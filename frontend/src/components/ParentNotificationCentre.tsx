"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, Check, CheckCheck, Clock, Flag, MapPin } from "lucide-react";
import {
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  SkeletonBlock,
  StatusBadge,
  type BadgeTone,
} from "@/components/ui";
import {
  apiFetch,
  type NotificationListResponse,
} from "@/lib/api-client";
import type { Locale, TranslationDict } from "@/lib/i18n";

interface ParentNotificationCentreProps {
  enabled: boolean;
  t: TranslationDict;
  locale: Locale;
}

function notifMeta(type: string): { tone: BadgeTone; icon: typeof Bell } {
  switch (type) {
    case "DELAY":
      return { tone: "warning", icon: Clock };
    case "ARRIVAL":
      return { tone: "success", icon: MapPin };
    case "COMPLETION":
      return { tone: "primary", icon: Flag };
    default:
      return { tone: "neutral", icon: Bell };
  }
}

export default function ParentNotificationCentre({
  enabled,
  t,
  locale,
}: ParentNotificationCentreProps) {
  const queryClient = useQueryClient();

  const notifQuery = useQuery({
    queryKey: ["parent", "notifications"],
    queryFn: () =>
      apiFetch<NotificationListResponse>(
        "/api/v1/parent/notifications?limit=20&offset=0"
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
    <Card className="p-5 sm:p-6">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <h2 className="text-lg font-bold text-[#0F172A]">{t.notifTitle}</h2>
          <StatusBadge tone={unread > 0 ? "primary" : "neutral"}>
            {unread} {t.unread}
          </StatusBadge>
        </div>
        {unread > 0 && (
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={() => markAllMutation.mutate()}
            disabled={markAllMutation.isPending}
          >
            <CheckCheck className="h-3.5 w-3.5" aria-hidden="true" />
            {t.markAllRead}
          </Button>
        )}
      </div>

      {notifQuery.isLoading ? (
        <div className="space-y-3">
          <SkeletonBlock className="h-16 w-full" />
          <SkeletonBlock className="h-16 w-full" />
        </div>
      ) : notifQuery.isError ? (
        <ErrorBanner
          message={t.notifError}
          retryLabel={t.retry}
          onRetry={() => void notifQuery.refetch()}
        />
      ) : items.length === 0 ? (
        <EmptyState
          icon={<Bell className="h-5 w-5" aria-hidden="true" />}
          title={t.noNotifsTitle}
          description={t.noNotifsDesc}
        />
      ) : (
        <ul className="space-y-2.5">
          {items.map((n) => {
            const isUnread = !n.read_at;
            const meta = notifMeta(n.notification_type);
            const Icon = meta.icon;
            return (
              <li
                key={n.id}
                className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border p-3.5 text-sm ${
                  isUnread
                    ? "border-blue-200 bg-blue-50/40"
                    : "border-slate-200 bg-white opacity-85"
                }`}
              >
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge
                      tone={meta.tone}
                      icon={<Icon className="h-3 w-3" aria-hidden="true" />}
                    >
                      {n.notification_type}
                    </StatusBadge>
                    <span className="text-xs text-[#64748B]">
                      {new Date(n.created_at).toLocaleString(
                        locale === "ta" ? "ta-IN" : "en-IN",
                        { timeZone: "Asia/Kolkata" }
                      )}
                    </span>
                  </div>
                  <p className="text-[#0F172A]">{n.message}</p>
                </div>
                {isUnread && (
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() => markReadMutation.mutate(n.id)}
                    disabled={markReadMutation.isPending}
                  >
                    <Check className="h-3.5 w-3.5" aria-hidden="true" />
                    {t.markRead}
                  </Button>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}
