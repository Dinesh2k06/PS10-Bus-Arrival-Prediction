"use client";

import React from "react";
import { Card } from "@/components/ui";

interface BarComparisonProps {
  title: string;
  subtitle: string;
  items: Array<{
    label: string;
    baseline?: number | null;
    model: number;
    unit?: string;
  }>;
}

export function HorizontalComparisonChart({
  title,
  subtitle,
  items,
}: BarComparisonProps) {
  const maxVal = Math.max(
    1,
    ...items.flatMap((i) => [i.baseline ?? 0, i.model])
  );

  return (
    <Card className="p-4">
      <div className="mb-3">
        <h3 className="text-sm font-semibold text-[#0F172A] dark:text-[#F1F5F9]">
          {title}
        </h3>
        <p className="text-xs text-[#64748B] dark:text-[#94A3B8]">
          {subtitle}
        </p>
      </div>

      <div
        role="img"
        aria-label={`${title}: ${items
          .map(
            (i) =>
              `${i.label} LightGBM ${i.model.toFixed(2)}${i.unit ?? " min"}${
                i.baseline != null
                  ? ` vs Baseline ${i.baseline.toFixed(2)}${i.unit ?? " min"}`
                  : ""
              }`
          )
          .join("; ")}`}
        className="space-y-3"
      >
        {items.map((item) => {
          const modelPct = Math.min(100, (item.model / maxVal) * 100);
          const basePct =
            item.baseline != null
              ? Math.min(100, (item.baseline / maxVal) * 100)
              : null;
          const unit = item.unit ?? " min";
          return (
            <div key={item.label} className="space-y-1 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-medium text-[#0F172A] dark:text-[#F1F5F9]">
                  {item.label}
                </span>
                <span className="tabular-nums text-[#64748B] dark:text-[#94A3B8]">
                  {basePct !== null && (
                    <span className="mr-2">
                      Base: {item.baseline!.toFixed(2)}
                      {unit}
                    </span>
                  )}
                  <strong className="text-[#2563EB] dark:text-[#60A5FA]">
                    LGBM: {item.model.toFixed(2)}
                    {unit}
                  </strong>
                </span>
              </div>
              {basePct !== null && (
                <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100 dark:bg-[#18263B]">
                  <div
                    className="h-full rounded-full bg-slate-400 dark:bg-slate-500"
                    style={{ width: `${basePct}%` }}
                  />
                </div>
              )}
              <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100 dark:bg-[#18263B]">
                <div
                  className="h-full rounded-full bg-[#2563EB] dark:bg-[#60A5FA]"
                  style={{ width: `${modelPct}%` }}
                />
              </div>
            </div>
          );
        })}
      </div>
    </Card>
  );
}
