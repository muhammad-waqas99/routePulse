import type { PerformanceMetrics, PerformanceMetric } from "../../types/performanceLab";

const measures = [
  ["averageWaitingTime", "Average wait"],
  ["unservedPassengers", "Unserved riders"],
  ["capacityViolations", "Capacity violations"],
  ["vehicleDistance", "Distance"],
  ["operatingCost", "Operating cost"],
] as const;

function format(value: number, unit: string) {
  const suffix = unit === "cost units" ? " units" : ["min", "km"].includes(unit) ? " " + unit : "";
  return value.toLocaleString(undefined, { maximumFractionDigits: 1 }) + suffix;
}

function MetricChange({ metric }: { metric: PerformanceMetric }) {
  const { baseline, optimized, lowerIsBetter, unit } = metric;
  const change = optimized - baseline;
  if (!change) return <span className="text-secondary">No change</span>;
  const better = lowerIsBetter ? change < 0 : change > 0;
  const percent = baseline ? Math.abs(change / baseline) * 100 : null;
  const difference = format(Math.abs(change), unit);
  const rate = percent === null ? "" : " (" + (percent < 0.1 ? "<0.1" : percent.toFixed(1)) + "%)";

  return (
    <span className={better ? "text-emerald-700" : "text-amber-800"}>
      {change < 0 ? "−" : "+"}{difference}{rate}
    </span>
  );
}

export default function PerformanceKpiCards({ metrics }: { metrics?: PerformanceMetrics }) {
  return (
    <section aria-label="Optimized results compared with the baseline" aria-busy={!metrics}
      className="grid grid-cols-2 overflow-hidden rounded-xl border border-border bg-white tabular-nums md:grid-cols-5">
      {measures.map(([key, title]) => {
        const metric = metrics?.[key];
        return (
          <div key={key} className="min-w-0 border-border px-3 py-3 max-md:border-b max-md:odd:border-r max-md:last:col-span-2 max-md:last:border-0 md:border-r md:last:border-0 xl:px-4">
            <h3 className="truncate text-xs font-medium text-secondary" title={title}>{title}</h3>
            {metrics ? (
              <>
                <p className="mt-1 text-lg font-semibold md:max-xl:text-base md:max-xl:leading-7 xl:text-xl">{metric ? format(metric.optimized, metric.unit) : "—"}</p>
                <p className="mt-1 min-h-4 text-xs text-secondary">{metric ? "Baseline " + format(metric.baseline, metric.unit) : "Unavailable"}</p>
                <p className="mt-1 min-h-4 text-xs font-medium md:max-xl:min-h-8">{metric && <MetricChange metric={metric} />}</p>
              </>
            ) : <div className="mt-1 h-[68px] md:h-[84px] xl:h-[68px] rounded-md bg-surface-secondary" />}
          </div>
        );
      })}
    </section>
  );
}
