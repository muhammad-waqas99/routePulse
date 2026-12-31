export type ScenarioCategory = "Normal" | "Stress Test" | "Disruption";

export interface Scenario {
  id: string;
  name: string;
  category: ScenarioCategory;
  description: string;
  evaluationHorizonMin: number;
  demandMultipliers: Record<string, number>;
  travelTimeMultipliers: Record<string, number>;
  unavailableVehicleIds: string[];
  closedLinks?: [string, string][];
}

export interface BackendScenario {
  scenario_id: string;
  description?: string;
  breakdowns_min?: Record<string, number>;
  closed_links?: [string, string][];
  evaluation_horizon_min: number;
  demand_multipliers: Record<string, number>;
  travel_time_multipliers: Record<string, number>;
  unavailable_vehicle_ids: string[];
}
