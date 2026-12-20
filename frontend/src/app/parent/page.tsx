"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import JourneyAssistantPanel from "@/components/JourneyAssistantPanel";
import ParentArrivalCard from "@/components/ParentArrivalCard";
import ParentNotificationCentre from "@/components/ParentNotificationCentre";
import SmartJourneyView from "@/components/SmartJourneyView";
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
  type UserProfile,
} from "@/lib/api-client";

const LiveBusMap = dynamic(() => import("@/components/LiveBusMap"), {
  ssr: false,
  loading: () => (
    <div className="flex h-80 items-center justify-center rounded-xl border border-slate-200 bg-slate-100 text-sm text-slate-500">
      Loading live map...
    </div>
  ),
});

function freshnessStyle(freshness: GpsFreshness | undefined): string {
  switch (freshness) {
    case "LIVE":
      return "bg-emerald-100 text-emerald-800 border-emerald-200";
    case "STALE":
      return "bg-amber-100 text-amber-800 border-amber-200";
    case "EXTENDED_OUTAGE":
    case "UNAVAILABLE":
    default:
      return "bg-rose-100 text-rose-800 border-rose-200";
  }
}

export default function ParentPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [selectedChildId, setSelectedChildId] = useState<string>("");
  const [liveGps, setLiveGps] = useState<LatestGpsSnapshot | null>(null);
  const [liveEtas, setLiveEtas] = useState<StopEtaPrediction[]>([]);
  const [liveJourney, setLiveJourney] = useState<SmartJourneyResponse | null>(null);
  const [trackingView, setTrackingView] = useState<"MAP" | "LINEAR">("MAP");
  const [clockOffsetMs, setClockOffsetMs] = useState<number>(0);
  const [tripCompleted, setTripCompleted] = useState<boolean>(false);
  const [sseStatus, setSseStatus] = useState<string>("Idle");
  const [sseReconnectSeq, setSseReconnectSeq] = useState<number>(0);
  const [deletionReason, setDeletionReason] = useState("");
  const [deletionNotice, setDeletionNotice] = useState<string | null>(null);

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
    queryFn: () =>
      apiFetch<ParentAssignmentItem[]>("/api/v1/parent/assignments"),
    enabled: isParent,
  });

  const activeTripsQuery = useQuery({
    queryKey: ["parent", "active-trips"],
    queryFn: () => apiFetch<ActiveTripItem[]>("/api/v1/parent/trips/active"),
    enabled: isParent,
    refetchInterval: (query) => (query.state.error ? false : 10000),
  });

  const deletionQuery = useQuery({
    queryKey: ["parent", "deletion-requests"],
    queryFn: () =>
      apiFetch<DeletionRequestItem[]>("/api/v1/parent/deletion-requests"),
    enabled: isParent,
  });

  const children = useMemo(() => childrenQuery.data ?? [], [childrenQuery.data]);
  useEffect(() => {
    if (children.length > 0 && !selectedChildId) {
      setSelectedChildId(children[0].id);
    }
  }, [children, selectedChildId]);

  const childAssignments = (assignmentsQuery.data ?? []).filter(
    (a) => !selectedChildId || a.student_id === selectedChildId
  );
  const childScheduleIds = new Set(childAssignments.map((a) => a.schedule_id));
  const activeTripForChild =
    (activeTripsQuery.data ?? []).find((t) =>
      childScheduleIds.has(t.schedule_id)
    ) ?? null;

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
    if (journeyQuery.data) {
      setLiveJourney(journeyQuery.data);
      if (journeyQuery.data.server_time) {
        setClockOffsetMs(
          new Date(journeyQuery.data.server_time).getTime() - Date.now()
        );
      }
    } else {
      setLiveJourney(null);
    }
  }, [journeyQuery.data]);

  useEffect(() => {
    if (tripContextQuery.data?.latest_gps) {
      setLiveGps(tripContextQuery.data.latest_gps);
    } else {
      setLiveGps(null);
    }
    if (tripContextQuery.data?.etas) {
      setLiveEtas(tripContextQuery.data.etas);
    } else {
      setLiveEtas([]);
    }
    if (tripContextQuery.data?.server_time) {
      setClockOffsetMs(
        new Date(tripContextQuery.data.server_time).getTime() - Date.now()
      );
    }
    setTripCompleted(tripContextQuery.data?.status === "COMPLETED");
  }, [tripContextQuery.data]);

  // SSE subscription for authorised active trip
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
      setSseStatus("Refreshing session");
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

    es.onopen = () => setSseStatus("Connected");

    es.addEventListener("snapshot", (ev) => {
      try {
        const parsed = JSON.parse((ev as MessageEvent).data) as {
          latest_gps?: LatestGpsSnapshot | null;
          etas?: StopEtaPrediction[];
          journey?: SmartJourneyResponse | null;
          server_time?: string;
        };
        if (parsed.latest_gps) {
          setLiveGps(parsed.latest_gps);
        }
        if (parsed.etas) {
          setLiveEtas(parsed.etas);
        }
        if (parsed.journey) {
          setLiveJourney(parsed.journey);
        }
        if (parsed.server_time) {
          setClockOffsetMs(new Date(parsed.server_time).getTime() - Date.now());
        }
        void queryClient.invalidateQueries({
          queryKey: ["parent", "notifications"],
        });
      } catch {
        // ignore parse errors
      }
    });

    es.addEventListener("gps_update", (ev) => {
      try {
        const parsed = JSON.parse((ev as MessageEvent).data) as LatestGpsSnapshot;
        setLiveGps(parsed);
      } catch {
        // ignore
      }
    });

    es.addEventListener("eta_update", (ev) => {
      try {
        const parsed = JSON.parse((ev as MessageEvent).data) as {
          predictions?: StopEtaPrediction[];
          server_time?: string;
        };
        if (parsed.predictions) {
          const incoming = parsed.predictions;
          setLiveEtas((prev) => {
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
        if (parsed.server_time) {
          setClockOffsetMs(new Date(parsed.server_time).getTime() - Date.now());
        }
      } catch {
        // ignore
      }
    });

    es.addEventListener("journey_update", (ev) => {
      try {
        const parsed = JSON.parse((ev as MessageEvent).data) as SmartJourneyResponse;
        setLiveJourney(parsed);
        if (parsed.server_time) {
          setClockOffsetMs(new Date(parsed.server_time).getTime() - Date.now());
        }
      } catch {
        // ignore
      }
    });

    es.addEventListener("notification_update", () => {
      void queryClient.invalidateQueries({
        queryKey: ["parent", "notifications"],
      });
    });

    es.addEventListener("freshness_update", (ev) => {
      try {
        const parsed = JSON.parse((ev as MessageEvent).data) as {
          freshness: GpsFreshness;
          age_seconds: number | null;
          server_time?: string;
        };
        setLiveGps((prev) =>
          prev
            ? {
                ...prev,
                freshness: parsed.freshness,
                age_seconds: parsed.age_seconds,
              }
            : prev
        );
        if (parsed.server_time) {
          setClockOffsetMs(new Date(parsed.server_time).getTime() - Date.now());
        }
      } catch {
        // ignore
      }
    });

    es.addEventListener("trip_status", (ev) => {
      try {
        const parsed = JSON.parse((ev as MessageEvent).data) as {
          status?: string;
        };
        if (parsed.status === "COMPLETED") {
          setTripCompleted(true);
        }
      } catch {
        // ignore
      }
      void queryClient.invalidateQueries({
        queryKey: ["parent", "active-trips"],
      });
      void queryClient.invalidateQueries({
        queryKey: ["parent", "notifications"],
      });
    });

    es.addEventListener("stream_closed", (ev) => {
      try {
        const parsed = JSON.parse((ev as MessageEvent).data) as {
          reason?: string;
        };
        if (parsed.reason === "session_revoked") {
          void attemptRecovery();
          return;
        }
      } catch {
        // ignore parse errors
      }
      setSseStatus("Closed");
      es.close();
      void queryClient.invalidateQueries({
        queryKey: ["parent", "active-trips"],
      });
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
      setDeletionNotice("Deletion request submitted for admin review.");
      void queryClient.invalidateQueries({
        queryKey: ["parent", "deletion-requests"],
      });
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
      <main className="flex min-h-screen items-center justify-center bg-slate-50 text-slate-700">
        <p className="text-sm font-medium">Verifying parent session...</p>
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
  const isStaleOrOutage = currentFreshness !== "LIVE";

  return (
    <main className="min-h-screen bg-slate-50 text-slate-900">
      <div className="mx-auto max-w-5xl px-6 py-8">
        <header className="mb-8 flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div>
            <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">
              Parent Portal · Day 3 Live Tracking
            </p>
            <h1 className="text-2xl font-bold text-slate-900">
              Authorised Children &amp; Live Bus Map
            </h1>
            <p className="text-sm text-slate-600">
              Signed in as {meQuery.data.full_name} ({meQuery.data.email})
            </p>
          </div>
          <div className="flex items-center gap-3">
            <Link
              href="/"
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              System Status
            </Link>
            <button
              type="button"
              onClick={() => logoutMutation.mutate()}
              disabled={logoutMutation.isPending}
              className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
            >
              {logoutMutation.isPending ? "Signing out..." : "Sign Out"}
            </button>
          </div>
        </header>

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
        />

        <ParentNotificationCentre enabled={isParent} />

        <section className="mb-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-lg font-semibold">Authorised Children</h2>
            {children.length > 1 && (
              <div className="flex flex-wrap gap-2">
                {children.map((child) => (
                  <button
                    key={child.id}
                    type="button"
                    onClick={() => setSelectedChildId(child.id)}
                    className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                      selectedChildId === child.id
                        ? "bg-slate-900 text-white"
                        : "border border-slate-300 text-slate-700 hover:bg-slate-50"
                    }`}
                  >
                    {child.display_name} ({child.student_code})
                  </button>
                ))}
              </div>
            )}
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            {children.map((child) => (
              <div
                key={child.id}
                className={`rounded-xl border p-4 ${
                  selectedChildId === child.id
                    ? "border-slate-900 bg-slate-50"
                    : "border-slate-200 bg-white"
                }`}
              >
                <p className="font-semibold text-slate-900">
                  {child.display_name}
                </p>
                <p className="text-xs text-slate-600">
                  {child.student_code} · {child.grade_label} ·{" "}
                  {child.relationship_type}
                </p>
              </div>
            ))}
          </div>
        </section>

        <section className="mb-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-lg font-semibold">Live Bus Tracking</h2>
            {activeTripForChild && (
              <div className="flex flex-wrap items-center gap-2">
                <div className="mr-2 inline-flex rounded-lg border border-slate-200 bg-slate-100 p-0.5 text-xs">
                  <button
                    type="button"
                    onClick={() => setTrackingView("MAP")}
                    className={`rounded-md px-2.5 py-1 font-medium ${
                      trackingView === "MAP"
                        ? "bg-white text-slate-900 shadow-xs"
                        : "text-slate-600"
                    }`}
                  >
                    Live Map
                  </button>
                  <button
                    type="button"
                    onClick={() => setTrackingView("LINEAR")}
                    className={`rounded-md px-2.5 py-1 font-medium ${
                      trackingView === "LINEAR"
                        ? "bg-white text-slate-900 shadow-xs"
                        : "text-slate-600"
                    }`}
                  >
                    Journey View
                  </button>
                </div>
                <span className="rounded-full border border-slate-200 bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
                  SSE: {sseStatus}
                </span>
                <span
                  className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold ${freshnessStyle(currentFreshness)}`}
                >
                  GPS: {currentFreshness}
                </span>
              </div>
            )}
          </div>

          {!activeTripForChild ? (
            <p className="text-sm text-slate-600">
              No active trip is currently running for the selected child.
            </p>
          ) : !tripCtx ? (
            <p className="text-sm text-slate-500">
              Loading active trip route and telemetry...
            </p>
          ) : (
            <div className="space-y-4">
              {isStaleOrOutage && (
                <div
                  role="status"
                  className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900"
                >
                  <strong>GPS Signal {currentFreshness}:</strong> Displaying the
                  last verified bus position without simulated extrapolation.
                </div>
              )}

              <div className="grid gap-3 sm:grid-cols-4">
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs">
                  <p className="text-slate-500">Assigned Bus &amp; Route</p>
                  <p className="mt-1 font-semibold text-slate-900">
                    {tripCtx.bus_code} · {tripCtx.route_code}
                  </p>
                </div>
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs">
                  <p className="text-slate-500">Current Speed</p>
                  <p className="mt-1 font-semibold text-slate-900">
                    {liveGps ? `${liveGps.speed_kmh.toFixed(1)} km/h` : "—"}
                  </p>
                </div>
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs">
                  <p className="text-slate-500">Scheduled Stop Arrival</p>
                  <p className="mt-1 font-semibold text-slate-900">
                    {assignedEta?.scheduled_arrival
                      ? new Date(
                          assignedEta.scheduled_arrival
                        ).toLocaleTimeString([], {
                          hour: "2-digit",
                          minute: "2-digit",
                        })
                      : assignedStop
                        ? new Date(
                            assignedStop.scheduled_arrival_at
                          ).toLocaleTimeString([], {
                            hour: "2-digit",
                            minute: "2-digit",
                          })
                        : "—"}
                  </p>
                </div>
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs">
                  <p className="text-slate-500">Expected Arrival</p>
                  <p className="mt-1 font-semibold text-slate-900">
                    {assignedEta?.arrived
                      ? "Bus arrived"
                      : assignedEta?.predicted_arrival
                        ? new Date(
                            assignedEta.predicted_arrival
                          ).toLocaleTimeString([], {
                            hour: "2-digit",
                            minute: "2-digit",
                          })
                        : "Unavailable"}
                  </p>
                </div>
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs">
                  <p className="text-slate-500">Remaining Distance &amp; Stops</p>
                  <p className="mt-1 font-semibold text-slate-900">
                    {liveJourney?.journey.remaining_distance_m !== null &&
                    liveJourney?.journey.remaining_distance_m !== undefined
                      ? `${(liveJourney.journey.remaining_distance_m / 1000).toFixed(2)} km · ${liveJourney.journey.stops_before_assigned_stop ?? 0} stops`
                      : "—"}
                  </p>
                </div>
              </div>

              {liveJourney && (
                <JourneyAssistantPanel
                  tripId={tripCtx.trip_id}
                  assistant={liveJourney.assistant}
                />
              )}

              {trackingView === "LINEAR" ? (
                liveJourney ? (
                  <SmartJourneyView data={liveJourney} />
                ) : journeyQuery.isError ? (
                  <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
                    Unable to load Smart Journey View right now.
                  </div>
                ) : (
                  <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm text-slate-500">
                    Loading Smart Journey View...
                  </div>
                )
              ) : (
                <LiveBusMap context={tripCtx} latestGps={liveGps} />
              )}

              <p className="text-xs text-slate-500">
                {liveGps
                  ? `Last verified GPS: (${liveGps.latitude.toFixed(5)}, ${liveGps.longitude.toFixed(5)}) · Seq #${liveGps.sequence_number} · Observed at ${new Date(liveGps.recorded_at).toLocaleTimeString()}`
                  : "Waiting for first verified GPS observation..."}
              </p>
            </div>
          )}
        </section>

        <section className="mb-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="mb-4 text-lg font-semibold">
            Assigned Bus Schedules &amp; Stops
          </h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 text-xs text-slate-500 uppercase">
                <tr>
                  <th className="py-2">Student</th>
                  <th className="py-2">Shift</th>
                  <th className="py-2">Bus</th>
                  <th className="py-2">Route</th>
                  <th className="py-2">Stop</th>
                  <th className="py-2">Planned Arrival</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {childAssignments.map((item) => (
                  <tr key={item.assignment_id}>
                    <td className="py-2 font-medium">{item.student_name}</td>
                    <td className="py-2 text-slate-600">{item.shift}</td>
                    <td className="py-2 text-slate-600">{item.bus_code}</td>
                    <td className="py-2 text-slate-600">{item.route_name}</td>
                    <td className="py-2 text-slate-600">{item.stop_name}</td>
                    <td className="py-2 text-slate-600">
                      {item.planned_arrival_time ?? "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="mb-2 text-lg font-semibold">
            Personal Data Deletion Request
          </h2>
          <p className="mb-4 text-sm text-slate-600">
            Submit a request to delete your personal account data. Shared
            historical trip telemetry is preserved in anonymised form.
          </p>
          {deletionNotice && (
            <p className="mb-3 rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-800">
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
            className="flex flex-col gap-3 sm:flex-row"
          >
            <input
              type="text"
              value={deletionReason}
              onChange={(e) => setDeletionReason(e.target.value)}
              minLength={10}
              required
              placeholder="Reason for deletion request (min 10 characters)..."
              className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-500 focus:outline-none"
            />
            <button
              type="submit"
              disabled={deletionMutation.isPending}
              className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
            >
              {deletionMutation.isPending ? "Submitting..." : "Submit Request"}
            </button>
          </form>

          {(deletionQuery.data ?? []).length > 0 && (
            <ul className="mt-4 space-y-2 text-sm">
              {(deletionQuery.data ?? []).map((req) => (
                <li
                  key={req.id}
                  className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2"
                >
                  <span className="font-medium">{req.status}</span> —{" "}
                  {req.reason}
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </main>
  );
}
