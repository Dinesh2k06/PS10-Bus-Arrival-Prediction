"use client";

import { useEffect, type ButtonHTMLAttributes, type ReactNode } from "react";
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Info,
  RefreshCw,
  Search,
  ShieldAlert,
  X,
} from "lucide-react";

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
  const sizes =
    size === "sm"
      ? "min-h-[36px] px-3 py-1.5 text-xs"
      : "min-h-[42px] px-4 py-2 text-sm";
  const variants: Record<ButtonVariant, string> = {
    primary:
      "bg-[#2563EB] text-white hover:bg-[#163D91] dark:bg-[#2563EB] dark:hover:bg-[#1D4ED8]",
    secondary:
      "border border-slate-300 bg-white text-[#0F172A] hover:bg-slate-50 dark:border-[#29384D] dark:bg-[#18263B] dark:text-[#F1F5F9] dark:hover:bg-[#21334E]",
    ghost:
      "text-[#64748B] hover:bg-slate-100 hover:text-[#0F172A] dark:text-[#94A3B8] dark:hover:bg-[#18263B] dark:hover:text-[#F1F5F9]",
    danger: "bg-[#DC2626] text-white hover:bg-red-700",
  };
  return (
    <button
      className={`${base} ${sizes} ${variants[variant]} ${className}`}
      {...rest}
    >
      {children}
    </button>
  );
}

export function IconButton({
  label,
  className = "",
  children,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className={`inline-flex h-9 w-9 items-center justify-center rounded-xl border border-slate-200 bg-white text-slate-600 transition-colors hover:bg-slate-100 hover:text-slate-900 dark:border-[#29384D] dark:bg-[#18263B] dark:text-slate-300 dark:hover:bg-[#21334E] ${className}`}
      {...rest}
    >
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
      className={`rounded-2xl border border-[#E2E8F0] bg-white shadow-xs transition-colors dark:border-[#29384D] dark:bg-[#111C2E] ${className}`}
    >
      {children}
    </section>
  );
}

export function MetricCard({
  label,
  value,
  sublabel,
  accentClass = "text-[#0F172A] dark:text-[#F1F5F9]",
  icon,
}: {
  label: string;
  value: ReactNode;
  sublabel?: string;
  accentClass?: string;
  icon?: ReactNode;
}) {
  return (
    <Card className="p-4">
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs font-medium text-[#64748B] dark:text-[#94A3B8]">
          {label}
        </p>
        {icon && (
          <span className="text-[#64748B] dark:text-[#94A3B8]">{icon}</span>
        )}
      </div>
      <p className={`mt-1.5 text-2xl font-bold tabular-nums ${accentClass}`}>
        {value}
      </p>
      {sublabel && (
        <p className="mt-0.5 text-[11px] text-[#64748B] dark:text-[#94A3B8]">
          {sublabel}
        </p>
      )}
    </Card>
  );
}

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string;
  description?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h2 className="text-lg font-bold text-[#0F172A] dark:text-[#F1F5F9]">
          {title}
        </h2>
        {description && (
          <p className="text-xs text-[#64748B] dark:text-[#94A3B8]">
            {description}
          </p>
        )}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </div>
  );
}

export function SectionHeader({
  title,
  subtitle,
  action,
}: {
  title: string;
  subtitle?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div>
        <h3 className="text-sm font-semibold text-[#0F172A] dark:text-[#F1F5F9]">
          {title}
        </h3>
        {subtitle && (
          <p className="text-xs text-[#64748B] dark:text-[#94A3B8]">
            {subtitle}
          </p>
        )}
      </div>
      {action}
    </div>
  );
}

export function SearchInput({
  value,
  onChange,
  placeholder = "Search...",
  ariaLabel = "Search",
}: {
  value: string;
  onChange: (val: string) => void;
  placeholder?: string;
  ariaLabel?: string;
}) {
  return (
    <div className="relative">
      <Search
        className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#64748B] dark:text-[#94A3B8]"
        aria-hidden="true"
      />
      <input
        type="search"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        aria-label={ariaLabel}
        className="w-full rounded-xl border border-slate-300 bg-white py-1.5 pl-8 pr-3 text-xs text-[#0F172A] placeholder:text-[#64748B] dark:border-[#29384D] dark:bg-[#18263B] dark:text-[#F1F5F9] dark:placeholder:text-[#94A3B8]"
      />
    </div>
  );
}

export function ConfirmationDialog({
  open,
  title,
  description,
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  variant = "danger",
  onConfirm,
  onCancel,
}: {
  open: boolean;
  title: string;
  description: string;
  confirmLabel?: string;
  cancelLabel?: string;
  variant?: "danger" | "primary";
  onConfirm: () => void;
  onCancel: () => void;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onCancel();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onCancel]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="confirm-dialog-title"
    >
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-5 shadow-xl dark:border-[#29384D] dark:bg-[#111C2E]">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <ShieldAlert
              className="mt-0.5 h-5 w-5 shrink-0 text-[#D97706]"
              aria-hidden="true"
            />
            <div>
              <h3
                id="confirm-dialog-title"
                className="text-base font-semibold text-[#0F172A] dark:text-[#F1F5F9]"
              >
                {title}
              </h3>
              <p className="mt-1 text-sm text-[#64748B] dark:text-[#94A3B8]">
                {description}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onCancel}
            aria-label={cancelLabel}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 dark:hover:bg-[#18263B]"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="secondary" size="sm" onClick={onCancel}>
            {cancelLabel}
          </Button>
          <Button variant={variant} size="sm" onClick={onConfirm}>
            {confirmLabel}
          </Button>
        </div>
      </div>
    </div>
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
    neutral:
      "border-slate-200 bg-slate-100 text-slate-800 dark:border-[#29384D] dark:bg-[#18263B] dark:text-slate-200",
    primary:
      "border-blue-200 bg-blue-50 text-[#163D91] dark:border-blue-800 dark:bg-blue-950/60 dark:text-[#60A5FA]",
    success:
      "border-emerald-200 bg-emerald-50 text-[#16A34A] dark:border-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-400",
    warning:
      "border-amber-200 bg-amber-50 text-[#B45309] dark:border-amber-800 dark:bg-amber-950/60 dark:text-amber-300",
    error:
      "border-red-200 bg-red-50 text-[#DC2626] dark:border-red-800 dark:bg-red-950/60 dark:text-red-400",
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

export function SkeletonBlock({
  className = "h-24 w-full",
}: {
  className?: string;
}) {
  return (
    <div
      aria-hidden="true"
      className={`motion-safe:animate-pulse rounded-xl bg-slate-200/70 dark:bg-[#18263B] ${className}`}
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
    <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-slate-300 bg-white px-6 py-10 text-center dark:border-[#29384D] dark:bg-[#111C2E]">
      <div className="mb-3 flex h-11 w-11 items-center justify-center rounded-full bg-slate-100 text-[#64748B] dark:bg-[#18263B] dark:text-[#94A3B8]">
        {icon}
      </div>
      <h3 className="text-base font-semibold text-[#0F172A] dark:text-[#F1F5F9]">
        {title}
      </h3>
      <p className="mt-1 max-w-md text-sm text-[#64748B] dark:text-[#94A3B8]">
        {description}
      </p>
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
      className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-[#DC2626] dark:border-red-800 dark:bg-red-950/60 dark:text-red-300"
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
