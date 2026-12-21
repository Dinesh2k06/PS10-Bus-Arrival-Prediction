"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  Activity,
  BarChart3,
  BellRing,
  Bus,
  ChevronLeft,
  ChevronRight,
  Clock,
  LogOut,
  MapPin,
  Menu,
  Radio,
  Route as RouteIcon,
  ShieldCheck,
  Users,
  X,
} from "lucide-react";
import { Ps10Logo } from "@/components/Ps10Logo";
import { ThemeToggle } from "@/components/ThemeToggle";

export type AdminSection =
  | "fleet"
  | "trips"
  | "routes"
  | "people"
  | "ai"
  | "events";

interface AdminAppShellProps {
  activeSection: AdminSection;
  onSelectSection: (section: AdminSection) => void;
  adminEmail?: string;
  schoolName?: string;
  onLogout: () => void;
  children: React.ReactNode;
}

const NAV_ITEMS: Array<{
  id: AdminSection;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  { id: "fleet", label: "Fleet & Live Map", icon: MapPin },
  { id: "trips", label: "Trips & Operations", icon: Bus },
  { id: "routes", label: "Routes & Schedules", icon: RouteIcon },
  { id: "people", label: "Students & Privacy", icon: Users },
  { id: "ai", label: "AI & Model Monitor", icon: BarChart3 },
  { id: "events", label: "Events & Outbox", icon: BellRing },
];

function formatIstClock(date: Date): string {
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: true,
  }).format(date);
}

export function AdminAppShell({
  activeSection,
  onSelectSection,
  adminEmail,
  schoolName = "Coimbatore Synthetic Academy",
  onLogout,
  children,
}: AdminAppShellProps) {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [now, setNow] = useState<Date>(() => new Date());

  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  const activeLabel =
    NAV_ITEMS.find((n) => n.id === activeSection)?.label ?? "Overview";

  const renderNav = (mobile = false) => (
    <nav className="flex-1 space-y-1 px-2 py-3" aria-label="Admin sections">
      {NAV_ITEMS.map((item) => {
        const Icon = item.icon;
        const active = activeSection === item.id;
        return (
          <button
            key={item.id}
            type="button"
            onClick={() => {
              onSelectSection(item.id);
              if (mobile) setMobileOpen(false);
            }}
            aria-current={active ? "page" : undefined}
            className={`flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors ${
              active
                ? "bg-[#2563EB] text-white shadow-xs"
                : "text-slate-700 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-[#18263B]"
            }`}
          >
            <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
            {(!collapsed || mobile) && (
              <span className="truncate">{item.label}</span>
            )}
          </button>
        );
      })}
      <div className="my-2 border-t border-slate-200 pt-2 dark:border-[#29384D]">
        <Link
          href="/admin/simulator"
          className="flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium text-[#163D91] hover:bg-blue-50 dark:text-[#60A5FA] dark:hover:bg-[#18263B]"
        >
          <Radio className="h-4 w-4 shrink-0" aria-hidden="true" />
          {(!collapsed || mobile) && <span>GPS Simulator &amp; Scenarios</span>}
        </Link>
      </div>
    </nav>
  );

  return (
    <div className="flex min-h-screen bg-[#F8FAFC] text-[#0F172A] dark:bg-[#0B1220] dark:text-[#F1F5F9]">
      {/* Desktop Sidebar */}
      <aside
        className={`hidden flex-col border-r border-slate-200 bg-white transition-all duration-200 md:flex dark:border-[#29384D] dark:bg-[#111C2E] ${
          collapsed ? "w-16" : "w-64"
        }`}
      >
        <div className="flex h-16 items-center justify-between border-b border-slate-200 px-3 dark:border-[#29384D]">
          <Ps10Logo compact={collapsed} />
          <button
            type="button"
            onClick={() => setCollapsed((v) => !v)}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-[#18263B]"
          >
            {collapsed ? (
              <ChevronRight className="h-4 w-4" aria-hidden="true" />
            ) : (
              <ChevronLeft className="h-4 w-4" aria-hidden="true" />
            )}
          </button>
        </div>

        {renderNav(false)}

        <div className="border-t border-slate-200 p-3 text-xs text-slate-500 dark:border-[#29384D] dark:text-[#94A3B8]">
          {!collapsed && (
            <div className="mb-2 flex items-center gap-1.5 text-[#16A34A] dark:text-emerald-400">
              <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
              <span>School-Scoped RLS Active</span>
            </div>
          )}
          <button
            type="button"
            onClick={onLogout}
            className="flex w-full items-center gap-2 rounded-xl border border-slate-200 px-2.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-[#29384D] dark:text-slate-200 dark:hover:bg-[#18263B]"
          >
            <LogOut className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            {!collapsed && <span>Sign Out</span>}
          </button>
        </div>
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <div
            className="fixed inset-0 bg-slate-900/50"
            onClick={() => setMobileOpen(false)}
          />
          <div className="relative z-10 flex w-72 flex-col bg-white shadow-xl dark:bg-[#111C2E]">
            <div className="flex h-16 items-center justify-between border-b border-slate-200 px-4 dark:border-[#29384D]">
              <Ps10Logo />
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                aria-label="Close navigation menu"
                className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-[#18263B]"
              >
                <X className="h-5 w-5" aria-hidden="true" />
              </button>
            </div>
            {renderNav(true)}
            <div className="space-y-3 border-t border-slate-200 p-4 dark:border-[#29384D]">
              <ThemeToggle />
              <button
                type="button"
                onClick={onLogout}
                className="flex w-full items-center justify-center gap-2 rounded-xl border border-slate-200 px-3 py-2 text-sm font-medium text-slate-700 dark:border-[#29384D] dark:text-slate-200"
              >
                <LogOut className="h-4 w-4" aria-hidden="true" />
                Sign Out
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between border-b border-slate-200 bg-white/95 px-4 backdrop-blur md:px-6 dark:border-[#29384D] dark:bg-[#111C2E]/95">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              className="rounded-lg p-2 text-slate-600 hover:bg-slate-100 md:hidden dark:text-slate-300 dark:hover:bg-[#18263B]"
            >
              <Menu className="h-5 w-5" aria-hidden="true" />
            </button>
            <div>
              <nav aria-label="Breadcrumb" className="text-[11px] text-[#64748B] dark:text-[#94A3B8]">
                <span>{schoolName}</span>
                <span className="mx-1.5">/</span>
                <span className="font-semibold text-[#2563EB] dark:text-[#60A5FA]">
                  {activeLabel}
                </span>
              </nav>
              <h1 className="text-base font-bold text-[#0F172A] md:text-lg dark:text-[#F1F5F9]">
                PS10 Transit Control Centre
              </h1>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <div className="hidden sm:block">
              <ThemeToggle compact />
            </div>
            <div className="hidden items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs font-medium text-slate-700 sm:flex dark:border-[#29384D] dark:bg-[#18263B] dark:text-slate-200">
              <Clock className="h-3.5 w-3.5 text-[#2563EB] dark:text-[#60A5FA]" aria-hidden="true" />
              <span className="tabular-nums">{formatIstClock(now)} IST</span>
            </div>
            {adminEmail && (
              <div className="hidden items-center gap-1.5 rounded-xl bg-blue-50 px-2.5 py-1.5 text-xs font-medium text-[#163D91] lg:flex dark:bg-[#18263B] dark:text-[#60A5FA]">
                <Activity className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{adminEmail}</span>
              </div>
            )}
          </div>
        </header>

        <main id="main-content" className="flex-1 p-4 md:p-6">
          {children}
        </main>
      </div>
    </div>
  );
}
