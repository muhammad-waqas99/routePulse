import AnalysisDetails from "./AnalysisDetails";
import type { BackendEvaluationResponse } from "../../types/optimization";
import type { Stop } from "../../types/operations";
import { humanizeIdentifier } from "../../lib/presentation";
import { describeRun } from "../../lib/analysisLabels";
import { compareServices, tripsFor } from "../../lib/routeComparison";

interface Props {
  evaluation: BackendEvaluationResponse | null;
  stops: Stop[];
  error: string | null;
}

export default function PerformanceRunDetail({ evaluation, stops, error }: Props) {
  if (error) return <p role="alert" className="rounded-xl bg-warning-soft p-4 text-sm text-warning">Run details unavailable. {error}</p>;
  if (!evaluation) return null;

  const validation = evaluation.comparison.candidate_validation;
  const findings = [
    ...(validation?.violations ?? []).map(issue => {
      if (issue.code === "CAPACITY_EXCEEDED" && typeof issue.actual_load === "number" && typeof issue.capacity === "number") {
        const service = [issue.route_id, issue.vehicle_id].filter(Boolean).join(" · ");
        return `${service} carried ${issue.actual_load} passengers with capacity for ${issue.capacity}.`;
      }
      return issue.message ?? issue.detail ?? issue.reason ?? humanizeIdentifier(issue.code ?? "Constraint issue");
    }),
    ...(validation?.unverified_constraints ?? []).map(issue => issue.reason ?? humanizeIdentifier(issue.code ?? "Unverified constraint")),
  ];
  const counts = new Map<string, number>();
  for (const event of evaluation.candidate?.events ?? []) {
    counts.set(event.event_type, (counts.get(event.event_type) ?? 0) + 1);
  }
  const changes = evaluation.baseline_plan && evaluation.candidate_plan
    ? compareServices(tripsFor(evaluation.baseline_plan), tripsFor(evaluation.candidate_plan)).filter(service => service.fields.length)
    : [];
  const assignments = changes.flatMap(({ oldTrip, newTrip }) => [oldTrip, newTrip].filter(trip => !!trip));
  const statistics = [
    ["Trips changed", changes.length],
    ["Routes affected", new Set(assignments.map(trip => trip.route_id)).size],
    ["Buses involved", new Set(assignments.map(trip => trip.vehicle_id)).size],
    ["Extra trips", evaluation.candidate_plan?.extra_trips.length],
    ["Unassigned trips", evaluation.candidate_plan?.unassigned_trip_ids.length],
  ] as const;

  return (
    <section className="rounded-xl border border-border bg-white p-4 sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-semibold">Operational analysis</h3>
        <span className={validation?.feasible && !findings.length ? "text-sm text-success" : "text-sm text-warning"}>
          {validation?.feasible && !findings.length ? "Constraints passed" : "Review constraints"}
        </span>
      </div>
      <dl className="mt-3 flex flex-wrap gap-x-8 gap-y-3 text-sm">
        {statistics.map(([label, count]) => count ? (
          <div key={label}><dt className="text-secondary">{label}</dt><dd className="text-lg font-semibold">{count}</dd></div>
        ) : null)}
      </dl>
      {findings.length > 0 && (
        <div className="mt-3 text-sm">
          <h4 className="font-medium">Constraint findings ({findings.length})</h4>
          <ul className="mt-2 max-h-56 list-disc space-y-1 overflow-auto pl-5 text-secondary">
            {findings.map((finding, index) => <li key={String(finding) + index}>{describeRun(String(finding), stops)}</li>)}
          </ul>
        </div>
      )}
      {!!counts.size && (
        <div className="mt-3">
          <AnalysisDetails title="Run activity">
            <dl className="grid gap-x-5 gap-y-2 border-t border-border p-5 text-sm sm:grid-cols-2">
              {[...counts].map(([event, count]) => (
                <div key={event} className="flex justify-between gap-2">
                  <dt className="text-secondary">{humanizeIdentifier(event)}</dt><dd>{count.toLocaleString()}</dd>
                </div>
              ))}
            </dl>
          </AnalysisDetails>
        </div>
      )}
    </section>
  );
}
