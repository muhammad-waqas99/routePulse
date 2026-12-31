import MapPopup from "./MapPopup";
import { Fragment, useEffect, useMemo } from "react";
import { divIcon, latLngBounds } from "leaflet";
import {
  CircleMarker,
  MapContainer,
  Marker,
  Pane,
  Polyline,
  TileLayer,
  Tooltip,
  useMap,
} from "react-leaflet";
import { Minus, Plus, RotateCcw } from "lucide-react";

import { networkMapConfig } from "../../config/networkMap";
import { getRouteColor, useRoadRouteGeometries } from "../../lib/mapRoutes";
import type { StopArrival } from "../../lib/arrivalEstimates";
import { busLabel } from "../../lib/analysisLabels";
import { routeLabel } from "../../lib/presentation";
import type { Route, Stop, Vehicle } from "../../types/operations";

interface CampusMapProps {
  stops: Stop[];
  routes: Route[];
  vehicles: Vehicle[];
  selectedRouteId: string;
  onRouteSelect: (routeId: string) => void;
  arrivalsByStop: Map<string, StopArrival | null>;
  selectedStopId: string | null;
  onStopSelect: (stopId: string | null) => void;
}

interface RouteLinesProps {
  routes: Route[];
  stops: Stop[];
  selectedRouteId: string;
  onRouteSelect: (routeId: string) => void;
  focused: boolean;
}


function busIcon(count: number) {
  return divIcon({
    className: "",
    html: `
      <div style="
        width: 38px;
        height: 38px;
        display: flex;
        align-items: center;
        justify-content: center;
        background: #0F172A;
        border: 2px solid white;
        border-radius: 12px;
        box-shadow: 0 2px 8px rgba(15, 23, 42, 0.25);
      ">
        <svg
          width="23"
          height="23"
          viewBox="0 0 24 24"
          fill="none"
          stroke="white"
          stroke-width="1.8"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <path d="M8 6v6m8-6v6M4 12h16" />
          <rect x="4" y="3" width="16" height="15" rx="2" />
          <path d="M6 18v2m12-2v2M8 15h.01M16 15h.01" />
        </svg>
        ${count > 1 ? `<span class="absolute -right-2 -top-2 rounded-full bg-primary px-1.5 text-xs font-semibold text-white">${count}</span>` : ""}
      </div>
    `,
    iconSize: [38, 38],
    iconAnchor: [19, 52],
    popupAnchor: [0, -50],
  });
}

function RouteLines({
  routes,
  stops,
  selectedRouteId,
  onRouteSelect,
  focused,
}: RouteLinesProps) {
  const visibleRoutes =
    selectedRouteId === "all"
      ? routes
      : routes.filter((route) => route.id === selectedRouteId);
  const geometries = useRoadRouteGeometries(routes, stops);

  return (
    <>
      {visibleRoutes.map((route) => {
        const positions = geometries[route.id] ?? [];

        if (positions.length < 2) return null;

        const color = getRouteColor(route.id);
        const displayPositions = positions;
        const opacity = focused && selectedRouteId !== route.id ? 0.12 : selectedRouteId === "all" ? 0.72 : 0.95;
        return <Fragment key={route.id}><Polyline positions={displayPositions} pathOptions={{ color: "#FFFFFF", weight: selectedRouteId === route.id ? 9 : 7, opacity: opacity * 0.85 }} eventHandlers={{ click: () => onRouteSelect(route.id) }} /><Polyline positions={displayPositions} pathOptions={{ color, weight: selectedRouteId === route.id ? 5 : 3.5, opacity }} eventHandlers={{ click: () => onRouteSelect(route.id) }} /></Fragment>;
      })}
    </>
  );
}

function FitMapToStops({ stops, selectedStopId }: { stops: Stop[]; selectedStopId: string | null }) {
  const map = useMap();


  useEffect(() => {
    if (!selectedStopId) map.closePopup();
  }, [map, selectedStopId]);

  useEffect(() => {
    map.closePopup();
    if (stops.length === 0) return;

    const bounds = latLngBounds(stops.map((stop) => [stop.latitude, stop.longitude] as [number, number]));
    map.fitBounds(bounds, { paddingTopLeft: [40, 68], paddingBottomRight: [40, 40], maxZoom: 14, animate: false });
  }, [map, stops]);

  return null;
}

interface MapControlsProps {
  allStops: Stop[];
  onReset: () => void;
}

function MapControls({ allStops, onReset }: MapControlsProps) {
  const map = useMap();

  function resetMap() {
    onReset();

    if (allStops.length === 0) {
      map.setView(networkMapConfig.center, networkMapConfig.zoom);
      return;
    }

    const bounds = latLngBounds(allStops.map((stop) => [stop.latitude, stop.longitude] as [number, number]));
    map.fitBounds(bounds, { paddingTopLeft: [40, 68], paddingBottomRight: [40, 40], maxZoom: 14, animate: false });
  }

  return (
    <div className="absolute right-3 top-3 z-[500] flex flex-col gap-1 group-has-[.leaflet-popup]:hidden">
      <button
        type="button"
        onClick={() => map.zoomIn()}
        aria-label="Zoom in"
        className="rounded-lg border border-border bg-white p-2 text-foreground shadow-sm hover:bg-slate-50"
      >
        <Plus size={18} />
      </button>

      <button
        type="button"
        onClick={() => map.zoomOut()}
        aria-label="Zoom out"
        className="rounded-lg border border-border bg-white p-2 text-foreground shadow-sm hover:bg-slate-50"
      >
        <Minus size={18} />
      </button>

      <button
        type="button"
        onClick={resetMap}
        aria-label="Reset map"
        title="Show all stops"
        className="rounded-lg border border-border bg-white p-2 text-foreground shadow-sm hover:bg-slate-50"
      >
        <RotateCcw size={18} />
      </button>
    </div>
  );
}

export default function CampusMap({
  stops,
  routes,
  vehicles,
  selectedRouteId,
  onRouteSelect,
  arrivalsByStop,
  selectedStopId,
  onStopSelect,
}: CampusMapProps) {
  function setSelectedRouteId(routeId: string) {
    onStopSelect(null);
    onRouteSelect(routeId);
  }

  const visibleStops = useMemo(
    () =>
      selectedRouteId === "all"
        ? stops
        : stops.filter((stop) =>
            routes
              .find((route) => route.id === selectedRouteId)
              ?.stopIds.includes(stop.id),
          ),
    [stops, routes, selectedRouteId],
  );

  const visibleVehicles = vehicles.filter((vehicle) => {
    if ((vehicle.status !== "in-service" && vehicle.status !== "available") || !vehicle.currentStopId) {
      return false;
    }

    return (
      selectedRouteId === "all" || vehicle.routeId === selectedRouteId
    );
  });
  const busesAtStops = new Map<string, Vehicle[]>();
  for (const vehicle of visibleVehicles) {
    const stop = vehicle.currentStopId;
    if (stop) busesAtStops.set(stop, [...(busesAtStops.get(stop) ?? []), vehicle]);
  }

  return (
    <div className="space-y-3">
      <div className="min-w-0 space-y-2">
        <div className="grid grid-cols-4 gap-1.5 sm:grid-cols-6" role="group" aria-label="Select route">
          <button type="button" onClick={() => setSelectedRouteId("all")} aria-pressed={selectedRouteId === "all"}
            className="min-h-10 rounded-lg border border-border text-sm font-medium hover:border-primary aria-pressed:border-primary aria-pressed:bg-primary aria-pressed:text-white sm:row-span-2">
            All
          </button>
          {routes.map(route => (
            <button key={route.id} type="button" aria-pressed={selectedRouteId === route.id}
              onClick={() => setSelectedRouteId(route.id)}
              className="flex min-h-10 items-center justify-center gap-1.5 whitespace-nowrap rounded-lg border border-border bg-white text-xs font-medium hover:bg-slate-50 aria-pressed:border-primary aria-pressed:bg-primary-soft aria-pressed:text-primary sm:text-sm">
              <span aria-hidden className="h-1 w-2.5 rounded-full sm:w-4" style={{ backgroundColor: getRouteColor(route.id) }} />
              {routeLabel(route)}
            </button>
          ))}
        </div>

        <span className="block text-xs text-secondary">
          {selectedRouteId === "all" ? routes.length + " routes" : "1 route"} · {visibleStops.length} stops · {visibleVehicles.length} buses
        </span>
      </div>

      <div className="relative isolate z-0 h-72 w-full overflow-hidden rounded-xl border border-border sm:h-80 lg:h-105">

        <MapContainer
          center={networkMapConfig.center}
          zoom={networkMapConfig.zoom}
          minZoom={networkMapConfig.minZoom}
          maxZoom={networkMapConfig.maxZoom}
          maxBounds={networkMapConfig.maxBounds}
          maxBoundsViscosity={1}
          zoomControl={false}
          scrollWheelZoom={false}
          zoomSnap={0.5}
          className="group h-full w-full"
        >
          <TileLayer
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
            url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
          />

          <FitMapToStops stops={visibleStops} selectedStopId={selectedStopId} />

   
          <Pane name="route-lines" style={{ zIndex: 410 }}>
            <RouteLines
              routes={routes}
              stops={stops}
              selectedRouteId={selectedRouteId}
              onRouteSelect={setSelectedRouteId}
              focused={selectedRouteId !== "all"}
            />
          </Pane>

          <MapControls
            allStops={stops}
            onReset={() => setSelectedRouteId("all")}
          />


          <Pane name="stops" style={{ zIndex: 500 }}>
            {visibleStops.map((stop) => {
              const isUniversityTerminal = stop.id === "S01";
              const isSelected = stop.id === selectedStopId;

              const serving = routes.filter(route => route.stopIds.includes(stop.id) &&
                (selectedRouteId === "all" || route.id === selectedRouteId));
              const routeColor = getRouteColor(serving[0]?.id ?? stop.id);
              const nextArrival = arrivalsByStop.get(stop.id);

              return (
                <Fragment key={stop.id}>
                
                  <CircleMarker
                    center={[stop.latitude, stop.longitude]}
                    radius={isSelected ? 13 : isUniversityTerminal ? 12 : 9}
                    interactive={false}
                    pathOptions={{
                      color: "#FFFFFF",
                      weight: isSelected ? 4 : 3,
                      fillColor: isSelected
                        ? "#0F172A"
                        : isUniversityTerminal
                          ? "#DC2626"
                          : routeColor,
                      fillOpacity: 1,
                    }}
                  />

             
                  <CircleMarker
                    center={[stop.latitude, stop.longitude]}
                    radius={18}
                    eventHandlers={{
                      click: () => onStopSelect(stop.id),
                    }}
                    pathOptions={{
                      stroke: false,
                      fillColor: "#000000",
                      fillOpacity: 0,
                    }}
                  >
                    {!isSelected && <Tooltip pane="tooltipPane" direction="top" offset={[0, -12]}>{stop.name}</Tooltip>}

                    <MapPopup>
                      <div className="space-y-1 text-sm">
                        <strong className="block">{stop.name}</strong>
                        <div>{isUniversityTerminal && selectedRouteId === "all" ? "Campus terminal" : serving.map(routeLabel).join(", ")}</div>
                        {nextArrival && (
                          <div>
                            {nextArrival.source === "live" ? "Live" : "Scheduled"} · {nextArrival.estimatedArrival}
                            {nextArrival.dayOffset ? " tomorrow" : ""}
                            {serving.length > 1 && " · " + serving.filter(route => route.id === nextArrival.routeId).map(routeLabel).join(", ")}
                          </div>
                        )}
                      </div>
                    </MapPopup>
                  </CircleMarker>
                </Fragment>
              );
            })}
          </Pane>

          {[...busesAtStops].map(([stopId, buses]) => {
            const stop = stops.find(item => item.id === stopId);
            if (!stop) return null;
            const title = buses.map(bus => busLabel(bus.id)).join(", ");
            return (
              <Marker key={stopId} position={[stop.latitude, stop.longitude]} icon={busIcon(buses.length)}
                title={title} alt={title} autoPanOnFocus={false}>
                <MapPopup>
                  <strong>{stop.name}</strong>
                  <ul className="mt-2 space-y-1">
                    {buses.map(bus => {
                      const route = routes.find(item => item.id === bus.routeId);
                      return (
                        <li key={bus.id}>
                          {busLabel(bus.id)} · {route ? routeLabel(route) : "Unassigned"} · {bus.capacity} seats
                        </li>
                      );
                    })}
                  </ul>
                </MapPopup>
              </Marker>
            );
          })}
        </MapContainer>
      </div>
    </div>
  );
}
