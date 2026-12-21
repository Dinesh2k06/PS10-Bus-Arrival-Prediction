"use client";

import React, { useEffect, useMemo, useState } from "react";
import L from "leaflet";
import {
  MapContainer,
  Marker,
  Popup,
  TileLayer,
  useMap,
} from "react-leaflet";
import "leaflet/dist/leaflet.css";
import { AlertTriangle, Crosshair, Info, Maximize2 } from "lucide-react";
import {
  createBusDivIcon,
  type BusMarkerState,
} from "@/lib/map-icons";
import type { FleetBusState } from "@/lib/api-client";

interface AdminFleetMapProps {
  buses: FleetBusState[];
  selectedBusId: string | null;
  onSelectBus: (busId: string) => void;
}

const DEFAULT_CENTER: [number, number] = [11.0168, 76.9558]; // Synthetic Coimbatore centre

function buildFleetBusIcon(bus: FleetBusState, isSelected: boolean): L.DivIcon {
  const isStale =
    bus.gps_freshness === "STALE" || bus.gps_freshness === "EXTENDED_OUTAGE";
  const isUnavailable = bus.gps_freshness === "UNAVAILABLE";
  const speed = bus.speed_kmh ?? bus.latest_gps?.speed_kmh ?? 0;

  let state: BusMarkerState = "LIVE";
  if (isUnavailable) {
    state = "UNAVAILABLE";
  } else if (isStale) {
    state = "STALE";
  } else if (bus.is_delayed) {
    state = "DELAYED";
  } else if (!bus.trip_id || speed <= 2) {
    state = "STOPPED";
  }

  return createBusDivIcon({
    busCode: bus.bus_code,
    state,
    isDelayed: bus.is_delayed,
    isSelected,
  });
}

function MapViewportController({
  positions,
  selectedPos,
  fitTrigger,
  recenterTrigger,
}: {
  positions: Array<[number, number]>;
  selectedPos: [number, number] | null;
  fitTrigger: number;
  recenterTrigger: number;
}) {
  const map = useMap();

  useEffect(() => {
    if (positions.length === 0) return;
    if (positions.length === 1) {
      map.setView(positions[0], 13, { animate: true });
      return;
    }
    const bounds = L.latLngBounds(positions);
    map.fitBounds(bounds, { padding: [40, 40], maxZoom: 14 });
  }, [fitTrigger]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!selectedPos) return;
    map.setView(selectedPos, 14, { animate: true });
  }, [recenterTrigger]); // eslint-disable-line react-hooks/exhaustive-deps

  return null;
}

export default function AdminFleetMap({
  buses,
  selectedBusId,
  onSelectBus,
}: AdminFleetMapProps) {
  const [tileError, setTileError] = useState(false);
  const [fitTrigger, setFitTrigger] = useState(0);
  const [recenterTrigger, setRecenterTrigger] = useState(0);
  const [showLegend, setShowLegend] = useState(false);

  const locatedBuses = useMemo(
    () => buses.filter((b) => b.latest_gps !== null),
    [buses]
  );

  const positions = useMemo<Array<[number, number]>>(
    () =>
      locatedBuses.map((b) => [
        b.latest_gps!.latitude,
        b.latest_gps!.longitude,
      ]),
    [locatedBuses]
  );

  const selectedBus = useMemo(
    () => locatedBuses.find((b) => b.bus_id === selectedBusId) ?? null,
    [locatedBuses, selectedBusId]
  );

  const selectedPos = useMemo<[number, number] | null>(
    () =>
      selectedBus?.latest_gps
        ? [selectedBus.latest_gps.latitude, selectedBus.latest_gps.longitude]
        : null,
    [selectedBus]
  );

  return (
    <div className="relative overflow-hidden rounded-xl border border-slate-200 bg-white dark:border-[#29384D] dark:bg-[#111C2E]">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50 px-3 py-2 text-xs dark:border-[#29384D] dark:bg-[#18263B]">
        <div className="flex items-center gap-3 text-slate-600 dark:text-[#CBD5E1]">
          <span className="font-semibold text-slate-800 dark:text-[#F1F5F9]">
            All-Bus Verified GPS Map
          </span>
          <span>
            {locatedBuses.length} of {buses.length} buses with verified coordinates
          </span>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setShowLegend((v) => !v)}
            className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-100 dark:border-[#29384D] dark:bg-[#111C2E] dark:text-[#CBD5E1] dark:hover:bg-[#21334E]"
          >
            <Info className="h-3.5 w-3.5" />
            Legend
          </button>
          <button
            type="button"
            onClick={() => setFitTrigger((v) => v + 1)}
            disabled={positions.length === 0}
            className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-50 dark:border-[#29384D] dark:bg-[#111C2E] dark:text-[#CBD5E1] dark:hover:bg-[#21334E]"
          >
            <Maximize2 className="h-3.5 w-3.5" />
            Fit Fleet
          </button>
          <button
            type="button"
            onClick={() => setRecenterTrigger((v) => v + 1)}
            disabled={!selectedPos}
            className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-50 dark:border-[#29384D] dark:bg-[#111C2E] dark:text-[#CBD5E1] dark:hover:bg-[#21334E]"
          >
            <Crosshair className="h-3.5 w-3.5" />
            Recenter Selected
          </button>
        </div>
      </div>

      {showLegend && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 border-b border-slate-200 bg-white px-3 py-2 text-[11px] text-slate-600 dark:border-[#29384D] dark:bg-[#111C2E] dark:text-[#CBD5E1]">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-[#2563EB]" /> Live GPS
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-[#475569]" /> Stopped
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-[#D97706]" /> Delayed
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-[#64748B] ring-1 ring-amber-500" /> Stale GPS (Frozen)
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-[#64748B] ring-1 ring-red-500" /> GPS Unavailable
          </span>
        </div>
      )}

      {tileError && (
        <div className="flex items-center gap-2 border-b border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-800/60 dark:bg-amber-950/40 dark:text-amber-300">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>
            OpenStreetMap tiles failed to load. Verified bus coordinates and Smart Journey View remain operational.
          </span>
        </div>
      )}

      <div className="h-[380px] w-full">
        <MapContainer
          center={positions[0] ?? DEFAULT_CENTER}
          zoom={12}
          className="h-full w-full"
        >
          <TileLayer
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
            url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
            eventHandlers={{
              tileerror: () => setTileError(true),
            }}
          />
          <MapViewportController
            positions={positions}
            selectedPos={selectedPos}
            fitTrigger={fitTrigger}
            recenterTrigger={recenterTrigger}
          />
          {locatedBuses.map((bus) => {
            const gps = bus.latest_gps!;
            const isStale =
              bus.gps_freshness === "STALE" ||
              bus.gps_freshness === "EXTENDED_OUTAGE" ||
              bus.gps_freshness === "UNAVAILABLE";
            return (
              <Marker
                key={bus.bus_id}
                position={[gps.latitude, gps.longitude]}
                icon={buildFleetBusIcon(bus, bus.bus_id === selectedBusId)}
                eventHandlers={{
                  click: () => onSelectBus(bus.bus_id),
                }}
              >
                <Popup>
                  <div className="space-y-1 text-xs">
                    <p className="font-bold">
                      {bus.bus_code} · {bus.route_code ?? "No Route"}
                    </p>
                    <p>
                      Direction: {bus.direction ?? "—"} · Status:{" "}
                      {bus.trip_status ?? "INACTIVE"}
                    </p>
                    <p>
                      GPS: {bus.gps_freshness}
                      {isStale ? " (Position Frozen)" : ""} · Speed:{" "}
                      {gps.speed_kmh.toFixed(1)} km/h
                    </p>
                    {bus.is_delayed && bus.delay_minutes !== null && (
                      <p className="font-semibold text-red-500">
                        Delayed +{bus.delay_minutes.toFixed(1)} min
                      </p>
                    )}
                  </div>
                </Popup>
              </Marker>
            );
          })}
        </MapContainer>
      </div>
    </div>
  );
}
