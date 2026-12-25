"use client";

import "leaflet/dist/leaflet.css";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  MapContainer,
  Marker,
  Polyline,
  Popup,
  TileLayer,
  useMap,
} from "react-leaflet";
import {
  AlertTriangle,
  Crosshair,
  Info,
  Maximize2,
  Minimize2,
  Radio,
  WifiOff,
} from "lucide-react";
import { Button, StatusBadge } from "@/components/ui";
import {
  createBusDivIcon,
  createPointDivIcon,
  type BusMarkerState,
  type StopVisualStatus,
} from "@/lib/map-icons";
import { splitPolylineWithMonotonicProgress } from "@/lib/route-progress";
import type {
  JourneyPointItem,
  LatestGpsSnapshot,
  ParentTripContext,
  StopEtaPrediction,
} from "@/lib/api-client";
import type { TranslationDict } from "@/lib/i18n";

interface LiveBusMapProps {
  context: ParentTripContext;
  latestGps: LatestGpsSnapshot | null;
  routePoints?: JourneyPointItem[];
  eta?: StopEtaPrediction | null;
  remainingDistanceM?: number | null;
  t?: TranslationDict;
}

function MapController({
  busPos,
  boundsPositions,
  recenterSignal,
  fitSignal,
  expanded,
}: {
  busPos: [number, number] | null;
  boundsPositions: [number, number][];
  recenterSignal: number;
  fitSignal: number;
  expanded: boolean;
}) {
  const map = useMap();

  useEffect(() => {
    if (recenterSignal > 0 && busPos) {
      map.setView(busPos, Math.max(map.getZoom(), 14), { animate: true });
    }
  }, [recenterSignal, busPos, map]);

  useEffect(() => {
    if (fitSignal > 0 && boundsPositions.length > 1) {
      map.fitBounds(boundsPositions, { padding: [32, 32] });
    }
  }, [fitSignal, boundsPositions, map]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      map.invalidateSize();
    }, 150);
    return () => window.clearTimeout(timer);
  }, [expanded, map]);

  return null;
}

function mapStopStatus(raw?: string): StopVisualStatus {
  if (raw === "ARRIVED_CONFIRMED" || raw === "ARRIVED") {
    return "ARRIVED_CONFIRMED";
  }
  if (raw === "PASSED_UNCONFIRMED" || raw === "PASSED" || raw === "SKIPPED") {
    return "PASSED_UNCONFIRMED";
  }
  if (raw === "APPROACHING") {
    return "APPROACHING";
  }
  if (raw === "UPCOMING") {
    return "UPCOMING";
  }
  return "DEFAULT";
}

function interpolateAlongPolyline(
  points: [number, number][],
  targetDistM: number
): [number, number] | null {
  if (points.length === 0) return null;
  if (points.length === 1 || targetDistM <= 0) return points[0];

  const toMeters = (a: [number, number], b: [number, number]) => {
    const R = 6371000;
    const dLat = ((b[0] - a[0]) * Math.PI) / 180;
    const dLon = ((b[1] - a[1]) * Math.PI) / 180;
    const lat1 = (a[0] * Math.PI) / 180;
    const lat2 = (b[0] * Math.PI) / 180;
    const s =
      Math.sin(dLat / 2) * Math.sin(dLat / 2) +
      Math.cos(lat1) * Math.cos(lat2) * Math.sin(dLon / 2) * Math.sin(dLon / 2);
    return 2 * R * Math.atan2(Math.sqrt(s), Math.sqrt(1 - s));
  };

  let acc = 0;
  for (let i = 0; i < points.length - 1; i++) {
    const segLen = toMeters(points[i], points[i + 1]);
    if (acc + segLen >= targetDistM && segLen > 0) {
      const ratio = (targetDistM - acc) / segLen;
      return [
        points[i][0] + (points[i + 1][0] - points[i][0]) * ratio,
        points[i][1] + (points[i + 1][1] - points[i][1]) * ratio,
      ];
    }
    acc += segLen;
  }
  return points[points.length - 1];
}

export default function LiveBusMap({
  context,
  latestGps,
  routePoints,
  eta,
  remainingDistanceM,
  t,
}: LiveBusMapProps) {
  const [tileError, setTileError] = useState(false);
  const [recenterSignal, setRecenterSignal] = useState(0);
  const [fitSignal, setFitSignal] = useState(0);
  const [expanded, setExpanded] = useState(false);
  const [showLegend, setShowLegend] = useState(false);

  const polylinePositions: [number, number][] = useMemo(
    () =>
      (context.geometry ?? []).map((pt) => [
        pt.latitude,
        pt.longitude,
      ]),
    [context.geometry]
  );

  const freshness = latestGps?.freshness ?? "UNAVAILABLE";
  const isStale =
    freshness === "STALE" ||
    freshness === "EXTENDED_OUTAGE" ||
    freshness === "UNAVAILABLE";

  const targetPos: [number, number] | null = latestGps
    ? [latestGps.latitude, latestGps.longitude]
    : null;

  // Smooth bus coordinate interpolation between verified 10s GPS updates.
  // Never extrapolates beyond verified coordinates and freezes during stale GPS.
  const [animPos, setAnimPos] = useState<[number, number] | null>(targetPos);
  const animPosRef = useRef<[number, number] | null>(targetPos);
  const rafRef = useRef<number | null>(null);

  const maxProgressMRef = useRef<number>(0);
  const lastObsMsRef = useRef<number>(0);

  useEffect(() => {
    maxProgressMRef.current = 0;
    lastObsMsRef.current = 0;
  }, [context.trip_id]);

  const obsMs = latestGps?.recorded_at
    ? new Date(latestGps.recorded_at).getTime()
    : 0;
  const isOutOfOrderObs =
    obsMs > 0 && lastObsMsRef.current > 0 && obsMs < lastObsMsRef.current;

  useEffect(() => {
    if (obsMs > lastObsMsRef.current) {
      lastObsMsRef.current = obsMs;
    }
  }, [obsMs]);

  useEffect(() => {
    if (!targetPos) {
      animPosRef.current = null;
      setAnimPos(null);
      return;
    }

    if (isOutOfOrderObs) {
      return;
    }

    const from = animPosRef.current;
    if (!from || isStale) {
      animPosRef.current = targetPos;
      setAnimPos(targetPos);
      return;
    }

    const distDeg = Math.hypot(
      targetPos[0] - from[0],
      targetPos[1] - from[1]
    );
    // Snap cleanly on GPS reconnect jumps or identical coords
    if (distDeg < 1e-6 || distDeg > 0.025) {
      animPosRef.current = targetPos;
      setAnimPos(targetPos);
      return;
    }

    const durationMs = 1400;
    const startMs = performance.now();

    const step = (now: number) => {
      const progress = Math.min(1, (now - startMs) / durationMs);
      const eased = 1 - Math.pow(1 - progress, 3);
      const next: [number, number] = [
        from[0] + (targetPos[0] - from[0]) * eased,
        from[1] + (targetPos[1] - from[1]) * eased,
      ];
      animPosRef.current = next;
      setAnimPos(next);
      if (progress < 1) {
        rafRef.current = window.requestAnimationFrame(step);
      }
    };

    if (rafRef.current !== null) {
      window.cancelAnimationFrame(rafRef.current);
    }
    rafRef.current = window.requestAnimationFrame(step);

    return () => {
      if (rafRef.current !== null) {
        window.cancelAnimationFrame(rafRef.current);
      }
    };
  }, [targetPos?.[0], targetPos?.[1], isStale]); // eslint-disable-line react-hooks/exhaustive-deps

  const center: [number, number] = animPos ??
    polylinePositions[0] ?? [11.0168, 76.9558];

  const originPt = polylinePositions[0] ?? null;
  const destPt =
    polylinePositions.length > 1
      ? polylinePositions[polylinePositions.length - 1]
      : null;

  const { travelled, remaining } = useMemo(() => {
    const res = splitPolylineWithMonotonicProgress({
      points: polylinePositions,
      pos: animPos,
      previousMaxProgressM: maxProgressMRef.current,
      isCompleted: context.status === "COMPLETED",
    });
    if (res.progressM > maxProgressMRef.current) {
      maxProgressMRef.current = res.progressM;
    }
    return res;
  }, [polylinePositions, animPos, context.status]);

  const landmarks = useMemo(
    () =>
      (routePoints ?? [])
        .filter((p) => p.point_type === "LANDMARK")
        .map((lm) => ({
          ...lm,
          pos: interpolateAlongPolyline(
            polylinePositions,
            lm.distance_along_route_m
          ),
        }))
        .filter((lm): lm is typeof lm & { pos: [number, number] } => lm.pos !== null),
    [routePoints, polylinePositions]
  );

  const stopStatusById = useMemo(() => {
    const map = new Map<string, StopVisualStatus>();
    for (const pt of routePoints ?? []) {
      if (pt.point_type === "PASSENGER_STOP") {
        map.set(pt.point_id, mapStopStatus(pt.status));
        map.set(pt.display_name, mapStopStatus(pt.status));
      }
    }
    return map;
  }, [routePoints]);

  const isMorning = context.shift === "MORNING";
  const isDelayed = Boolean(eta?.delay_flag);

  const busMarkerState: BusMarkerState =
    freshness === "UNAVAILABLE" || !latestGps
      ? "UNAVAILABLE"
      : freshness === "STALE" || freshness === "EXTENDED_OUTAGE"
        ? "STALE"
        : isDelayed
          ? "DELAYED"
          : latestGps.speed_kmh <= 2
            ? "STOPPED"
            : "LIVE";

  const busIcon = useMemo(
    () =>
      createBusDivIcon({
        busCode: context.bus_code,
        state: busMarkerState,
        isDelayed,
      }),
    [context.bus_code, busMarkerState, isDelayed]
  );

  const originIcon = useMemo(
    () =>
      createPointDivIcon({
        kind: isMorning ? "DEPOT" : "SCHOOL",
      }),
    [isMorning]
  );

  const destIcon = useMemo(
    () =>
      createPointDivIcon({
        kind: isMorning ? "SCHOOL" : "STOP",
      }),
    [isMorning]
  );

  const landmarkIcon = useMemo(
    () => createPointDivIcon({ kind: "LANDMARK" }),
    []
  );

  return (
    <div className="space-y-2.5">
      {tileError && (
        <div
          role="status"
          className="flex items-center gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-[#B45309] dark:border-amber-800/60 dark:bg-amber-950/40 dark:text-amber-300"
        >
          <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
          <span>
            {t?.mapTileError ??
              "Map tiles could not be loaded. Smart Journey View remains active."}
          </span>
        </div>
      )}

      {/* Map Header & Info Overlay */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-xs dark:border-[#29384D] dark:bg-[#111C2E]">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-bold text-[#0F172A] dark:text-[#F1F5F9]">
            {context.bus_code}
          </span>
          <span className="text-[#64748B] dark:text-[#94A3B8]">·</span>
          <span className="text-[#475569] dark:text-[#CBD5E1]">
            {context.route_name}
          </span>
          <StatusBadge
            tone={
              busMarkerState === "LIVE" || busMarkerState === "STOPPED"
                ? "success"
                : busMarkerState === "UNAVAILABLE"
                  ? "error"
                  : "warning"
            }
            icon={
              busMarkerState === "UNAVAILABLE" ? (
                <WifiOff className="h-3 w-3" aria-hidden="true" />
              ) : busMarkerState === "STALE" || busMarkerState === "DELAYED" ? (
                <AlertTriangle className="h-3 w-3" aria-hidden="true" />
              ) : (
                <Radio className="h-3 w-3" aria-hidden="true" />
              )
            }
          >
            {freshness}
          </StatusBadge>
          {isDelayed && busMarkerState !== "DELAYED" && (
            <StatusBadge tone="warning">Delayed</StatusBadge>
          )}
          {remainingDistanceM !== null && remainingDistanceM !== undefined && (
            <span className="font-medium text-[#0F172A] dark:text-[#F1F5F9]">
              {(remainingDistanceM / 1000).toFixed(2)} km left
            </span>
          )}
          <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-[#64748B] dark:bg-[#18263B] dark:text-[#94A3B8]">
            Simulated Route
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={() => setShowLegend((v) => !v)}
          >
            <Info className="h-3.5 w-3.5" aria-hidden="true" />
            Legend
          </Button>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={!animPos}
            onClick={() => setRecenterSignal((n) => n + 1)}
          >
            <Crosshair
              className="h-3.5 w-3.5 text-[#2563EB] dark:text-[#60A5FA]"
              aria-hidden="true"
            />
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
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={() => setExpanded((v) => !v)}
            aria-label={expanded ? "Collapse map" : "Expand map"}
          >
            {expanded ? (
              <Minimize2 className="h-3.5 w-3.5" aria-hidden="true" />
            ) : (
              <Maximize2 className="h-3.5 w-3.5" aria-hidden="true" />
            )}
          </Button>
        </div>
      </div>

      {showLegend && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[11px] text-[#475569] dark:border-[#29384D] dark:bg-[#111C2E] dark:text-[#CBD5E1]">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-[#2563EB]" /> Live Bus /
            Remaining Route
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-[#D97706]" /> Delayed /
            Stale GPS
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-[#94A3B8]" /> Travelled
            / Landmark
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-[#16A34A]" /> School /
            Arrived Stop
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded bg-[#163D91]" /> Central Depot
          </span>
        </div>
      )}

      <div
        className={`w-full overflow-hidden rounded-2xl border border-slate-200 dark:border-[#29384D] ${
          expanded ? "h-[520px]" : "h-80 sm:h-96"
        }`}
      >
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
            expanded={expanded}
          />

          {travelled.length > 1 && (
            <Polyline
              positions={travelled}
              pathOptions={{
                color: "#94A3B8",
                weight: 4,
                opacity: 0.85,
                dashArray: "6 6",
              }}
            />
          )}

          {remaining.length > 1 && (
            <Polyline
              positions={remaining}
              pathOptions={{ color: "#2563EB", weight: 4.5, opacity: 0.85 }}
            />
          )}

          {originPt && (
            <Marker position={originPt} icon={originIcon}>
              <Popup>
                <div className="text-xs">
                  <p className="font-semibold">
                    {isMorning
                      ? "Central Bus Depot (Synthetic)"
                      : "Greenfield Synthetic Public School"}
                  </p>
                  <p className="text-slate-500 dark:text-[#94A3B8]">Journey Origin</p>
                </div>
              </Popup>
            </Marker>
          )}

          {destPt && (
            <Marker position={destPt} icon={destIcon}>
              <Popup>
                <div className="text-xs">
                  <p className="font-semibold">
                    {isMorning
                      ? "Greenfield Synthetic Public School"
                      : "Final Drop-off Terminal"}
                  </p>
                  <p className="text-slate-500 dark:text-[#94A3B8]">Destination</p>
                </div>
              </Popup>
            </Marker>
          )}

          {landmarks.map((lm) => (
            <Marker
              key={lm.point_id}
              position={lm.pos}
              icon={landmarkIcon}
            >
              <Popup>
                <div className="text-xs">
                  <p className="font-semibold">{lm.display_name}</p>
                  <p className="text-slate-500 dark:text-[#94A3B8]">
                    Intermediate Landmark ·{" "}
                    {(lm.distance_along_route_m / 1000).toFixed(2)} km
                  </p>
                </div>
              </Popup>
            </Marker>
          ))}

          {context.stops.map((stop) => {
            const stStatus =
              stopStatusById.get(stop.stop_id) ??
              stopStatusById.get(stop.stop_name) ??
              "DEFAULT";
            return (
              <Marker
                key={stop.stop_id}
                position={[stop.latitude, stop.longitude]}
                icon={createPointDivIcon({
                  kind: "STOP",
                  status: stStatus,
                  isAssigned: stop.is_assigned_stop,
                })}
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
                    {stStatus !== "DEFAULT" && (
                      <p className="font-medium">Status: {stStatus}</p>
                    )}
                  </div>
                </Popup>
              </Marker>
            );
          })}

          {animPos && latestGps && (
            <Marker position={animPos} icon={busIcon}>
              <Popup>
                <div className="space-y-0.5 text-xs">
                  <p className="font-bold">
                    {context.bus_code} · {context.route_name}
                  </p>
                  <p>Speed: {latestGps.speed_kmh.toFixed(1)} km/h</p>
                  <p>
                    GPS Freshness: {latestGps.freshness}
                    {isStale ? " (Position Frozen)" : ""}
                  </p>
                  {isDelayed && (
                    <p className="font-semibold text-amber-600">
                      Status: Delayed (&gt; 5 min)
                    </p>
                  )}
                  <p>
                    Last GPS:{" "}
                    {new Date(latestGps.recorded_at).toLocaleTimeString()}
                  </p>
                </div>
              </Popup>
            </Marker>
          )}
        </MapContainer>
      </div>
    </div>
  );
}
