import { humanizeIdentifier } from "./presentation";
import type { Stop } from "../types/operations";

const dateFormat = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeStyle: "medium" });

export function runDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Saved evaluation" : dateFormat.format(date);
}

export function busLabel(value: string) {
  return value ? humanizeIdentifier(value).replace(/^Vehicle /, "Bus ") : "All buses";
}

export function stopName(id: string, stops: Stop[]) {
  return stops.find(stop => stop.id === id)?.name || humanizeIdentifier(id);
}

export function describeRun(text: string, stops: Stop[]) {
  return text.replace(/\b(?:R|S|BUS|T|trip|route|stop|vehicle)[_-]?\d+\b/gi, id =>
    /^S\d/i.test(id) ? stopName(id, stops) : busLabel(id),
  );
}
