"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  BarChart3,
  BellRing,
  Bus,
  CheckCircle2,
  Clock,
  RotateCcw,
  Upload,
  XCircle,
} from "lucide-react";
import { AdminAppShell, type AdminSection } from "@/components/AdminAppShell";
import { HorizontalComparisonChart } from "@/components/AiEvaluationCharts";
import SmartJourneyView from "@/components/SmartJourneyView";
import { useToast } from "@/components/ToastProvider";
import {
  Button,
  Card,
  ConfirmationDialog,
  EmptyState,
  ErrorBanner,
  SearchInput,
  SkeletonBlock,
  StatusBadge,
} from "@/components/ui";
import {
  apiFetch,
  type AdminBusDetailResponse,
  type AdminEtaOverview,
  type AdminRouteDetail,
  type AdminScheduleDetail,
  type AdminSystemHealthResponse,
  type AdminTripHistoryItem,
  type DeletionRequestItem,
  type FleetOverviewResponse,
  type OfflineAnalyticsResponse,
  type RuntimeMonitoringResponse,
  type ScheduleCalibrationApplyResponse,
  type ScheduleCalibrationPreviewResponse,
  type StudentAssignmentItem,
  type UserProfile,
} from "@/lib/api-client";
import { DICT } from "@/lib/i18n";

const AdminFleetMap = dynamic(() => import("@/components/AdminFleetMap"), {
  ssr: false,
  loading: () => <SkeletonBlock className="h-[380px] w-full rounded-xl" />,
});

function fmtIstTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleTimeString("en-IN", {
    timeZone: "Asia/Kolkata",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export default function AdminPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { showToast } = useToast();
  const t = DICT.en;

  const [activeSection, setActiveSection] = useState<AdminSection>("fleet");
  const [selectedBusId, setSelectedBusId] = useState<string | null>(null);
  const [fleetSearch, setFleetSearch] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [routeFilter, setRouteFilter] = useState<string>("ALL");
  const [tripStatusFilter, setTripStatusFilter] = useState<string>("ALL");
  const [confirmAction, setConfirmAction] = useState<{
    title: string;
    description: string;
    onConfirm: () => void;
  } | null>(null);
  const [bannerMessage, setBannerMessage] = useState<string | null>(null);
  const [csvFile, setCsvFile] = useState<File | null>(null);
  const [editingStop, setEditingStop] = useState<{
    scheduleId: string;
    stopId: string;
    time: string;
  } | null>(null);
  const [calibBufferSec, setCalibBufferSec] = useState<number>(30);
  const [calibExpandedId, setCalibExpandedId] = useState<string | null>(null);

  const meQuery = useQuery({
    queryKey: ["auth", "me"],
    queryFn: () => apiFetch<UserProfile>("/api/v1/auth/me"),
    retry: false,
  });

  useEffect(() => {
    if (meQuery.isError) {
      router.replace("/login");
    } else if (meQuery.data && meQuery.data.role !== "ADMIN") {
      router.replace("/parent");
    }
  }, [meQuery.isError, meQuery.data, router]);

  const isAdmin = meQuery.data?.role === "ADMIN";

  const fleetQuery = useQuery({
    queryKey: ["admin", "fleet", "overview"],
    queryFn: () => apiFetch<FleetOverviewResponse>("/api/v1/admin/fleet/overview"),
    enabled: isAdmin,
    refetchInterval: 8000,
  });

  useEffect(() => {
    const buses = fleetQuery.data?.buses ?? [];
    if (buses.length > 0 && !selectedBusId) {
      const activeFirst = buses.find((b) => b.trip_id !== null) ?? buses[0];
      setSelectedBusId(activeFirst.bus_id);
    }
  }, [fleetQuery.data, selectedBusId]);

  const busDetailQuery = useQuery({
    queryKey: ["admin", "bus", "detail", selectedBusId],
    queryFn: () =>
      apiFetch<AdminBusDetailResponse>(
        `/api/v1/admin/buses/${selectedBusId}/detail`
      ),
    enabled: isAdmin && !!selectedBusId && activeSection === "fleet",
    refetchInterval: 8000,
  });

  const tripsQuery = useQuery({
    queryKey: ["admin", "trips", tripStatusFilter],
    queryFn: () =>
      apiFetch<AdminTripHistoryItem[]>(
        tripStatusFilter === "ALL"
          ? "/api/v1/admin/trips?limit=100"
          : `/api/v1/admin/trips?status_filter=${tripStatusFilter}&limit=100`
      ),
    enabled: isAdmin && activeSection === "trips",
  });

  const systemHealthQuery = useQuery({
    queryKey: ["admin", "system-health"],
    queryFn: () => apiFetch<AdminSystemHealthResponse>("/api/v1/admin/system-health"),
    enabled: isAdmin && activeSection === "ai",
  });

  const routesDetailQuery = useQuery({
    queryKey: ["admin", "routes", "detail"],
    queryFn: () => apiFetch<AdminRouteDetail[]>("/api/v1/admin/routes/detail"),
    enabled: isAdmin && (activeSection === "routes" || activeSection === "fleet"),
  });

  const schedulesDetailQuery = useQuery({
    queryKey: ["admin", "schedules", "detail"],
    queryFn: () =>
      apiFetch<AdminScheduleDetail[]>("/api/v1/admin/schedules/detail"),
    enabled: isAdmin && activeSection === "routes",
  });

  const calibrationPreviewQuery = useQuery({
    queryKey: ["admin", "schedules", "calibration-preview", calibBufferSec],
    queryFn: () =>
      apiFetch<ScheduleCalibrationPreviewResponse>(
        `/api/v1/admin/schedules/calibration-preview?buffer_seconds_per_segment=${calibBufferSec}`
      ),
    enabled: isAdmin && activeSection === "routes",
  });

  const assignmentsQuery = useQuery({
    queryKey: ["admin", "assignments"],
    queryFn: () =>
      apiFetch<StudentAssignmentItem[]>("/api/v1/admin/assignments?limit=100"),
    enabled: isAdmin && activeSection === "people",
  });

  const deletionQuery = useQuery({
    queryKey: ["admin", "deletion-requests"],
    queryFn: () =>
      apiFetch<DeletionRequestItem[]>("/api/v1/admin/deletion-requests"),
    enabled: isAdmin && activeSection === "people",
  });

  const offlineAiQuery = useQuery({
    queryKey: ["admin", "ai", "offline"],
    queryFn: () =>
      apiFetch<OfflineAnalyticsResponse>("/api/v1/admin/ai/offline-analytics"),
    enabled: isAdmin && activeSection === "ai",
  });

  const runtimeAiQuery = useQuery({
    queryKey: ["admin", "ai", "runtime"],
    queryFn: () =>
      apiFetch<RuntimeMonitoringResponse>(
        "/api/v1/admin/ai/runtime-monitoring"
      ),
    enabled: isAdmin && activeSection === "ai",
    refetchInterval: 15000,
  });

  const etaOverviewQuery = useQuery({
    queryKey: ["admin", "eta-overview"],
    queryFn: () => apiFetch<AdminEtaOverview>("/api/v1/admin/eta/overview"),
    enabled: isAdmin && activeSection === "events",
    refetchInterval: 10000,
  });

  const logoutMutation = useMutation({
    mutationFn: () =>
      apiFetch<{ message: string }>("/api/v1/auth/logout", { method: "POST" }),
    onSuccess: () => {
      queryClient.clear();
      router.replace("/login");
    },
  });

  const tripActionMutation = useMutation({
    mutationFn: ({
      tripId,
      action,
    }: {
      tripId: string;
      action: "complete" | "cancel";
    }) =>
      apiFetch(`/api/v1/admin/simulator/trips/${tripId}/${action}`, {
        method: "POST",
      }),
    onSuccess: () => {
      setBannerMessage("Trip status updated.");
      queryClient.invalidateQueries({ queryKey: ["admin", "trips"] });
      queryClient.invalidateQueries({ queryKey: ["admin", "fleet"] });
    },
  });

  const retryOutboxMutation = useMutation({
    mutationFn: (outboxId: string) =>
      apiFetch<{ message: string }>(`/api/v1/admin/outbox/${outboxId}/retry`, {
        method: "POST",
      }),
    onSuccess: (res) => {
      setBannerMessage(res.message);
      queryClient.invalidateQueries({ queryKey: ["admin", "eta-overview"] });
    },
  });

  const updateScheduleStopMutation = useMutation({
    mutationFn: ({
      scheduleId,
      stopId,
      planned_arrival_time,
    }: {
      scheduleId: string;
      stopId: string;
      planned_arrival_time: string;
    }) =>
      apiFetch(`/api/v1/admin/schedules/${scheduleId}/stops/${stopId}`, {
        method: "PATCH",
        body: JSON.stringify({ planned_arrival_time }),
      }),
    onSuccess: () => {
      setEditingStop(null);
      setBannerMessage("Scheduled stop arrival updated.");
      queryClient.invalidateQueries({
        queryKey: ["admin", "schedules", "detail"],
      });
      queryClient.invalidateQueries({
        queryKey: ["admin", "schedules", "calibration-preview"],
      });
    },
  });

  const applyCalibrationMutation = useMutation({
    mutationFn: () =>
      apiFetch<ScheduleCalibrationApplyResponse>(
        "/api/v1/admin/schedules/calibration-apply",
        {
          method: "POST",
          body: JSON.stringify({
            buffer_seconds_per_segment: calibBufferSec,
            min_segment_seconds: 120,
            confirm_apply: true,
          }),
        }
      ),
    onSuccess: (res) => {
      setBannerMessage(res.message);
      queryClient.invalidateQueries({
        queryKey: ["admin", "schedules", "detail"],
      });
      queryClient.invalidateQueries({
        queryKey: ["admin", "schedules", "calibration-preview"],
      });
    },
  });

  const csvUploadMutation = useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return apiFetch<{ message?: string; imported_routes?: number }>(
        "/api/v1/admin/routes/import-csv",
        { method: "POST", body: form }
      );
    },
    onSuccess: () => {
      setCsvFile(null);
      setBannerMessage("Route CSV imported successfully.");
      queryClient.invalidateQueries({
        queryKey: ["admin", "routes", "detail"],
      });
    },
  });

  const deletionReviewMutation = useMutation({
    mutationFn: ({
      id,
      status,
    }: {
      id: string;
      status: "APPROVED" | "REJECTED";
    }) =>
      apiFetch(`/api/v1/admin/deletion-requests/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      }),
    onSuccess: () => {
      setBannerMessage("Deletion request updated.");
      queryClient.invalidateQueries({
        queryKey: ["admin", "deletion-requests"],
      });
    },
  });

  const filteredBuses = useMemo(() => {
    const all = fleetQuery.data?.buses ?? [];
    const q = fleetSearch.trim().toLowerCase();
    return all.filter((b) => {
      if (statusFilter === "ACTIVE" && !b.trip_id) return false;
      if (statusFilter === "INACTIVE" && b.trip_id) return false;
      if (statusFilter === "DELAYED" && !b.is_delayed) return false;
      if (routeFilter !== "ALL" && b.route_code !== routeFilter) return false;
      if (
        q &&
        !b.bus_code.toLowerCase().includes(q) &&
        !(b.route_code ?? "").toLowerCase().includes(q) &&
        !(b.route_name ?? "").toLowerCase().includes(q)
      ) {
        return false;
      }
      return true;
    });
  }, [fleetQuery.data, statusFilter, routeFilter, fleetSearch]);

  if (meQuery.isLoading || !meQuery.data || !isAdmin) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-[#F8FAFC] text-[#475569] dark:bg-[#0B1220] dark:text-[#CBD5E1]">
        <p className="text-sm font-medium">Verifying administrator session...</p>
      </main>
    );
  }

  const kpis = fleetQuery.data?.kpis;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const v2Eval = offlineAiQuery.data?.v2_evaluation as Record<string, any> | undefined;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const v1Eval = offlineAiQuery.data?.v1_evaluation as Record<string, any> | undefined;
  const v2OverallLgbm = v2Eval?.overall?.lgbm as Record<string, number> | undefined;
  const v2OverallBaseline = v2Eval?.overall?.baseline as Record<string, number> | undefined;
  const v2GainPct = v2Eval?.overall?.mae_improvement_pct as number | undefined;
  const v1OverallLgbm = v1Eval?.overall?.lgbm as Record<string, number> | undefined;

  return (
    <AdminAppShell
      activeSection={activeSection}
      onSelectSection={setActiveSection}
      adminEmail={meQuery.data.email}
      onLogout={() => logoutMutation.mutate()}
    >
      {bannerMessage && (
        <div className="mb-4 flex items-center justify-between rounded-lg border border-blue-200 bg-blue-50 px-4 py-2.5 text-sm text-[#163D91] dark:border-blue-800/70 dark:bg-blue-950/40 dark:text-[#60A5FA]">
          <span>{bannerMessage}</span>
          <button
            type="button"
            onClick={() => setBannerMessage(null)}
            className="text-xs font-semibold underline"
          >
            Dismiss
          </button>
        </div>
      )}

      <ConfirmationDialog
        open={Boolean(confirmAction)}
        title={confirmAction?.title ?? ""}
        description={confirmAction?.description ?? ""}
        confirmLabel="Confirm Action"
        onCancel={() => setConfirmAction(null)}
        onConfirm={() => {
          if (confirmAction) {
            confirmAction.onConfirm();
            showToast("Action submitted.", "info");
          }
          setConfirmAction(null);
        }}
      />

      {/* SECTION 1: FLEET OVERVIEW & LIVE MAP */}
      {activeSection === "fleet" && (
        <div className="space-y-6">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
            <Card className="p-4">
              <p className="text-xs font-medium text-slate-500 dark:text-[#94A3B8]">Total Buses</p>
              <p className="mt-1 text-2xl font-bold text-slate-900 dark:text-[#F1F5F9]">
                {kpis?.total_buses ?? "—"}
              </p>
              <p className="text-[11px] text-slate-500 dark:text-[#94A3B8]">
                {kpis?.active_trips ?? 0} active · {kpis?.inactive_buses ?? 0}{" "}
                inactive
              </p>
            </Card>
            <Card className="p-4">
              <p className="text-xs font-medium text-slate-500 dark:text-[#94A3B8]">Delayed Buses</p>
              <p className="mt-1 text-2xl font-bold text-red-600 dark:text-red-400">
                {kpis?.delayed_buses ?? "—"}
              </p>
              <p className="text-[11px] text-slate-500 dark:text-[#94A3B8]">
                &gt; 5 min threshold (deduped)
              </p>
            </Card>
            <Card className="p-4">
              <p className="text-xs font-medium text-slate-500 dark:text-[#94A3B8]">Live GPS</p>
              <p className="mt-1 text-2xl font-bold text-emerald-600 dark:text-emerald-400">
                {kpis?.live_gps_buses ?? "—"}
              </p>
              <p className="text-[11px] text-slate-500 dark:text-[#94A3B8]">
                {kpis?.stale_gps_buses ?? 0} stale ·{" "}
                {kpis?.unavailable_gps_buses ?? 0} unavail
              </p>
            </Card>
            <Card className="p-4">
              <p className="text-xs font-medium text-slate-500 dark:text-[#94A3B8]">
                Completed Trips
              </p>
              <p className="mt-1 text-2xl font-bold text-[#163D91] dark:text-[#60A5FA]">
                {kpis?.completed_trips ?? "—"}
              </p>
              <p className="text-[11px] text-slate-500 dark:text-[#94A3B8]">
                Verified destination arrivals
              </p>
            </Card>
            <Card className="p-4">
              <p className="text-xs font-medium text-slate-500 dark:text-[#94A3B8]">
                Simulator Control
              </p>
              <Link
                href="/admin/simulator"
                className="mt-2 inline-flex items-center gap-1 rounded-lg bg-[#2563EB] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#163D91]"
              >
                Open Simulator
              </Link>
            </Card>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <div className="w-full sm:w-56">
              <SearchInput
                value={fleetSearch}
                onChange={setFleetSearch}
                placeholder="Search bus or route..."
                ariaLabel="Search fleet by bus or route"
              />
            </div>
            <select
              aria-label="Filter buses by status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-[#0F172A] dark:border-[#29384D] dark:bg-[#18263B] dark:text-[#F1F5F9]"
            >
              <option value="ALL">All Statuses</option>
              <option value="ACTIVE">Active Trips</option>
              <option value="INACTIVE">Inactive</option>
              <option value="DELAYED">Delayed Only</option>
            </select>
            <select
              aria-label="Filter buses by route"
              value={routeFilter}
              onChange={(e) => setRouteFilter(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-[#0F172A] dark:border-[#29384D] dark:bg-[#18263B] dark:text-[#F1F5F9]"
            >
              <option value="ALL">All Routes</option>
              {(routesDetailQuery.data ?? []).map((r) => (
                <option key={r.id} value={r.route_code}>
                  {r.route_code} — {r.name}
                </option>
              ))}
            </select>
          </div>

          <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
            <div className="space-y-4 xl:col-span-7">
              <AdminFleetMap
                buses={filteredBuses}
                selectedBusId={selectedBusId}
                onSelectBus={setSelectedBusId}
              />

              <Card className="overflow-hidden">
                <div className="border-b border-slate-200 px-4 py-3 dark:border-[#29384D]">
                  <h2 className="text-sm font-semibold text-slate-900 dark:text-[#F1F5F9]">
                    Fleet Status Table
                  </h2>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-slate-50 text-slate-500 dark:bg-[#18263B] dark:text-[#94A3B8]">
                      <tr>
                        <th className="px-4 py-2.5">Bus</th>
                        <th className="px-4 py-2.5">Route / Dir</th>
                        <th className="px-4 py-2.5">GPS</th>
                        <th className="px-4 py-2.5">Speed</th>
                        <th className="px-4 py-2.5">Delay</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-[#29384D]">
                      {filteredBuses.map((b) => (
                        <tr
                          key={b.bus_id}
                          onClick={() => setSelectedBusId(b.bus_id)}
                          className={`cursor-pointer transition-colors hover:bg-blue-50/60 dark:hover:bg-[#18263B]/80 ${
                            selectedBusId === b.bus_id ? "bg-blue-50 dark:bg-[#18263B]" : ""
                          }`}
                        >
                          <td className="px-4 py-2.5 font-semibold text-slate-900 dark:text-[#F1F5F9]">
                            {b.bus_code}
                            <span className="block text-[10px] font-normal text-slate-500 dark:text-[#94A3B8]">
                              {b.trip_status ?? "INACTIVE"}
                            </span>
                          </td>
                          <td className="px-4 py-2.5 text-slate-700 dark:text-[#CBD5E1]">
                            {b.route_code ?? "—"}
                            {b.direction ? ` (${b.direction})` : ""}
                          </td>
                          <td className="px-4 py-2.5">
                            <StatusBadge
                              tone={
                                b.gps_freshness === "LIVE"
                                  ? "success"
                                  : b.gps_freshness === "STALE" ||
                                    b.gps_freshness === "DELAYED"
                                  ? "warning"
                                  : "neutral"
                              }
                            >
                              {b.gps_freshness}
                            </StatusBadge>
                          </td>
                          <td className="px-4 py-2.5 tabular-nums">
                            {b.speed_kmh !== null
                              ? `${b.speed_kmh.toFixed(1)} km/h`
                              : "—"}
                          </td>
                          <td className="px-4 py-2.5">
                            {b.is_delayed && b.delay_minutes !== null ? (
                              <StatusBadge tone="error">
                                +{b.delay_minutes.toFixed(1)}m
                              </StatusBadge>
                            ) : (
                              <span className="text-slate-500 dark:text-[#94A3B8]">On time</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Card>
            </div>

            {/* Bus Detail Panel */}
            <div className="xl:col-span-5">
              <Card className="p-4">
                <h2 className="text-sm font-semibold text-slate-900 dark:text-[#F1F5F9]">
                  Bus Detail View
                </h2>
                {busDetailQuery.isLoading ? (
                  <SkeletonBlock className="mt-3 h-64 w-full" />
                ) : busDetailQuery.data ? (
                  <div className="mt-3 space-y-4">
                    <div className="flex items-center justify-between rounded-lg bg-slate-50 p-3 text-xs dark:bg-[#18263B]">
                      <div>
                        <p className="text-sm font-bold text-[#163D91] dark:text-[#60A5FA]">
                          {busDetailQuery.data.bus_state.bus_code} (
                          {busDetailQuery.data.bus_state.registration_no})
                        </p>
                        <p className="text-slate-600 dark:text-[#CBD5E1]">
                          {busDetailQuery.data.bus_state.route_name ??
                            "No active trip"}
                        </p>
                      </div>
                      <StatusBadge
                        tone={
                          busDetailQuery.data.bus_state.trip_id
                            ? "primary"
                            : "neutral"
                        }
                      >
                        {busDetailQuery.data.bus_state.trip_status ?? "INACTIVE"}
                      </StatusBadge>
                    </div>

                    {busDetailQuery.data.journey ? (
                      <SmartJourneyView
                        data={busDetailQuery.data.journey}
                        t={t}
                        locale="en"
                      />
                    ) : (
                      <EmptyState
                        icon={<Bus className="h-5 w-5" />}
                        title="No Active Trip"
                        description="Start a trip from the GPS Simulator & Scenarios page to inspect live Smart Journey progress."
                      />
                    )}
                  </div>
                ) : (
                  <p className="mt-3 text-xs text-slate-500 dark:text-[#94A3B8]">
                    Select a bus from the map or table.
                  </p>
                )}
              </Card>
            </div>
          </div>
        </div>
      )}

      {/* SECTION 2: TRIPS & OPERATIONS */}
      {activeSection === "trips" && (
        <Card className="overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-3 dark:border-[#29384D]">
            <div>
              <h2 className="text-sm font-semibold text-slate-900 dark:text-[#F1F5F9]">
                Trip Lifecycle &amp; History
              </h2>
              <p className="text-xs text-slate-500 dark:text-[#94A3B8]">
                Morning and evening trips across DEMONSTRATION and REAL_TIME modes.
              </p>
            </div>
            <select
              aria-label="Filter trips by status"
              value={tripStatusFilter}
              onChange={(e) => setTripStatusFilter(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-[#0F172A] dark:border-[#29384D] dark:bg-[#18263B] dark:text-[#F1F5F9]"
            >
              <option value="ALL">All Trips</option>
              <option value="ACTIVE">Active</option>
              <option value="SCHEDULED">Scheduled</option>
              <option value="COMPLETED">Completed</option>
              <option value="CANCELLED">Cancelled</option>
            </select>
          </div>
          <div className="overflow-x-auto">
            {tripsQuery.isLoading ? (
              <div className="p-4">
                <SkeletonBlock className="h-48 w-full" />
              </div>
            ) : tripsQuery.isError ? (
              <div className="p-4">
                <ErrorBanner
                  message="Unable to load trip history."
                  retryLabel="Retry"
                  onRetry={() => void tripsQuery.refetch()}
                />
              </div>
            ) : (tripsQuery.data ?? []).length === 0 ? (
              <div className="p-4">
                <EmptyState
                  icon={<Clock className="h-5 w-5" aria-hidden="true" />}
                  title="No trips found"
                  description="No trips match the selected status filter yet."
                />
              </div>
            ) : (
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-slate-500 dark:bg-[#18263B] dark:text-[#94A3B8]">
                <tr>
                  <th className="px-4 py-2.5">Bus / Schedule</th>
                  <th className="px-4 py-2.5">Route</th>
                  <th className="px-4 py-2.5">Mode</th>
                  <th className="px-4 py-2.5">Status</th>
                  <th className="px-4 py-2.5">Started (IST)</th>
                  <th className="px-4 py-2.5">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-[#29384D]">
                {(tripsQuery.data ?? []).map((trip) => (
                  <tr key={trip.id}>
                    <td className="px-4 py-2.5 font-semibold text-slate-900 dark:text-[#F1F5F9]">
                      {trip.bus_code} · {trip.schedule_code}
                      <span className="block text-[10px] font-normal text-slate-500 dark:text-[#94A3B8]">
                        {trip.shift} · {trip.operating_date}
                      </span>
                    </td>
                    <td className="px-4 py-2.5 text-slate-700 dark:text-[#CBD5E1]">
                      {trip.route_code} — {trip.route_name}
                    </td>
                    <td className="px-4 py-2.5">
                      <StatusBadge tone="primary">
                        {trip.simulation_mode}
                      </StatusBadge>
                    </td>
                    <td className="px-4 py-2.5">
                      <StatusBadge
                        tone={
                          trip.status === "ACTIVE"
                            ? "success"
                            : trip.status === "CANCELLED"
                            ? "error"
                            : "neutral"
                        }
                      >
                        {trip.status}
                      </StatusBadge>
                    </td>
                    <td className="px-4 py-2.5 tabular-nums">
                      {fmtIstTime(trip.actual_departure_at)}
                    </td>
                    <td className="px-4 py-2.5">
                      {trip.status === "ACTIVE" && (
                        <div className="flex gap-2">
                          <button
                            type="button"
                            onClick={() =>
                              setConfirmAction({
                                title: `Cancel trip for ${trip.bus_code}?`,
                                description:
                                  "Cancelling an active trip stops live tracking and marks the trip CANCELLED.",
                                onConfirm: () =>
                                  tripActionMutation.mutate({
                                    tripId: trip.id,
                                    action: "cancel",
                                  }),
                              })
                            }
                            className="inline-flex items-center gap-1 rounded border border-red-200 bg-red-50 px-2 py-1 text-[11px] font-semibold text-red-700 hover:bg-red-100 dark:border-red-800/70 dark:bg-red-950/40 dark:text-red-300 dark:hover:bg-red-950/70"
                          >
                            <XCircle className="h-3 w-3" />
                            Cancel
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            )}
          </div>
        </Card>
      )}

      {/* SECTION 3: ROUTES & SCHEDULES */}
      {activeSection === "routes" && (
        <div className="space-y-6">
          <Card className="p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold text-slate-900 dark:text-[#F1F5F9]">
                  Synthetic Route Network (Coimbatore Demonstration)
                </h2>
                <p className="text-xs text-slate-500 dark:text-[#94A3B8]">
                  Morning trips depart Central Bus Depot (Synthetic) and arrive at Greenfield Synthetic Public School. Evening trips depart School.
                </p>
              </div>
              <div className="flex items-center gap-2">
                <input
                  type="file"
                  accept=".csv"
                  onChange={(e) => setCsvFile(e.target.files?.[0] ?? null)}
                  className="text-xs text-[#475569] dark:text-[#CBD5E1]"
                />
                <Button
                  size="sm"
                  disabled={!csvFile || csvUploadMutation.isPending}
                  onClick={() => csvFile && csvUploadMutation.mutate(csvFile)}
                >
                  <Upload className="mr-1 h-3.5 w-3.5" />
                  Import CSV
                </Button>
              </div>
            </div>

            <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
              {(routesDetailQuery.data ?? []).map((r) => (
                <div
                  key={r.id}
                  className="rounded-lg border border-slate-200 bg-slate-50/70 p-3 text-xs dark:border-[#29384D] dark:bg-[#18263B]"
                >
                  <div className="flex items-center justify-between">
                    <p className="font-bold text-[#163D91] dark:text-[#60A5FA]">
                      {r.route_code} — {r.name}
                    </p>
                    <span className="rounded bg-white px-2 py-0.5 font-semibold text-slate-700 dark:bg-[#111C2E] dark:text-[#CBD5E1]">
                      {r.total_distance_km} km
                    </span>
                  </div>
                  <p className="mt-1 text-slate-600 dark:text-[#CBD5E1]">
                    Buses: {r.assigned_bus_codes.join(", ") || "—"} · Depot →
                    Stop 1: {r.depot_to_stop1_km} km
                  </p>
                  <p className="mt-1 text-slate-600 dark:text-[#CBD5E1]">
                    Stops ({r.stops.length}):{" "}
                    {r.stops.map((s) => s.name).join(" → ")}
                  </p>
                  <p className="mt-1 text-slate-500 dark:text-[#94A3B8]">
                    Landmarks ({r.landmarks.length}):{" "}
                    {r.landmarks.map((l) => l.name).join(", ") || "None"}
                  </p>
                </div>
              ))}
            </div>
          </Card>

          <Card className="p-4">
            <h2 className="text-sm font-semibold text-slate-900 dark:text-[#F1F5F9]">
              Schedules &amp; Feasibility Diagnostics
            </h2>
            <p className="mt-0.5 text-xs text-slate-500 dark:text-[#94A3B8]">
              Feasibility warnings flag routes where Depot-to-Stop-1 travel at 35 km/h exceeds the 10-minute scheduled window (schedules preserved without silent mutation).
            </p>
            <div className="mt-4 space-y-3">
              {(schedulesDetailQuery.data ?? []).map((s) => (
                <div
                  key={s.id}
                  className="rounded-lg border border-slate-200 p-3 text-xs dark:border-[#29384D]"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <span className="font-bold text-slate-900 dark:text-[#F1F5F9]">
                        {s.schedule_code}
                      </span>{" "}
                      · {s.bus_code} · {s.route_code} ({s.shift}) · Departs{" "}
                      {s.departure_time}
                    </div>
                    {s.feasibility && !s.feasibility.feasible && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-0.5 font-semibold text-amber-800 dark:bg-amber-950/60 dark:text-amber-300">
                        <AlertTriangle className="h-3.5 w-3.5" />
                        {s.feasibility.warning_message}
                      </span>
                    )}
                  </div>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {s.stops.map((st) => (
                      <div
                        key={st.stop_id}
                        className="flex items-center gap-1.5 rounded border border-slate-200 bg-slate-50 px-2 py-1 dark:border-[#29384D] dark:bg-[#18263B]"
                      >
                        <span className="font-medium">{st.stop_name}:</span>
                        <span className="tabular-nums">
                          {st.planned_arrival_time}
                        </span>
                        <button
                          type="button"
                          onClick={() =>
                            setEditingStop({
                              scheduleId: s.id,
                              stopId: st.stop_id,
                              time: st.planned_arrival_time,
                            })
                          }
                          className="text-[10px] font-semibold text-[#2563EB] dark:text-[#60A5FA] underline"
                        >
                          Edit
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>

            {editingStop && (
              <div className="mt-4 flex items-center gap-2 rounded-lg border border-blue-200 bg-blue-50 p-3 text-xs dark:border-blue-800/70 dark:bg-blue-950/40">
                <span>New planned arrival (HH:MM:SS):</span>
                <input
                  type="text"
                  value={editingStop.time}
                  onChange={(e) =>
                    setEditingStop({ ...editingStop, time: e.target.value })
                  }
                  className="rounded border border-slate-300 bg-white px-2 py-1 text-[#0F172A] dark:border-[#29384D] dark:bg-[#18263B] dark:text-[#F1F5F9]"
                />
                <Button
                  size="sm"
                  onClick={() =>
                    updateScheduleStopMutation.mutate({
                      scheduleId: editingStop.scheduleId,
                      stopId: editingStop.stopId,
                      planned_arrival_time: editingStop.time,
                    })
                  }
                >
                  Save
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => setEditingStop(null)}
                >
                  Cancel
                </Button>
              </div>
            )}
          </Card>

          {/* SCHEDULE CALIBRATION PREVIEW & APPROVAL */}
          <Card className="p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold text-slate-900 dark:text-[#F1F5F9]">
                  Route-Specific Schedule Calibration (Preview Mode)
                </h2>
                <p className="text-xs text-slate-500 dark:text-[#94A3B8]">
                  Uses V2 training segment speeds, stop dwell, and buffer. Morning schedules calculate backwards from target school arrival; evening schedules calculate forward from school departure.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <label className="flex items-center gap-1.5 text-slate-600 dark:text-[#CBD5E1]">
                  Buffer/seg (s):
                  <input
                    type="number"
                    min={0}
                    max={300}
                    step={15}
                    value={calibBufferSec}
                    onChange={(e) =>
                      setCalibBufferSec(Math.max(0, Number(e.target.value) || 0))
                    }
                    className="w-16 rounded border border-slate-300 bg-white px-2 py-1 text-[#0F172A] dark:border-[#29384D] dark:bg-[#18263B] dark:text-[#F1F5F9]"
                  />
                </label>
                <Button
                  size="sm"
                  disabled={applyCalibrationMutation.isPending}
                  onClick={() =>
                    setConfirmAction({
                      title: "Apply Calibrated Schedules?",
                      description:
                        "This updates Schedule and ScheduleStop rows for future trips only and records an audit snapshot. Active trips, completed trips, TripStop snapshots, and existing notifications remain untouched.",
                      onConfirm: () => applyCalibrationMutation.mutate(),
                    })
                  }
                >
                  Review &amp; Apply Calibration
                </Button>
              </div>
            </div>

            <div className="mt-4 overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-slate-500 dark:bg-[#18263B] dark:text-[#94A3B8]">
                  <tr>
                    <th className="px-3 py-2">Schedule</th>
                    <th className="px-3 py-2">Current Dep → End</th>
                    <th className="px-3 py-2">Recommended Dep → End</th>
                    <th className="px-3 py-2">Dep Diff</th>
                    <th className="px-3 py-2">Duration</th>
                    <th className="px-3 py-2">Feasibility</th>
                    <th className="px-3 py-2">Segments</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-[#29384D]">
                  {(calibrationPreviewQuery.data?.schedules ?? []).map((item) => (
                    <tr key={item.schedule_id}>
                      <td className="px-3 py-2 font-semibold text-slate-900 dark:text-[#F1F5F9]">
                        {item.schedule_code} ({item.route_code})
                        <span className="block text-[10px] font-normal text-slate-500 dark:text-[#94A3B8]">
                          {item.shift} · {item.total_distance_km} km
                        </span>
                      </td>
                      <td className="px-3 py-2 tabular-nums">
                        {item.current_departure_time} → {item.current_end_time}
                      </td>
                      <td className="px-3 py-2 font-semibold text-[#163D91] dark:text-[#60A5FA] tabular-nums">
                        {item.recommended_departure_time} →{" "}
                        {item.recommended_end_time}
                      </td>
                      <td className="px-3 py-2 tabular-nums">
                        {item.departure_diff_minutes > 0 ? "+" : ""}
                        {item.departure_diff_minutes}m
                      </td>
                      <td className="px-3 py-2 tabular-nums">
                        {item.current_duration_minutes}m →{" "}
                        {item.recommended_duration_minutes}m
                      </td>
                      <td className="px-3 py-2">
                        {item.current_feasible ? (
                          <StatusBadge tone="success">Feasible</StatusBadge>
                        ) : (
                          <StatusBadge tone="warning">
                            {item.feasibility_warnings.length} warning(s)
                          </StatusBadge>
                        )}
                      </td>
                      <td className="px-3 py-2">
                        <button
                          type="button"
                          onClick={() =>
                            setCalibExpandedId(
                              calibExpandedId === item.schedule_id
                                ? null
                                : item.schedule_id
                            )
                          }
                          className="font-semibold text-[#2563EB] underline"
                        >
                          {calibExpandedId === item.schedule_id
                            ? "Hide"
                            : "Inspect"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {calibExpandedId && (
              <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs dark:border-[#29384D] dark:bg-[#18263B]">
                {(() => {
                  const sel = calibrationPreviewQuery.data?.schedules.find(
                    (s) => s.schedule_id === calibExpandedId
                  );
                  if (!sel) return null;
                  return (
                    <div className="space-y-2">
                      <p className="font-semibold text-slate-900 dark:text-[#F1F5F9]">
                        Segment Breakdown — {sel.schedule_code} ({sel.route_code})
                      </p>
                      {sel.feasibility_warnings.map((w, i) => (
                        <p key={i} className="text-amber-800 dark:text-amber-300">
                          • {w}
                        </p>
                      ))}
                      <div className="overflow-x-auto">
                        <table className="w-full text-left text-[11px]">
                          <thead className="text-slate-500 dark:text-[#94A3B8]">
                            <tr>
                              <th className="py-1 pr-2">Stop</th>
                              <th className="py-1 pr-2">Dist</th>
                              <th className="py-1 pr-2">Hist Speed</th>
                              <th className="py-1 pr-2">Cur Req</th>
                              <th className="py-1 pr-2">Cur → Rec Arr</th>
                              <th className="py-1 pr-2">Travel / Dwell / Buf</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-slate-200 dark:divide-[#29384D]">
                            {sel.segments.map((seg) => (
                              <tr key={seg.stop_id}>
                                <td className="py-1 pr-2 font-medium">
                                  {seg.stop_name}
                                </td>
                                <td className="py-1 pr-2 tabular-nums">
                                  {seg.segment_distance_km} km
                                </td>
                                <td className="py-1 pr-2 tabular-nums">
                                  {seg.historical_speed_kmh} km/h
                                </td>
                                <td className="py-1 pr-2 tabular-nums">
                                  {seg.current_required_speed_kmh} km/h
                                </td>
                                <td className="py-1 pr-2 tabular-nums">
                                  {seg.current_arrival_time} →{" "}
                                  <strong>{seg.recommended_arrival_time}</strong>{" "}
                                  ({seg.arrival_diff_minutes > 0 ? "+" : ""}
                                  {seg.arrival_diff_minutes}m)
                                </td>
                                <td className="py-1 pr-2 tabular-nums">
                                  {seg.recommended_travel_seconds}s /{" "}
                                  {seg.dwell_seconds}s / {seg.buffer_seconds}s
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  );
                })()}
              </div>
            )}
          </Card>
        </div>
      )}

      {/* SECTION 4: STUDENTS & PRIVACY */}
      {activeSection === "people" && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <Card className="overflow-hidden">
            <div className="border-b border-slate-200 px-4 py-3 dark:border-[#29384D]">
              <h2 className="text-sm font-semibold text-slate-900 dark:text-[#F1F5F9]">
                Synthetic Student Assignments
              </h2>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 text-slate-500 dark:bg-[#18263B] dark:text-[#94A3B8]">
                  <tr>
                    <th className="px-4 py-2">Student</th>
                    <th className="px-4 py-2">Schedule</th>
                    <th className="px-4 py-2">Bus</th>
                    <th className="px-4 py-2">Stop</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-[#29384D]">
                  {(assignmentsQuery.data ?? []).map((a) => (
                    <tr key={a.id}>
                      <td className="px-4 py-2 font-medium text-slate-900 dark:text-[#F1F5F9]">
                        {a.student.display_name} ({a.student.student_code})
                      </td>
                      <td className="px-4 py-2">{a.schedule_code}</td>
                      <td className="px-4 py-2">{a.bus_code}</td>
                      <td className="px-4 py-2">{a.stop_name}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          <Card className="p-4">
            <h2 className="text-sm font-semibold text-slate-900 dark:text-[#F1F5F9]">
              Personal Data Deletion Requests
            </h2>
            <div className="mt-3 space-y-2 text-xs">
              {(deletionQuery.data ?? []).length === 0 ? (
                <EmptyState
                  icon={<CheckCircle2 className="h-5 w-5" />}
                  title="No Deletion Requests"
                  description="All synthetic parent deletion requests appear here for administrator review."
                />
              ) : (
                (deletionQuery.data ?? []).map((d) => (
                  <div
                    key={d.id}
                    className="flex items-center justify-between rounded-lg border border-slate-200 p-3 dark:border-[#29384D]"
                  >
                    <div>
                      <p className="font-semibold text-slate-900 dark:text-[#F1F5F9]">
                        Status: {d.status}
                      </p>
                      <p className="text-slate-600 dark:text-[#CBD5E1]">{d.reason ?? "No reason"}</p>
                    </div>
                    {d.status === "PENDING" && (
                      <div className="flex gap-2">
                        <Button
                          size="sm"
                          onClick={() =>
                            deletionReviewMutation.mutate({
                              id: d.id,
                              status: "APPROVED",
                            })
                          }
                        >
                          Approve
                        </Button>
                        <Button
                          size="sm"
                          variant="danger"
                          onClick={() =>
                            deletionReviewMutation.mutate({
                              id: d.id,
                              status: "REJECTED",
                            })
                          }
                        >
                          Reject
                        </Button>
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>
          </Card>
        </div>
      )}

      {/* SECTION 5: AI & MODEL MONITOR */}
      {activeSection === "ai" && (
        <div className="space-y-6">
          <Card className="p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold text-slate-900 dark:text-[#F1F5F9]">
                  System Health Diagnostics (Admin Only)
                </h2>
                <p className="text-xs text-slate-500 dark:text-[#94A3B8]">
                  {systemHealthQuery.data?.checked_at
                    ? `Last checked: ${fmtIstTime(systemHealthQuery.data.checked_at)} IST`
                    : "Checking service availability..."}
                </p>
              </div>
              <Button
                size="sm"
                variant="secondary"
                disabled={systemHealthQuery.isFetching}
                onClick={() => void systemHealthQuery.refetch()}
              >
                <RotateCcw className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
                {systemHealthQuery.isFetching ? "Refreshing..." : "Refresh"}
              </Button>
            </div>

            <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs dark:border-[#29384D] dark:bg-[#18263B]">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-slate-900 dark:text-[#F1F5F9]">
                    Frontend Availability
                  </span>
                  <StatusBadge tone="success">Healthy</StatusBadge>
                </div>
                <p className="mt-1 text-slate-500 dark:text-[#94A3B8]">
                  RouteNexa App Router active
                </p>
              </div>

              {systemHealthQuery.isError ? (
                <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs sm:col-span-2 lg:col-span-3 dark:border-red-800/60 dark:bg-red-950/40">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-red-900 dark:text-red-300">
                      Backend API &amp; Dependencies
                    </span>
                    <StatusBadge tone="error">Unavailable</StatusBadge>
                  </div>
                  <p className="mt-1 text-red-700 dark:text-red-400">
                    Unable to retrieve verified backend system health status.
                  </p>
                </div>
              ) : (
                (systemHealthQuery.data?.services ?? []).map((svc) => (
                  <div
                    key={svc.key}
                    className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs dark:border-[#29384D] dark:bg-[#18263B]"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-slate-900 dark:text-[#F1F5F9]">
                        {svc.label}
                      </span>
                      <StatusBadge
                        tone={
                          svc.status === "Healthy"
                            ? "success"
                            : svc.status === "Degraded"
                              ? "warning"
                              : svc.status === "Unavailable"
                                ? "error"
                                : "neutral"
                        }
                      >
                        {svc.status}
                      </StatusBadge>
                    </div>
                    <p className="mt-1 text-slate-500 dark:text-[#94A3B8]">
                      {svc.detail}
                    </p>
                    {svc.metrics?.last_successful_gps_ingest_at && (
                      <p className="mt-1 text-[11px] text-slate-500 dark:text-[#94A3B8]">
                        Last GPS: {fmtIstTime(svc.metrics.last_successful_gps_ingest_at)} IST
                      </p>
                    )}
                  </div>
                ))
              )}
            </div>
          </Card>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Card className="p-4">
              <div className="flex items-center gap-2">
                <BarChart3 className="h-4 w-4 text-[#2563EB] dark:text-[#60A5FA]" />
                <h2 className="text-sm font-semibold text-slate-900 dark:text-[#F1F5F9]">
                  Offline Model Analytics (Synthetic Held-Out Test Set)
                </h2>
              </div>
              <p className="mt-1 text-xs text-slate-500 dark:text-[#94A3B8]">
                {offlineAiQuery.data?.source_note}
              </p>

              {offlineAiQuery.isLoading ? (
                <SkeletonBlock className="mt-4 h-24 w-full" />
              ) : offlineAiQuery.isError ? (
                <div className="mt-4">
                  <ErrorBanner
                    message="Unable to load offline model evaluation artifacts."
                    retryLabel="Retry"
                    onRetry={() => void offlineAiQuery.refetch()}
                  />
                </div>
              ) : v2OverallLgbm && v2OverallBaseline ? (
                <div className="mt-4 grid grid-cols-2 gap-3 text-xs">
                  <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-[#29384D] dark:bg-[#18263B]">
                    <p className="text-slate-500 dark:text-[#94A3B8]">Active V2 LightGBM MAE</p>
                    <p className="mt-1 text-xl font-bold text-[#163D91] dark:text-[#60A5FA]">
                      {Number(v2OverallLgbm.mae_min).toFixed(2)} min
                    </p>
                    <p className="text-[11px] text-slate-500 dark:text-[#94A3B8]">
                      Baseline: {Number(v2OverallBaseline.mae_min).toFixed(2)}{" "}
                      min (
                      {Number(v2GainPct ?? 0).toFixed(2)}% gain)
                    </p>
                  </div>
                  <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 dark:border-[#29384D] dark:bg-[#18263B]">
                    <p className="text-slate-500 dark:text-[#94A3B8]">Preserved V1 LightGBM MAE</p>
                    <p className="mt-1 text-xl font-bold text-slate-800 dark:text-[#F1F5F9]">
                      {v1OverallLgbm
                        ? `${Number(v1OverallLgbm.mae_min).toFixed(2)} min`
                        : "Unavailable"}
                    </p>
                    <p className="text-[11px] text-slate-500 dark:text-[#94A3B8]">
                      Archived pre-depot route configuration
                    </p>
                  </div>
                </div>
              ) : (
                <p className="mt-4 rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600 dark:border-[#29384D] dark:bg-[#18263B] dark:text-[#94A3B8]">
                  Offline evaluation summary is currently unavailable.
                </p>
              )}
            </Card>

            <Card className="p-4">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Clock className="h-4 w-4 text-[#2563EB] dark:text-[#60A5FA]" />
                  <h2 className="text-sm font-semibold text-slate-900 dark:text-[#F1F5F9]">
                    Runtime Prediction Monitoring
                  </h2>
                </div>
                <StatusBadge tone="primary">
                  {runtimeAiQuery.data?.active_model_version ?? "Loading..."}
                </StatusBadge>
              </div>

              {runtimeAiQuery.data && (
                <div className="mt-4 space-y-3 text-xs">
                  <div className="grid grid-cols-3 gap-2">
                    <div className="rounded-xl bg-slate-50 p-2.5 dark:bg-[#18263B]">
                      <p className="text-slate-500 dark:text-[#94A3B8]">Stored ETAs</p>
                      <p className="text-lg font-bold">
                        {runtimeAiQuery.data.total_eta_predictions}
                      </p>
                    </div>
                    <div className="rounded-xl bg-slate-50 p-2.5 dark:bg-[#18263B]">
                      <p className="text-slate-500 dark:text-[#94A3B8]">Completed Stops</p>
                      <p className="text-lg font-bold">
                        {runtimeAiQuery.data.completed_trip_stops}
                      </p>
                    </div>
                    <div className="rounded-xl bg-slate-50 p-2.5 dark:bg-[#18263B]">
                      <p className="text-slate-500 dark:text-[#94A3B8]">Evaluated Pairs</p>
                      <p className="text-lg font-bold">
                        {runtimeAiQuery.data.evaluated_pairs}
                      </p>
                    </div>
                  </div>

                  {runtimeAiQuery.data.sufficient_data ? (
                    <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 dark:border-emerald-800 dark:bg-emerald-950/50">
                      <p className="font-semibold text-emerald-900 dark:text-emerald-200">
                        Runtime MAE:{" "}
                        {runtimeAiQuery.data.runtime_mae_minutes} min · Bias:{" "}
                        {runtimeAiQuery.data.runtime_bias_minutes} min
                      </p>
                    </div>
                  ) : (
                    <div
                      role="status"
                      className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-slate-700 dark:border-[#29384D] dark:bg-[#18263B] dark:text-[#CBD5E1]"
                    >
                      <p className="font-medium">
                        Insufficient runtime sample size: collected{" "}
                        {runtimeAiQuery.data.evaluated_pairs} of{" "}
                        {runtimeAiQuery.data.minimum_sample_threshold} verified
                        stop-prediction pairs (&ge; 60s horizon) required to
                        compute runtime MAE without distortion.
                      </p>
                    </div>
                  )}
                </div>
              )}
            </Card>
          </div>

          {v2OverallLgbm && v2OverallBaseline && (
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
              <HorizontalComparisonChart
                title="V2 Error Metrics: Baseline vs LightGBM"
                subtitle="Synthetic held-out test split (minutes; lower is better)"
                items={[
                  {
                    label: "Mean Absolute Error (MAE)",
                    baseline: Number(v2OverallBaseline.mae_min),
                    model: Number(v2OverallLgbm.mae_min),
                  },
                  {
                    label: "Root Mean Squared Error (RMSE)",
                    baseline: Number(v2OverallBaseline.rmse_min),
                    model: Number(v2OverallLgbm.rmse_min),
                  },
                  {
                    label: "Median Absolute Error",
                    baseline: Number(v2OverallBaseline.median_ae_min),
                    model: Number(v2OverallLgbm.median_ae_min),
                  },
                  {
                    label: "P90 Absolute Error",
                    baseline: Number(v2OverallBaseline.p90_ae_min),
                    model: Number(v2OverallLgbm.p90_ae_min),
                  },
                ]}
              />
              <HorizontalComparisonChart
                title="V2 LightGBM Performance by Slice"
                subtitle="Near-stop accuracy and directional MAE (minutes)"
                items={[
                  ...(v2Eval?.by_distance?.short_le_3000m?.lgbm
                    ? [
                        {
                          label: "Near-Stop (<= 3 km)",
                          model: Number(v2Eval.by_distance.short_le_3000m.lgbm.mae_min),
                        },
                      ]
                    : []),
                  ...(v2Eval?.by_direction?.MORNING?.lgbm
                    ? [
                        {
                          label: "Morning Pickup",
                          model: Number(v2Eval.by_direction.MORNING.lgbm.mae_min),
                        },
                      ]
                    : []),
                  ...(v2Eval?.by_direction?.EVENING?.lgbm
                    ? [
                        {
                          label: "Evening Drop-off",
                          model: Number(v2Eval.by_direction.EVENING.lgbm.mae_min),
                        },
                      ]
                    : []),
                ].filter((x) => x.model > 0)}
              />
            </div>
          )}
        </div>
      )}

      {/* SECTION 6: EVENTS & OUTBOX */}
      {activeSection === "events" && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <Card className="p-4">
            <div className="flex items-center gap-2">
              <BellRing className="h-4 w-4 text-[#2563EB] dark:text-[#60A5FA]" aria-hidden="true" />
              <h2 className="text-sm font-semibold text-slate-900 dark:text-[#F1F5F9]">
                Recent Logical Events
              </h2>
            </div>
            <div className="mt-3 space-y-2 text-xs">
              {(etaOverviewQuery.data?.recent_events ?? []).length === 0 ? (
                <p className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-slate-600 dark:border-[#29384D] dark:bg-[#18263B] dark:text-[#94A3B8]">
                  No recent logical events recorded yet.
                </p>
              ) : (
                (etaOverviewQuery.data?.recent_events ?? []).map((ev) => (
                  <div
                    key={ev.id}
                    className="rounded-lg border border-slate-200 bg-slate-50/60 p-2.5 dark:border-[#29384D] dark:bg-[#18263B]/70"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-slate-900 dark:text-[#F1F5F9]">
                        {ev.event_type}
                      </span>
                      <span className="text-slate-500 dark:text-[#94A3B8]">
                        {fmtIstTime(ev.event_timestamp)} IST
                      </span>
                    </div>
                    <p className="mt-0.5 truncate text-[11px] text-slate-600 dark:text-[#CBD5E1]">
                      Logical ID: {ev.logical_event_id}
                    </p>
                  </div>
                ))
              )}
            </div>
          </Card>

          <Card className="p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-slate-900 dark:text-[#F1F5F9]">
                Transactional Outbox
              </h2>
              <div className="flex flex-wrap gap-2 text-xs">
                {Object.entries(
                  etaOverviewQuery.data?.outbox_counts ?? {}
                ).map(([k, v]) => {
                  const upper = k.toUpperCase();
                  const tone =
                    upper === "DELIVERED" || upper === "SENT"
                      ? "success"
                      : upper === "FAILED"
                        ? "error"
                        : upper === "RETRYING"
                          ? "warning"
                          : "primary";
                  return (
                    <StatusBadge
                      key={k}
                      tone={tone}
                      icon={
                        tone === "success" ? (
                          <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                        ) : undefined
                      }
                    >
                      {k}: {v}
                    </StatusBadge>
                  );
                })}
              </div>
            </div>

            <div className="mt-3 space-y-2 text-xs">
              {(etaOverviewQuery.data?.failed_outbox ?? []).length === 0 ? (
                <div className="flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-emerald-800 dark:border-emerald-800/60 dark:bg-emerald-950/40 dark:text-emerald-300">
                  <CheckCircle2 className="h-4 w-4" />
                  <span>No failed outbox deliveries.</span>
                </div>
              ) : (
                (etaOverviewQuery.data?.failed_outbox ?? []).map((o) => (
                  <div
                    key={o.id}
                    className="flex items-center justify-between rounded-lg border border-red-200 bg-red-50 p-3 dark:border-red-800/60 dark:bg-red-950/40"
                  >
                    <div>
                      <p className="font-semibold text-red-900 dark:text-red-300">
                        Event {o.event_id} (Attempts: {o.attempt_count})
                      </p>
                      <p className="text-red-700 dark:text-red-400">{o.last_error ?? "Error"}</p>
                    </div>
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => retryOutboxMutation.mutate(o.id)}
                    >
                      <RotateCcw className="mr-1 h-3.5 w-3.5" />
                      Retry
                    </Button>
                  </div>
                ))
              )}
            </div>
          </Card>
        </div>
      )}
    </AdminAppShell>
  );
}
