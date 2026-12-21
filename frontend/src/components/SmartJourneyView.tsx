"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Bus,
  CheckCircle2,
  Crosshair,
  Flag,
  Landmark,
  MapPin,
  Minimize2,
  Maximize2,
  School,
} from "lucide-react";
import { Button, StatusBadge } from "@/components/ui";
import type { SmartJourneyResponse } from "@/lib/api-client";
import type { Locale, TranslationDict } from "@/lib/i18n";

interface SmartJourneyViewProps {
  data: SmartJourneyResponse;
  t: TranslationDict;
  locale: Locale;
}

const ANIMATION_DURATION_MS = 850;
const RECONNECT_SNAP_THRESHOLD_M = 3000;

function fmtIst(iso: string | null | undefined, locale: Locale): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleTimeString(locale === "ta" ? "ta-IN" : "en-IN", {
    timeZone: "Asia/Kolkata",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function easeOutCubic(x: number): number {
  return 1 - Math.pow(1 - x, 3);
}

export default function SmartJourneyView({
  data,
  t,
  locale,
}: SmartJourneyViewProps) {
  const { journey, route_points: allPoints } = data;
  const isStale = journey.gps_freshness !== "LIVE";

  const [compact, setCompact] = useState(false);
  const [renderedDistM, setRenderedDistM] = useState<number>(
    journey.distance_travelled_m
  );
  const [busTopPx, setBusTopPx] = useState<number>(0);
  const [userScrolled, setUserScrolled] = useState(false);

  const renderedDistRef = useRef<number>(journey.distance_travelled_m);
  const rafRef = useRef<number | null>(null);
  const lastTripIdRef = useRef<string>(journey.trip_id);
  const listRef = useRef<HTMLOListElement | null>(null);
  const busBadgeRef = useRef<HTMLDivElement | null>(null);
  const pointRefs = useRef<Array<HTMLLIElement | null>>([]);

  const points = useMemo(() => {
    if (!compact) return allPoints;
    return allPoints.filter((p) => p.point_type !== "LANDMARK");
  }, [allPoints, compact]);

  // Animate renderedDistM smoothly toward verified distance_travelled_m
  useEffect(() => {
    const target = journey.distance_travelled_m;
    const prevTrip = lastTripIdRef.current;
    lastTripIdRef.current = journey.trip_id;

    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }

    const prefersReduced =
      typeof window !== "undefined" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    const start = renderedDistRef.current;
    const delta = Math.abs(target - start);

    // Snap immediately on trip switch, reduced-motion, stale GPS, or large reconnect jump
    if (
      prevTrip !== journey.trip_id ||
      prefersReduced ||
      isStale ||
      delta > RECONNECT_SNAP_THRESHOLD_M ||
      delta < 0.5
    ) {
      renderedDistRef.current = target;
      setRenderedDistM(target);
      return;
    }

    const t0 = performance.now();
    const step = (now: number) => {
      const elapsed = now - t0;
      const frac = Math.min(1, elapsed / ANIMATION_DURATION_MS);
      const val = start + (target - start) * easeOutCubic(frac);
      renderedDistRef.current = val;
      setRenderedDistM(val);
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
  }, [journey.distance_travelled_m, journey.trip_id, isStale]);

  // Compute pixel Y position of the bus marker along the rendered vertical timeline
  const recomputeBusTop = useCallback(() => {
    const listEl = listRef.current;
    if (!listEl || points.length === 0) return;

    const listRect = listEl.getBoundingClientRect();
    const centers = points.map((_, i) => {
      const el = pointRefs.current[i];
      if (!el) return 0;
      const r = el.getBoundingClientRect();
      return r.top - listRect.top + 14;
    });

    if (centers.length === 1) {
      setBusTopPx(centers[0]);
      return;
    }

    const d = renderedDistM;
    if (d <= points[0].distance_along_route_m) {
      setBusTopPx(centers[0]);
      return;
    }
    const lastIdx = points.length - 1;
    if (d >= points[lastIdx].distance_along_route_m) {
      setBusTopPx(centers[lastIdx]);
      return;
    }

    for (let i = 0; i < lastIdx; i++) {
      const d0 = points[i].distance_along_route_m;
      const d1 = points[i + 1].distance_along_route_m;
      if (d >= d0 && d <= d1) {
        const span = Math.max(1e-3, d1 - d0);
        const frac = (d - d0) / span;
        setBusTopPx(centers[i] + (centers[i + 1] - centers[i]) * frac);
        return;
      }
    }
  }, [points, renderedDistM]);

  useEffect(() => {
    recomputeBusTop();
  }, [recomputeBusTop]);

  useEffect(() => {
    const listEl = listRef.current;
    if (!listEl || typeof ResizeObserver === "undefined") return;
    const obs = new ResizeObserver(() => recomputeBusTop());
    obs.observe(listEl);
    return () => obs.disconnect();
  }, [recomputeBusTop]);

  useEffect(() => {
    const onScroll = () => setUserScrolled(true);
    window.addEventListener("wheel", onScroll, { passive: true });
    window.addEventListener("touchmove", onScroll, { passive: true });
    return () => {
      window.removeEventListener("wheel", onScroll);
      window.removeEventListener("touchmove", onScroll);
    };
  }, []);

  const recenterOnBus = () => {
    setUserScrolled(false);
    busBadgeRef.current?.scrollIntoView({
      behavior: "smooth",
      block: "center",
    });
  };

  useEffect(() => {
    if (!userScrolled && !isStale && busBadgeRef.current) {
      // Gently keep bus in view only when user has not scrolled manually
    }
  }, [userScrolled, isStale]);

  const passengerCount = allPoints.filter((p) => p.point_type === "PASSENGER_STOP").length;
  const landmarkCount = allPoints.filter((p) => p.point_type === "LANDMARK").length;

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-4 sm:p-5 dark:border-[#29384D] dark:bg-[#111C2E]">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-3 dark:border-[#29384D]">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-bold text-[#0F172A] dark:text-[#F1F5F9]">
              {journey.journey_type === "MORNING_PICKUP"
                ? `${t.viewJourney} · Morning`
                : `${t.viewJourney} · Evening`}
            </h3>
            <StatusBadge tone={isStale ? "warning" : "success"}>
              {isStale ? t.lastKnown : `${journey.progress_percent.toFixed(0)}%`}
            </StatusBadge>
          </div>
          <p className="mt-1 text-xs text-[#64748B] dark:text-[#94A3B8]">
            {(journey.distance_travelled_m / 1000).toFixed(2)} /{" "}
            {(journey.total_distance_m / 1000).toFixed(2)} km · {passengerCount}{" "}
            {t.pointStop.toLowerCase()}s · {landmarkCount}{" "}
            {t.pointLandmark.toLowerCase()}s · {t.lastUpdate}:{" "}
            <span className="font-medium text-[#0F172A] dark:text-[#F1F5F9]">
              {journey.last_gps_timestamp
                ? fmtIst(journey.last_gps_timestamp, locale)
                : "—"}
            </span>
          </p>
        </div>

        <div className="flex items-center gap-2">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={() => setCompact((c) => !c)}
          >
            {compact ? (
              <>
                <Maximize2 className="h-3.5 w-3.5" aria-hidden="true" />
                {t.detailedView}
              </>
            ) : (
              <>
                <Minimize2 className="h-3.5 w-3.5" aria-hidden="true" />
                {t.compactView}
              </>
            )}
          </Button>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={recenterOnBus}
          >
            <Crosshair className="h-3.5 w-3.5 text-[#2563EB]" aria-hidden="true" />
            {t.recenterBus}
          </Button>
        </div>
      </div>

      <div className="relative pl-10">
        {/* Background vertical track */}
        <div
          aria-hidden="true"
          className="absolute bottom-4 left-4 top-4 w-1 rounded-full bg-slate-200"
        />
        {/* Animated completed vertical track */}
        <div
          aria-hidden="true"
          className="absolute left-4 top-4 w-1 rounded-full bg-[#2563EB] transition-[height] duration-300 motion-reduce:transition-none"
          style={{ height: `${Math.max(0, busTopPx - 16)}px` }}
        />

        {/* Animated Bus Marker */}
        <div
          ref={busBadgeRef}
          data-testid="linear-bus-marker"
          style={{ top: `${Math.max(0, busTopPx - 14)}px` }}
          className="absolute left-0.5 z-10 flex items-center gap-1.5"
        >
          <div
            title={`${journey.bus_code} (${(renderedDistM / 1000).toFixed(2)} km)`}
            className={`flex h-8 w-8 items-center justify-center rounded-full border-2 border-white shadow-md ${
              isStale ? "bg-[#D97706] text-white" : "bg-[#2563EB] text-white"
            }`}
          >
            <Bus className="h-4 w-4" aria-hidden="true" />
          </div>
        </div>

        <ol ref={listRef} className="space-y-3">
          {points.map((pt, idx) => {
            const isArrived = pt.status === "ARRIVED";
            const isPassed = pt.status === "PASSED";
            const isLandmark = pt.point_type === "LANDMARK";

            const Icon =
              pt.point_type === "ORIGIN"
                ? Flag
                : pt.point_type === "DESTINATION"
                  ? School
                  : isLandmark
                    ? Landmark
                    : isArrived
                      ? CheckCircle2
                      : MapPin;

            const typeLabel =
              pt.point_type === "ORIGIN"
                ? t.pointOrigin
                : pt.point_type === "DESTINATION"
                  ? t.pointDestination
                  : isLandmark
                    ? t.pointLandmark
                    : t.pointStop;

            return (
              <li
                key={pt.point_id}
                ref={(el) => {
                  pointRefs.current[idx] = el;
                }}
                className="relative"
              >
                <div
                  className={`rounded-xl border p-3 text-xs transition-colors ${
                    pt.is_assigned_stop
                      ? "border-[#2563EB] bg-blue-50/60 dark:border-[#60A5FA] dark:bg-blue-950/40"
                      : isLandmark
                        ? "border-dashed border-slate-300 bg-slate-50/80 dark:border-[#29384D] dark:bg-[#18263B]/60"
                        : isArrived
                          ? "border-emerald-200 bg-emerald-50/40 dark:border-emerald-800 dark:bg-emerald-950/40"
                          : isPassed && pt.point_type === "PASSENGER_STOP"
                            ? "border-amber-200 bg-amber-50/40 dark:border-amber-800 dark:bg-amber-950/40"
                            : isPassed
                              ? "border-slate-200 bg-slate-50/60 dark:border-[#29384D] dark:bg-[#18263B]/40"
                              : "border-slate-200 bg-white dark:border-[#29384D] dark:bg-[#111C2E]"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex min-w-0 items-center gap-2">
                      <Icon
                        className={`h-4 w-4 shrink-0 ${
                          pt.is_assigned_stop
                            ? "text-[#2563EB]"
                            : isArrived || isPassed
                              ? "text-[#16A34A]"
                              : isLandmark
                                ? "text-[#64748B] dark:text-[#94A3B8]"
                                : "text-slate-500 dark:text-[#94A3B8]"
                        }`}
                        aria-hidden="true"
                      />
                      <span className="text-[10px] font-semibold text-[#64748B] dark:text-[#94A3B8] uppercase">
                        {typeLabel}
                      </span>
                      <span className="truncate font-semibold text-[#0F172A] dark:text-[#F1F5F9]">
                        {pt.display_name}
                      </span>
                      {pt.is_assigned_stop && (
                        <StatusBadge tone="primary">{t.yourStop}</StatusBadge>
                      )}
                    </div>

                    <span className="shrink-0 font-medium text-[#64748B] dark:text-[#94A3B8]">
                      {(pt.distance_along_route_m / 1000).toFixed(2)} km ·{" "}
                      {pt.status}
                    </span>
                  </div>

                  {(pt.point_type === "PASSENGER_STOP" ||
                    pt.point_type === "DESTINATION") && (
                    <div className="mt-1.5 flex flex-wrap gap-3 text-[11px] text-[#64748B] dark:text-[#94A3B8]">
                      <span>
                        {t.scheduledPickup}: {fmtIst(pt.scheduled_arrival, locale)}
                      </span>
                      {pt.actual_arrival ? (
                        <span className="font-semibold text-[#16A34A] dark:text-emerald-400">
                          {t.statusArrived}: {fmtIst(pt.actual_arrival, locale)}
                        </span>
                      ) : pt.predicted_arrival ? (
                        <span className="font-medium text-[#0F172A] dark:text-[#F1F5F9]">
                          {t.expectedArrival}: {fmtIst(pt.predicted_arrival, locale)}
                        </span>
                      ) : null}
                    </div>
                  )}
                </div>
              </li>
            );
          })}
        </ol>
      </div>
    </div>
  );
}
