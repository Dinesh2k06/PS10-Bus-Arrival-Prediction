"use client";

import { useState } from "react";
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  Clock,
  HelpCircle,
  Navigation,
} from "lucide-react";
import { Card, StatusBadge } from "@/components/ui";
import {
  apiFetch,
  type AssistantQuickIntent,
  type JourneyAssistantInfo,
  type QuickQuestionAnswer,
} from "@/lib/api-client";
import {
  localizeAssistantMessage,
  type Locale,
  type TranslationDict,
} from "@/lib/i18n";

interface JourneyAssistantPanelProps {
  tripId: string;
  assistant: JourneyAssistantInfo;
  t: TranslationDict;
  locale: Locale;
}

export default function JourneyAssistantPanel({
  tripId,
  assistant,
  t,
  locale,
}: JourneyAssistantPanelProps) {
  const [answer, setAnswer] = useState<QuickQuestionAnswer | null>(null);
  const [loadingIntent, setLoadingIntent] =
    useState<AssistantQuickIntent | null>(null);
  const [qaError, setQaError] = useState<string | null>(null);

  const quickQuestions: Array<{ intent: AssistantQuickIntent; label: string }> = [
    { intent: "WHERE_IS_MY_BUS", label: t.qWhere },
    { intent: "WHEN_WILL_IT_ARRIVE", label: t.qWhen },
    { intent: "WHY_IS_IT_LATE", label: t.qWhyLate },
    { intent: "WHEN_SHOULD_I_GET_READY", label: t.qReady },
    { intent: "WHY_IS_LOCATION_NOT_UPDATING", label: t.qLocation },
    { intent: "HAS_BUS_ARRIVED", label: t.qArrived },
    { intent: "WHAT_IS_NEXT_STOP", label: t.qNextStop },
  ];

  const ask = async (intent: AssistantQuickIntent) => {
    setLoadingIntent(intent);
    setQaError(null);
    try {
      const res = await apiFetch<QuickQuestionAnswer>(
        `/api/v1/parent/trips/${tripId}/assistant/ask?intent=${intent}`
      );
      setAnswer(res);
    } catch {
      setQaError(t.journeyError);
    } finally {
      setLoadingIntent(null);
    }
  };

  const displayMessage = localizeAssistantMessage(
    locale,
    assistant.message_key,
    assistant.assistant_message
  );

  const isStale = assistant.gps_freshness !== "LIVE";
  const isPositive =
    assistant.status_code === "ASSIGNED_STOP_ARRIVED" ||
    assistant.status_code === "TRIP_COMPLETED";

  const StatusIcon = isStale
    ? AlertTriangle
    : isPositive
      ? CheckCircle2
      : Navigation;

  return (
    <Card className="p-4 sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-blue-50 text-[#2563EB] dark:bg-[#18263B] dark:text-[#60A5FA]">
            <Bot className="h-4 w-4" aria-hidden="true" />
          </div>
          <div>
            <h3 className="text-sm font-bold text-[#0F172A] dark:text-[#F1F5F9]">
              {t.assistantTitle}
            </h3>
            <p className="flex items-center gap-1 text-[11px] text-[#64748B] dark:text-[#94A3B8]">
              <Clock className="h-3 w-3" aria-hidden="true" />
              <span>
                {new Date(assistant.updated_at).toLocaleTimeString(
                  locale === "ta" ? "ta-IN" : "en-IN",
                  { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit" }
                )}
              </span>
            </p>
          </div>
        </div>
        <StatusBadge
          tone={isStale ? "warning" : isPositive ? "success" : "primary"}
          icon={<StatusIcon className="h-3.5 w-3.5" aria-hidden="true" />}
        >
          {assistant.gps_freshness}
        </StatusBadge>
      </div>

      <p className="mt-3 text-sm font-medium text-[#0F172A] dark:text-[#F1F5F9]">{displayMessage}</p>

      <div className="mt-3 flex flex-wrap gap-1.5">
        {quickQuestions.map((q) => (
          <button
            key={q.intent}
            type="button"
            disabled={loadingIntent === q.intent}
            onClick={() => void ask(q.intent)}
            className="inline-flex min-h-[34px] items-center gap-1.5 rounded-xl border border-slate-300 bg-[#F8FAFC] px-3 py-1 text-xs font-medium text-[#0F172A] transition-colors hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB] disabled:opacity-50 dark:border-[#29384D] dark:bg-[#18263B] dark:text-[#F1F5F9] dark:hover:bg-[#21334E]"
          >
            <HelpCircle className="h-3.5 w-3.5 text-[#2563EB]" aria-hidden="true" />
            <span>{q.label}</span>
          </button>
        ))}
      </div>

      {qaError && (
        <p role="alert" className="mt-3 text-xs font-medium text-[#DC2626]">
          {qaError}
        </p>
      )}

      {answer && (
        <div className="mt-3 rounded-xl border border-blue-200 bg-blue-50/70 px-3.5 py-2.5 text-xs leading-relaxed text-[#163D91] dark:border-blue-800 dark:bg-blue-950/50 dark:text-[#CBD5E1]">
          {answer.answer}
        </div>
      )}
    </Card>
  );
}
