import type { BackendEvaluationResponse } from "../../types/optimization";

export default function PassengerCoverage({ evaluation }: { evaluation: BackendEvaluationResponse }) {
  const before = evaluation.baseline?.metrics;
  const after = evaluation.candidate?.metrics;
  if (!before || !after || !before.total_demand || before.total_demand !== after.total_demand) return null;

  const change = after.served_passengers - before.served_passengers;
  const cost = after.operating_cost - before.operating_cost;
  const plans = [
    { label: "Baseline", metrics: before, color: "bg-slate-400" },
    { label: "Optimized", metrics: after, color: "bg-primary" },
  ];

  return (
    <section aria-label="Passenger coverage" className="space-y-3 tabular-nums">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="font-semibold">
          {change === 0 ? "Same number of riders served" : `${Math.abs(change).toLocaleString()} ${change > 0 ? "more" : "fewer"} riders served`}
        </h3>
        <span className="text-sm text-secondary">{before.total_demand.toLocaleString()} riders requested service</span>
      </div>
      {plans.map(({ label, metrics, color }) => {
        const share = 100 * metrics.served_passengers / metrics.total_demand;
        return (
          <div key={label} className="grid grid-cols-[5rem_1fr_7rem] items-center gap-2 text-sm sm:gap-4">
            <span>{label}</span>
            <div className="h-2.5 overflow-hidden rounded-full bg-slate-100">
              <div className={`h-full rounded-full ${color}`} style={{ width: share + "%" }} />
            </div>
            <span className="text-right">{metrics.served_passengers.toLocaleString()} ({share.toFixed(1)}%)</span>
          </div>
        );
      })}
      <p className="text-sm text-secondary">
        Skipped trips changed from {before.skipped_trips} to {after.skipped_trips}.
        {before.cost_available && after.cost_available && (
          cost === 0 ? " Operating cost stayed the same." :
            ` Operating cost ${cost > 0 ? "rose" : "fell"} by ${Math.abs(cost).toLocaleString(undefined, { maximumFractionDigits: 2 })} units.`
        )}
      </p>
    </section>
  );
}
