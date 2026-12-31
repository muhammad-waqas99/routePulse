import assert from "node:assert/strict";
import test from "node:test";
import { compareRoutes, compareServices, defaultVehicle, stopValue } from "../src/lib/routeComparison.ts";

const original = { trip_id: "T01", vehicle_id: "BUS01", route_id: "R01", departure_min: 420 };
const reassigned = { ...original, vehicle_id: "BUS02", departure_min: 425 };
const extra = { ...original, trip_id: "T02", route_id: "R02" };
const evaluation = {
  baseline_plan: { assignments: [original], extra_trips: [] },
  candidate_plan: { assignments: [reassigned], extra_trips: [extra] },
  baseline: {
    vehicle_histories: [
      { trip_id: "T01", event: "departure", stop_id: "S02", segment_index: 0, onboard: 7, load: 7 },
      { trip_id: "T01", event: "departure", stop_id: "S03", segment_index: 1, onboard: 2, load: 9 },
      { trip_id: "T01", event: "arrival", stop_id: "S01", segment_index: 1, onboard: 9, load: 0 },
    ],
  },
  candidate: null,
};

test("a bus filter preserves the counterpart of a reassigned trip", () => {
  const { routes, services } = compareRoutes(evaluation, "BUS01", "");
  assert.deepEqual(routes, [
    { id: "R01", before: 1, after: 0 },
    { id: "R02", before: 0, after: 1 },
  ]);
  assert.equal(services.find(row => row.id === "T01").newTrip, reassigned);
  assert.deepEqual(services.find(row => row.id === "T01").fields, ["Bus", "Time"]);
  assert.deepEqual(services.find(row => row.id === "T02").fields, ["Added"]);
  assert.equal(defaultVehicle([original], [reassigned, extra]), "BUS01");
});

test("route totals distinguish boardings from onboard load and missing observations", () => {
  const { baseline, candidate } = compareRoutes(evaluation, "", "R01");
  assert.equal(baseline.departures, 1);
  assert.equal(baseline.boardings, 9);
  assert.equal(baseline.peak, 9);
  assert.equal(stopValue(baseline, "S03", "boardings"), 2);
  assert.equal(stopValue(baseline, "S01", "exits"), 9);
  assert.equal(stopValue(candidate, "S01", "exits"), "—");
  assert.equal(candidate.boardings, null);
  assert.equal(candidate.trips.length, 1);
});

test("removed trips and changes in stop holds or staging are reported separately", () => {
  const changed = { ...original, stage_to_stop_id: "S04", stop_holds_min: { S03: 2 } };
  const changes = compareServices([original, extra], [changed]);
  assert.deepEqual(changes.map(row => row.fields), [["Staging", "Hold"], ["Removed"]]);
  assert.equal(defaultVehicle([original], [changed]), "");
});
