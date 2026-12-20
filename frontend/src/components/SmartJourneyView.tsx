"use client";

import type { SmartJourneyResponse } from "@/lib/api-client";

interface SmartJourneyViewProps {
  data: SmartJourneyResponse;
}

function fmtIst(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleTimeString("en-IN", {
    timeZone: "Asia/Kolkata",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function pointIcon(type: SmartJourneyResponse["route_points"][number]["point_type"]): string {
  switch (type) {
    case "ORIGIN":
      return "🏁";
    case "PASSENGER_STOP":
      return "🚏";
    case "LANDMARK":
      return "📍";
    case "DESTINATION":
      return "🏫";
  }
}

export default function SmartJourneyView({ data }: SmartJourneyViewProps) {
  const { journey, route_points: points } = data;
  const isStale = journey.gps_freshness !== "LIVE";

  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-3 text-xs">
        <div>
          <span className="font-semibold text-slate-900">
            {journey.journey_type === "MORNING_PICKUP"
              ? "Morning Pickup Journey"
              : "Evening Drop-off Journey"}
          </span>
          <span className="ml-2 text-slate-600">
            · {journey.progress_percent.toFixed(0)}% complete (
            {(journey.distance_travelled_m / 1000).toFixed(2)} /{" "}
            {(journey.total_distance_m / 1000).toFixed(2)} km)
          </span>
        </div>
        <div className="text-slate-600">
          {isStale
            ? `Last known position (${journey.gps_freshness})`
            : `Next: ${journey.next_stop ?? journey.destination}`}
        </div>
      </div>

      <div className="mb-3 h-2 w-full overflow-hidden rounded-full bg-slate-200">
        <div
          className="h-full rounded-full bg-emerald-500 transition-all"
          style={{ width: `${Math.min(100, Math.max(0, journey.progress_percent))}%` }}
        />
      </div>

      <p className="mb-3 text-[11px] text-slate-600">
        Last verified GPS:{" "}
        <span className="font-medium text-slate-800">
          {journey.last_gps_timestamp ? fmtIst(journey.last_gps_timestamp) : "Waiting"}
        </span>{" "}
        · {points.filter((p) => p.point_type === "PASSENGER_STOP").length} passenger stops ·{" "}
        {points.filter((p) => p.point_type === "LANDMARK").length} landmarks
      </p>

      <ol className="relative space-y-3 border-l-2 border-slate-300 pl-5">
        {points.map((pt, idx) => {
          const isCompleted =
            pt.status === "ARRIVED" || pt.status === "PASSED";
          const nextPt = points[idx + 1];
          const isLast = idx === points.length - 1;
          const busBetweenHereAndNext =
            (nextPt &&
              journey.distance_travelled_m >= pt.distance_along_route_m &&
              journey.distance_travelled_m < nextPt.distance_along_route_m) ||
            (isLast && journey.distance_travelled_m >= pt.distance_along_route_m);

          return (
            <li key={pt.point_id} className="relative">
              <span
                className={`absolute -left-[27px] top-1 h-3 w-3 rounded-full border-2 ${
                  pt.is_assigned_stop
                    ? "border-amber-600 bg-amber-400"
                    : isCompleted
                      ? "border-emerald-600 bg-emerald-500"
                      : "border-slate-400 bg-white"
                }`}
              />
              <div
                className={`rounded-lg border p-2.5 text-xs ${
                  pt.is_assigned_stop
                    ? "border-amber-300 bg-amber-50"
                    : pt.point_type === "LANDMARK"
                      ? "border-dashed border-slate-300 bg-white/80"
                      : "border-slate-200 bg-white"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span aria-hidden="true">{pointIcon(pt.point_type)}</span>
                    <span className="text-[10px] font-semibold text-slate-500 uppercase">
                      {pt.point_type.replace("_", " ")}
                    </span>
                    <span className="font-semibold text-slate-900">
                      {pt.display_name}
                    </span>
                    {pt.is_assigned_stop && (
                      <span className="rounded bg-amber-200 px-1.5 py-0.5 text-[10px] font-semibold text-amber-950">
                        Your Stop
                      </span>
                    )}
                  </div>
                  <span className="font-medium text-slate-600">
                    {(pt.distance_along_route_m / 1000).toFixed(2)} km · {pt.status}
                  </span>
                </div>

                {pt.point_type === "PASSENGER_STOP" && (
                  <div className="mt-1 flex flex-wrap gap-3 text-[11px] text-slate-600">
                    <span>Sched: {fmtIst(pt.scheduled_arrival)}</span>
                    {pt.actual_arrival ? (
                      <span className="font-semibold text-emerald-700">
                        Arrived: {fmtIst(pt.actual_arrival)}
                      </span>
                    ) : pt.predicted_arrival ? (
                      <span>Est: {fmtIst(pt.predicted_arrival)}</span>
                    ) : null}
                  </div>
                )}
              </div>

              {busBetweenHereAndNext && (
                <div className="my-2 ml-1 inline-flex items-center gap-2 rounded-full border border-sky-300 bg-sky-50 px-3 py-1 text-[11px] font-semibold text-sky-900">
                  <span>
                    Bus {journey.bus_code} is here (
                    {(journey.distance_travelled_m / 1000).toFixed(2)} km)
                  </span>
                  {isStale && (
                    <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] text-amber-900">
                      Last known
                    </span>
                  )}
                </div>
              )}
            </li>
          );
        })}
      </ol>
    </div>
  );
}
