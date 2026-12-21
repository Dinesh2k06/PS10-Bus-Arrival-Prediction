"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Bell,
  BellRing,
  Bus,
  Check,
  CheckCheck,
  Clock,
  Flag,
  GraduationCap,
  MapPin,
  Navigation,
  PlayCircle,
  Radio,
  School,
} from "lucide-react";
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
  type ParentChildItem,
} from "@/lib/api-client";
import type { Locale, TranslationDict } from "@/lib/i18n";

interface ParentNotificationCentreProps {
  enabled: boolean;
  childrenList?: ParentChildItem[];
  t: TranslationDict;
  locale: Locale;
}

function notifMeta(
  type: string,
  locale: Locale
): { tone: BadgeTone; icon: typeof Bell; label: string } {
  const ta = locale === "ta";
  switch (type) {
    case "TRIP_STARTED":
      return {
        tone: "primary",
        icon: PlayCircle,
        label: ta ? "பயணம் தொடங்கியது" : "Journey Started",
      };
    case "GET_READY":
      return {
        tone: "primary",
        icon: BellRing,
        label: ta ? "தயாராக இருங்கள்" : "Get Ready",
      };
    case "PROCEED_TO_STOP":
      return {
        tone: "warning",
        icon: Navigation,
        label: ta ? "நிறுத்தத்திற்குச் செல்லுங்கள்" : "Proceed to Stop",
      };
    case "BUS_NEARBY":
      return {
        tone: "warning",
        icon: Radio,
        label: ta ? "பேருந்து அருகில் உள்ளது" : "Bus Nearby",
      };
    case "DELAY":
      return {
        tone: "warning",
        icon: Clock,
        label: ta ? "தாமதம்" : "Delay",
      };
    case "ARRIVAL":
      return {
        tone: "success",
        icon: MapPin,
        label: ta ? "வருகை உறுதி" : "Arrival",
      };
    case "STOP_PASSED_UNCONFIRMED":
      return {
        tone: "warning",
        icon: AlertTriangle,
        label: ta ? "கடந்தது (உறுதி இல்லை)" : "Passed Unconfirmed",
      };
    case "SCHOOL_ARRIVAL":
      return {
        tone: "success",
        icon: School,
        label: ta ? "பள்ளி வருகை" : "School Arrival",
      };
    case "COMPLETION":
      return {
        tone: "primary",
        icon: Flag,
        label: ta ? "பயணம் நிறைவு" : "Journey Completed",
      };
    default:
      return { tone: "neutral", icon: Bell, label: type };
  }
}

export default function ParentNotificationCentre({
  enabled,
  childrenList = [],
  t,
  locale,
}: ParentNotificationCentreProps) {
  const queryClient = useQueryClient();
  const [selectedStudentId, setSelectedStudentId] = useState<string>("ALL");
  const [unreadOnly, setUnreadOnly] = useState<boolean>(false);

  const notifQuery = useQuery({
    queryKey: ["parent", "notifications", selectedStudentId, unreadOnly],
    queryFn: () => {
      const params = new URLSearchParams({ limit: "30", offset: "0" });
      if (unreadOnly) params.set("unread_only", "true");
      if (selectedStudentId !== "ALL") params.set("student_id", selectedStudentId);
      return apiFetch<NotificationListResponse>(
        `/api/v1/parent/notifications?${params.toString()}`
      );
    },
    enabled,
    refetchInterval: 15000,
  });

  const markReadMutation = useMutation({
    mutationFn: (id: string) =>
      apiFetch(`/api/v1/parent/notifications/${id}/read`, { method: "POST" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["parent", "notifications"] });
      void queryClient.invalidateQueries({ queryKey: ["parent", "notifications-unread"] });
    },
  });

  const markAllMutation = useMutation({
    mutationFn: () =>
      apiFetch("/api/v1/parent/notifications/read-all", { method: "POST" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["parent", "notifications"] });
      void queryClient.invalidateQueries({ queryKey: ["parent", "notifications-unread"] });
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

      <div className="mb-4 flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter by student">
          <button
            type="button"
            onClick={() => setSelectedStudentId("ALL")}
            className={`rounded-lg px-2.5 py-1 text-xs font-medium ${
              selectedStudentId === "ALL"
                ? "bg-[#2563EB] text-white"
                : "border border-slate-300 bg-white text-[#64748B] hover:text-[#0F172A]"
            }`}
          >
            {locale === "ta" ? "அனைத்து மாணவர்கள்" : "All Children"}
          </button>
          {childrenList.map((c) => (
            <button
              key={c.id}
              type="button"
              onClick={() => setSelectedStudentId(c.id)}
              className={`rounded-lg px-2.5 py-1 text-xs font-medium ${
                selectedStudentId === c.id
                  ? "bg-[#2563EB] text-white"
                  : "border border-slate-300 bg-white text-[#64748B] hover:text-[#0F172A]"
              }`}
            >
              {c.display_name}
            </button>
          ))}
        </div>

        <div className="flex gap-1.5">
          <button
            type="button"
            onClick={() => setUnreadOnly(false)}
            className={`rounded-lg px-2.5 py-1 text-xs font-medium ${
              !unreadOnly
                ? "bg-[#0F172A] text-white"
                : "border border-slate-300 bg-white text-[#64748B]"
            }`}
          >
            {locale === "ta" ? "அனைத்தும்" : "All"}
          </button>
          <button
            type="button"
            onClick={() => setUnreadOnly(true)}
            className={`rounded-lg px-2.5 py-1 text-xs font-medium ${
              unreadOnly
                ? "bg-[#0F172A] text-white"
                : "border border-slate-300 bg-white text-[#64748B]"
            }`}
          >
            {locale === "ta" ? "படிக்காதவை" : "Unread"}
          </button>
        </div>
      </div>

      {notifQuery.isLoading ? (
        <div className="space-y-3">
          <SkeletonBlock className="h-20 w-full" />
          <SkeletonBlock className="h-20 w-full" />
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
            const meta = notifMeta(n.notification_type, locale);
            const Icon = meta.icon;
            const studentLabel =
              n.student_names && n.student_names.length > 0
                ? n.student_names.join(", ")
                : locale === "ta"
                  ? "அங்கீகரிக்கப்பட்ட மாணவர்"
                  : "Authorized student";
            const dirLabel =
              n.direction === "EVENING"
                ? locale === "ta"
                  ? "மாலை இறக்கம்"
                  : "Evening drop-off"
                : n.direction === "MORNING"
                  ? locale === "ta"
                    ? "காலை அழைப்பு"
                    : "Morning pickup"
                  : null;

            return (
              <li
                key={n.id}
                className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border p-3.5 text-sm ${
                  isUnread
                    ? "border-blue-200 bg-blue-50/40"
                    : "border-slate-200 bg-white opacity-85"
                }`}
              >
                <div className="min-w-0 flex-1 space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge
                      tone={meta.tone}
                      icon={<Icon className="h-3 w-3" aria-hidden="true" />}
                    >
                      {meta.label}
                    </StatusBadge>
                    <span className="inline-flex items-center gap-1 rounded-md bg-slate-100 px-2 py-0.5 text-xs font-semibold text-[#0F172A]">
                      <GraduationCap className="h-3 w-3 text-[#2563EB]" aria-hidden="true" />
                      {studentLabel}
                    </span>
                    {n.bus_code && (
                      <span className="inline-flex items-center gap-1 text-xs font-medium text-[#64748B]">
                        <Bus className="h-3 w-3" aria-hidden="true" />
                        {n.bus_code}
                        {dirLabel ? ` · ${dirLabel}` : ""}
                      </span>
                    )}
                    <span className="text-xs text-[#64748B]">
                      {new Date(n.created_at).toLocaleString(
                        locale === "ta" ? "ta-IN" : "en-IN",
                        { timeZone: "Asia/Kolkata" }
                      )}
                    </span>
                  </div>
                  <p className="text-[#0F172A]">{n.message}</p>
                  {(n.stop_name || n.expected_arrival) && (
                    <p className="text-xs text-[#64748B]">
                      {n.stop_name ? `${t.pointStop}: ${n.stop_name}` : ""}
                      {n.stop_name && n.expected_arrival ? " · " : ""}
                      {n.expected_arrival
                        ? `${t.expectedArrival}: ${new Date(
                            n.expected_arrival
                          ).toLocaleTimeString(locale === "ta" ? "ta-IN" : "en-IN", {
                            timeZone: "Asia/Kolkata",
                            hour: "2-digit",
                            minute: "2-digit",
                          })}`
                        : ""}
                    </p>
                  )}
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
