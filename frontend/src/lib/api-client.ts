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
export type ActiveTripItem = components["schemas"]["ActiveTripOut"];
export type DeletionRequestItem = components["schemas"]["DeletionRequestOut"];
export type DeletionRequestCreate = components["schemas"]["DeletionRequestCreate"];
export type SimBusOverview = components["schemas"]["SimBusOverviewOut"];
export type SimInternalState = components["schemas"]["SimInternalStateOut"];
export type LatestGpsSnapshot = components["schemas"]["LatestGpsSnapshot"];
export type GpsRecordItem = components["schemas"]["GpsRecordOut"];
export type GpsIngestResult = components["schemas"]["GpsIngestResponse"];
export type ParentTripContext = components["schemas"]["ParentTripContextOut"];
export type GpsFreshness = components["schemas"]["GpsFreshness"];
export type TrafficCondition = components["schemas"]["TrafficCondition"];
export type GpsTestCaseType = components["schemas"]["GpsTestCaseType"];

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

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const method = (options.method ?? "GET").toUpperCase();
  const headers = new Headers(options.headers);

  if (!headers.has("Content-Type") && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }

  if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
    const csrf = getCookie("ps10_csrf_token");
    if (csrf) {
      headers.set("X-CSRF-Token", csrf);
    }
  }

  const response = await fetch(`${getApiBaseUrl()}${path}`, {
    ...options,
    method,
    headers,
    credentials: "include",
    cache: "no-store",
  });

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
