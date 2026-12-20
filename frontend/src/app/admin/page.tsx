"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import {
  apiFetch,
  type AdminEtaOverview,
  type AdminSummary,
  type BusItem,
  type DeletionRequestItem,
  type RouteItem,
  type StudentAssignmentItem,
  type UserProfile,
} from "@/lib/api-client";

export default function AdminPage() {
  const router = useRouter();
  const queryClient = useQueryClient();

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

  const summaryQuery = useQuery({
    queryKey: ["admin", "summary"],
    queryFn: () => apiFetch<AdminSummary>("/api/v1/admin/summary"),
    enabled: isAdmin,
  });

  const busesQuery = useQuery({
    queryKey: ["admin", "buses"],
    queryFn: () => apiFetch<BusItem[]>("/api/v1/admin/buses?limit=20"),
    enabled: isAdmin,
  });

  const routesQuery = useQuery({
    queryKey: ["admin", "routes"],
    queryFn: () => apiFetch<RouteItem[]>("/api/v1/admin/routes?limit=20"),
    enabled: isAdmin,
  });

  const assignmentsQuery = useQuery({
    queryKey: ["admin", "assignments"],
    queryFn: () =>
      apiFetch<StudentAssignmentItem[]>("/api/v1/admin/assignments?limit=20"),
    enabled: isAdmin,
  });

  const deletionQuery = useQuery({
    queryKey: ["admin", "deletion-requests"],
    queryFn: () =>
      apiFetch<DeletionRequestItem[]>("/api/v1/admin/deletion-requests"),
    enabled: isAdmin,
  });

  const etaOverviewQuery = useQuery({
    queryKey: ["admin", "eta-overview"],
    queryFn: () => apiFetch<AdminEtaOverview>("/api/v1/admin/eta/overview"),
    enabled: isAdmin,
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

  if (meQuery.isLoading || !meQuery.data || !isAdmin) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-slate-50 text-slate-700">
        <p className="text-sm font-medium">Verifying admin session...</p>
      </main>
    );
  }

  const summary = summaryQuery.data;

  return (
    <main className="min-h-screen bg-slate-50 text-slate-900">
      <div className="mx-auto max-w-6xl px-6 py-8">
        <header className="mb-8 flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div>
            <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">
              Admin Portal · Day 2 Foundation
            </p>
            <h1 className="text-2xl font-bold text-slate-900">
              Synthetic Fleet &amp; Route Overview
            </h1>
            <p className="text-sm text-slate-600">
              Signed in as {meQuery.data.full_name} ({meQuery.data.email})
            </p>
          </div>
          <div className="flex items-center gap-3">
            <Link
              href="/admin/simulator"
              className="rounded-lg bg-emerald-600 px-3 py-2 text-sm font-medium text-white hover:bg-emerald-700"
            >
              GPS Simulator
            </Link>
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

        {summary && (
          <section className="mb-8 grid grid-cols-2 gap-4 sm:grid-cols-4 lg:grid-cols-7">
            {[
              ["Buses", summary.buses],
              ["Routes", summary.routes],
              ["Stops", summary.stops],
              ["Schedules", summary.schedules],
              ["Students", summary.students],
              ["Assignments", summary.assignments],
              ["Pending Deletions", summary.pending_deletion_requests],
            ].map(([label, val]) => (
              <div
                key={String(label)}
                className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
              >
                <p className="text-xs font-medium text-slate-500">{label}</p>
                <p className="mt-1 text-2xl font-bold text-slate-900">{val}</p>
              </div>
            ))}
          </section>
        )}

        <div className="grid gap-6 lg:grid-cols-2">
          <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
            <h2 className="mb-4 text-lg font-semibold">Simulated Buses</h2>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 text-xs text-slate-500 uppercase">
                  <tr>
                    <th className="py-2">Code</th>
                    <th className="py-2">Registration</th>
                    <th className="py-2">Capacity</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {(busesQuery.data ?? []).map((bus) => (
                    <tr key={bus.id}>
                      <td className="py-2 font-medium">{bus.bus_code}</td>
                      <td className="py-2 text-slate-600">
                        {bus.registration_no}
                      </td>
                      <td className="py-2 text-slate-600">{bus.capacity}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
            <h2 className="mb-4 text-lg font-semibold">
              Synthetic Routes (Coimbatore Area)
            </h2>
            <div className="space-y-3">
              {(routesQuery.data ?? []).map((route) => (
                <div
                  key={route.id}
                  className="rounded-lg border border-slate-200 bg-slate-50 p-3"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-medium text-slate-900">
                      {route.route_code} · {route.name}
                    </span>
                    <span className="text-xs text-slate-500">
                      {route.route_stops?.length ?? 0} stops
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </section>
        </div>

        <section className="mt-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="mb-4 text-lg font-semibold">
            Synthetic Student Assignments
          </h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 text-xs text-slate-500 uppercase">
                <tr>
                  <th className="py-2">Student</th>
                  <th className="py-2">Schedule</th>
                  <th className="py-2">Shift</th>
                  <th className="py-2">Bus</th>
                  <th className="py-2">Stop</th>
                  <th className="py-2">Planned Arrival</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(assignmentsQuery.data ?? []).map((a) => (
                  <tr key={a.id}>
                    <td className="py-2 font-medium">
                      {a.student.display_name} ({a.student.student_code})
                    </td>
                    <td className="py-2 text-slate-600">{a.schedule_code}</td>
                    <td className="py-2 text-slate-600">{a.shift}</td>
                    <td className="py-2 text-slate-600">{a.bus_code}</td>
                    <td className="py-2 text-slate-600">{a.stop_name}</td>
                    <td className="py-2 text-slate-600">
                      {a.planned_arrival_time ?? "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="mt-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-lg font-semibold">
              Live ETA, Events &amp; Notification Outbox
            </h2>
            <div className="flex flex-wrap gap-2 text-xs">
              {Object.entries(etaOverviewQuery.data?.outbox_counts ?? {}).map(
                ([k, v]) => (
                  <span
                    key={k}
                    className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 font-medium text-slate-700"
                  >
                    Outbox {k}: {v}
                  </span>
                )
              )}
            </div>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <div>
              <h3 className="mb-2 text-sm font-semibold text-slate-700">
                Active Trips &amp; Prediction Method
              </h3>
              {(etaOverviewQuery.data?.active_trips ?? []).length === 0 ? (
                <p className="text-sm text-slate-500">No active trips.</p>
              ) : (
                <div className="space-y-2">
                  {(etaOverviewQuery.data?.active_trips ?? []).map((t) => (
                    <div
                      key={t.trip_id}
                      className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs"
                    >
                      <p className="font-semibold text-slate-900">
                        Trip {t.trip_id.slice(0, 8)} · {t.freshness} ·{" "}
                        {t.prediction_method}
                        {t.model_version ? ` (${t.model_version})` : ""}
                      </p>
                      <p className="mt-1 text-slate-600">
                        Next: {t.next_stop_name ?? "—"} · ETA:{" "}
                        {t.predicted_arrival
                          ? new Date(t.predicted_arrival).toLocaleTimeString()
                          : "Unavailable"}
                        {t.delay_flag
                          ? ` · Delayed ~${Math.round(t.delay_minutes ?? 0)} min`
                          : ""}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div>
              <h3 className="mb-2 text-sm font-semibold text-slate-700">
                Recent Events (Delay / Arrival / Completion)
              </h3>
              {(etaOverviewQuery.data?.recent_events ?? []).length === 0 ? (
                <p className="text-sm text-slate-500">No events recorded yet.</p>
              ) : (
                <div className="space-y-2">
                  {(etaOverviewQuery.data?.recent_events ?? [])
                    .slice(0, 6)
                    .map((ev) => (
                      <div
                        key={ev.id}
                        className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs"
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-semibold text-slate-900">
                            {ev.event_type}
                          </span>
                          <span className="text-slate-500">
                            {new Date(ev.event_timestamp).toLocaleTimeString()}
                          </span>
                        </div>
                        <p className="mt-0.5 text-slate-600">
                          {ev.logical_event_id}
                        </p>
                      </div>
                    ))}
                </div>
              )}
            </div>
          </div>

          {(etaOverviewQuery.data?.failed_outbox ?? []).length > 0 && (
            <div className="mt-4 rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-900">
              <p className="font-semibold">Failed Outbox Deliveries</p>
              {(etaOverviewQuery.data?.failed_outbox ?? []).map((f) => (
                <p key={f.id} className="mt-1">
                  Event {f.event_id.slice(0, 8)} (attempts: {f.attempt_count}):{" "}
                  {f.last_error}
                </p>
              ))}
            </div>
          )}
        </section>

        <section className="mt-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="mb-4 text-lg font-semibold">
            Personal Data Deletion Requests
          </h2>
          {(deletionQuery.data ?? []).length === 0 ? (
            <p className="text-sm text-slate-500">
              No deletion requests submitted yet.
            </p>
          ) : (
            <ul className="space-y-3">
              {(deletionQuery.data ?? []).map((req) => (
                <li
                  key={req.id}
                  className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-medium">Status: {req.status}</span>
                    <span className="text-xs text-slate-500">
                      {new Date(req.created_at).toLocaleString()}
                    </span>
                  </div>
                  <p className="mt-1 text-slate-600">{req.reason}</p>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </main>
  );
}
