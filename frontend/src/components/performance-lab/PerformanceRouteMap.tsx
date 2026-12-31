import { useEffect, useMemo, useRef, useState } from "react";
import { BusFront, Layers, RotateCcw } from "lucide-react";
import { busLabel } from "../../lib/analysisLabels";
import { humanizeIdentifier } from "../../lib/presentation";
import AnalysisSelect from "./AnalysisSelect";
import { compareRoutes, defaultVehicle, tripsFor, type MapLayer } from "../../lib/routeComparison";
import type { BackendEvaluationResponse } from "../../types/optimization";
import type { OperationsData } from "../../types/operations";
import RunMapCanvas from "./RunMapCanvas";
import RouteSchedule from "./RouteSchedule";
import StopActivity from "./StopActivity";

interface Props {
  data: OperationsData | null;
  loading: boolean;
  evaluation: BackendEvaluationResponse | null;
  closedLinks?: [string, string][];
}

const noClosures: [string, string][] = [];
const layers: MapLayer[] = ["Original", "Compare", "Updated"];
const measures = [
  ["Scheduled trips", "trips"], ["Trips started", "departures"],
  ["Boardings", "boardings"], ["Peak onboard", "peak"],
] as const;

function RouteAnalysis({ evaluation, data, closedLinks }: {
  evaluation: BackendEvaluationResponse;
  data: OperationsData;
  closedLinks: [string, string][];
}) {
  const original = useMemo(() => tripsFor(evaluation.baseline_plan), [evaluation]);
  const updated = useMemo(() => tripsFor(evaluation.candidate_plan), [evaluation]);
  const vehicles = useMemo(() => [...new Set([...original, ...updated].map(trip => trip.vehicle_id))].sort(), [original, updated]);
  const [vehicle, setVehicle] = useState(() => defaultVehicle(original, updated));
  const [route, setRoute] = useState("");
  const [layer, setLayer] = useState<MapLayer>("Compare");
  const [preview, setPreview] = useState(() => !window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  const section = useRef<HTMLElement>(null);
  const comparison = useMemo(() => compareRoutes(evaluation, vehicle, route), [evaluation, vehicle, route]);
  const { baseline, candidate, routes, services } = comparison;
  const shown = preview ? "Original" : layer;

  useEffect(() => {
    if (!preview || !section.current) return;
    let timer: number | undefined;
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) {
        observer.disconnect();
        timer = window.setTimeout(() => setPreview(false), 1250);
      }
    }, { threshold: 0.25 });
    observer.observe(section.current);
    return () => {
      observer.disconnect();
      window.clearTimeout(timer);
    };
  }, [preview]);

  function selectRoute(id: string) {
    setPreview(false);
    setRoute(id === route ? "" : id);
    setLayer("Compare");
  }

  return (
    <section ref={section} className="min-w-0 overflow-hidden rounded-xl border border-border bg-white" aria-label="Route comparison">
      <div className="flex flex-col items-start justify-between gap-3 p-4 sm:p-5 md:flex-row md:items-center">
        <div>
          <h3 className="font-semibold text-foreground">Route comparison</h3>
          <p className="mt-1 text-sm text-secondary">
            {baseline.trips.length} original trips · {candidate.trips.length} updated trips
          </p>
        </div>
        <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
          <div className="w-full sm:w-36">
            <AnalysisSelect label="Compare bus assignments" compact icon={<BusFront size={17} className="text-secondary" />}
              value={vehicle} options={["", ...vehicles].map(id => ({ value: id, label: busLabel(id) }))}
              onChange={id => {
                setVehicle(id);
                setRoute("");
                setLayer("Compare");
                setPreview(false);
              }}
            />
          </div>
          <div className="flex w-full rounded-lg sm:w-auto bg-surface-secondary p-1" role="group" aria-label="Route layers">
            {layers.map(option => (
              <button type="button" key={option} aria-pressed={shown === option}
                className={`flex-1 rounded-md px-2 py-1.5 sm:px-3 text-sm font-medium ${shown === option ? "bg-white text-primary shadow-sm" : "text-secondary hover:text-foreground"}`}
                onClick={() => { setPreview(false); setLayer(option); }}>
                {option}
              </button>
            ))}
          </div>
        </div>
      </div>
      <div className="grid min-w-0 border-y border-border lg:grid-cols-[minmax(0,1fr)_296px]">
        <RunMapCanvas data={data} comparison={comparison} selectedRoute={route} onRoute={selectRoute} layer={shown} closedLinks={closedLinks} />
        <aside className="min-w-0 divide-y divide-border border-t border-border lg:border-l lg:border-t-0">
          <div className="p-4">
            <div className="mb-3 flex items-center justify-between">
              <h4 className="flex items-center gap-2 text-sm font-semibold"><Layers size={16} className="text-primary" />Trips by route</h4>
              {route && <button type="button" className="flex items-center gap-1 text-xs font-medium text-primary" onClick={() => selectRoute("")}><RotateCcw size={13} />All routes</button>}
            </div>
            <div className="grid grid-cols-[1fr_54px_54px] px-2 pb-1 text-right text-xs text-secondary"><span className="text-left">Route</span><span>Original</span><span>Updated</span></div>
            <div key={vehicle} className="h-56 overflow-y-auto overscroll-contain [scrollbar-width:thin]">
              {routes.map(row => (
                <button type="button" key={row.id} onClick={() => selectRoute(row.id)} aria-pressed={route === row.id}
                  aria-label={`${humanizeIdentifier(row.id)}, ${row.before} original trips, ${row.after} updated trips`}
                  className={`grid w-full grid-cols-[1fr_54px_54px] items-center rounded-md px-2 py-2 text-right text-sm tabular-nums ${route === row.id ? "bg-primary-soft text-primary" : "hover:bg-surface-secondary"}`}>
                  <span className="flex items-center gap-1.5 text-left font-medium">
                    <span className={`w-4 border-t-[3px] ${row.after ? "border-primary" : "border-dashed border-slate-500"}`} />{humanizeIdentifier(row.id)}
                    {(!row.before || !row.after) && <span className="text-xs text-secondary">{row.after ? "New" : "Removed"}</span>}
                  </span>
                  <span className="text-secondary">{row.before}</span>
                  <strong className="font-semibold text-primary">{row.after}</strong>
                </button>
              ))}
            </div>
          </div>
          <div className="p-4" aria-live="polite">
            <h4 className="mb-2 text-sm font-semibold">{busLabel(vehicle)} / {route ? humanizeIdentifier(route) : "All routes"}</h4>
            <table className="w-full table-fixed text-right text-sm tabular-nums">
              <thead className="text-xs text-secondary"><tr><th className="w-[49%] text-left font-medium">Run data</th><th className="font-medium">Original</th><th className="font-medium">Updated</th></tr></thead>
              <tbody>{measures.map(([label, key]) => (
                <tr key={key}>
                  <th className="py-1.5 text-left font-normal text-secondary">{label}</th>
                  {[baseline, candidate].map((plan, index) => <td key={index} className={index ? "font-semibold text-primary" : "text-secondary"}>
                    {(key === "trips" ? plan.trips.length : plan[key])?.toLocaleString() ?? "—"}
                  </td>)}
                </tr>
              ))}</tbody>
            </table>
          </div>
        </aside>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-xs text-secondary sm:px-5">
        <div className="flex flex-wrap gap-x-4 gap-y-2">
          <span className="flex items-center gap-2"><span className="w-6 border-t-[3px] border-dashed border-slate-500" />Original</span>
          <span className="flex items-center gap-2"><span className="w-6 border-t-[3px] border-blue-700" />Updated</span>
          <span className="flex items-center gap-2"><span className="size-2.5 rounded-full bg-slate-900" />Terminal</span>
          {closedLinks.length > 0 && <span className="flex items-center gap-2"><span className="w-6 border-t-[3px] border-dashed border-red-700" />Closed link</span>}
        </div>
        <p>Numbers mark route starts. Select a stop for passenger counts.</p>
      </div>
      {closedLinks.length > 0 && <p className="px-4 pb-3 text-xs text-secondary sm:px-5">
        Closed links apply to both plans. Red dashes connect the affected stops. Detours use the current network geometry.
      </p>}
      <StopActivity key={`stops-${vehicle}-${route}`} comparison={comparison} data={data} route={route} />
      <RouteSchedule key={`trips-${vehicle}-${route}`} services={services} stops={data.stops} />
    </section>
  );
}

export default function PerformanceRouteMap({ evaluation, data, loading, closedLinks = noClosures }: Props) {
  if (loading) return (
    <section role="status" className="overflow-hidden rounded-xl border border-border bg-white">
      <div className="h-[184px] p-4 sm:h-[144px] sm:p-5 md:h-[88px]">
        <p className="font-semibold text-foreground">Route comparison</p>
        <p className="mt-1 text-sm text-secondary">Loading route comparison…</p>
      </div>
      <div className="h-[868px] bg-surface-secondary sm:h-[958px] lg:h-[510px]" />
      <div className="h-36" />
    </section>
  );
  if (!evaluation) return null;
  if (!evaluation.baseline_plan || !evaluation.candidate_plan) return <p>Route plans are unavailable for this run.</p>;
  if (!data?.stops.length) return <p role="alert" className="text-sm text-secondary">Route map unavailable. Network data could not be loaded.</p>;
  return <RouteAnalysis key={evaluation.evaluation_id ?? evaluation.baseline?.run_id} evaluation={evaluation} data={data} closedLinks={closedLinks} />;
}
