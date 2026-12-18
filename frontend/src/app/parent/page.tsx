"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  apiFetch,
  type ActiveTripItem,
  type DeletionRequestItem,
  type ParentAssignmentItem,
  type ParentChildItem,
  type UserProfile,
} from "@/lib/api-client";

export default function ParentPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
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
  });

  const deletionQuery = useQuery({
    queryKey: ["parent", "deletion-requests"],
    queryFn: () =>
      apiFetch<DeletionRequestItem[]>("/api/v1/parent/deletion-requests"),
    enabled: isParent,
  });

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

  return (
    <main className="min-h-screen bg-slate-50 text-slate-900">
      <div className="mx-auto max-w-5xl px-6 py-8">
        <header className="mb-8 flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div>
            <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">
              Parent Portal · Day 2 Foundation
            </p>
            <h1 className="text-2xl font-bold text-slate-900">
              Authorised Children &amp; Transport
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

        <section className="mb-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="mb-3 text-lg font-semibold">Active Bus Trips</h2>
          {(activeTripsQuery.data ?? []).length === 0 ? (
            <p className="text-sm text-slate-600">
              No active trip is currently running for your authorised children.
              Live GPS tracking and ETA predictions will appear in upcoming
              phases.
            </p>
          ) : (
            <ul className="space-y-2">
              {(activeTripsQuery.data ?? []).map((trip) => (
                <li
                  key={trip.id}
                  className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-900"
                >
                  Active Trip {trip.id} · Service Date: {trip.service_date}
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="mb-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="mb-4 text-lg font-semibold">Authorised Children</h2>
          <div className="grid gap-4 sm:grid-cols-2">
            {(childrenQuery.data ?? []).map((child) => (
              <div
                key={child.id}
                className="rounded-xl border border-slate-200 bg-slate-50 p-4"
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
                {(assignmentsQuery.data ?? []).map((item) => (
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
