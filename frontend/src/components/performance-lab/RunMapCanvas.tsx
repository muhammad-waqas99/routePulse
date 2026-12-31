import MapPopup from "../map/MapPopup";
import { useEffect, useMemo, useState } from "react";
import { latLngBounds } from "leaflet";
import { CircleMarker, MapContainer, Pane, Polyline, TileLayer, Tooltip, useMap } from "react-leaflet";
import { describeRun } from "../../lib/analysisLabels";
import { humanizeIdentifier } from "../../lib/presentation";
import { Scan } from "lucide-react";
import { networkMapConfig } from "../../config/networkMap";
import { getClosurePaths, useRoadRouteGeometries, type LatLng } from "../../lib/mapRoutes";
import { stopMetrics, stopValue, type MapLayer, type RouteComparison } from "../../lib/routeComparison";
import type { OperationsData } from "../../types/operations";

interface Props {
  data: OperationsData;
  comparison: RouteComparison;
  selectedRoute: string;
  onRoute: (id: string) => void;
  layer: MapLayer;
  closedLinks: [string, string][];
}

function MapFrame({ coordinates }: { coordinates: LatLng[] }) {
  const map = useMap();
  const bounds = useMemo(() => latLngBounds(coordinates), [coordinates]);
  useEffect(() => {
    const fit = () => {
      map.invalidateSize();
      if (bounds.isValid()) map.fitBounds(bounds, { padding: [44, 44], maxZoom: 15, animate: false });
    };
    const observer = new ResizeObserver(fit);
    observer.observe(map.getContainer());
    fit();
    return () => observer.disconnect();
  }, [bounds, map]);

  return (
    <button type="button" aria-label="Fit routes to map" title="Fit routes to map"
      className="absolute right-3 top-3 z-[500] rounded-lg border border-border bg-white p-2 text-foreground shadow-sm hover:bg-slate-50"
      onClick={() => map.fitBounds(bounds, { padding: [44, 44], maxZoom: 15, animate: false })}>
      <Scan size={18} />
    </button>
  );
}

const grey = "#64748b";
const blue = "#1d4ed8";

export default function RunMapCanvas({ data, comparison, selectedRoute, onRoute, layer, closedLinks }: Props) {
  const [tileError, setTileError] = useState(false);
  const geometry = useRoadRouteGeometries(data.routes, data.stops);
  const { closed, detours, via } = useMemo(() => getClosurePaths(data.routes, data.stops, closedLinks), [data, closedLinks]);
  const { baseline, candidate, routes } = comparison;
  const paths = useMemo(() => routes.filter(route => !selectedRoute || route.id === selectedRoute).map(route => ({
    ...route, points: detours.get(route.id) ?? geometry[route.id] ?? [],
  })), [routes, selectedRoute, detours, geometry]);
  const visible = paths.filter(route =>
    (layer !== "Updated" && route.before) || (layer !== "Original" && route.after)
  );
  const stopIds = new Set(data.routes.filter(route => visible.some(item => item.id === route.id)).flatMap(route => route.stopIds));
  const stops = data.stops.filter(stop => stopIds.has(stop.id) && Number.isFinite(stop.latitude) && Number.isFinite(stop.longitude));
  const showClosure = visible.some(item => detours.has(item.id));
  const waypoints = new Set(visible.flatMap(item => [...(via.get(item.id) ?? [])]));
  const frame = useMemo(() => paths.flatMap(path => path.points), [paths]);

  if (!visible.length || !frame.length) {
    return <div className="grid h-[360px] sm:h-[450px] lg:h-full place-items-center bg-surface-secondary text-sm text-secondary">
      {visible.length ? "Route geometry unavailable." : "No trips in this layer. Select Compare to see both plans."}
    </div>;
  }

  return (
    <div className="relative isolate h-[360px] min-w-0 sm:h-[450px] lg:h-full lg:min-h-[455px]" aria-label="Planned service routes and stop activity" role="region">
      <MapContainer center={networkMapConfig.center} zoom={networkMapConfig.zoom} zoomSnap={0.25}
        minZoom={9} maxZoom={18} scrollWheelZoom={false} className="h-full w-full bg-slate-100 [&_path:focus:not(:focus-visible)]:outline-none">
        <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" className="saturate-[0.35] opacity-80"
          eventHandlers={{ tileerror: () => setTileError(true) }} />
        <MapFrame coordinates={frame} />
        {visible.map(route => route.points.length > 1 && (
          <Polyline key={route.id} positions={route.points} interactive={false}
            pathOptions={{ color: "white", weight: layer !== "Updated" && route.before ? 15 : 8, opacity: 0.85 }} />
        ))}
        <Pane name="analysis-original" style={{ zIndex: 410 }}>
          {layer !== "Updated" && visible.filter(route => route.before && route.points.length > 1).map(route => (
            <Polyline key={route.id} positions={route.points} eventHandlers={{ click: () => onRoute(route.id) }}
              pathOptions={{ color: grey, weight: layer === "Compare" && route.after ? 12 : 6, opacity: 0.95, dashArray: "12 7", lineCap: "butt" }}>
              <Tooltip pane="tooltipPane">{humanizeIdentifier(route.id)} · {route.before} original trips</Tooltip>
            </Polyline>
          ))}
        </Pane>
        <Pane name="analysis-updated" style={{ zIndex: 420 }}>
          {layer !== "Original" && visible.filter(route => route.after && route.points.length > 1).map(route => (
            <Polyline key={route.id} positions={route.points} eventHandlers={{ click: () => onRoute(route.id) }}
              pathOptions={{ color: blue, weight: 4.5, opacity: 0.96 }}>
              <Tooltip pane="tooltipPane">{humanizeIdentifier(route.id)} · {route.after} updated trips</Tooltip>
            </Polyline>
          ))}
        </Pane>
        <Pane name="analysis-closures" style={{ zIndex: 430 }}>
          {showClosure && [...closed].map(([label, points]) => (
            <Polyline key={label} positions={points} pathOptions={{ color: "#b91c1c", weight: 3, dashArray: "4 6" }}>
              <Tooltip pane="tooltipPane">Closed link · {describeRun(label, data.stops)}</Tooltip>
            </Polyline>
          ))}
          {data.stops.filter(stop => waypoints.has(stop.id) && !stopIds.has(stop.id)).map(stop => (
            <CircleMarker key={stop.id} center={[stop.latitude, stop.longitude]} radius={5}
              pathOptions={{ color: "#0f172a", weight: 2, fillColor: "white", fillOpacity: 1 }}>
              <Tooltip pane="tooltipPane" direction="left" offset={[-5, 0]}>Via {stop.name}</Tooltip>
            </CircleMarker>
          ))}
        </Pane>
        <Pane name="analysis-stops" style={{ zIndex: 510 }}>
          {stops.map(stop => {
            const serving = data.routes.filter(route => route.stopIds.includes(stop.id) && visible.some(row => row.id === route.id));
            const starts = serving.filter(route => route.stopIds[0] === stop.id);
            const current = layer !== "Original" && serving.some(route => visible.some(row => row.id === route.id && row.after));
            const end = serving.every(route => route.stopIds.at(-1) === stop.id);
            const plans = [baseline, candidate];
            return (
              <CircleMarker key={stop.id} center={[stop.latitude, stop.longitude]} radius={end ? 8 : starts.length ? 7 : 5.5}
                pathOptions={{ color: "#fff", weight: 2, fillColor: end ? "#0f172a" : current ? blue : grey, fillOpacity: 1 }}>
                {starts.length || end ? (
                  <Tooltip pane="tooltipPane" permanent direction={end ? "bottom" : "top"} offset={[0, end ? 7 : -7]} opacity={1} className="font-semibold">
                    {starts.length ? starts.map(route => humanizeIdentifier(route.id).replace("Route ", "")).join(", ") : "Terminal"}
                  </Tooltip>
                ) : <Tooltip pane="tooltipPane">{stop.name}</Tooltip>}
                <MapPopup>
                  <div className="min-w-44 space-y-1.5 text-xs text-secondary">
                    <strong className="block text-sm text-foreground">{stop.name}</strong>
                    <div>{serving.map(route => humanizeIdentifier(route.id)).join(", ")}</div>
                    <table className="w-full text-right tabular-nums">
                      <thead><tr><th /><th>Original</th><th>Updated</th></tr></thead>
                      <tbody>{stopMetrics.map(([label, key]) => (
                        <tr key={key}><th className="py-1 text-left font-medium">{label}</th>
                          {plans.map((plan, side) => <td key={side}>{stopValue(plan, stop.id, key)}</td>)}
                        </tr>
                      ))}</tbody>
                    </table>
                  </div>
                </MapPopup>
              </CircleMarker>
            );
          })}
        </Pane>
      </MapContainer>
      {tileError && <p className="absolute bottom-6 left-3 z-[500] max-w-[80%] rounded-md bg-white px-3 py-1 text-xs text-secondary shadow">Some street tiles failed to load. Route data is still available.</p>}
    </div>
  );
}
