"use client";

import type { ReactNode } from "react";
import { Bell, Bus, Home, Languages, LogOut, Route, User } from "lucide-react";
import type { Locale, TranslationDict } from "@/lib/i18n";

export type ParentTab = "home" | "journey" | "notifications" | "profile";

interface ParentAppShellProps {
  activeTab: ParentTab;
  onTabChange: (tab: ParentTab) => void;
  locale: Locale;
  onToggleLocale: () => void;
  t: TranslationDict;
  unreadCount: number;
  userName: string;
  onLogout: () => void;
  loggingOut: boolean;
  children: ReactNode;
}

export default function ParentAppShell({
  activeTab,
  onTabChange,
  locale,
  onToggleLocale,
  t,
  unreadCount,
  userName,
  onLogout,
  loggingOut,
  children,
}: ParentAppShellProps) {
  const navItems: Array<{
    id: ParentTab;
    label: string;
    icon: typeof Home;
    badge?: number;
  }> = [
    { id: "home", label: t.navHome, icon: Home },
    { id: "journey", label: t.navJourney, icon: Route },
    {
      id: "notifications",
      label: t.navNotifications,
      icon: Bell,
      badge: unreadCount,
    },
    { id: "profile", label: t.navProfile, icon: User },
  ];

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-[#0F172A]">
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur-xs">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#2563EB] text-white">
              <Bus className="h-5 w-5" aria-hidden="true" />
            </div>
            <div className="min-w-0">
              <p className="truncate text-sm font-bold text-[#0F172A]">
                {t.appShortName}
              </p>
              <p className="truncate text-xs text-[#64748B]">
                {t.schoolName} · {userName}
              </p>
            </div>
          </div>

          <nav
            aria-label="Primary parent navigation"
            className="hidden items-center gap-1 md:flex"
          >
            {navItems.map((item) => {
              const Icon = item.icon;
              const isActive = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => onTabChange(item.id)}
                  aria-current={isActive ? "page" : undefined}
                  className={`relative inline-flex items-center gap-2 rounded-xl px-3.5 py-2 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB] ${
                    isActive
                      ? "bg-[#2563EB] text-white"
                      : "text-[#64748B] hover:bg-slate-100 hover:text-[#0F172A]"
                  }`}
                >
                  <Icon className="h-4 w-4" aria-hidden="true" />
                  <span>{item.label}</span>
                  {item.badge !== undefined && item.badge > 0 && (
                    <span
                      className={`rounded-full px-1.5 py-0.5 text-[11px] font-bold leading-none ${
                        isActive
                          ? "bg-white text-[#163D91]"
                          : "bg-[#2563EB] text-white"
                      }`}
                    >
                      {item.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>

          <div className="flex shrink-0 items-center gap-2">
            <button
              type="button"
              onClick={onToggleLocale}
              aria-label={`Switch language (${locale === "en" ? "Tamil" : "English"})`}
              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-[#0F172A] hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]"
            >
              <Languages className="h-3.5 w-3.5 text-[#2563EB]" aria-hidden="true" />
              <span>{locale === "en" ? "தமிழ்" : "EN"}</span>
            </button>
            <button
              type="button"
              onClick={onLogout}
              disabled={loggingOut}
              aria-label={t.signOut}
              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-[#0F172A] hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB] disabled:opacity-50"
            >
              <LogOut className="h-3.5 w-3.5 text-[#64748B]" aria-hidden="true" />
              <span className="hidden sm:inline">
                {loggingOut ? t.signingOut : t.signOut}
              </span>
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 pb-24 pt-5 sm:px-6 md:pb-10">
        {children}
      </main>

      <nav
        aria-label="Mobile parent navigation"
        className="fixed bottom-0 left-0 right-0 z-30 border-t border-slate-200 bg-white md:hidden"
      >
        <div className="grid grid-cols-4">
          {navItems.map((item) => {
            const Icon = item.icon;
            const isActive = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onTabChange(item.id)}
                aria-current={isActive ? "page" : undefined}
                className={`relative flex min-h-[56px] flex-col items-center justify-center gap-1 px-1 py-2 text-[11px] font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#2563EB] ${
                  isActive ? "text-[#2563EB]" : "text-[#64748B]"
                }`}
              >
                <div className="relative">
                  <Icon className="h-5 w-5" aria-hidden="true" />
                  {item.badge !== undefined && item.badge > 0 && (
                    <span className="absolute -right-2.5 -top-1.5 rounded-full bg-[#DC2626] px-1.5 py-0.2 text-[10px] font-bold text-white">
                      {item.badge}
                    </span>
                  )}
                </div>
                <span className="truncate max-w-full">{item.label}</span>
              </button>
            );
          })}
        </div>
      </nav>
    </div>
  );
}
