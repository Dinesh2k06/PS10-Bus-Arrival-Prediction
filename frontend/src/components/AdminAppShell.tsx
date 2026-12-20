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
  schoolName = "Greenfield Synthetic Public School",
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
            className={`flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
              active
                ? "bg-[#2563EB] text-white shadow-sm"
                : "text-slate-700 hover:bg-slate-100"
            }`}
          >
            <Icon className="h-4 w-4 shrink-0" />
            {(!collapsed || mobile) && <span className="truncate">{item.label}</span>}
          </button>
        );
      })}
      <div className="my-2 border-t border-slate-200 pt-2">
        <Link
          href="/admin/simulator"
          className="flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium text-[#163D91] hover:bg-blue-50"
        >
          <Radio className="h-4 w-4 shrink-0" />
          {(!collapsed || mobile) && <span>GPS Simulator & Scenarios</span>}
        </Link>
      </div>
    </nav>
  );

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-[#0F172A] flex">
      {/* Desktop Sidebar */}
      <aside
        className={`hidden md:flex flex-col border-r border-slate-200 bg-white transition-all duration-200 ${
          collapsed ? "w-16" : "w-64"
        }`}
      >
        <div className="flex h-16 items-center justify-between border-b border-slate-200 px-3">
          {!collapsed && (
            <div className="min-w-0">
              <p className="truncate text-sm font-bold text-[#163D91]">
                PS10 Control Centre
              </p>
              <p className="truncate text-[11px] text-[#64748B]">{schoolName}</p>
            </div>
          )}
          <button
            type="button"
            onClick={() => setCollapsed((v) => !v)}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100"
          >
            {collapsed ? (
              <ChevronRight className="h-4 w-4" />
            ) : (
              <ChevronLeft className="h-4 w-4" />
            )}
          </button>
        </div>

        {renderNav(false)}

        <div className="border-t border-slate-200 p-3 text-xs text-slate-500">
          {!collapsed && (
            <div className="mb-2 flex items-center gap-1.5 text-emerald-700">
              <ShieldCheck className="h-3.5 w-3.5" />
              <span>School-Scoped RLS Active</span>
            </div>
          )}
          <button
            type="button"
            onClick={onLogout}
            className="flex w-full items-center gap-2 rounded-lg border border-slate-200 px-2.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <LogOut className="h-3.5 w-3.5 shrink-0" />
            {!collapsed && <span>Sign Out</span>}
          </button>
        </div>
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <div
            className="fixed inset-0 bg-slate-900/40"
            onClick={() => setMobileOpen(false)}
          />
          <div className="relative z-10 flex w-72 flex-col bg-white shadow-xl">
            <div className="flex h-16 items-center justify-between border-b border-slate-200 px-4">
              <div>
                <p className="text-sm font-bold text-[#163D91]">
                  PS10 Control Centre
                </p>
                <p className="text-[11px] text-[#64748B]">{schoolName}</p>
              </div>
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                aria-label="Close navigation menu"
                className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            {renderNav(true)}
            <div className="border-t border-slate-200 p-4">
              <button
                type="button"
                onClick={onLogout}
                className="flex w-full items-center justify-center gap-2 rounded-lg border border-slate-200 px-3 py-2 text-sm font-medium text-slate-700"
              >
                <LogOut className="h-4 w-4" />
                Sign Out
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between border-b border-slate-200 bg-white/95 px-4 backdrop-blur md:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              className="rounded-md p-2 text-slate-600 hover:bg-slate-100 md:hidden"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div>
              <h1 className="text-base font-semibold text-slate-900 md:text-lg">
                Intelligent Transportation Control Centre
              </h1>
              <p className="hidden text-xs text-slate-500 sm:block">
                Parent Bus Arrival &amp; Delay Prediction Portal · Synthetic Simulation Environment
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <div className="hidden items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs font-medium text-slate-700 sm:flex">
              <Clock className="h-3.5 w-3.5 text-[#2563EB]" />
              <span className="tabular-nums">{formatIstClock(now)} IST</span>
            </div>
            {adminEmail && (
              <div className="hidden items-center gap-1.5 rounded-lg bg-blue-50 px-2.5 py-1.5 text-xs font-medium text-[#163D91] lg:flex">
                <Activity className="h-3.5 w-3.5" />
                <span>{adminEmail}</span>
              </div>
            )}
          </div>
        </header>

        <main className="flex-1 p-4 md:p-6">{children}</main>
      </div>
    </div>
  );
}
