"use client";

import { useEffect, useState } from "react";
import {
  AlertTriangle,
  Bus,
  CheckCircle2,
  Clock,
  Radio,
  WifiOff,
  XCircle,
} from "lucide-react";
import { Card, StatusBadge, type BadgeTone } from "@/components/ui";
import type { StopEtaPrediction } from "@/lib/api-client";
import type { Locale, TranslationDict } from "@/lib/i18n";

interface ParentArrivalCardProps {
  hasActiveTrip: boolean;
  tripCompleted?: boolean;
  tripCancelled?: boolean;
  simulationMode?: string;
  busCode?: string;
  routeName?: string;
  stopName?: string;
  scheduledArrival?: string | null;
  lastLocationAt?: string | null;
  freshness: string;
  eta: StopEtaPrediction | null;
  clockOffsetMs: number;
  t: TranslationDict;
  locale: Locale;
}

function formatCountdownHms(totalSeconds: number): string {
  const clamped = Math.max(0, Math.floor(totalSeconds));
  const hrs = Math.floor(clamped / 3600);
  const mins = Math.floor((clamped % 3600) / 60);
  const secs = clamped % 60;
  return [hrs, mins, secs].map((v) => String(v).padStart(2, "0")).join(":");
}

function formatClockTime(
  iso: string | null | undefined,
  locale: Locale
): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleTimeString(locale === "ta" ? "ta-IN" : "en-IN", {
    timeZone: "Asia/Kolkata",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatClockWithSeconds(ms: number, locale: Locale): string {
  return new Date(ms).toLocaleTimeString(locale === "ta" ? "ta-IN" : "en-IN", {
    timeZone: "Asia/Kolkata",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export default function ParentArrivalCard({
  hasActiveTrip,
  tripCompleted = false,
  tripCancelled = false,
  simulationMode = "REAL_TIME",
  busCode,
  routeName,
  stopName,
  scheduledArrival,
  lastLocationAt,
  freshness,
  eta,
  clockOffsetMs,
  t,
  locale,
}: ParentArrivalCardProps) {
  const [nowMs, setNowMs] = useState<number>(() => Date.now());

  useEffect(() => {
    const id = setInterval(() => {
      setNowMs(Date.now());
    }, 1000);
    return () => clearInterval(id);
  }, []);

  const syncedNowMs = nowMs + clockOffsetMs;
  const currentClockIst = formatClockWithSeconds(syncedNowMs, locale);
  const effectiveSched = eta?.scheduled_arrival ?? scheduledArrival ?? null;
  const schedTimeText = formatClockTime(effectiveSched, locale);

  if (tripCancelled) {
    return (
      <Card className="border-red-200 bg-red-50/50 p-5 sm:p-6 dark:border-red-800/60 dark:bg-red-950/35">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <StatusBadge
            tone="error"
            icon={<XCircle className="h-3.5 w-3.5" aria-hidden="true" />}
          >
            {t.statusCancelled}
          </StatusBadge>
          <span className="font-mono text-xs text-[#64748B] dark:text-[#94A3B8]" aria-live="off">
            {currentClockIst}
          </span>
        </div>
        <h2 className="mt-2 text-xl font-bold text-[#0F172A] dark:text-[#F1F5F9]">
          {t.statusCancelled}
        </h2>
        <p className="mt-1 text-sm text-[#64748B] dark:text-[#CBD5E1]">{t.msgCancelled}</p>
      </Card>
    );
  }

  if (tripCompleted) {
    return (
      <Card className="border-emerald-200 bg-emerald-50/60 p-5 sm:p-6 dark:border-emerald-800/60 dark:bg-emerald-950/35">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <StatusBadge
            tone="success"
            icon={<CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />}
          >
            {t.statusCompleted}
          </StatusBadge>
          <span className="font-mono text-xs text-[#64748B] dark:text-[#94A3B8]" aria-live="off">
            {currentClockIst}
          </span>
        </div>
        <h2 className="mt-2 text-xl font-bold text-[#0F172A] dark:text-[#F1F5F9]">
          {t.statusCompleted}
        </h2>
        <p className="mt-1 text-sm text-[#64748B] dark:text-[#CBD5E1]">{t.msgCompleted}</p>
      </Card>
    );
  }

  if (!hasActiveTrip) {
    return (
      <Card className="p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <StatusBadge tone="neutral">{t.noActiveTripTitle}</StatusBadge>
          <span className="font-mono text-xs text-[#64748B] dark:text-[#94A3B8]" aria-live="off">
            {currentClockIst}
          </span>
        </div>
        <h2 className="mt-2 text-lg font-bold text-[#0F172A] dark:text-[#F1F5F9]">
          {t.noActiveTripTitle}
        </h2>
        <p className="mt-1 text-sm text-[#64748B] dark:text-[#CBD5E1]">{t.noActiveTripDesc}</p>
      </Card>
    );
  }

  if (eta?.arrived || eta?.stop_lifecycle_status === "ARRIVED_CONFIRMED") {
    return (
      <Card className="border-emerald-200 bg-emerald-50/60 p-5 sm:p-6 dark:border-emerald-800/60 dark:bg-emerald-950/35">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge
              tone="success"
              icon={<CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />}
            >
              {t.statusArrived}
            </StatusBadge>
            {simulationMode === "DEMONSTRATION" && (
              <StatusBadge tone="primary">{t.demoModeBadge}</StatusBadge>
            )}
          </div>
          <span className="font-mono text-xs text-[#64748B] dark:text-[#94A3B8]" aria-live="off">
            {currentClockIst}
          </span>
        </div>
        <h2 className="mt-2 text-2xl font-bold text-[#0F172A] dark:text-[#F1F5F9]">
          Bus arrived at {formatClockTime(eta.actual_arrival, locale)}
        </h2>
        <p className="mt-1 text-sm text-[#64748B] dark:text-[#CBD5E1]">
          {busCode} · {stopName ?? eta.stop_name ?? "—"} · {t.scheduledPickup}:{" "}
          {schedTimeText}
        </p>
      </Card>
    );
  }

  if (
    eta?.passed_without_confirmation ||
    eta?.stop_lifecycle_status === "PASSED_UNCONFIRMED" ||
    eta?.eta_eligible === false
  ) {
    return (
      <Card className="border-amber-200 bg-amber-50/60 p-5 sm:p-6 dark:border-amber-800/60 dark:bg-amber-950/30">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge
              tone="warning"
              icon={<AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />}
            >
              {t.stopPassedBadge}
            </StatusBadge>
            {simulationMode === "DEMONSTRATION" && (
              <StatusBadge tone="primary">{t.demoModeBadge}</StatusBadge>
            )}
          </div>
          <span className="font-mono text-xs text-[#64748B] dark:text-[#94A3B8]" aria-live="off">
            {currentClockIst}
          </span>
        </div>
        <h2 className="mt-2 text-lg font-bold text-[#0F172A] dark:text-[#F1F5F9]">
          {t.stopPassedTitle}
        </h2>
        {eta.reconciled_from_gps_outage && (
          <p className="mt-1 text-sm text-amber-900 dark:text-amber-300">
            {t.stopPassedOutageNote}
          </p>
        )}
        <p className="mt-2 text-xs text-[#64748B] dark:text-[#94A3B8]">
          {busCode} · {stopName ?? eta.stop_name ?? "—"} · {t.scheduledPickup}:{" "}
          {schedTimeText}
        </p>
      </Card>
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

  let statusLabel: string = t.statusApproaching;
  let badgeTone: BadgeTone = "success";
  let statusBanner: string | null = null;
  let borderAccent = "border-slate-200 dark:border-[#29384D]";

  if (isUnavailable) {
    statusLabel = t.statusUnavailable;
    badgeTone = "error";
    statusBanner = `${t.msgUnavailable} ${t.scheduledPickup}: ${schedTimeText}.`;
    borderAccent = "border-red-200 dark:border-red-900/60";
  } else if (freshness === "EXTENDED_OUTAGE") {
    statusLabel = t.statusOutage;
    badgeTone = "warning";
    statusBanner = t.msgOutage;
    borderAccent = "border-amber-200 dark:border-amber-800/60";
  } else if (freshness === "STALE") {
    statusLabel = t.statusStale;
    badgeTone = "warning";
    statusBanner = t.msgStale;
    borderAccent = "border-amber-200 dark:border-amber-800/60";
  } else if (eta.delay_flag) {
    statusLabel = t.statusDelayed;
    badgeTone = "warning";
    borderAccent = "border-amber-300 dark:border-amber-700/60";
  }

  return (
    <Card className={`p-5 sm:p-6 ${borderAccent}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge
            tone={badgeTone}
            icon={
              isUnavailable ? (
                <WifiOff className="h-3.5 w-3.5" aria-hidden="true" />
              ) : badgeTone === "warning" ? (
                <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
              ) : (
                <Radio className="h-3.5 w-3.5" aria-hidden="true" />
              )
            }
          >
            {statusLabel}
          </StatusBadge>
          {simulationMode === "DEMONSTRATION" && (
            <StatusBadge tone="primary">{t.demoModeBadge}</StatusBadge>
          )}
        </div>
        <div className="flex items-center gap-1.5 text-xs text-[#64748B] dark:text-[#94A3B8]">
          <Bus className="h-3.5 w-3.5 text-[#2563EB] dark:text-[#60A5FA]" aria-hidden="true" />
          <span className="font-semibold text-[#0F172A] dark:text-[#F1F5F9]">{busCode ?? "Bus"}</span>
          <span>·</span>
          <span className="truncate max-w-[200px]">{routeName ?? ""}</span>
        </div>
      </div>

      <div className="mt-4 flex flex-col justify-between gap-5 lg:flex-row lg:items-end">
        <div>
          <p className="text-xs font-medium text-[#64748B] dark:text-[#94A3B8]">
            {stopName ?? eta?.stop_name ?? "Assigned Stop"}
          </p>

          {isUnavailable ? (
            <p className="mt-2 text-lg font-bold text-[#DC2626] dark:text-red-400">
              {statusBanner}
            </p>
          ) : countdownZeroWithoutArrival ? (
            <p className="mt-2 text-xl font-bold text-[#D97706] dark:text-amber-400">
              {t.msgAwaitingConfirm}
            </p>
          ) : (
            <div className="mt-2 flex flex-wrap items-baseline gap-5">
              <div>
                <p className="text-[11px] font-semibold tracking-wide text-[#64748B] dark:text-[#94A3B8] uppercase">
                  {t.estRemaining}
                </p>
                <p
                  data-testid="eta-countdown"
                  aria-live="off"
                  className="font-mono text-4xl font-bold tracking-tight text-[#0F172A] dark:text-[#F1F5F9] sm:text-5xl"
                >
                  {formatCountdownHms(remainingSec ?? 0)}
                </p>
              </div>
              <div>
                <p className="text-[11px] font-semibold tracking-wide text-[#64748B] dark:text-[#94A3B8] uppercase">
                  {t.expectedArrival}
                </p>
                <p className="text-2xl font-bold text-[#2563EB] dark:text-[#60A5FA]">
                  {formatClockTime(predictedIso, locale)}
                </p>
              </div>
            </div>
          )}

          {!isUnavailable && statusBanner && (
            <p className="mt-2 text-xs font-medium text-[#B45309] dark:text-amber-300">
              {statusBanner}
            </p>
          )}
          {!isUnavailable && (
            <p className="mt-1.5 text-xs text-[#64748B] dark:text-[#94A3B8]">
              {eta?.is_approximate ? t.approxDistanceNote : t.estimateNote}
            </p>
          )}
          {!isUnavailable &&
            eta?.delay_flag &&
            eta.delay_minutes !== null &&
            eta.delay_minutes !== undefined && (
              <div className="mt-2">
                <StatusBadge tone="warning">
                  {t.delayedByPrefix}
                  {Math.max(1, Math.round(eta.delay_minutes))} {t.minutesSuffix}
                </StatusBadge>
              </div>
            )}
        </div>

        <div className="grid grid-cols-3 gap-2.5 text-xs">
          <div className="rounded-xl border border-slate-200 bg-[#F8FAFC] px-3 py-2 dark:border-[#29384D] dark:bg-[#18263B]">
            <p className="flex items-center gap-1 text-[11px] text-[#64748B] dark:text-[#94A3B8]">
              <Clock className="h-3 w-3" aria-hidden="true" />
              <span>{t.currentTimeIst}</span>
            </p>
            <p
              data-testid="synced-current-time"
              aria-live="off"
              className="mt-1 font-mono text-sm font-semibold text-[#0F172A] dark:text-[#F1F5F9]"
            >
              {currentClockIst}
            </p>
          </div>
          <div className="rounded-xl border border-slate-200 bg-[#F8FAFC] px-3 py-2 dark:border-[#29384D] dark:bg-[#18263B]">
            <p className="text-[11px] text-[#64748B] dark:text-[#94A3B8]">{t.scheduledPickup}</p>
            <p className="mt-1 text-sm font-semibold text-[#0F172A] dark:text-[#F1F5F9]">
              {schedTimeText}
            </p>
          </div>
          <div className="rounded-xl border border-slate-200 bg-[#F8FAFC] px-3 py-2 dark:border-[#29384D] dark:bg-[#18263B]">
            <p className="text-[11px] text-[#64748B] dark:text-[#94A3B8]">{t.lastUpdate}</p>
            <p className="mt-1 text-sm font-semibold text-[#0F172A] dark:text-[#F1F5F9]">
              {lastLocationAt ? formatClockTime(lastLocationAt, locale) : "—"}
            </p>
          </div>
        </div>
      </div>
    </Card>
  );
}
