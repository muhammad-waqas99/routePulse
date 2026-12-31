import AnalysisDetails from "./AnalysisDetails";
import { CalendarClock, LoaderCircle, Play, Waypoints } from "lucide-react";
import type { PerformanceRun } from "../../types/performanceLab";
import type { Scenario } from "../../types/scenarios";
import type { Stop } from "../../types/operations";
import { describeRun, runDate } from "../../lib/analysisLabels";
import AnalysisSelect from "./AnalysisSelect";

type Props = {
  scenarios: { value: string; label: string }[];
  scenario?: Scenario;
  legacyRun: boolean;
  stops: Stop[];
  runs: PerformanceRun[];
  selectedScenarioId: string;
  selectedRunId: string;
  onScenarioChange: (scenarioId: string) => void;
  onRunChange: (runId: string) => void;
  onRunEvaluation: () => void;
  isRunning: boolean;
  loading: boolean;
};

export default function PerformanceLabHeader({
  scenarios, scenario, legacyRun, stops, runs, selectedScenarioId, selectedRunId,
  onScenarioChange, onRunChange, onRunEvaluation, isRunning, loading,
}: Props) {
  const disabled = loading || isRunning;
  const runOptions = runs.map((run, index) => ({
    value: run.runId,
    label: runDate(run.createdAt),
    detail: [index === 0 && "Latest", run.status === "completed" ? "Feasible" : "Needs review"].filter(Boolean).join(" · "),
  }));

  return (
    <section aria-label="Analysis controls" className="min-w-0 rounded-xl border border-border bg-white p-4 sm:p-5">
      <div className="grid min-w-0 items-end gap-3 sm:grid-cols-2 md:grid-cols-[1fr_1.1fr_10rem] lg:grid-cols-2 xl:grid-cols-[1fr_1.1fr_10rem]">
        <AnalysisSelect label="Scenario" icon={<Waypoints size={17} className="text-secondary" />}
          value={selectedScenarioId} options={loading ? [] : scenarios} onChange={onScenarioChange}
          disabled={disabled} placeholder="Loading scenarios…" />
        <AnalysisSelect label="Saved run" icon={<CalendarClock size={17} className="text-secondary" />}
          value={selectedRunId} options={runOptions} onChange={onRunChange}
          disabled={disabled} placeholder={loading ? "Loading runs…" : "No saved runs"} />
        <button type="button" onClick={onRunEvaluation} disabled={disabled} aria-busy={isRunning}
          className="inline-flex h-11 items-center justify-center gap-2 rounded-lg bg-primary px-4 text-sm font-semibold text-white hover:bg-primary/90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary disabled:cursor-wait disabled:opacity-60 sm:col-span-2 md:col-span-1 lg:col-span-2 xl:col-span-1">
          {isRunning ? <LoaderCircle size={16} className="motion-safe:animate-spin" /> : <Play size={15} fill="currentColor" />}
          {isRunning ? "Running…" : "Run analysis"}
        </button>
      </div>
      <div className="mt-3 flex min-h-5 items-start justify-between gap-3 text-sm text-secondary">
        <AnalysisDetails title="Scenario details">
          {scenario && (
            <div className="space-y-2 border-t border-border p-5">
              {legacyRun && <p className="font-medium">This older run has no saved scenario settings. Current settings are shown below.</p>}
              <p>{describeRun(scenario.description, stops)}</p>
              {Object.entries(scenario.demandMultipliers).map(([stop, multiplier]) =>
                <p key={stop}>{describeRun(stop, stops)} · {multiplier}× demand</p>
              )}
              {Object.entries(scenario.travelTimeMultipliers).map(([route, multiplier]) =>
                <p key={route}>{describeRun(route, stops)} · {multiplier}× travel time</p>
              )}
              {!!scenario.unavailableVehicleIds.length && <p>Unavailable buses · {scenario.unavailableVehicleIds.map(id => describeRun(id, stops)).join(", ")}</p>}
            </div>
          )}
        </AnalysisDetails>
        {scenario && <span className="shrink-0 tabular-nums">{scenario.evaluationHorizonMin} min</span>}
      </div>
    </section>
  );
}
