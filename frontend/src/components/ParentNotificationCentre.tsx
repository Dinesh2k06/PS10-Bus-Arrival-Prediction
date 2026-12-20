"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  apiFetch,
  type NotificationListResponse,
} from "@/lib/api-client";

interface ParentNotificationCentreProps {
  enabled: boolean;
}

function badgeStyle(type: string): string {
  switch (type) {
    case "DELAY":
      return "bg-amber-100 text-amber-900 border-amber-200";
    case "ARRIVAL":
      return "bg-emerald-100 text-emerald-900 border-emerald-200";
    case "COMPLETION":
      return "bg-sky-100 text-sky-900 border-sky-200";
    default:
      return "bg-slate-100 text-slate-800 border-slate-200";
  }
}

export default function ParentNotificationCentre({
  enabled,
}: ParentNotificationCentreProps) {
  const queryClient = useQueryClient();

  const notifQuery = useQuery({
    queryKey: ["parent", "notifications"],
    queryFn: () =>
      apiFetch<NotificationListResponse>(
        "/api/v1/parent/notifications?limit=15&offset=0"
      ),
    enabled,
    refetchInterval: 15000,
  });

  const markReadMutation = useMutation({
    mutationFn: (id: string) =>
      apiFetch(`/api/v1/parent/notifications/${id}/read`, { method: "POST" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: ["parent", "notifications"],
      });
    },
  });

  const markAllMutation = useMutation({
    mutationFn: () =>
      apiFetch("/api/v1/parent/notifications/read-all", { method: "POST" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: ["parent", "notifications"],
      });
    },
  });

  const items = notifQuery.data?.items ?? [];
  const unread = notifQuery.data?.unread_count ?? 0;

  return (
    <section className="mb-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <h2 className="text-lg font-semibold text-slate-900">
            Notifications
          </h2>
          <span className="rounded-full bg-slate-900 px-2.5 py-0.5 text-xs font-semibold text-white">
            {unread} unread
          </span>
        </div>
        {unread > 0 && (
          <button
            type="button"
            onClick={() => markAllMutation.mutate()}
            disabled={markAllMutation.isPending}
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
          >
            Mark all as read
          </button>
        )}
      </div>

      {items.length === 0 ? (
        <p className="text-sm text-slate-600">No notifications yet.</p>
      ) : (
        <div className="space-y-2.5">
          {items.map((n) => {
            const isUnread = !n.read_at;
            return (
              <div
                key={n.id}
                className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border p-3.5 text-sm ${
                  isUnread
                    ? "border-slate-300 bg-slate-50"
                    : "border-slate-200 bg-white opacity-80"
                }`}
              >
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <span
                      className={`rounded-full border px-2 py-0.5 text-[11px] font-semibold ${badgeStyle(n.notification_type)}`}
                    >
                      {n.notification_type}
                    </span>
                    <span className="text-xs text-slate-500">
                      {new Date(n.created_at).toLocaleString()}
                    </span>
                    {isUnread && (
                      <span className="text-[11px] font-semibold text-sky-700">
                        · New
                      </span>
                    )}
                  </div>
                  <p className="text-slate-900">{n.message}</p>
                </div>
                {isUnread && (
                  <button
                    type="button"
                    onClick={() => markReadMutation.mutate(n.id)}
                    disabled={markReadMutation.isPending}
                    className="rounded-lg border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
                  >
                    Mark read
                  </button>
                )}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
