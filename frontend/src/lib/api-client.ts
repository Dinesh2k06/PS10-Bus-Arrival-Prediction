import type { components } from "./api-types";

export type UserProfile = components["schemas"]["UserProfileResponse"];
export type AuthStatus = components["schemas"]["AuthStatusResponse"];
export type LoginPayload = components["schemas"]["LoginRequest"];
export type AdminSummary = components["schemas"]["AdminSummaryOut"];
export type BusItem = components["schemas"]["BusOut"];
export type RouteItem = components["schemas"]["RouteOut"];
export type ScheduleItem = components["schemas"]["ScheduleOut"];
export type StudentAssignmentItem = components["schemas"]["StudentAssignmentOut"];
export type ParentChildItem = components["schemas"]["ParentChildOut"];
export type ParentAssignmentItem = components["schemas"]["ParentAssignmentOut"];
export type ActiveTripItem = components["schemas"]["ActiveTripOut"] & {
  simulation_mode?: SimulationMode;
};
export type DeletionRequestItem = components["schemas"]["DeletionRequestOut"];
export type DeletionRequestCreate = components["schemas"]["DeletionRequestCreate"];
export type SimBusOverview = components["schemas"]["SimBusOverviewOut"] & {
  simulation_mode?: SimulationMode | null;
};
export type SimInternalState = components["schemas"]["SimInternalStateOut"];
export type LatestGpsSnapshot = components["schemas"]["LatestGpsSnapshot"];
export type GpsRecordItem = components["schemas"]["GpsRecordOut"];
export type GpsIngestResult = components["schemas"]["GpsIngestResponse"];
export type SimulationMode = "REAL_TIME" | "DEMONSTRATION";
export type ParentTripContext = Omit<
  components["schemas"]["ParentTripContextOut"],
  "eta_text"
> & {
  simulation_mode?: SimulationMode;
  etas?: StopEtaPrediction[];
  server_time?: string | null;
};
export type GpsFreshness = components["schemas"]["GpsFreshness"];
export type TrafficCondition = components["schemas"]["TrafficCondition"];
export type GpsTestCaseType = components["schemas"]["GpsTestCaseType"];

export interface StopEtaPrediction {
  bus_id: string;
  trip_id: string;
  stop_id: string;
  stop_name?: string | null;
  stop_order?: number | null;
  scheduled_arrival?: string | null;
  predicted_arrival?: string | null;
  remaining_time_seconds?: number | null;
  observation_timestamp?: string | null;
  prediction_timestamp: string;
  gps_age_seconds?: number | null;
  data_freshness: string;
  prediction_method: string;
  model_version?: string | null;
  confidence: string;
  delay_minutes?: number | null;
  delay_flag?: boolean | null;
  is_estimate: boolean;
  is_approximate: boolean;
  awaiting_confirmation: boolean;
  arrived: boolean;
  actual_arrival?: string | null;
  event_id?: string | null;
  stop_lifecycle_status?: "UPCOMING" | "APPROACHING" | "ARRIVED_CONFIRMED" | "PASSED_UNCONFIRMED";
  eta_eligible?: boolean;
  passed_without_confirmation?: boolean;
  reconciled_from_gps_outage?: boolean;
  state_revision?: number;
}

export interface NotificationItem {
  id: string;
  event_id: string;
  trip_id: string;
  stop_id?: string | null;
  notification_type: string;
  message: string;
  student_ids?: string[] | null;
  student_names?: string[] | null;
  bus_code?: string | null;
  direction?: string | null;
  stop_name?: string | null;
  expected_arrival?: string | null;
  delay_minutes?: number | null;
  read_at?: string | null;
  delivery_status: string;
  created_at: string;
}

export interface NotificationListResponse {
  items: NotificationItem[];
  total: number;
  unread_count: number;
}

export interface UnreadCountResponse {
  unread_count: number;
}

export interface AdminEtaOverview {
  active_trips: Array<{
    trip_id: string;
    bus_id: string;
    freshness: string;
    age_seconds: number | null;
    prediction_method: string;
    model_version: string | null;
    next_stop_name: string | null;
    predicted_arrival: string | null;
    delay_minutes: number | null;
    delay_flag: boolean | null;
  }>;
  recent_events: Array<{
    id: string;
    logical_event_id: string;
    trip_id: string;
    stop_id: string | null;
    event_type: string;
    event_timestamp: string;
    payload: Record<string, unknown>;
  }>;
  outbox_counts: Record<string, number>;
  failed_outbox: Array<{
    id: string;
    event_id: string;
    attempt_count: number;
    last_error: string | null;
  }>;
}

export type AssistantQuickIntent =
  | "WHERE_IS_MY_BUS"
  | "WHEN_WILL_IT_ARRIVE"
  | "WHY_IS_IT_LATE"
  | "WHEN_SHOULD_I_GET_READY"
  | "WHY_IS_LOCATION_NOT_UPDATING"
  | "HAS_BUS_ARRIVED"
  | "WHAT_IS_NEXT_STOP";

export interface JourneyPointItem {
  point_id: string;
  point_type: "ORIGIN" | "PASSENGER_STOP" | "LANDMARK" | "DESTINATION";
  display_name: string;
  distance_along_route_m: number;
  scheduled_arrival?: string | null;
  predicted_arrival?: string | null;
  actual_arrival?: string | null;
  status: "UPCOMING" | "PASSED" | "ARRIVED" | "SKIPPED" | "UNKNOWN";
  is_assigned_stop: boolean;
}

export interface JourneyAssistantInfo {
  status_code: string;
  message_key: string;
  tamil_message_key: string;
  assistant_message: string;
  reason_code: string;
  updated_at: string;
  gps_freshness: string;
  is_delayed: boolean;
  delay_minutes?: number | null;
  prediction_available: boolean;
}

export interface SmartJourneyResponse {
  journey: {
    trip_id: string;
    bus_id: string;
    bus_code: string;
    route_code: string;
    route_name: string;
    journey_type: "MORNING_PICKUP" | "EVENING_DROPOFF";
    simulation_mode: string;
    trip_status: string;
    origin: string;
    destination: string;
    progress_percent: number;
    total_distance_m: number;
    distance_travelled_m: number;
    current_segment: number;
    current_speed_kmh?: number | null;
    recent_avg_speed_kmh?: number | null;
    last_gps_timestamp?: string | null;
    gps_freshness: string;
    assigned_stop_id?: string | null;
    remaining_distance_m?: number | null;
    stops_before_assigned_stop?: number | null;
    next_stop?: string | null;
    last_verified_stop?: string | null;
    last_passed_landmark?: string | null;
    next_landmark?: string | null;
    prediction_revision: string;
  };
  route_points: JourneyPointItem[];
  assistant: JourneyAssistantInfo;
  server_time: string;
}

export interface QuickQuestionAnswer {
  intent: AssistantQuickIntent;
  answer: string;
  message_key: string;
  tamil_message_key: string;
  updated_at: string;
}

const LAST_REFRESH_TS_KEY = "ps10_last_auth_refresh_ms";
const AUTH_NO_REFRESH_PATHS = new Set([
  "/api/v1/auth/login",
  "/api/v1/auth/refresh",
  "/api/v1/auth/activate",
]);

let inFlightRefresh: Promise<boolean> | null = null;
const sessionExpiredListeners = new Set<() => void>();

export function onSessionExpired(listener: () => void): () => void {
  sessionExpiredListeners.add(listener);
  return () => {
    sessionExpiredListeners.delete(listener);
  };
}

export function notifySessionExpired(): void {
  sessionExpiredListeners.forEach((listener) => listener());
}

export function getApiBaseUrl(): string {
  const configured =
    process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";
  if (typeof window === "undefined") {
    return configured;
  }
  try {
    const url = new URL(configured);
    if (
      (window.location.hostname === "127.0.0.1" ||
        window.location.hostname === "localhost") &&
      url.hostname !== window.location.hostname
    ) {
      url.hostname = window.location.hostname;
      return url.origin;
    }
  } catch {
    // keep configured URL
  }
  return configured;
}

export const API_BASE_URL = getApiBaseUrl();

function getCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie
    .split("; ")
    .find((row) => row.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.split("=")[1]) : null;
}

export function hasSessionCookieHint(): boolean {
  return Boolean(getCookie("ps10_csrf_token"));
}

async function performRefreshRequest(): Promise<boolean> {
  if (typeof window === "undefined") return false;
  if (!getCookie("ps10_csrf_token")) return false;

  const execute = async (): Promise<boolean> => {
    // Avoid redundant rotation if another browser tab refreshed within the last 2s
    try {
      const lastTs = Number(window.localStorage.getItem(LAST_REFRESH_TS_KEY) || "0");
      if (Date.now() - lastTs < 2000) {
        return true;
      }
    } catch {
      // ignore storage access issues
    }

    const headers = new Headers({ "Content-Type": "application/json" });
    const csrf = getCookie("ps10_csrf_token");
    if (csrf) {
      headers.set("X-CSRF-Token", csrf);
    }

    try {
      const res = await fetch(`${getApiBaseUrl()}/api/v1/auth/refresh`, {
        method: "POST",
        headers,
        credentials: "include",
        cache: "no-store",
      });
      if (!res.ok) {
        return false;
      }
      try {
        window.localStorage.setItem(LAST_REFRESH_TS_KEY, String(Date.now()));
      } catch {
        // ignore
      }
      return true;
    } catch {
      return false;
    }
  };

  if (typeof navigator !== "undefined" && "locks" in navigator && navigator.locks) {
    return navigator.locks.request("ps10-auth-refresh", execute);
  }
  return execute();
}

/**
 * Single-flight token refresh shared across concurrent requests in this tab
 * and serialized across browser tabs via Web Locks.
 */
export async function ensureFreshSession(): Promise<boolean> {
  if (inFlightRefresh) {
    return inFlightRefresh;
  }
  inFlightRefresh = performRefreshRequest().finally(() => {
    inFlightRefresh = null;
  });
  return inFlightRefresh;
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export interface ApiFetchOptions extends RequestInit {
  /** Override automatic retry on 401 after refresh (default: true for GET/HEAD, false for mutations). */
  retryOn401?: boolean;
  /** Internal guard to prevent infinite refresh loops. */
  _hasRetriedAfterRefresh?: boolean;
}

export async function apiFetch<T>(
  path: string,
  options: ApiFetchOptions = {}
): Promise<T> {
  const { retryOn401, _hasRetriedAfterRefresh = false, ...fetchInit } = options;
  const method = (fetchInit.method ?? "GET").toUpperCase();
  const headers = new Headers(fetchInit.headers);

  if (!headers.has("Content-Type") && !(fetchInit.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }

  if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
    const csrf = getCookie("ps10_csrf_token");
    if (csrf) {
      headers.set("X-CSRF-Token", csrf);
    }
  }

  const response = await fetch(`${getApiBaseUrl()}${path}`, {
    ...fetchInit,
    method,
    headers,
    credentials: "include",
    cache: "no-store",
  });

  if (
    response.status === 401 &&
    !_hasRetriedAfterRefresh &&
    !AUTH_NO_REFRESH_PATHS.has(path)
  ) {
    const refreshed = await ensureFreshSession();
    if (!refreshed) {
      notifySessionExpired();
      throw new ApiError(401, "Session expired. Please sign in again.");
    }

    const isSafeMethod = method === "GET" || method === "HEAD";
    const canRetry = retryOn401 ?? isSafeMethod;
    if (canRetry) {
      return apiFetch<T>(path, {
        ...fetchInit,
        retryOn401,
        _hasRetriedAfterRefresh: true,
      });
    }

    throw new ApiError(
      401,
      "Your session was refreshed. Please repeat your action."
    );
  }

  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const errBody = (await response.json()) as {
        error?: { message?: string };
        detail?: string;
      };
      detail = errBody?.error?.message ?? errBody?.detail ?? detail;
    } catch {
      // keep generic status message
    }
    throw new ApiError(response.status, detail);
  }

  return (await response.json()) as T;
}

export interface FleetBusState {
  bus_id: string;
  bus_code: string;
  registration_no: string;
  capacity: number;
  is_active: boolean;
  trip_id: string | null;
  trip_status: string | null;
  simulation_mode: string | null;
  schedule_code: string | null;
  route_id: string | null;
  route_code: string | null;
  route_name: string | null;
  direction: "MORNING" | "EVENING" | null;
  latest_gps: {
    bus_id: string;
    trip_id: string;
    latitude: number;
    longitude: number;
    speed_kmh: number;
    recorded_at: string;
    received_at: string;
    sequence_number: number;
    freshness: string;
    age_seconds: number | null;
  } | null;
  gps_freshness: string;
  speed_kmh: number | null;
  is_delayed: boolean;
  delay_minutes: number | null;
  next_stop_name: string | null;
  predicted_arrival: string | null;
}

export interface FleetOverviewResponse {
  server_time: string;
  kpis: {
    total_buses: number;
    active_trips: number;
    inactive_buses: number;
    delayed_buses: number;
    live_gps_buses: number;
    stale_gps_buses: number;
    unavailable_gps_buses: number;
    completed_trips: number;
    recent_events_count: number;
  };
  buses: FleetBusState[];
  recent_events: Array<{
    id: string;
    logical_event_id: string;
    trip_id: string;
    bus_code: string | null;
    stop_id: string | null;
    event_type: string;
    event_timestamp: string;
    payload: Record<string, unknown>;
  }>;
}

export interface AdminBusDetailResponse {
  server_time: string;
  bus_state: FleetBusState;
  journey: SmartJourneyResponse | null;
  etas: Array<{
    stop_id: string;
    stop_name: string | null;
    stop_order: number | null;
    scheduled_arrival: string | null;
    predicted_arrival: string | null;
    remaining_time_seconds: number | null;
    prediction_method: string;
    confidence: string;
    delay_minutes: number | null;
    delay_flag: boolean | null;
    arrived: boolean;
    actual_arrival: string | null;
  }>;
}

export interface AdminTripHistoryItem {
  id: string;
  bus_id: string;
  bus_code: string;
  route_code: string;
  route_name: string;
  schedule_id: string;
  schedule_code: string;
  shift: "MORNING" | "EVENING";
  operating_date: string;
  status: string;
  simulation_mode: string;
  actual_departure_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface AdminRouteDetail {
  id: string;
  route_code: string;
  name: string;
  direction: string;
  is_active: boolean;
  assigned_bus_codes: string[];
  morning_origin: string;
  morning_destination: string;
  evening_origin: string;
  evening_destination: string;
  total_distance_km: number;
  depot_to_stop1_km: number;
  stops: Array<{
    stop_id: string;
    stop_code: string;
    name: string;
    stop_sequence: number;
    distance_from_start_km: number;
    latitude: number;
    longitude: number;
    is_school_stop: boolean;
  }>;
  landmarks: Array<{
    id: string;
    name: string;
    landmark_type: string;
    direction: string;
    latitude: number;
    longitude: number;
    distance_along_route_m: number;
    display_order: number;
    is_active: boolean;
  }>;
}

export interface AdminScheduleDetail {
  id: string;
  schedule_code: string;
  shift: "MORNING" | "EVENING";
  departure_time: string;
  is_active: boolean;
  bus_code: string;
  route_code: string;
  route_name: string;
  total_duration_minutes: number | null;
  feasibility: {
    route_code: string;
    depot_to_stop1_km: number;
    scheduled_window_minutes: number;
    estimated_minutes_at_35kmh: number;
    feasible: boolean;
    warning_message: string | null;
  } | null;
  stops: Array<{
    stop_id: string;
    stop_sequence: number;
    stop_name: string;
    planned_arrival_time: string;
  }>;
}

export interface OfflineAnalyticsResponse {
  active_model: Record<string, unknown> | null;
  v2_evaluation: Record<string, unknown> | null;
  v1_evaluation: Record<string, unknown> | null;
  source_note: string;
}

export interface RuntimeMonitoringResponse {
  server_time: string;
  total_eta_predictions: number;
  completed_trip_stops: number;
  evaluated_pairs: number;
  minimum_sample_threshold: number;
  sufficient_data: boolean;
  runtime_mae_minutes: number | null;
  runtime_bias_minutes: number | null;
  method_distribution: Record<string, number>;
  freshness_distribution: Record<string, number>;
  active_model_version: string | null;
  recent_comparisons: Array<{
    trip_id: string;
    stop_id: string;
    prediction_method: string;
    predicted_arrival: string;
    actual_arrival: string;
    error_minutes: number;
  }>;
}

export interface DemoScenarioResult {
  scenario: string;
  description: string;
  affected_buses: string[];
  started_trips: string[];
  steps_executed: number;
  note: string;
}

export interface CalibrationSegmentPreview {
  stop_id: string;
  stop_sequence: number;
  stop_name: string;
  is_destination: boolean;
  segment_distance_km: number;
  historical_speed_kmh: number;
  speed_source: string;
  current_required_speed_kmh: number;
  current_arrival_time: string;
  recommended_arrival_time: string;
  recommended_departure_time: string;
  arrival_diff_minutes: number;
  recommended_travel_seconds: number;
  dwell_seconds: number;
  buffer_seconds: number;
}

export interface ScheduleCalibrationPreviewItem {
  schedule_id: string;
  schedule_code: string;
  bus_code: string;
  route_code: string;
  route_name: string;
  shift: "MORNING" | "EVENING";
  current_departure_time: string;
  recommended_departure_time: string;
  departure_diff_minutes: number;
  current_end_time: string;
  recommended_end_time: string;
  end_diff_minutes: number;
  current_duration_minutes: number;
  recommended_duration_minutes: number;
  total_distance_km: number;
  current_feasible: boolean;
  feasibility_warnings: string[];
  segments: CalibrationSegmentPreview[];
}

export interface ScheduleCalibrationPreviewResponse {
  generated_at: string;
  buffer_seconds_per_segment: number;
  min_segment_seconds: number;
  dwell_override_seconds: number | null;
  fallback_morning_speed_kmh: number;
  fallback_evening_speed_kmh: number;
  schedules: ScheduleCalibrationPreviewItem[];
}

export interface ScheduleCalibrationApplyResponse {
  applied_count: number;
  applied_schedule_codes: string[];
  active_trips_unaffected: number;
  completed_trips_unaffected: number;
  audit_ids: string[];
  message: string;
}

export type SystemServiceHealthStatus =
  | "Healthy"
  | "Idle"
  | "Degraded"
  | "Unavailable"
  | "Unknown";

export interface SystemServiceHealthItem {
  key: string;
  label: string;
  status: SystemServiceHealthStatus;
  detail: string;
  metrics?: {
    runner_initialized?: boolean;
    tick_loop_executing?: boolean;
    active_simulation_trips?: number;
    last_successful_tick_at?: string | null;
    last_successful_gps_ingest_at?: string | null;
    recent_error_count?: number;
  };
}

export interface AdminSystemHealthResponse {
  checked_at: string;
  services: SystemServiceHealthItem[];
}
