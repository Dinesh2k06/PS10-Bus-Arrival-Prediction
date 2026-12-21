"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Ps10Logo } from "@/components/Ps10Logo";
import { ThemeToggle } from "@/components/ThemeToggle";
import { getApiBaseUrl } from "@/lib/api-client";

type StatusState = "checking" | "connected" | "unavailable";

interface DependencyCheck {
  status: string;
  detail: string;
}

interface ReadinessPayload {
  status: string;
  checks: {
    postgres: DependencyCheck;
    redis: DependencyCheck;
  };
}

interface SystemStatus {
  backend: StatusState;
  backendDetail: string;
  postgres: StatusState;
  postgresDetail: string;
  redis: StatusState;
  redisDetail: string;
  lastChecked: string | null;
}

function StatusBadge({ state }: { state: StatusState }) {
  const styles: Record<StatusState, string> = {
    checking: "bg-amber-100 text-amber-800 border-amber-200",
    connected: "bg-emerald-100 text-emerald-800 border-emerald-200",
    unavailable: "bg-rose-100 text-rose-800 border-rose-200",
  };

  const labels: Record<StatusState, string> = {
    checking: "Checking",
    connected: "Connected",
    unavailable: "Unavailable",
  };

  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium ${styles[state]}`}
    >
      {labels[state]}
    </span>
  );
}

export default function HomePage() {
  const [apiBaseUrl, setApiBaseUrl] = useState("http://127.0.0.1:8000");

  useEffect(() => {
    setApiBaseUrl(getApiBaseUrl());
  }, []);

  const [status, setStatus] = useState<SystemStatus>({
    backend: "checking",
    backendDetail: "Verifying FastAPI liveness...",
    postgres: "checking",
    postgresDetail: "Verifying PostgreSQL connection...",
    redis: "checking",
    redisDetail: "Verifying Redis connection...",
    lastChecked: null,
  });

  const checkConnectivity = useCallback(async () => {
    setStatus((prev) => ({
      ...prev,
      backend: "checking",
      postgres: "checking",
      redis: "checking",
    }));

    let backendState: StatusState = "unavailable";
    let backendDetail = "Unable to reach backend API";
    let postgresState: StatusState = "unavailable";
    let postgresDetail = "Readiness check not reached";
    let redisState: StatusState = "unavailable";
    let redisDetail = "Readiness check not reached";

    const baseUrl = getApiBaseUrl();

    try {
      const healthRes = await fetch(`${baseUrl}/api/v1/health`, {
        cache: "no-store",
      });
      if (healthRes.ok) {
        const data = (await healthRes.json()) as {
          status: string;
          version: string;
          environment: string;
        };
        backendState = "connected";
        backendDetail = `API v${data.version} (${data.environment})`;
      } else {
        backendDetail = `HTTP ${healthRes.status}`;
      }
    } catch {
      backendDetail = `Cannot reach ${baseUrl}`;
    }

    try {
      const readyRes = await fetch(`${baseUrl}/api/v1/health/ready`, {
        cache: "no-store",
      });
      const readyData = (await readyRes.json()) as ReadinessPayload;

      if (readyData?.checks?.postgres) {
        postgresState =
          readyData.checks.postgres.status === "up"
            ? "connected"
            : "unavailable";
        postgresDetail = readyData.checks.postgres.detail;
      }

      if (readyData?.checks?.redis) {
        redisState =
          readyData.checks.redis.status === "up" ? "connected" : "unavailable";
        redisDetail = readyData.checks.redis.detail;
      }
    } catch {
      if (backendState === "unavailable") {
        postgresDetail = "Backend API offline";
        redisDetail = "Backend API offline";
      }
    }

    setStatus({
      backend: backendState,
      backendDetail,
      postgres: postgresState,
      postgresDetail,
      redis: redisState,
      redisDetail,
      lastChecked: new Date().toLocaleTimeString(),
    });
  }, []);

  useEffect(() => {
    void checkConnectivity();
  }, [checkConnectivity]);

  return (
    <main
      id="main-content"
      className="min-h-screen bg-[#F8FAFC] text-[#0F172A] dark:bg-[#0B1220] dark:text-[#F1F5F9]"
    >
      <div className="mx-auto max-w-4xl px-4 py-10 sm:px-6">
        <header className="mb-8 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs sm:p-8 dark:border-[#29384D] dark:bg-[#111C2E]">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <Ps10Logo showTagline />
            <ThemeToggle compact />
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-[#0F172A] sm:text-3xl dark:text-[#F1F5F9]">
            Parent Bus Arrival &amp; Delay Prediction Portal
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-[#64748B] dark:text-[#94A3B8]">
            Integrated school transportation platform for simulated live bus
            tracking, stop-specific LightGBM ETAs, delay alerts, and historical
            segment-speed fallback.
          </p>
          <div className="mt-5 flex flex-wrap gap-3">
            <Link
              href="/login"
              className="rounded-xl bg-[#2563EB] px-4 py-2 text-sm font-semibold text-white transition hover:bg-[#163D91]"
            >
              Portal Sign In
            </Link>
          </div>
        </header>

        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs sm:p-8 dark:border-[#29384D] dark:bg-[#111C2E]">
          <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
            <div>
              <h2 className="text-lg font-semibold text-slate-900">
                System Connectivity Status
              </h2>
              <p className="text-sm text-slate-500">
                Target API:{" "}
                <code className="rounded bg-slate-100 px-1.5 py-0.5 text-xs text-slate-800">
                  {apiBaseUrl}
                </code>
                {status.lastChecked
                  ? ` · Last checked at ${status.lastChecked}`
                  : ""}
              </p>
            </div>
            <button
              type="button"
              onClick={() => void checkConnectivity()}
              className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white transition hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-slate-500 focus:ring-offset-2"
            >
              Re-check Status
            </button>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 dark:border-[#29384D] dark:bg-[#18263B]">
              <div className="flex items-center justify-between">
                <span className="text-sm font-semibold text-slate-800 dark:text-[#F1F5F9]">
                  Frontend (Next.js)
                </span>
                <StatusBadge state="connected" />
              </div>
              <p className="mt-2 text-xs text-slate-600 dark:text-[#94A3B8]">
                App Router active · Day 1 foundation UI
              </p>
            </div>

            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 dark:border-[#29384D] dark:bg-[#18263B]">
              <div className="flex items-center justify-between">
                <span className="text-sm font-semibold text-slate-800 dark:text-[#F1F5F9]">
                  Backend (FastAPI)
                </span>
                <StatusBadge state={status.backend} />
              </div>
              <p className="mt-2 text-xs text-slate-600 dark:text-[#94A3B8]">
                {status.backendDetail}
              </p>
            </div>

            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 dark:border-[#29384D] dark:bg-[#18263B]">
              <div className="flex items-center justify-between">
                <span className="text-sm font-semibold text-slate-800 dark:text-[#F1F5F9]">
                  Database (PostgreSQL)
                </span>
                <StatusBadge state={status.postgres} />
              </div>
              <p className="mt-2 text-xs text-slate-600 dark:text-[#94A3B8]">
                {status.postgresDetail}
              </p>
            </div>

            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 dark:border-[#29384D] dark:bg-[#18263B]">
              <div className="flex items-center justify-between">
                <span className="text-sm font-semibold text-slate-800 dark:text-[#F1F5F9]">
                  Cache &amp; Broker (Redis)
                </span>
                <StatusBadge state={status.redis} />
              </div>
              <p className="mt-2 text-xs text-slate-600 dark:text-[#94A3B8]">
                {status.redisDetail}
              </p>
            </div>
          </div>
        </section>
      </div>
    </main>
  );
}
