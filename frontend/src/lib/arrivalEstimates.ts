import type { EtaRecord, Route, Trip } from "../types/operations";

export interface StopArrival {
  tripId: string;
  routeId: string;
  scheduledArrival: string;
  estimatedArrival: string;
  dayOffset: number;
  source: "live" | "schedule";
}

function parseTime(value: string): number | null {
  const match = /^([01]?\d|2[0-3]):([0-5]\d)$/.exec(value);
  return match ? Number(match[1]) * 60 + Number(match[2]) : null;
}

function formatTime(minutes: number) {
  const hours = Math.floor(minutes / 60) % 24;
  return `${String(hours).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
}

export function getNextStopArrival(
  stopId: string,
  routes: Route[],
  trips: Trip[],
  etas: EtaRecord[],
  now = new Date(),
): StopArrival | null {
  const nowMinutes = now.getHours() * 60 + now.getMinutes();
  const routeById = new Map(routes.map(route => [route.id, route]));
  const live = new Map(etas.filter(eta => eta.stopId === stopId).map(eta => [eta.tripId, eta]));
  let next: StopArrival | null = null;
  let earliest = Infinity;
  for (const trip of trips) {
    const route = routeById.get(trip.routeId);
    const stopIndex = route?.stopIds.indexOf(stopId) ?? -1;
    const departure = parseTime(trip.departureTime);
    if (!route || stopIndex < 0 || departure === null || trip.status === "cancelled" || trip.status === "completed") continue;
    const eta = live.get(trip.id);
    const estimate = eta && parseTime(eta.estimatedArrival);
    const segments = route.segmentTravelMin?.slice(0, stopIndex) ?? [];
    const supplied = eta && parseTime(eta.scheduledArrival);
    if (supplied == null && (segments.length !== stopIndex || segments.some(value => !Number.isFinite(value) || value < 0))) continue;
    const scheduled = supplied ?? departure + Math.round(segments.reduce((total, value) => total + value, 0));
    const minute = (estimate ?? scheduled) % 1440;
    const dayOffset = minute < nowMinutes ? 1 : 0;
    const arrival = minute + dayOffset * 1440;
    if (arrival >= earliest) continue;
    earliest = arrival;
    next = {
      tripId: trip.id,
      routeId: trip.routeId,
      scheduledArrival: formatTime(scheduled),
      estimatedArrival: formatTime(minute),
      dayOffset,
      source: estimate == null ? "schedule" : "live",
    };
  }
  return next;
}
