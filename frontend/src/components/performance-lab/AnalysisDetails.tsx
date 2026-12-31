import { useId, useRef, type ReactNode } from "react";
import { ChevronDown, X } from "lucide-react";

interface Props {
  title: string;
  summary?: ReactNode;
  children: ReactNode;
}

export default function AnalysisDetails({ title, summary, children }: Props) {
  const id = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  return (
    <>
      <button type="button" aria-haspopup="dialog" aria-controls={id}
        className={`flex min-w-0 items-center gap-2 text-left text-sm font-medium hover:text-primary ${summary ? "w-full border-t border-border px-4 py-3 hover:bg-slate-50 sm:px-5" : ""}`}
        onClick={() => dialog.current?.showModal()}>
        <span className="shrink-0">{title}</span>
        {summary && <span className="min-w-0 flex-1 text-xs font-normal text-secondary">{summary}</span>}
        <ChevronDown size={16} aria-hidden className="shrink-0" />
      </button>
      <dialog id={id} ref={dialog} aria-labelledby={id + "-title"}
        className="fixed inset-0 m-auto max-h-[85dvh] w-[min(54rem,94vw)] max-w-none overflow-hidden rounded-xl border border-border bg-white text-foreground shadow-xl backdrop:bg-slate-950/35"
        onClick={event => {
          if (event.target === dialog.current) dialog.current?.close();
        }}>
        <div className="flex max-h-[84dvh] flex-col">
          <div className="flex shrink-0 items-center justify-between gap-4 px-4 py-3 sm:px-5">
            <h3 className="font-semibold" id={id + "-title"}>{title}</h3>
            <button type="button" aria-label="Close details" onClick={() => dialog.current?.close()}
              className="rounded-lg p-2 text-secondary hover:bg-surface-secondary focus-visible:outline-primary">
              <X size={19} />
            </button>
          </div>
          <div className="min-h-0 overflow-auto overscroll-contain">{children}</div>
        </div>
      </dialog>
    </>
  );
}
