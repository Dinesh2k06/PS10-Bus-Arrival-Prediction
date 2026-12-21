"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bus,
  Gauge,
  GraduationCap,
  Map as MapIcon,
  MapPin,
  Navigation,
  Route,
  ShieldAlert,
  UserCheck,
} from "lucide-react";
import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import JourneyAssistantPanel from "@/components/JourneyAssistantPanel";
import ParentAppShell, { type ParentTab } from "@/components/ParentAppShell";
import ParentArrivalCard from "@/components/ParentArrivalCard";
import ParentNotificationCentre from "@/components/ParentNotificationCentre";
import SmartJourneyView from "@/components/SmartJourneyView";
import { ThemeToggle } from "@/components/ThemeToggle";
import {
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  SkeletonBlock,
  StatusBadge,
} from "@/components/ui";
import {
  apiFetch,
  ensureFreshSession,
  getApiBaseUrl,
  notifySessionExpired,
  type ActiveTripItem,
  type DeletionRequestItem,
  type GpsFreshness,
  type LatestGpsSnapshot,
  type ParentAssignmentItem,
  type ParentChildItem,
  type ParentTripContext,
  type SmartJourneyResponse,
  type StopEtaPrediction,
  type UnreadCountResponse,
  type UserProfile,
} from "@/lib/api-client";
import { DICT, LOCALE_STORAGE_KEY, type Locale } from "@/lib/i18n";

const LiveBusMap = dynamic(() => import("@/components/LiveBusMap"), {
  ssr: false,
  loading: () => <SkeletonBlock className="h-80 w-full sm:h-96" />,
});

export default function ParentPage() {
  const router = useRouter();
  const queryClient = useQueryClient();

  const [activeTab, setActiveTab] = useState<ParentTab>("home");
  const [locale, setLocale] = useState<Locale>("en");
  const [selectedChildId, setSelectedChildId] = useState<string>("");
  const [liveGps, setLiveGps] = useState<LatestGpsSnapshot | null>(null);
  const [liveEtas, setLiveEtas] = useState<StopEtaPrediction[]>([]);
  const [liveJourney, setLiveJourney] = useState<SmartJourneyResponse | null>(null);
  const [trackingView, setTrackingView] = useState<"LINEAR" | "MAP">("LINEAR");
  const [clockOffsetMs, setClockOffsetMs] = useState<number>(0);
  const [tripCompleted, setTripCompleted] = useState<boolean>(false);
  const [sseStatus, setSseStatus] = useState<"Idle" | "Connecting" | "Connected" | "Reconnecting" | "Session expired">("Idle");
  const [sseReconnectSeq, setSseReconnectSeq] = useState<number>(0);
  const [deletionReason, setDeletionReason] = useState("");
  const [deletionNotice, setDeletionNotice] = useState<string | null>(null);

  useEffect(() => {
    try {
      const saved = window.localStorage.getItem(LOCALE_STORAGE_KEY);
      if (saved === "en" || saved === "ta") setLocale(saved);
    } catch {
      // ignore storage unavailable
    }
  }, []);

  const toggleLocale = () => {
    setLocale((prev) => {
      const next: Locale = prev === "en" ? "ta" : "en";
      try {
        window.localStorage.setItem(LOCALE_STORAGE_KEY, next);
      } catch {
        // ignore
      }
      return next;
    });
  };

  const t = DICT[locale];

  const meQuery = useQuery({
    queryKey: ["auth", "me"],
    queryFn: () => apiFetch<UserProfile>("/api/v1/auth/me"),
    retry: false,
  });

  useEffect(() => {
    if (meQuery.isError) {
      router.replace("/login");
    } else if (meQuery.data && meQuery.data.role !== "PARENT") {
      router.replace("/admin");
    }
  }, [meQuery.isError, meQuery.data, router]);

  const isParent = meQuery.data?.role === "PARENT";

  const childrenQuery = useQuery({
    queryKey: ["parent", "children"],
    queryFn: () => apiFetch<ParentChildItem[]>("/api/v1/parent/children"),
    enabled: isParent,
  });

  const assignmentsQuery = useQuery({
    queryKey: ["parent", "assignments"],
    queryFn: () => apiFetch<ParentAssignmentItem[]>("/api/v1/parent/assignments"),
    enabled: isParent,
  });

  const activeTripsQuery = useQuery({
    queryKey: ["parent", "active-trips"],
    queryFn: () => apiFetch<ActiveTripItem[]>("/api/v1/parent/trips/active"),
    enabled: isParent,
    refetchInterval: (query) => (query.state.error ? false : 10000),
  });

  const unreadQuery = useQuery({
    queryKey: ["parent", "notifications-unread"],
    queryFn: () =>
      apiFetch<UnreadCountResponse>("/api/v1/parent/notifications/unread-count"),
    enabled: isParent,
    refetchInterval: 15000,
  });

  const deletionQuery = useQuery({
    queryKey: ["parent", "deletion-requests"],
    queryFn: () =>
      apiFetch<DeletionRequestItem[]>("/api/v1/parent/deletion-requests"),
    enabled: isParent && activeTab === "profile",
  });

  const children = useMemo(() => childrenQuery.data ?? [], [childrenQuery.data]);

  useEffect(() => {
    if (children.length > 0 && !selectedChildId) {
      setSelectedChildId(children[0].id);
    }
  }, [children, selectedChildId]);

  const handleSelectChild = (childId: string) => {
    if (childId === selectedChildId) return;
    // Reset obsolete telemetry & journey state immediately on child switch
    setLiveGps(null);
    setLiveEtas([]);
    setLiveJourney(null);
    setTripCompleted(false);
    setSseStatus("Idle");
    setSelectedChildId(childId);
  };

  const childAssignments = useMemo(
    () =>
      (assignmentsQuery.data ?? []).filter(
        (a) => !selectedChildId || a.student_id === selectedChildId
      ),
    [assignmentsQuery.data, selectedChildId]
  );

  const activeTripForChild = useMemo(() => {
    const schedIds = new Set(childAssignments.map((a) => a.schedule_id));
    return (
      (activeTripsQuery.data ?? []).find((tr) => schedIds.has(tr.schedule_id)) ??
      null
    );
  }, [activeTripsQuery.data, childAssignments]);

  const tripContextQuery = useQuery({
    queryKey: ["parent", "trip-context", activeTripForChild?.id],
    queryFn: () =>
      apiFetch<ParentTripContext>(
        `/api/v1/parent/trips/${activeTripForChild?.id}/context`
      ),
    enabled: isParent && Boolean(activeTripForChild?.id),
  });

  const journeyQuery = useQuery({
    queryKey: ["parent", "trip-journey", activeTripForChild?.id],
    queryFn: () =>
      apiFetch<SmartJourneyResponse>(
        `/api/v1/parent/trips/${activeTripForChild?.id}/journey`
      ),
    enabled: isParent && Boolean(activeTripForChild?.id),
  });

  useEffect(() => {
    if (!activeTripForChild?.id) {
      setLiveGps(null);
      setLiveEtas([]);
      setLiveJourney(null);
      return;
    }
    if (tripContextQuery.data) {
      setLiveGps(tripContextQuery.data.latest_gps ?? null);
      if (tripContextQuery.data.etas) setLiveEtas(tripContextQuery.data.etas);
      if (tripContextQuery.data.server_time) {
        setClockOffsetMs(
          new Date(tripContextQuery.data.server_time).getTime() - Date.now()
        );
      }
      setTripCompleted(tripContextQuery.data.status === "COMPLETED");
    }
  }, [activeTripForChild?.id, tripContextQuery.data]);

  useEffect(() => {
    if (journeyQuery.data && journeyQuery.data.journey.trip_id === activeTripForChild?.id) {
      setLiveJourney(journeyQuery.data);
      if (journeyQuery.data.server_time) {
        setClockOffsetMs(
          new Date(journeyQuery.data.server_time).getTime() - Date.now()
        );
      }
    }
  }, [journeyQuery.data, activeTripForChild?.id]);

  // Authorised SSE stream scoped to activeTripForChild.id
  useEffect(() => {
    const tripId = activeTripForChild?.id;
    if (!isParent || !tripId) {
      setSseStatus("Idle");
      return;
    }

    let disposed = false;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    setSseStatus("Connecting");
    const url = `${getApiBaseUrl()}/api/v1/parent/trips/${tripId}/stream`;
    const es = new EventSource(url, { withCredentials: true });

    const attemptRecovery = async () => {
      es.close();
      if (disposed) return;
      setSseStatus("Reconnecting");
      const ok = await ensureFreshSession();
      if (disposed) return;
      if (ok) {
        reconnectTimer = setTimeout(() => {
          if (!disposed) setSseReconnectSeq((n) => n + 1);
        }, 1000);
      } else {
        setSseStatus("Session expired");
        notifySessionExpired();
      }
    };

    es.onopen = () => {
      if (!disposed) setSseStatus("Connected");
    };

    es.addEventListener("snapshot", (ev) => {
      if (disposed) return;
      try {
        const parsed = JSON.parse((ev as MessageEvent).data) as {
          latest_gps?: LatestGpsSnapshot | null;
          etas?: StopEtaPrediction[];
          journey?: SmartJourneyResponse | null;
          server_time?: string;
        };
        if (parsed.latest_gps) setLiveGps(parsed.latest_gps);
        if (parsed.etas) setLiveEtas(parsed.etas);
        if (parsed.journey && parsed.journey.journey.trip_id === tripId) {
          setLiveJourney(parsed.journey);
        }
        if (parsed.server_time) {
          setClockOffsetMs(new Date(parsed.server_time).getTime() - Date.now());
        }
        void queryClient.invalidateQueries({ queryKey: ["parent", "notifications"] });
        void queryClient.invalidateQueries({ queryKey: ["parent", "notifications-unread"] });
      } catch {
        // ignore
      }
    });

    es.addEventListener("gps_update", (ev) => {
      if (disposed) return;
      try {
        const parsed = JSON.parse((ev as MessageEvent).data) as LatestGpsSnapshot;
        if (parsed.trip_id === tripId) setLiveGps(parsed);
      } catch {
        // ignore
      }
    });

    es.addEventListener("eta_update", (ev) => {
      if (disposed) return;
      try {
        const parsed = JSON.parse((ev as MessageEvent).data) as {
          predictions?: StopEtaPrediction[];
          server_time?: string;
        };
        if (parsed.predictions) {
          const incoming = parsed.predictions.filter((p) => p.trip_id === tripId);
          if (incoming.length > 0) {
            setLiveEtas((prev) => {
              const prevRev = prev[0]?.state_revision ?? 0;
              const nextRev = incoming[0]?.state_revision ?? 0;
              if (nextRev > 0 && prevRev > 0 && nextRev < prevRev) {
                return prev;
              }
              const prevObs = prev[0]?.observation_timestamp;
              const nextObs = incoming[0]?.observation_timestamp;
              if (
                prevObs &&
                nextObs &&
                new Date(nextObs).getTime() < new Date(prevObs).getTime()
              ) {
                return prev;
              }
              return incoming;
            });
          }
        }
        if (parsed.server_time) {
          setClockOffsetMs(new Date(parsed.server_time).getTime() - Date.now());
        }
      } catch {
        // ignore
      }
    });

    es.addEventListener("journey_update", (ev) => {
      if (disposed) return;
      try {
        const parsed = JSON.parse((ev as MessageEvent).data) as SmartJourneyResponse;
        if (parsed.journey.trip_id === tripId) {
          setLiveJourney(parsed);
          if (parsed.server_time) {
            setClockOffsetMs(new Date(parsed.server_time).getTime() - Date.now());
          }
        }
      } catch {
        // ignore
      }
    });

    es.addEventListener("freshness_update", (ev) => {
      if (disposed) return;
      try {
        const parsed = JSON.parse((ev as MessageEvent).data) as {
          freshness: GpsFreshness;
          age_seconds: number | null;
          server_time?: string;
        };
        setLiveGps((prev) =>
          prev
            ? { ...prev, freshness: parsed.freshness, age_seconds: parsed.age_seconds }
            : prev
        );
        if (parsed.server_time) {
          setClockOffsetMs(new Date(parsed.server_time).getTime() - Date.now());
        }
      } catch {
        // ignore
      }
    });

    es.addEventListener("notification_update", () => {
      if (disposed) return;
      void queryClient.invalidateQueries({ queryKey: ["parent", "notifications"] });
      void queryClient.invalidateQueries({ queryKey: ["parent", "notifications-unread"] });
    });

    es.addEventListener("trip_status", (ev) => {
      if (disposed) return;
      try {
        const parsed = JSON.parse((ev as MessageEvent).data) as { status?: string };
        if (parsed.status === "COMPLETED") setTripCompleted(true);
      } catch {
        // ignore
      }
      void queryClient.invalidateQueries({ queryKey: ["parent", "active-trips"] });
      void queryClient.invalidateQueries({ queryKey: ["parent", "notifications"] });
      void queryClient.invalidateQueries({ queryKey: ["parent", "notifications-unread"] });
    });

    es.addEventListener("stream_closed", (ev) => {
      if (disposed) return;
      try {
        const parsed = JSON.parse((ev as MessageEvent).data) as { reason?: string };
        if (parsed.reason === "session_revoked") {
          void attemptRecovery();
          return;
        }
      } catch {
        // ignore
      }
      es.close();
      void queryClient.invalidateQueries({ queryKey: ["parent", "active-trips"] });
    });

    es.onerror = () => {
      void attemptRecovery();
    };

    return () => {
      disposed = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      es.close();
    };
  }, [isParent, activeTripForChild?.id, sseReconnectSeq, queryClient]);

  const deletionMutation = useMutation({
    mutationFn: (reason: string) =>
      apiFetch<DeletionRequestItem>("/api/v1/parent/deletion-requests", {
        method: "POST",
        body: JSON.stringify({ reason }),
      }),
    onSuccess: () => {
      setDeletionReason("");
      setDeletionNotice(t.deletionSuccess);
      void queryClient.invalidateQueries({ queryKey: ["parent", "deletion-requests"] });
    },
  });

  const logoutMutation = useMutation({
    mutationFn: () =>
      apiFetch<{ message: string }>("/api/v1/auth/logout", { method: "POST" }),
    onSuccess: () => {
      queryClient.clear();
      router.replace("/login");
    },
  });

  if (meQuery.isLoading || !meQuery.data || !isParent) {
    return (
      <main className="mx-auto max-w-4xl space-y-4 px-4 py-10">
        <SkeletonBlock className="h-14 w-full" />
        <SkeletonBlock className="h-44 w-full" />
        <SkeletonBlock className="h-64 w-full" />
      </main>
    );
  }

  const tripCtx = tripContextQuery.data;
  const assignedStop = tripCtx?.stops.find((s) => s.is_assigned_stop);
  const assignedEta =
    (assignedStop
      ? liveEtas.find((e) => e.stop_id === assignedStop.stop_id)
      : liveEtas[0]) ?? null;
  const currentFreshness: GpsFreshness = liveGps?.freshness ?? "UNAVAILABLE";
  const isStale = currentFreshness !== "LIVE";

  const trackingSection = !activeTripForChild ? null : tripContextQuery.isLoading ? (
    <SkeletonBlock className="h-80 w-full" />
  ) : tripContextQuery.isError || !tripCtx ? (
    <ErrorBanner
      message={t.journeyError}
      retryLabel={t.retry}
      onRetry={() => {
        void tripContextQuery.refetch();
        void journeyQuery.refetch();
      }}
    />
  ) : (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div
          role="tablist"
          aria-label="Tracking view mode"
          className="inline-flex rounded-xl border border-slate-200 bg-white p-1 shadow-xs dark:border-[#29384D] dark:bg-[#111C2E]"
        >
          <button
            type="button"
            role="tab"
            aria-selected={trackingView === "LINEAR"}
            onClick={() => setTrackingView("LINEAR")}
            className={`inline-flex min-h-[36px] items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB] ${
              trackingView === "LINEAR"
                ? "bg-[#2563EB] text-white"
                : "text-[#64748B] hover:text-[#0F172A] dark:text-[#94A3B8] dark:hover:text-[#F1F5F9]"
            }`}
          >
            <Route className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{t.viewJourney}</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={trackingView === "MAP"}
            onClick={() => setTrackingView("MAP")}
            className={`inline-flex min-h-[36px] items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB] ${
              trackingView === "MAP"
                ? "bg-[#2563EB] text-white"
                : "text-[#64748B] hover:text-[#0F172A] dark:text-[#94A3B8] dark:hover:text-[#F1F5F9]"
            }`}
          >
            <MapIcon className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{t.viewMap}</span>
          </button>
        </div>

        <StatusBadge tone={sseStatus === "Connected" ? "success" : "warning"}>
          {sseStatus === "Connected"
            ? t.sseConnected
            : sseStatus === "Session expired"
              ? t.sseExpired
              : t.sseDisconnected}
        </StatusBadge>
      </div>

      {trackingView === "LINEAR" ? (
        liveJourney ? (
          <SmartJourneyView data={liveJourney} t={t} locale={locale} />
        ) : journeyQuery.isError ? (
          <ErrorBanner
            message={t.journeyError}
            retryLabel={t.retry}
            onRetry={() => void journeyQuery.refetch()}
          />
        ) : (
          <SkeletonBlock className="h-80 w-full" />
        )
      ) : (
        <LiveBusMap
          context={tripCtx}
          latestGps={liveGps}
          routePoints={liveJourney?.route_points}
          eta={assignedEta}
          remainingDistanceM={liveJourney?.journey.remaining_distance_m}
          t={t}
        />
      )}
    </div>
  );

  return (
    <ParentAppShell
      activeTab={activeTab}
      onTabChange={setActiveTab}
      locale={locale}
      onToggleLocale={toggleLocale}
      t={t}
      unreadCount={unreadQuery.data?.unread_count ?? 0}
      userName={meQuery.data.full_name}
      onLogout={() => logoutMutation.mutate()}
      loggingOut={logoutMutation.isPending}
    >
      {/* Child & Bus Selector */}
      {(activeTab === "home" || activeTab === "journey") && (
        <div className="mb-5">
          {childrenQuery.isLoading ? (
            <SkeletonBlock className="h-16 w-full" />
          ) : children.length === 0 ? (
            <EmptyState
              icon={<GraduationCap className="h-5 w-5" aria-hidden="true" />}
              title={t.noChildrenTitle}
              description={t.noChildrenDesc}
            />
          ) : (
            <div className="flex flex-wrap gap-2.5" role="group" aria-label={t.selectChild}>
              {children.map((child) => {
                const isSelected = selectedChildId === child.id;
                const firstAssign = (assignmentsQuery.data ?? []).find(
                  (a) => a.student_id === child.id
                );
                return (
                  <button
                    key={child.id}
                    type="button"
                    onClick={() => handleSelectChild(child.id)}
                    aria-pressed={isSelected}
                    className={`flex min-h-[48px] items-center gap-3 rounded-2xl border px-4 py-2 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB] ${
                      isSelected
                        ? "border-[#2563EB] bg-[#2563EB] text-white shadow-xs"
                        : "border-slate-200 bg-white text-[#0F172A] hover:border-slate-300 dark:border-[#29384D] dark:bg-[#111C2E] dark:text-[#F1F5F9] dark:hover:border-[#3B5272]"
                    }`}
                  >
                    <GraduationCap className="h-4 w-4 shrink-0" aria-hidden="true" />
                    <div>
                      <p className="text-sm font-semibold leading-tight">
                        {child.display_name}
                      </p>
                      <p
                        className={`text-[11px] ${
                          isSelected ? "text-blue-100" : "text-[#64748B] dark:text-[#94A3B8]"
                        }`}
                      >
                        {firstAssign
                          ? `${firstAssign.bus_code} · ${firstAssign.stop_name}`
                          : child.grade_label}
                      </p>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      )}

      {activeTab === "home" && children.length > 0 && (
        <div className="space-y-5">
          <ParentArrivalCard
            hasActiveTrip={Boolean(activeTripForChild)}
            tripCompleted={tripCompleted}
            simulationMode={tripCtx?.simulation_mode ?? "REAL_TIME"}
            busCode={tripCtx?.bus_code}
            routeName={tripCtx?.route_name}
            stopName={assignedStop?.stop_name}
            scheduledArrival={assignedStop?.scheduled_arrival_at}
            lastLocationAt={liveGps?.recorded_at}
            freshness={currentFreshness}
            eta={assignedEta}
            clockOffsetMs={clockOffsetMs}
            t={t}
            locale={locale}
          />

          {activeTripForChild && (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <Card className="p-3.5">
                <p className="flex items-center gap-1.5 text-xs text-[#64748B] dark:text-[#94A3B8]">
                  <MapPin className="h-3.5 w-3.5 text-[#2563EB] dark:text-[#60A5FA]" aria-hidden="true" />
                  <span>{t.remDistance}</span>
                </p>
                <p className="mt-1 text-base font-bold text-[#0F172A] dark:text-[#F1F5F9]">
                  {liveJourney?.journey.remaining_distance_m !== null &&
                  liveJourney?.journey.remaining_distance_m !== undefined
                    ? `${(liveJourney.journey.remaining_distance_m / 1000).toFixed(2)} km`
                    : "—"}
                </p>
              </Card>
              <Card className="p-3.5">
                <p className="flex items-center gap-1.5 text-xs text-[#64748B] dark:text-[#94A3B8]">
                  <Gauge className="h-3.5 w-3.5 text-[#2563EB] dark:text-[#60A5FA]" aria-hidden="true" />
                  <span>{t.currentSpeed}</span>
                </p>
                <p className="mt-1 text-base font-bold text-[#0F172A] dark:text-[#F1F5F9]">
                  {liveGps ? `${liveGps.speed_kmh.toFixed(1)} km/h` : "—"}
                </p>
                {isStale && liveGps && (
                  <p className="text-[10px] font-medium text-[#D97706] dark:text-amber-400">{t.lastKnown}</p>
                )}
              </Card>
              <Card className="p-3.5">
                <p className="flex items-center gap-1.5 text-xs text-[#64748B] dark:text-[#94A3B8]">
                  <Bus className="h-3.5 w-3.5 text-[#2563EB] dark:text-[#60A5FA]" aria-hidden="true" />
                  <span>{t.stopsRemaining}</span>
                </p>
                <p className="mt-1 text-base font-bold text-[#0F172A] dark:text-[#F1F5F9]">
                  {liveJourney?.journey.stops_before_assigned_stop ?? "—"}
                </p>
              </Card>
              <Card className="p-3.5">
                <p className="flex items-center gap-1.5 text-xs text-[#64748B] dark:text-[#94A3B8]">
                  <Navigation className="h-3.5 w-3.5 text-[#2563EB] dark:text-[#60A5FA]" aria-hidden="true" />
                  <span>{t.nextStop}</span>
                </p>
                <p className="mt-1 truncate text-sm font-bold text-[#0F172A] dark:text-[#F1F5F9]">
                  {liveJourney?.journey.next_stop ?? "—"}
                </p>
              </Card>
            </div>
          )}

          {liveJourney && tripCtx && (
            <JourneyAssistantPanel
              tripId={tripCtx.trip_id}
              assistant={liveJourney.assistant}
              t={t}
              locale={locale}
            />
          )}

          {trackingSection}
        </div>
      )}

      {activeTab === "journey" && children.length > 0 && (
        <div className="space-y-5">
          {!activeTripForChild ? (
            <EmptyState
              icon={<Route className="h-5 w-5" aria-hidden="true" />}
              title={t.noActiveTripTitle}
              description={t.noActiveTripDesc}
            />
          ) : (
            <>
              {liveJourney && tripCtx && (
                <JourneyAssistantPanel
                  tripId={tripCtx.trip_id}
                  assistant={liveJourney.assistant}
                  t={t}
                  locale={locale}
                />
              )}
              {trackingSection}
            </>
          )}
        </div>
      )}

      {activeTab === "notifications" && (
        <ParentNotificationCentre
          enabled={isParent}
          childrenList={children}
          t={t}
          locale={locale}
        />
      )}

      {activeTab === "profile" && (
        <div className="space-y-5">
          <Card className="p-5 sm:p-6">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-50 text-[#2563EB] dark:bg-[#18263B] dark:text-[#60A5FA]">
                <UserCheck className="h-5 w-5" aria-hidden="true" />
              </div>
              <div>
                <h2 className="text-lg font-bold text-[#0F172A] dark:text-[#F1F5F9]">
                  {t.profileTitle}
                </h2>
                <p className="text-xs text-[#64748B] dark:text-[#94A3B8]">
                  {meQuery.data.full_name} · {meQuery.data.email}
                </p>
              </div>
            </div>

            <div className="mt-5 grid gap-4 sm:grid-cols-2">
              <div>
                <p className="text-xs font-semibold text-[#64748B] dark:text-[#94A3B8] uppercase">
                  {t.linkedChildren}
                </p>
                <ul className="mt-2 space-y-2">
                  {children.map((c) => (
                    <li
                      key={c.id}
                      className="rounded-xl border border-slate-200 bg-[#F8FAFC] px-3 py-2 text-sm dark:border-[#29384D] dark:bg-[#18263B]"
                    >
                      <span className="font-semibold text-[#0F172A] dark:text-[#F1F5F9]">
                        {c.display_name}
                      </span>{" "}
                      <span className="text-xs text-[#64748B] dark:text-[#94A3B8]">
                        ({c.student_code} · {c.grade_label})
                      </span>
                    </li>
                  ))}
                </ul>
              </div>

              <div>
                <p className="text-xs font-semibold text-[#64748B] dark:text-[#94A3B8] uppercase">
                  {t.languagePref}
                </p>
                <div className="mt-2 flex gap-2">
                  <Button
                    type="button"
                    variant={locale === "en" ? "primary" : "secondary"}
                    size="sm"
                    onClick={() => {
                      setLocale("en");
                      try {
                        window.localStorage.setItem(LOCALE_STORAGE_KEY, "en");
                      } catch {}
                    }}
                  >
                    English
                  </Button>
                  <Button
                    type="button"
                    variant={locale === "ta" ? "primary" : "secondary"}
                    size="sm"
                    onClick={() => {
                      setLocale("ta");
                      try {
                        window.localStorage.setItem(LOCALE_STORAGE_KEY, "ta");
                      } catch {}
                    }}
                  >
                    தமிழ் (Tamil)
                  </Button>
                </div>
              </div>
              <div className="pt-2">
                <p className="mb-1.5 text-xs font-medium text-[#64748B] dark:text-[#94A3B8]">
                  {locale === "ta" ? "தோற்றம்" : "Appearance"}
                </p>
                <ThemeToggle />
              </div>
            </div>
          </Card>

          <Card className="p-5 sm:p-6">
            <div className="flex items-center gap-2">
              <ShieldAlert className="h-4 w-4 text-[#D97706]" aria-hidden="true" />
              <h3 className="text-base font-bold text-[#0F172A] dark:text-[#F1F5F9]">
                {t.deletionTitle}
              </h3>
            </div>
            <p className="mt-1 text-xs text-[#64748B] dark:text-[#94A3B8]">{t.deletionDesc}</p>

            {deletionNotice && (
              <p className="mt-3 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs font-medium text-[#16A34A] dark:border-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-400">
                {deletionNotice}
              </p>
            )}

            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (deletionReason.trim().length >= 10) {
                  deletionMutation.mutate(deletionReason.trim());
                }
              }}
              className="mt-3 space-y-3"
            >
              <textarea
                value={deletionReason}
                onChange={(e) => setDeletionReason(e.target.value)}
                minLength={10}
                maxLength={1000}
                rows={3}
                required
                placeholder="Reason for personal data deletion request (minimum 10 characters)..."
                className="block w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-[#0F172A] focus:border-[#2563EB] focus:outline-none focus:ring-2 focus:ring-[#2563EB]/20 dark:border-[#29384D] dark:bg-[#18263B] dark:text-[#F1F5F9] dark:placeholder:text-[#94A3B8]"
              />
              <Button
                type="submit"
                variant="secondary"
                disabled={deletionMutation.isPending || deletionReason.trim().length < 10}
              >
                {t.deletionSubmit}
              </Button>
            </form>

            {(deletionQuery.data ?? []).length > 0 && (
              <ul className="mt-4 space-y-2">
                {(deletionQuery.data ?? []).map((req) => (
                  <li
                    key={req.id}
                    className="rounded-xl border border-slate-200 bg-[#F8FAFC] p-3 text-xs dark:border-[#29384D] dark:bg-[#18263B]"
                  >
                    <div className="flex justify-between font-semibold text-[#0F172A] dark:text-[#F1F5F9]">
                      <span>{req.status}</span>
                      <span className="text-[#64748B] dark:text-[#94A3B8]">
                        {new Date(req.created_at).toLocaleDateString()}
                      </span>
                    </div>
                    <p className="mt-1 text-[#64748B] dark:text-[#94A3B8]">{req.reason}</p>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      )}
    </ParentAppShell>
  );
}
