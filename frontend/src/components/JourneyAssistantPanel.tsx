"use client";

import { useState } from "react";
import {
  apiFetch,
  type AssistantQuickIntent,
  type JourneyAssistantInfo,
  type QuickQuestionAnswer,
} from "@/lib/api-client";

interface JourneyAssistantPanelProps {
  tripId: string;
  assistant: JourneyAssistantInfo;
}

const QUICK_QUESTIONS: Array<{ intent: AssistantQuickIntent; label: string }> = [
  { intent: "WHERE_IS_MY_BUS", label: "Where is my bus?" },
  { intent: "WHEN_WILL_IT_ARRIVE", label: "When will it arrive?" },
  { intent: "WHY_IS_IT_LATE", label: "Why is it late?" },
  { intent: "WHEN_SHOULD_I_GET_READY", label: "When should I get ready?" },
  { intent: "WHY_IS_LOCATION_NOT_UPDATING", label: "Why isn't location updating?" },
  { intent: "HAS_BUS_ARRIVED", label: "Has the bus arrived?" },
  { intent: "WHAT_IS_NEXT_STOP", label: "What is the next stop?" },
];

export default function JourneyAssistantPanel({
  tripId,
  assistant,
}: JourneyAssistantPanelProps) {
  const [answer, setAnswer] = useState<QuickQuestionAnswer | null>(null);
  const [loadingIntent, setLoadingIntent] =
    useState<AssistantQuickIntent | null>(null);

  const ask = async (intent: AssistantQuickIntent) => {
    setLoadingIntent(intent);
    try {
      const res = await apiFetch<QuickQuestionAnswer>(
        `/api/v1/parent/trips/${tripId}/assistant/ask?intent=${intent}`
      );
      setAnswer(res);
    } finally {
      setLoadingIntent(null);
    }
  };

  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">
          Journey Assistant · {assistant.status_code.replace(/_/g, " ")}
        </p>
        <span className="text-[11px] text-slate-500">
          GPS: {assistant.gps_freshness}
        </span>
      </div>
      <p className="mt-1 text-sm font-medium text-slate-900">
        {assistant.assistant_message}
      </p>

      <div className="mt-3 flex flex-wrap gap-1.5">
        {QUICK_QUESTIONS.map((q) => (
          <button
            key={q.intent}
            type="button"
            disabled={loadingIntent === q.intent}
            onClick={() => void ask(q.intent)}
            className="rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-60"
          >
            {q.label}
          </button>
        ))}
      </div>

      {answer && (
        <div className="mt-3 rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-950">
          {answer.answer}
        </div>
      )}
    </div>
  );
}
