import type { BackendAssignment, BackendEvaluationResponse, BackendPlan, BackendSimulationResult } from "../types/optimization";

export type MapLayer = "Original" | "Compare" | "Updated";

export function tripsFor(plan: BackendPlan | null) {
  return plan ? [...plan.assignments, ...plan.extra_trips] : [];
}

export function defaultVehicle(before: BackendAssignment[], after: BackendAssignment[]) {
  const vehicles = new Set([...before, ...after].map(trip => trip.vehicle_id));
  let selected = "";
  let bestScore = 0;
  for (const vehicle of vehicles) {
    const original = new Set(before.filter(trip => trip.vehicle_id === vehicle).map(trip => trip.route_id));
    const updated = new Set(after.filter(trip => trip.vehicle_id === vehicle).map(trip => trip.route_id));
    if (!original.size || !updated.size) continue;
    const added = [...updated].filter(route => !original.has(route)).length;
    const removed = [...original].filter(route => !updated.has(route)).length;
    const score = added + removed;
    if (score > bestScore) {
      selected = vehicle;
      bestScore = score;
    }
  }
  return selected;
}

function summarizePlan(trips: BackendAssignment[], simulation: BackendSimulationResult | null) {
  const ids = new Set(trips.map(trip => trip.trip_id));
  const stops = new Map<string, { boardings: number; exits: number; visits: number; peak: number }>();
  const departures = new Set<string>();
  let boardings = 0;
  let peak = 0;
  for (const event of simulation?.vehicle_histories ?? []) {
    if (!event.trip_id || !ids.has(event.trip_id) || !event.stop_id) continue;
    const stop = stops.get(event.stop_id) ?? { boardings: 0, exits: 0, visits: 0, peak: 0 };
    if (event.event === "departure") {
      if (event.segment_index === 0) departures.add(event.trip_id);
      stop.boardings += event.onboard;
      boardings += event.onboard;
      stop.peak = Math.max(stop.peak, event.load);
      peak = Math.max(peak, event.load);
      stop.visits++;
    } else if (event.event === "arrival") {
      stop.exits += event.onboard;
    }
    stops.set(event.stop_id, stop);
  }
  const recorded = Boolean(simulation?.vehicle_histories?.length);
  return {
    trips, stops, recorded,
    departures: recorded ? departures.size : null,
    boardings: recorded ? boardings : null,
    peak: recorded && departures.size ? peak : null,
  };
}

export function compareRoutes(evaluation: BackendEvaluationResponse, vehicle: string, route: string) {
  const original = tripsFor(evaluation.baseline_plan);
  const updated = tripsFor(evaluation.candidate_plan);
  const matchesVehicle = (trip: BackendAssignment) => !vehicle || trip.vehicle_id === vehicle;
  const matchesRoute = (trip: BackendAssignment) => !route || trip.route_id === route;
  const before = original.filter(matchesVehicle);
  const after = updated.filter(matchesVehicle);
  const routeIds = [...new Set([...before, ...after].map(trip => trip.route_id))].sort();
  const routes = routeIds.map(id => ({
    id,
    before: before.filter(trip => trip.route_id === id).length,
    after: after.filter(trip => trip.route_id === id).length,
  }));
  const baseline = summarizePlan(before.filter(matchesRoute), evaluation.baseline);
  const candidate = summarizePlan(after.filter(matchesRoute), evaluation.candidate);
  const selected = [...baseline.trips, ...candidate.trips];
  const services = compareServices(original, updated, selected);
  return { routes, baseline, candidate, services };
}

export function compareServices(original: BackendAssignment[], updated: BackendAssignment[], selected = [...original, ...updated]) {
  const beforeById = new Map(original.map(trip => [trip.trip_id, trip]));
  const afterById = new Map(updated.map(trip => [trip.trip_id, trip]));
  const tripIds = new Set(selected.map(trip => trip.trip_id));
  return [...tripIds].map(id => {
    const oldTrip = beforeById.get(id);
    const newTrip = afterById.get(id);
    const fields: string[] = [];
    if (!oldTrip) fields.push("Added");
    else if (!newTrip) fields.push("Removed");
    else {
      if (oldTrip.vehicle_id !== newTrip.vehicle_id) fields.push("Bus");
      if (oldTrip.route_id !== newTrip.route_id) fields.push("Route");
      if (oldTrip.departure_min !== newTrip.departure_min) fields.push("Time");
      if (oldTrip.stage_to_stop_id !== newTrip.stage_to_stop_id) fields.push("Staging");
      const holdStops = new Set([...Object.keys(oldTrip.stop_holds_min ?? {}), ...Object.keys(newTrip.stop_holds_min ?? {})]);
      if ([...holdStops].some(stop => oldTrip.stop_holds_min?.[stop] !== newTrip.stop_holds_min?.[stop])) fields.push("Hold");
    }
    return { id, oldTrip, newTrip, fields, time: oldTrip?.departure_min ?? newTrip?.departure_min ?? 0 };
  }).sort((left, right) => left.time - right.time || left.id.localeCompare(right.id));
}

export type RouteComparison = ReturnType<typeof compareRoutes>;

export function clock(minutes: number) {
  const day = Math.floor(minutes / 1440);
  const normalized = ((Math.trunc(minutes) % 1440) + 1440) % 1440;
  return `${String(Math.floor(normalized / 60)).padStart(2, "0")}:${String(normalized % 60).padStart(2, "0")}${day ? ` +${day}d` : ""}`;
}

export const stopMetrics = [
  ["Boardings", "boardings"],
  ["Alightings", "exits"],
  ["Peak load", "peak"],
] as const;

export function stopValue(plan: RouteComparison["baseline"], stopId: string, key: typeof stopMetrics[number][1]) {
  const stop = plan.stops.get(stopId);
  if (!plan.recorded || (key === "peak" && !stop?.visits)) return "—";
  return stop?.[key] ?? 0;
}
