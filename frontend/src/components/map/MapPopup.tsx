import { useLayoutEffect, useRef, type ReactNode } from "react";
import type { Popup as LeafletPopup } from "leaflet";
import { Popup, useMap } from "react-leaflet";

export default function MapPopup({ children }: { children: ReactNode }) {
  const popup = useRef<LeafletPopup>(null);
  const map = useMap();

  useLayoutEffect(() => {
    const instance = popup.current;
    if (!instance) return;
    let frame: number;
    function fitPopup() {
      frame = requestAnimationFrame(() => {
        const element = instance?.getElement();
        if (!element || !instance?.isOpen()) return;
        const box = element.getBoundingClientRect();
        const viewport = map.getContainer().getBoundingClientRect();
        const horizontal = Math.min(0, box.left - viewport.left - 10) + Math.max(0, box.right - viewport.right + 10);
        const vertical = Math.min(0, box.top - viewport.top - 10) + Math.max(0, box.bottom - viewport.bottom + 10);
        if (horizontal || vertical) map.panBy([horizontal, vertical], { animate: false });
      });
    }
    instance.on("add", fitPopup);
    return () => {
      instance.off("add", fitPopup);
      cancelAnimationFrame(frame);
    };
  }, [map]);

  return (
    <Popup ref={popup} pane="popupPane" maxWidth={235} autoPan={false}>
      {children}
    </Popup>
  );
}
