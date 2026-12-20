"use client";

import "leaflet/dist/leaflet.css";
import { useEffect, useRef, useState } from "react";
import {
  CircleMarker,
  MapContainer,
  Polyline,
  Popup,
  TileLayer,
  useMap,
} from "react-leaflet";
import { Crosshair, Maximize2 } from "lucide-react";
import { Button } from "@/components/ui";
import type {
  JourneyPointItem,
  LatestGpsSnapshot,
  ParentTripContext,
} from "@/lib/api-client";
import type { TranslationDict } from "@/lib/i18n";

interface LiveBusMapProps {
  context: ParentTripContext;
  latestGps: LatestGpsSnapshot | null;
  routePoints?: JourneyPointItem[];
  t?: TranslationDict;
}

function MapController({
  busPos,
  boundsPositions,
  recenterSignal,
  fitSignal,
}: {
  busPos: [number, number] | null;
  boundsPositions: [number, number][];
  recenterSignal: number;
  fitSignal: number;
}) {
  const map = useMap();

  useEffect(() => {
    if (recenterSignal > 0 && busPos) {
      map.setView(busPos, Math.max(map.getZoom(), 14), { animate: true });
    }
  }, [recenterSignal, busPos, map]);

  useEffect(() => {
    if (fitSignal > 0 && boundsPositions.length > 1) {
      map.fitBounds(boundsPositions, { padding: [28, 28] });
    }
  }, [fitSignal, boundsPositions, map]);

  return null;
}

export default function LiveBusMap({
  context,
  latestGps,
  routePoints,
  t,
}: LiveBusMapProps) {
  const [tileError, setTileError] = useState(false);
  const [recenterSignal, setRecenterSignal] = useState(0);
  const [fitSignal, setFitSignal] = useState(0);
  const [animPos, setAnimPos] = useState<[number, number] | null>(
    latestGps ? [latestGps.latitude, latestGps.longitude] : null
  );
  const animPosRef = useRef<[number, number] | null>(animPos);
  const rafRef = useRef<number | null>(null);

  const isStale = latestGps?.freshness !== "LIVE";

  // Smoothly interpolate bus marker between verified GPS positions
  useEffect(() => {
    if (!latestGps) {
      animPosRef.current = null;
      setAnimPos(null);
      return;
    }
    const target: [number, number] = [latestGps.latitude, latestGps.longitude];
    const start = animPosRef.current;

    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }

    const prefersReduced =
      typeof window !== "undefined" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    if (!start || isStale || prefersReduced) {
      animPosRef.current = target;
      setAnimPos(target);
      return;
    }

    // Snap if jump > ~0.025 deg (~2.5 km) on reconnect
    if (
      Math.abs(target[0] - start[0]) > 0.025 ||
      Math.abs(target[1] - start[1]) > 0.025
    ) {
      animPosRef.current = target;
      setAnimPos(target);
      return;
    }

    const t0 = performance.now();
    const duration = 800;
    const step = (now: number) => {
      const frac = Math.min(1, (now - t0) / duration);
      const eased = 1 - Math.pow(1 - frac, 3);
      const cur: [number, number] = [
        start[0] + (target[0] - start[0]) * eased,
        start[1] + (target[1] - start[1]) * eased,
      ];
      animPosRef.current = cur;
      setAnimPos(cur);
      if (frac < 1) {
        rafRef.current = requestAnimationFrame(step);
      } else {
        rafRef.current = null;
      }
    };
    rafRef.current = requestAnimationFrame(step);

    return () => {
      if (rafRef.current !== null) {
        cancelAnimationFrame(rafRef.current);
        rafRef.current = null;
      }
    };
  }, [latestGps, isStale]);

  const polylinePositions: [number, number][] = context.geometry.map((pt) => [
    pt.latitude,
    pt.longitude,
  ]);

  const center: [number, number] = animPos ??
    polylinePositions[0] ?? [11.0168, 76.9558];

  const originPt = polylinePositions[0] ?? null;
  const destPt =
    polylinePositions.length > 1
      ? polylinePositions[polylinePositions.length - 1]
      : null;

  const landmarks = (routePoints ?? []).filter((p) => p.point_type === "LANDMARK");

  return (
    <div className="space-y-2">
      {tileError && (
        <div
          role="status"
          className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-[#B45309]"
        >
          {t?.mapTileError ??
            "Map tiles could not be loaded. Smart Journey View remains active."}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-end gap-2">
        <Button
          type="button"
          variant="secondary"
          size="sm"
          disabled={!animPos}
          onClick={() => setRecenterSignal((n) => n + 1)}
        >
          <Crosshair className="h-3.5 w-3.5 text-[#2563EB]" aria-hidden="true" />
          {t?.recenterBus ?? "Recenter on Bus"}
        </Button>
        <Button
          type="button"
          variant="secondary"
          size="sm"
          onClick={() => setFitSignal((n) => n + 1)}
        >
          <Maximize2 className="h-3.5 w-3.5" aria-hidden="true" />
          {t?.fitRoute ?? "Fit Route"}
        </Button>
      </div>

      <div className="h-80 w-full overflow-hidden rounded-2xl border border-slate-200 sm:h-96">
        <MapContainer
          center={center}
          zoom={13}
          scrollWheelZoom={true}
          className="h-full w-full"
        >
          <TileLayer
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
            url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
            eventHandlers={{
              tileerror: () => setTileError(true),
            }}
          />

          <MapController
            busPos={animPos}
            boundsPositions={polylinePositions}
            recenterSignal={recenterSignal}
            fitSignal={fitSignal}
          />

          {polylinePositions.length > 1 && (
            <Polyline
              positions={polylinePositions}
              pathOptions={{ color: "#2563EB", weight: 4, opacity: 0.7 }}
            />
          )}

          {originPt && (
            <CircleMarker
              center={originPt}
              radius={6}
              pathOptions={{
                color: "#0F172A",
                fillColor: "#FFFFFF",
                fillOpacity: 1,
                weight: 2,
              }}
            >
              <Popup>
                <span className="text-xs font-semibold">Origin</span>
              </Popup>
            </CircleMarker>
          )}

          {destPt && (
            <CircleMarker
              center={destPt}
              radius={7}
              pathOptions={{
                color: "#163D91",
                fillColor: "#2563EB",
                fillOpacity: 0.9,
                weight: 2,
              }}
            >
              <Popup>
                <span className="text-xs font-semibold">Destination</span>
              </Popup>
            </CircleMarker>
          )}

          {context.stops.map((stop) => (
            <CircleMarker
              key={stop.stop_id}
              center={[stop.latitude, stop.longitude]}
              radius={stop.is_assigned_stop ? 9 : 5}
              pathOptions={{
                color: stop.is_assigned_stop ? "#16A34A" : "#64748B",
                fillColor: stop.is_assigned_stop ? "#16A34A" : "#94A3B8",
                fillOpacity: 0.9,
              }}
            >
              <Popup>
                <div className="text-xs">
                  <p className="font-semibold">{stop.stop_name}</p>
                  <p>
                    Stop #{stop.stop_sequence}
                    {stop.is_assigned_stop ? " (Your Stop)" : ""}
                  </p>
                  <p>
                    Scheduled:{" "}
                    {new Date(stop.scheduled_arrival_at).toLocaleTimeString()}
                  </p>
                </div>
              </Popup>
            </CircleMarker>
          ))}

          {landmarks.length > 0 && null}

          {animPos && latestGps && (
            <CircleMarker
              center={animPos}
              radius={11}
              pathOptions={{
                color: "#FFFFFF",
                fillColor: isStale ? "#D97706" : "#2563EB",
                fillOpacity: 1,
                weight: 3,
              }}
            >
              <Popup>
                <div className="text-xs">
                  <p className="font-semibold">{context.bus_code}</p>
                  <p>Speed: {latestGps.speed_kmh.toFixed(1)} km/h</p>
                  <p>Freshness: {latestGps.freshness}</p>
                  <p>
                    Last seen:{" "}
                    {new Date(latestGps.recorded_at).toLocaleTimeString()}
                  </p>
                </div>
              </Popup>
            </CircleMarker>
          )}
        </MapContainer>
      </div>
    </div>
  );
}
