import assert from "node:assert/strict";
import test from "node:test";
import { getNextStopArrival } from "../src/lib/arrivalEstimates.ts";

const route = { id: "R03", stopIds: ["S10", "S11", "S12", "S13", "S01"], segmentTravelMin: [8, 3.4, 5.2, 15.3] };
const trip = { id: "T01", routeId: "R03", departureTime: "15:00", status: "scheduled" };
const time = new Date(2026, 11, 31, 14, 59);

test("Moreland stop uses a whole-minute arrival for both display fields", () => {
  const arrival = getNextStopArrival("S12", [route], [trip], [], time);
  assert.equal(arrival.scheduledArrival, "15:11");
  assert.equal(arrival.estimatedArrival, "15:11");
  assert.equal(arrival.dayOffset, 0);
});

test("late departures roll over to the correct service day", () => {
  const late = { ...trip, departureTime: "23:56" };
  const arrival = getNextStopArrival("S12", [route], [late], [], time);
  assert.equal(arrival.estimatedArrival, "00:07");
  assert.equal(arrival.dayOffset, 1);
});

test("cancelled, invalid and unrelated trips never supply an arrival", () => {
  const trips = [{ ...trip, status: "cancelled" }, { ...trip, departureTime: "25:71" }, { ...trip, routeId: "R09" }];
  assert.equal(getNextStopArrival("S12", [route], trips, [], time), null);
});

test("earliest upcoming estimate wins even if an older live record exists", () => {
  const earlier = { ...trip, id: "T02", departureTime: "10:20" };
  const estimate = { stopId: "S12", tripId: "T02", estimatedArrival: "10:32", scheduledArrival: "10:31" };
  const next = getNextStopArrival("S12", [route], [earlier, trip], [estimate], time);
  assert.equal(next.tripId, trip.id);
});
