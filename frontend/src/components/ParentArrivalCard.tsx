"use client";

import { useEffect, useState } from "react";
import type { StopEtaPrediction } from "@/lib/api-client";

interface ParentArrivalCardProps {
  hasActiveTrip: boolean;
  tripCompleted?: boolean;
  simulationMode?: string;
  busCode?: string;
  routeName?: string;
  stopName?: string;
  scheduledArrival?: string | null;
  lastLocationAt?: string | null;
  freshness: string;
  eta: StopEtaPrediction | null;
  clockOffsetMs: number;
}

function formatCountdownHms(totalSeconds: number): string {
  const clamped = Math.max(0, Math.floor(totalSeconds));
  const hrs = Math.floor(clamped / 3600);
  const mins = Math.floor((clamped % 3600) / 60);
  const secs = clamped % 60;
  return [hrs, mins, secs].map((v) => String(v).padStart(2, "0")).join(":");
}

function formatClockTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleTimeString("en-IN", {
    timeZone: "Asia/Kolkata",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatClockWithSeconds(ms: number): string {
  return new Date(ms).toLocaleTimeString("en-IN", {
    timeZone: "Asia/Kolkata",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export default function ParentArrivalCard({
  hasActiveTrip,
  tripCompleted = false,
  simulationMode = "REAL_TIME",
  busCode,
  routeName,
  stopName,
  scheduledArrival,
  lastLocationAt,
  freshness,
  eta,
  clockOffsetMs,
}: ParentArrivalCardProps) {
  const [nowMs, setNowMs] = useState<number>(() => Date.now());

  useEffect(() => {
    const id = setInterval(() => {
      setNowMs(Date.now());
    }, 1000);
    return () => clearInterval(id);
  }, []);

  const syncedNowMs = nowMs + clockOffsetMs;
  const currentClockIst = formatClockWithSeconds(syncedNowMs);

  const effectiveSched = eta?.scheduled_arrival ?? scheduledArrival ?? null;
  const schedTimeText = formatClockTime(effectiveSched);

  if (tripCompleted) {
    return (
      <section className="mb-6 rounded-2xl border border-emerald-200 bg-emerald-50 p-6 shadow-sm">
        <p className="text-xs font-semibold tracking-wide text-emerald-700 uppercase">
          Trip Status · Completed
        </p>
        <h2 className="mt-1 text-2xl font-bold text-emerald-950">
          Trip completed
        </h2>
        <p className="mt-1 text-sm text-emerald-800">
          The school bus has completed its scheduled route.
        </p>
      </section>
    );
  }

  if (!hasActiveTrip) {
    return (
      <section className="mb-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">
          Bus Arrival Status
        </p>
        <h2 className="mt-1 text-xl font-bold text-slate-900">
          No active trip
        </h2>
        <p className="mt-1 text-sm text-slate-600">
          There is no active school bus trip for the selected child right now.
        </p>
      </section>
    );
  }

  if (eta?.arrived) {
    return (
      <section className="mb-6 rounded-2xl border border-emerald-200 bg-emerald-50 p-6 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="text-xs font-semibold tracking-wide text-emerald-700 uppercase">
              Verified Stop Arrival · {busCode}
            </p>
            <h2 className="mt-1 text-2xl font-bold text-emerald-950">
              Bus arrived
            </h2>
            <p className="mt-1 text-sm text-emerald-800">
              Confirmed arrival at {stopName ?? eta.stop_name ?? "your pickup stop"} at{" "}
              {formatClockTime(eta.actual_arrival)}.
            </p>
          </div>
          <div className="rounded-xl border border-emerald-200 bg-white px-4 py-3 text-right">
            <p className="text-xs text-slate-500">Scheduled Pickup</p>
            <p className="text-base font-semibold text-slate-900">{schedTimeText}</p>
          </div>
        </div>
      </section>
    );
  }

  const predictedIso = eta?.predicted_arrival ?? null;
  const remainingSec =
    predictedIso !== null
      ? Math.max(0, (new Date(predictedIso).getTime() - syncedNowMs) / 1000)
      : null;

  const isUnavailable =
    !eta ||
    eta.prediction_method === "UNAVAILABLE" ||
    freshness === "UNAVAILABLE" ||
    predictedIso === null;

  const countdownZeroWithoutArrival =
    !isUnavailable &&
    remainingSec !== null &&
    remainingSec <= 0 &&
    !eta.arrived;

  let statusTitle = "Bus approaching";
  let statusBanner: string | null = null;
  let cardTone = "border-slate-200 bg-white";

  if (isUnavailable) {
    statusTitle = "Location unavailable";
    statusBanner = `Unable to estimate arrival. Scheduled pickup: ${schedTimeText}.`;
    cardTone = "border-rose-200 bg-rose-50/60";
  } else if (freshness === "EXTENDED_OUTAGE") {
    statusTitle = "Live location unavailable";
    statusBanner = "Live location unavailable. Arrival estimate may change.";
    cardTone = "border-amber-200 bg-amber-50/60";
  } else if (freshness === "STALE") {
    statusTitle = "Location update delayed";
    statusBanner = "Location update delayed. Showing an estimated arrival.";
    cardTone = "border-amber-200 bg-amber-50/60";
  } else if (eta.delay_flag) {
    statusTitle = "Bus delayed";
    cardTone = "border-amber-300 bg-amber-50/40";
  }

  return (
    <section className={`mb-6 rounded-2xl border p-6 shadow-sm ${cardTone}`}>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">
            {busCode ?? "Bus"} · {routeName ?? "Assigned Route"} · {statusTitle}
            {simulationMode === "DEMONSTRATION" ? " · Demonstration Mode" : ""}
          </p>
          <p className="mt-1 text-sm text-slate-600">
            Stop: <span className="font-semibold text-slate-900">{stopName ?? eta?.stop_name ?? "Assigned Stop"}</span>
          </p>

          {isUnavailable ? (
            <p className="mt-3 text-lg font-bold text-rose-900">
              {statusBanner}
            </p>
          ) : countdownZeroWithoutArrival ? (
            <p className="mt-3 text-2xl font-bold text-amber-900">
              Arrival awaiting confirmation.
            </p>
          ) : (
            <div className="mt-3 flex flex-wrap items-baseline gap-4">
              <div>
                <p className="text-xs font-medium text-slate-500">
                  Estimated Remaining Time
                </p>
                <p
                  data-testid="eta-countdown"
                  className="font-mono text-4xl font-bold tracking-tight text-slate-900"
                >
                  {formatCountdownHms(remainingSec ?? 0)}
                </p>
              </div>
              <div>
                <p className="text-xs font-medium text-slate-500">
                  Expected Arrival
                </p>
                <p className="text-xl font-semibold text-slate-900">
                  {formatClockTime(predictedIso)}
                </p>
              </div>
            </div>
          )}

          {!isUnavailable && statusBanner && (
            <p className="mt-2 text-sm font-medium text-amber-900">
              {statusBanner}
            </p>
          )}
          {!isUnavailable && !statusBanner && eta?.is_approximate && (
            <p className="mt-2 text-xs text-slate-600">
              Arrival time is approximate while the bus is more than 3 km away.
            </p>
          )}
          {!isUnavailable && eta?.delay_flag && eta.delay_minutes !== null && eta.delay_minutes !== undefined && (
            <p className="mt-2 inline-flex items-center rounded-lg bg-amber-100 px-2.5 py-1 text-xs font-semibold text-amber-900">
              Delayed by ~{Math.max(1, Math.round(eta.delay_minutes))} min compared to schedule
            </p>
          )}
        </div>

        <div className="grid grid-cols-3 gap-3 text-xs sm:text-right">
          <div className="rounded-xl border border-slate-200 bg-white px-3 py-2">
            <p className="text-slate-500">Current Time (IST)</p>
            <p
              data-testid="synced-current-time"
              className="mt-0.5 font-mono font-semibold text-slate-900"
            >
              {currentClockIst}
            </p>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white px-3 py-2">
            <p className="text-slate-500">Scheduled Pickup</p>
            <p className="mt-0.5 font-semibold text-slate-900">{schedTimeText}</p>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white px-3 py-2">
            <p className="text-slate-500">Last Location Update</p>
            <p className="mt-0.5 font-semibold text-slate-900">
              {lastLocationAt ? formatClockTime(lastLocationAt) : "Waiting"}
            </p>
          </div>
        </div>
      </div>
    </section>
  );
}
