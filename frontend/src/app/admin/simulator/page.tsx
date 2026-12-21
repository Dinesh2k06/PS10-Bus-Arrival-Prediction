"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { Ps10Logo } from "@/components/Ps10Logo";
import { ThemeToggle } from "@/components/ThemeToggle";
import { ConfirmationDialog } from "@/components/ui";
import {
  ApiError,
  apiFetch,
  type DemoScenarioResult,
  type GpsIngestResult,
  type GpsRecordItem,
  type GpsTestCaseType,
  type SimBusOverview,
  type SimulationMode,
  type TrafficCondition,
  type UserProfile,
} from "@/lib/api-client";

export default function AdminSimulatorPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [selectedBusId, setSelectedBusId] = useState<string | null>(null);
  const [selectedScheduleByBus, setSelectedScheduleByBus] = useState<
    Record<string, string>
  >({});
  const [simulationMode, setSimulationMode] =
    useState<SimulationMode>("DEMONSTRATION");
  const [speedInput, setSpeedInput] = useState<number>(35);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [pendingScenario, setPendingScenario] = useState<string | null>(null);

  const scenarioMutation = useMutation({
    mutationFn: ({
      scenario,
      confirmOverride,
    }: {
      scenario: string;
      confirmOverride: boolean;
    }) =>
      apiFetch<DemoScenarioResult>(
        `/api/v1/admin/simulator/scenarios/${scenario}`,
        {
          method: "POST",
          body: JSON.stringify({
            confirm_override: confirmOverride,
            bus_id: selectedBusId,
          }),
        }
      ),
    onSuccess: (res) => {
      setPendingScenario(null);
      setFeedback(
        `Scenario "${res.scenario}" completed (${res.steps_executed} GPS steps across ${res.affected_buses.join(", ")}).`
      );
      queryClient.invalidateQueries({ queryKey: ["admin", "simulator", "buses"] });
      queryClient.invalidateQueries({ queryKey: ["admin", "fleet"] });
    },
    onError: (err, vars) => {
      if (err instanceof ApiError && err.status === 409) {
        setPendingScenario(vars.scenario);
      } else {
        setFeedback(err instanceof Error ? err.message : "Scenario failed.");
      }
    },
  });

  const meQuery = useQuery({
    queryKey: ["auth", "me"],
    queryFn: () => apiFetch<UserProfile>("/api/v1/auth/me"),
    retry: false,
  });

  useEffect(() => {
    if (meQuery.isError) {
      router.replace("/login");
    } else if (meQuery.data && meQuery.data.role !== "ADMIN") {
      router.replace("/parent");
    }
  }, [meQuery.isError, meQuery.data, router]);

  const isAdmin = meQuery.data?.role === "ADMIN";

  const busesQuery = useQuery({
    queryKey: ["admin", "simulator", "buses"],
    queryFn: () => apiFetch<SimBusOverview[]>("/api/v1/admin/simulator/buses"),
    enabled: isAdmin,
    refetchInterval: (query) => (query.state.error ? false : 4000),
  });

  const buses = useMemo(() => busesQuery.data ?? [], [busesQuery.data]);
  const activeBus =
    buses.find((b) => b.bus_id === selectedBusId) ?? buses[0] ?? null;

  useEffect(() => {
    if (buses.length > 0 && !selectedBusId) {
      setSelectedBusId(buses[0].bus_id);
    }
  }, [buses, selectedBusId]);

  const historyQuery = useQuery({
    queryKey: ["admin", "simulator", "history", activeBus?.active_trip_id],
    queryFn: () =>
      apiFetch<GpsRecordItem[]>(
        `/api/v1/admin/simulator/trips/${activeBus?.active_trip_id}/gps-history?limit=20`
      ),
    enabled: isAdmin && Boolean(activeBus?.active_trip_id),
    refetchInterval: (query) => (query.state.error ? false : 4000),
  });

  const refreshAll = () => {
    void queryClient.invalidateQueries({ queryKey: ["admin", "simulator"] });
  };

  const startTripMutation = useMutation({
    mutationFn: ({
      scheduleId,
      mode,
    }: {
      scheduleId: string;
      mode: SimulationMode;
    }) =>
      apiFetch("/api/v1/admin/simulator/trips/start", {
        method: "POST",
        body: JSON.stringify({
          schedule_id: scheduleId,
          simulation_mode: mode,
        }),
      }),
    onSuccess: () => {
      setFeedback(`Simulated trip started in ${simulationMode} mode.`);
      refreshAll();
    },
    onError: (e: Error) => setFeedback(e.message),
  });

  const stepMutation = useMutation({
    mutationFn: (busId: string) =>
      apiFetch(`/api/v1/admin/simulator/buses/${busId}/step`, {
        method: "POST",
      }),
    onSuccess: () => {
      setFeedback("Advanced bus by 10 seconds.");
      refreshAll();
    },
    onError: (e: Error) => setFeedback(e.message),
  });

  const controlsMutation = useMutation({
    mutationFn: (vars: {
      busId: string;
      body: {
        paused?: boolean;
        target_speed_kmh?: number;
        traffic?: TrafficCondition;
        gps_connected?: boolean;
      };
    }) =>
      apiFetch(`/api/v1/admin/simulator/buses/${vars.busId}/controls`, {
        method: "PATCH",
        body: JSON.stringify(vars.body),
      }),
    onSuccess: () => {
      setFeedback("Simulator controls updated.");
      refreshAll();
    },
    onError: (e: Error) => setFeedback(e.message),
  });

  const injectMutation = useMutation({
    mutationFn: (vars: { busId: string; testCase: GpsTestCaseType }) =>
      apiFetch<GpsIngestResult>(
        `/api/v1/admin/simulator/buses/${vars.busId}/inject-test`,
        {
          method: "POST",
          body: JSON.stringify({ test_case: vars.testCase }),
        }
      ),
    onSuccess: (res) => {
      setFeedback(
        `Test injection result: ${res.status}${res.rejection_reason ? ` (${res.rejection_reason})` : ""}`
      );
      refreshAll();
    },
    onError: (e: Error) => setFeedback(`Test injection error: ${e.message}`),
  });

  const tripActionMutation = useMutation({
    mutationFn: (vars: { tripId: string; action: "complete" | "cancel" }) =>
      apiFetch(
        `/api/v1/admin/simulator/trips/${vars.tripId}/${vars.action}`,
        { method: "POST" }
      ),
    onSuccess: (_, vars) => {
      setFeedback(`Trip ${vars.action}d.`);
      refreshAll();
    },
    onError: (e: Error) => setFeedback(e.message),
  });

  if (meQuery.isLoading || !meQuery.data || !isAdmin) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-[#F8FAFC] text-[#475569] dark:bg-[#0B1220] dark:text-[#CBD5E1]">
        <p className="text-sm font-medium">Verifying admin session...</p>
      </main>
    );
  }

  const selectedScheduleId =
    (activeBus && selectedScheduleByBus[activeBus.bus_id]) ||
    activeBus?.schedules[0]?.id ||
    "";

  return (
    <main
      id="main-content"
      className="min-h-screen bg-[#F8FAFC] text-[#0F172A] dark:bg-[#0B1220] dark:text-[#F1F5F9]"
    >
      <div className="mx-auto max-w-6xl px-4 py-6 sm:px-6 sm:py-8">
        <header className="mb-6 flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-xs dark:border-[#29384D] dark:bg-[#111C2E]">
          <div className="space-y-1">
            <Ps10Logo />
            <h1 className="text-xl font-bold text-[#0F172A] dark:text-[#F1F5F9]">
              Interactive 5-Bus GPS Simulator &amp; Scenarios
            </h1>
            <p className="text-xs text-[#64748B] dark:text-[#94A3B8]">
              Synthetic Coimbatore corridors · 10-second live ticks · Controlled
              failure &amp; validation testing
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2.5">
            <ThemeToggle compact />
            <Link
              href="/admin"
              className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-[#0F172A] hover:bg-slate-50 dark:border-[#29384D] dark:bg-[#18263B] dark:text-[#F1F5F9] dark:hover:bg-[#21334E]"
            >
              &larr; Back to Control Centre
            </Link>
          </div>
        </header>

        {feedback && (
          <div className="mb-6 rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm text-[#0F172A] shadow-xs dark:border-[#29384D] dark:bg-[#111C2E] dark:text-[#F1F5F9]">
            {feedback}
          </div>
        )}

        <ConfirmationDialog
          open={Boolean(pendingScenario)}
          title={`Override active trip for ${pendingScenario ?? "scenario"}?`}
          description="An active trip is already running on the target bus. Confirming will cancel the active trip before starting this demonstration scenario."
          confirmLabel="Confirm Override"
          onCancel={() => setPendingScenario(null)}
          onConfirm={() => {
            if (pendingScenario) {
              scenarioMutation.mutate({
                scenario: pendingScenario,
                confirmOverride: true,
              });
            }
          }}
        />

        <section className="mb-6 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm dark:border-[#29384D] dark:bg-[#111C2E]">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-slate-900 dark:text-[#F1F5F9]">
                Predefined Demonstration Scenarios (DEMONSTRATION Mode)
              </h2>
              <p className="text-xs text-slate-500 dark:text-[#94A3B8]">
                Repeatable end-to-end scenarios using standard GPS ingestion, ETA prediction, and event pipelines.
              </p>
            </div>
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            {[
              { id: "normal_journey", label: "1. Normal Journey" },
              { id: "heavy_traffic", label: "2. Heavy Traffic" },
              { id: "gps_failure", label: "3. GPS Signal Failure" },
              { id: "gps_recovery", label: "4. GPS Recovery" },
              { id: "approaching_stop", label: "5. Approaching Stop" },
              { id: "journey_completion", label: "6. Journey Completion" },
              { id: "multi_bus", label: "7. Multi-Bus Operation" },
            ].map((sc) => (
              <button
                key={sc.id}
                type="button"
                disabled={scenarioMutation.isPending}
                onClick={() =>
                  scenarioMutation.mutate({
                    scenario: sc.id,
                    confirmOverride: false,
                  })
                }
                className="rounded-lg border border-blue-200 bg-blue-50 px-3 py-1.5 text-xs font-semibold text-[#163D91] hover:bg-blue-100 disabled:opacity-50 dark:border-blue-800/70 dark:bg-[#18263B] dark:text-[#60A5FA] dark:hover:bg-[#21334E]"
              >
                {sc.label}
              </button>
            ))}
          </div>
        </section>

        <section className="mb-6 grid gap-3 sm:grid-cols-5">
          {buses.map((bus) => {
            const isSelected = activeBus?.bus_id === bus.bus_id;
            const badge = !bus.active_trip_id
              ? "IDLE"
              : !bus.sim_state?.gps_connected
                ? "GPS OFF"
                : bus.sim_state?.paused
                  ? "PAUSED"
                  : "ACTIVE";

            return (
              <button
                key={bus.bus_id}
                type="button"
                onClick={() => setSelectedBusId(bus.bus_id)}
                className={`rounded-xl border p-4 text-left transition ${
                  isSelected
                    ? "border-[#2563EB] bg-[#2563EB] text-white dark:border-[#2563EB] dark:bg-[#2563EB]"
                    : "border-slate-200 bg-white text-slate-900 hover:border-slate-400 dark:border-[#29384D] dark:bg-[#111C2E] dark:text-[#F1F5F9] dark:hover:border-[#3B5272]"
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="font-bold">{bus.bus_code}</span>
                  <span
                    className={`rounded px-2 py-0.5 text-[10px] font-semibold ${
                      isSelected
                        ? "bg-white/20 text-white"
                        : "bg-slate-100 text-slate-700 dark:bg-[#18263B] dark:text-[#CBD5E1]"
                    }`}
                  >
                    {badge}
                  </span>
                </div>
                <p
                  className={`mt-1 text-xs ${
                    isSelected ? "text-blue-100" : "text-slate-500 dark:text-[#94A3B8]"
                  }`}
                >
                  {bus.registration_no}
                </p>
              </button>
            );
          })}
        </section>

        {activeBus && (
          <div className="grid gap-6 lg:grid-cols-2">
            <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-[#29384D] dark:bg-[#111C2E]">
              <h2 className="mb-4 text-lg font-semibold text-[#0F172A] dark:text-[#F1F5F9]">
                {activeBus.bus_code} Controls
              </h2>

              {!activeBus.active_trip_id ? (
                <div className="space-y-4">
                  <div>
                    <label className="block text-xs font-medium text-slate-600 dark:text-[#CBD5E1] uppercase">
                      Select Route &amp; Schedule
                    </label>
                    <select
                      value={selectedScheduleId}
                      onChange={(e) =>
                        setSelectedScheduleByBus((prev) => ({
                          ...prev,
                          [activeBus.bus_id]: e.target.value,
                        }))
                      }
                      className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-[#0F172A] dark:border-[#29384D] dark:bg-[#18263B] dark:text-[#F1F5F9]"
                    >
                      {activeBus.schedules.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.schedule_code} · {s.shift} · {s.route_name}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-slate-600 dark:text-[#CBD5E1] uppercase">
                      Simulation Mode
                    </label>
                    <select
                      value={simulationMode}
                      onChange={(e) =>
                        setSimulationMode(e.target.value as SimulationMode)
                      }
                      className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-[#0F172A] dark:border-[#29384D] dark:bg-[#18263B] dark:text-[#F1F5F9]"
                    >
                      <option value="DEMONSTRATION">
                        DEMONSTRATION (Shift schedule to current time)
                      </option>
                      <option value="REAL_TIME">
                        REAL_TIME (Keep actual school schedule)
                      </option>
                    </select>
                  </div>
                  <button
                    type="button"
                    disabled={!selectedScheduleId || startTripMutation.isPending}
                    onClick={() =>
                      startTripMutation.mutate({
                        scheduleId: selectedScheduleId,
                        mode: simulationMode,
                      })
                    }
                    className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-700 disabled:opacity-60"
                  >
                    {startTripMutation.isPending
                      ? "Starting..."
                      : "Start Simulated Trip"}
                  </button>
                </div>
              ) : (
                <div className="space-y-4">
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => stepMutation.mutate(activeBus.bus_id)}
                      className="rounded-lg bg-[#2563EB] px-3 py-2 text-xs font-medium text-white hover:bg-[#1D4ED8]"
                    >
                      Step +10s
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        controlsMutation.mutate({
                          busId: activeBus.bus_id,
                          body: { paused: !activeBus.sim_state?.paused },
                        })
                      }
                      className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-[#0F172A] hover:bg-slate-50 dark:border-[#29384D] dark:bg-[#18263B] dark:text-[#F1F5F9] dark:hover:bg-[#21334E]"
                    >
                      {activeBus.sim_state?.paused
                        ? "Resume Movement"
                        : "Pause Movement"}
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        controlsMutation.mutate({
                          busId: activeBus.bus_id,
                          body: {
                            gps_connected: !activeBus.sim_state?.gps_connected,
                          },
                        })
                      }
                      className={`rounded-lg px-3 py-2 text-xs font-medium text-white ${
                        activeBus.sim_state?.gps_connected
                          ? "bg-amber-600 hover:bg-amber-700"
                          : "bg-emerald-600 hover:bg-emerald-700"
                      }`}
                    >
                      {activeBus.sim_state?.gps_connected
                        ? "Disconnect GPS"
                        : `Reconnect GPS (${activeBus.sim_state?.buffered_count ?? 0} buffered)`}
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        tripActionMutation.mutate({
                          tripId: activeBus.active_trip_id!,
                          action: "complete",
                        })
                      }
                      className="rounded-lg border border-emerald-300 px-3 py-2 text-xs font-medium text-emerald-700 hover:bg-emerald-50 dark:border-emerald-800 dark:bg-emerald-950/30 dark:text-emerald-300 dark:hover:bg-emerald-950/60"
                    >
                      Complete Trip
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        tripActionMutation.mutate({
                          tripId: activeBus.active_trip_id!,
                          action: "cancel",
                        })
                      }
                      className="rounded-lg border border-rose-300 px-3 py-2 text-xs font-medium text-rose-700 hover:bg-rose-50 dark:border-rose-800 dark:bg-rose-950/30 dark:text-rose-300 dark:hover:bg-rose-950/60"
                    >
                      Cancel Trip
                    </button>
                  </div>

                  <div className="grid gap-3 sm:grid-cols-2">
                    <div>
                      <label className="block text-xs font-medium text-slate-600 dark:text-[#CBD5E1]">
                        Synthetic Traffic Condition
                      </label>
                      <div className="mt-1 flex gap-2">
                        {(["NORMAL", "MODERATE", "HEAVY"] as TrafficCondition[]).map(
                          (t) => (
                            <button
                              key={t}
                              type="button"
                              onClick={() =>
                                controlsMutation.mutate({
                                  busId: activeBus.bus_id,
                                  body: { traffic: t },
                                })
                              }
                              className={`rounded-md px-2.5 py-1 text-xs font-medium ${
                                activeBus.sim_state?.traffic === t
                                  ? "bg-[#2563EB] text-white"
                                  : "border border-slate-300 bg-white text-slate-700 hover:bg-slate-50 dark:border-[#29384D] dark:bg-[#18263B] dark:text-[#CBD5E1] dark:hover:bg-[#21334E]"
                              }`}
                            >
                              {t}
                            </button>
                          )
                        )}
                      </div>
                    </div>

                    <div>
                      <label className="block text-xs font-medium text-slate-600 dark:text-[#CBD5E1]">
                        Target Speed (km/h)
                      </label>
                      <div className="mt-1 flex gap-2">
                        <input
                          type="number"
                          min={0}
                          max={110}
                          value={speedInput}
                          onChange={(e) =>
                            setSpeedInput(Number(e.target.value))
                          }
                          className="w-24 rounded-md border border-slate-300 bg-white px-2 py-1 text-xs text-[#0F172A] dark:border-[#29384D] dark:bg-[#18263B] dark:text-[#F1F5F9]"
                        />
                        <button
                          type="button"
                          onClick={() =>
                            controlsMutation.mutate({
                              busId: activeBus.bus_id,
                              body: { target_speed_kmh: speedInput },
                            })
                          }
                          className="rounded-md bg-[#163D91] px-3 py-1 text-xs font-medium text-white hover:bg-[#2563EB]"
                        >
                          Apply
                        </button>
                      </div>
                    </div>
                  </div>

                  <div>
                    <p className="mb-1 text-xs font-medium text-slate-600 dark:text-[#CBD5E1]">
                      Controlled Synthetic GPS Test Injection
                    </p>
                    <div className="flex flex-wrap gap-2">
                      {(
                        [
                          ["INVALID_COORDS", "Invalid Coords"],
                          ["IMPLAUSIBLE_JUMP", "Implausible Jump"],
                          ["DELAYED_LATE", "Delayed/Late"],
                          ["DUPLICATE", "Duplicate"],
                          ["CONFLICTING_DUPLICATE", "Conflicting Dup"],
                        ] as [GpsTestCaseType, string][]
                      ).map(([code, label]) => (
                        <button
                          key={code}
                          type="button"
                          onClick={() =>
                            injectMutation.mutate({
                              busId: activeBus.bus_id,
                              testCase: code,
                            })
                          }
                          className="rounded-md border border-slate-300 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100 dark:border-[#29384D] dark:bg-[#18263B] dark:text-[#CBD5E1] dark:hover:bg-[#21334E]"
                        >
                          {label}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
              )}
            </section>

            <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-[#29384D] dark:bg-[#111C2E]">
              <h2 className="mb-4 text-lg font-semibold text-[#0F172A] dark:text-[#F1F5F9]">
                Simulated vs. Latest Verified Location
              </h2>
              {!activeBus.active_trip_id ? (
                <p className="text-sm text-slate-500 dark:text-[#94A3B8]">
                  Start a trip for {activeBus.bus_code} to inspect live
                  telemetry.
                </p>
              ) : (
                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs text-[#0F172A] dark:border-[#29384D] dark:bg-[#18263B] dark:text-[#CBD5E1]">
                    <p className="font-semibold text-slate-800 dark:text-[#F1F5F9] uppercase">
                      Simulated Internal State
                    </p>
                    <p className="mt-2">
                      Coords: {activeBus.sim_state?.latitude.toFixed(5)},{" "}
                      {activeBus.sim_state?.longitude.toFixed(5)}
                    </p>
                    <p>
                      Speed: {activeBus.sim_state?.speed_kmh.toFixed(1)} km/h
                    </p>
                    <p>Next Seq: #{activeBus.sim_state?.sequence_number}</p>
                    <p>
                      GPS Connected:{" "}
                      {activeBus.sim_state?.gps_connected ? "Yes" : "No (Buffering)"}
                    </p>
                    <p>
                      Buffered: {activeBus.sim_state?.buffered_count ?? 0}
                    </p>
                  </div>

                  <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs text-[#0F172A] dark:border-[#29384D] dark:bg-[#18263B] dark:text-[#CBD5E1]">
                    <p className="font-semibold text-slate-800 dark:text-[#F1F5F9] uppercase">
                      Latest Verified GPS (Parent View)
                    </p>
                    {activeBus.latest_verified_gps ? (
                      <>
                        <p className="mt-2">
                          Coords:{" "}
                          {activeBus.latest_verified_gps.latitude.toFixed(5)},{" "}
                          {activeBus.latest_verified_gps.longitude.toFixed(5)}
                        </p>
                        <p>
                          Speed:{" "}
                          {activeBus.latest_verified_gps.speed_kmh.toFixed(1)}{" "}
                          km/h
                        </p>
                        <p>
                          Seq: #{activeBus.latest_verified_gps.sequence_number}
                        </p>
                        <p>
                          Freshness: {activeBus.latest_verified_gps.freshness}
                        </p>
                        <p>
                          Obs Time:{" "}
                          {new Date(
                            activeBus.latest_verified_gps.recorded_at
                          ).toLocaleTimeString()}
                        </p>
                      </>
                    ) : (
                      <p className="mt-2 text-slate-500 dark:text-[#94A3B8]">
                        No verified GPS accepted yet.
                      </p>
                    )}
                  </div>
                </div>
              )}
            </section>
          </div>
        )}

        {activeBus?.active_trip_id && (
          <section className="mt-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-[#29384D] dark:bg-[#111C2E]">
            <h2 className="mb-4 text-lg font-semibold text-[#0F172A] dark:text-[#F1F5F9]">
              Recent GPS History &amp; Validation Outcomes
            </h2>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 text-slate-500 dark:border-[#29384D] dark:text-[#94A3B8] uppercase">
                  <tr>
                    <th className="py-2">Seq</th>
                    <th className="py-2">Status</th>
                    <th className="py-2">Lat / Lon</th>
                    <th className="py-2">Speed</th>
                    <th className="py-2">Observed</th>
                    <th className="py-2">Reason</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-[#29384D] text-[#0F172A] dark:text-[#CBD5E1]">
                  {(historyQuery.data ?? []).map((row) => (
                    <tr key={row.id}>
                      <td className="py-2 font-medium">
                        #{row.sequence_number}
                      </td>
                      <td className="py-2">
                        <span
                          className={`rounded px-2 py-0.5 font-semibold ${
                            row.validation_status === "ACCEPTED"
                              ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300"
                              : "bg-rose-100 text-rose-800 dark:bg-rose-950/60 dark:text-rose-300"
                          }`}
                        >
                          {row.validation_status}
                        </span>
                      </td>
                      <td className="py-2">
                        {row.latitude.toFixed(5)}, {row.longitude.toFixed(5)}
                      </td>
                      <td className="py-2">{row.speed_kmh.toFixed(1)} km/h</td>
                      <td className="py-2">
                        {new Date(row.recorded_at).toLocaleTimeString()}
                      </td>
                      <td className="py-2 text-slate-500 dark:text-[#94A3B8]">
                        {row.rejection_reason ?? "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}
      </div>
    </main>
  );
}
