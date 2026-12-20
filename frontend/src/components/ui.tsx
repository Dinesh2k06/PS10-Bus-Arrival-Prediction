"use client";

import type { ButtonHTMLAttributes, ReactNode } from "react";
import { AlertCircle, CheckCircle2, Info, AlertTriangle, RefreshCw } from "lucide-react";

type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: "sm" | "md";
}

export function Button({
  variant = "primary",
  size = "md",
  className = "",
  children,
  ...rest
}: ButtonProps) {
  const base =
    "inline-flex items-center justify-center gap-2 rounded-xl font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB] focus-visible:ring-offset-2 disabled:opacity-50 disabled:pointer-events-none";
  const sizes = size === "sm" ? "min-h-[36px] px-3 py-1.5 text-xs" : "min-h-[42px] px-4 py-2 text-sm";
  const variants: Record<ButtonVariant, string> = {
    primary: "bg-[#2563EB] text-white hover:bg-[#163D91]",
    secondary: "border border-slate-300 bg-white text-[#0F172A] hover:bg-slate-50",
    ghost: "text-[#64748B] hover:bg-slate-100 hover:text-[#0F172A]",
    danger: "bg-[#DC2626] text-white hover:bg-red-700",
  };
  return (
    <button className={`${base} ${sizes} ${variants[variant]} ${className}`} {...rest}>
      {children}
    </button>
  );
}

export function Card({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <section
      className={`rounded-2xl border border-slate-200 bg-white shadow-xs ${className}`}
    >
      {children}
    </section>
  );
}

export type BadgeTone = "neutral" | "primary" | "success" | "warning" | "error";

export function StatusBadge({
  tone = "neutral",
  icon,
  children,
  className = "",
}: {
  tone?: BadgeTone;
  icon?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  const tones: Record<BadgeTone, string> = {
    neutral: "border-slate-200 bg-slate-100 text-slate-800",
    primary: "border-blue-200 bg-blue-50 text-[#163D91]",
    success: "border-emerald-200 bg-emerald-50 text-[#16A34A]",
    warning: "border-amber-200 bg-amber-50 text-[#B45309]",
    error: "border-red-200 bg-red-50 text-[#DC2626]",
  };
  const defaultIcon: Record<BadgeTone, ReactNode> = {
    neutral: <Info className="h-3.5 w-3.5" aria-hidden="true" />,
    primary: <Info className="h-3.5 w-3.5" aria-hidden="true" />,
    success: <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />,
    warning: <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />,
    error: <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />,
  };
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${tones[tone]} ${className}`}
    >
      {icon ?? defaultIcon[tone]}
      <span>{children}</span>
    </span>
  );
}

export function SkeletonBlock({ className = "h-24 w-full" }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={`motion-safe:animate-pulse rounded-xl bg-slate-200/70 ${className}`}
    />
  );
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon: ReactNode;
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-slate-300 bg-white px-6 py-10 text-center">
      <div className="mb-3 flex h-11 w-11 items-center justify-center rounded-full bg-slate-100 text-[#64748B]">
        {icon}
      </div>
      <h3 className="text-base font-semibold text-[#0F172A]">{title}</h3>
      <p className="mt-1 max-w-md text-sm text-[#64748B]">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorBanner({
  message,
  onRetry,
  retryLabel = "Retry",
}: {
  message: string;
  onRetry?: () => void;
  retryLabel?: string;
}) {
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-[#DC2626]"
    >
      <div className="flex items-center gap-2">
        <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
        <span>{message}</span>
      </div>
      {onRetry && (
        <Button type="button" variant="secondary" size="sm" onClick={onRetry}>
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          {retryLabel}
        </Button>
      )}
    </div>
  );
}
