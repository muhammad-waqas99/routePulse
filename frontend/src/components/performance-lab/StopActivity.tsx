import { stopMetrics, stopValue, type RouteComparison } from "../../lib/routeComparison";
import type { OperationsData } from "../../types/operations";

interface Props {
  comparison: RouteComparison;
  data: OperationsData;
  route: string;
}

export default function StopActivity({ comparison, data, route }: Props) {
  const { baseline, candidate, routes } = comparison;
  const selected = new Set(route ? [route] : routes.map(item => item.id));
  const stopIds = new Set(data.routes.filter(item => selected.has(item.id)).flatMap(item => item.stopIds));
  const stops = data.stops.filter(stop => stopIds.has(stop.id));
  const ranked = stops.map(stop => ({
    stop,
    difference: (candidate.stops.get(stop.id)?.boardings ?? 0) - (baseline.stops.get(stop.id)?.boardings ?? 0),
  })).sort((left, right) => Math.abs(right.difference) - Math.abs(left.difference));
  const largest = baseline.recorded && candidate.recorded && ranked[0]?.difference ? ranked[0] : null;

  return (
    <details className="border-t border-border">
      <summary className="cursor-pointer px-4 py-3 text-sm font-medium hover:bg-slate-50 sm:px-5">
        Stop activity
        <span className="ml-2 text-xs font-normal text-secondary">
          {largest ? `Largest change at ${largest.stop.name} · ${Math.abs(largest.difference)} ${largest.difference > 0 ? "more" : "fewer"} boardings` : `${stops.length} stops`}
        </span>
      </summary>
      <div className="max-h-72 overflow-auto border-t border-border">
        <table className="w-full min-w-[610px] text-right text-sm tabular-nums">
          <thead className="sticky top-0 bg-surface-secondary text-xs text-secondary">
            <tr>
              <th className="px-4 py-2 text-left font-medium">Stop</th>
              {stopMetrics.map(([name]) => <th key={name} className="px-4 py-2 font-medium">{name}<br />Original / Updated</th>)}
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {ranked.map(({ stop }) => (
              <tr key={stop.id}>
                <th className="px-4 py-2 text-left font-medium">{stop.name}</th>
                {stopMetrics.map(([, key]) => (
                  <td className="whitespace-nowrap px-4 py-2 text-secondary" key={key}>
                    {stopValue(baseline, stop.id, key)} / <strong className="font-medium text-primary">{stopValue(candidate, stop.id, key)}</strong>
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
