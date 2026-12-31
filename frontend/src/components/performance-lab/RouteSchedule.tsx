import { busLabel, stopName } from "../../lib/analysisLabels";
import { humanizeIdentifier } from "../../lib/presentation";
import type { Stop } from "../../types/operations";
import { clock, type RouteComparison } from "../../lib/routeComparison";
import type { BackendAssignment } from "../../types/optimization";

function serviceText(trip: BackendAssignment | undefined, stops: Stop[]) {
  if (!trip) return "—";
  return (
    <>
      <span>{clock(trip.departure_min)} · {busLabel(trip.vehicle_id)} · {humanizeIdentifier(trip.route_id)}</span>
      {Object.entries(trip.stop_holds_min ?? {}).map(([stop, hold]) =>
        <div key={stop} className="text-xs text-secondary">Hold at {stopName(stop, stops)} for {hold} min</div>
      )}
      {trip.stage_to_stop_id && <div className="text-xs text-secondary">Stage at {stopName(trip.stage_to_stop_id, stops)} after trip</div>}
    </>
  );
}

export default function RouteSchedule({ services, stops }: Pick<RouteComparison, "services"> & { stops: Stop[] }) {
  const count = (field: string) => services.filter(service => service.fields.includes(field)).length;
  return (
    <details className="border-t border-border">
      <summary className="cursor-pointer px-4 py-3 text-sm font-medium hover:bg-slate-50 sm:px-5">
        Trip schedule
        <span className="ml-2 text-xs font-normal text-secondary">
          {count("Bus")} reassigned · {count("Time")} retimed · {count("Added")} added · {count("Removed")} removed
        </span>
      </summary>
      <div className="max-h-72 overflow-auto border-t border-border">
        <table className="w-full min-w-[680px] text-left text-sm tabular-nums">
          <thead className="sticky top-0 bg-surface-secondary text-xs text-secondary">
            <tr>{["Original", "Updated", "Changes"].map(title => <th key={title} className="px-4 py-2 font-medium">{title}</th>)}</tr>
          </thead>
          <tbody className="divide-y divide-border">
            {services.map(({ id, oldTrip, newTrip, fields }) => (
              <tr key={id}>
                <td className="px-4 py-2 text-secondary">{serviceText(oldTrip, stops)}</td>
                <td className="px-4 py-2">{serviceText(newTrip, stops)}</td>
                <td className="px-4 py-2 text-secondary">{fields.join(", ") || "Same assignment"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
