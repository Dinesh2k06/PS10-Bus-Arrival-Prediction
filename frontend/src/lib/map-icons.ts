import L from "leaflet";

export type BusMarkerState =
  | "LIVE"
  | "STOPPED"
  | "DELAYED"
  | "STALE"
  | "UNAVAILABLE";

export interface BusIconOptions {
  busCode: string;
  state: BusMarkerState;
  isDelayed?: boolean;
  isSelected?: boolean;
}

const STATE_COLORS: Record<
  BusMarkerState,
  { bg: string; border: string; halo: string; label: string }
> = {
  LIVE: {
    bg: "#2563EB",
    border: "#FFFFFF",
    halo: "rgba(37, 99, 235, 0.35)",
    label: "Live GPS",
  },
  STOPPED: {
    bg: "#475569",
    border: "#FFFFFF",
    halo: "transparent",
    label: "Stopped",
  },
  DELAYED: {
    bg: "#D97706",
    border: "#FFFFFF",
    halo: "rgba(217, 119, 6, 0.30)",
    label: "Delayed",
  },
  STALE: {
    bg: "#64748B",
    border: "#F59E0B",
    halo: "transparent",
    label: "Stale GPS",
  },
  UNAVAILABLE: {
    bg: "#64748B",
    border: "#EF4444",
    halo: "transparent",
    label: "GPS Unavailable",
  },
};

export function createBusDivIcon({
  busCode,
  state,
  isDelayed = false,
  isSelected = false,
}: BusIconOptions): L.DivIcon {
  const palette = STATE_COLORS[state];
  const showHalo = state === "LIVE" || state === "DELAYED";
  const selectedRing = isSelected
    ? "0 0 0 4px rgba(37, 99, 235, 0.45)"
    : "0 4px 10px rgba(15, 23, 42, 0.35)";

  const statusBadge =
    state === "STALE"
      ? `<span title="Stale GPS" style="position:absolute;top:-5px;right:-5px;width:14px;height:14px;border-radius:9999px;background:#D97706;color:#fff;font-size:9px;font-weight:800;display:flex;align-items:center;justify-content:center;border:1.5px solid #fff;">!</span>`
      : state === "UNAVAILABLE"
        ? `<span title="GPS Unavailable" style="position:absolute;top:-5px;right:-5px;width:14px;height:14px;border-radius:9999px;background:#DC2626;color:#fff;font-size:9px;font-weight:800;display:flex;align-items:center;justify-content:center;border:1.5px solid #fff;">×</span>`
        : "";

  const delayPill =
    isDelayed && (state === "STALE" || state === "UNAVAILABLE")
      ? `<span style="margin-left:3px;padding:0 4px;border-radius:4px;background:#D97706;color:#fff;font-size:9px;font-weight:700;">DELAY</span>`
      : "";

  const html = `
    <div role="img" aria-label="${busCode} (${palette.label})" style="position:relative;display:inline-flex;flex-direction:column;align-items:center;">
      <div style="position:relative;display:flex;align-items:center;justify-content:center;width:34px;height:34px;border-radius:9999px;background:${palette.bg};border:2.5px solid ${palette.border};box-shadow:${selectedRing};">
        ${
          showHalo
            ? `<span class="ps10-bus-halo" style="position:absolute;inset:-6px;border-radius:9999px;background:${palette.halo};pointer-events:none;"></span>`
            : ""
        }
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" style="position:relative;z-index:1;">
          <path d="M8 6v6" />
          <path d="M15 6v6" />
          <path d="M2 12h19.6" />
          <path d="M18 18h3s.5-1.7.8-2.8c.1-.4.2-.8.2-1.2 0-.4-.1-.8-.2-1.2l-1.4-5C20.1 6.8 19.1 6 18 6H4a2 2 0 0 0-2 2v10h3" />
          <circle cx="7" cy="18" r="2" />
          <path d="M9 18h5" />
          <circle cx="16" cy="18" r="2" />
        </svg>
        ${statusBadge}
      </div>
      <div style="margin-top:2px;display:inline-flex;align-items:center;padding:1px 6px;border-radius:9999px;background:#0F172A;color:#F8FAFC;font-size:10px;font-weight:700;letter-spacing:0.02em;border:1px solid rgba(255,255,255,0.85);white-space:nowrap;box-shadow:0 1px 3px rgba(0,0,0,0.3);">
        ${busCode}${delayPill}
      </div>
    </div>
  `;

  return L.divIcon({
    className: "ps10-bus-marker",
    html,
    iconSize: [64, 54],
    iconAnchor: [32, 17],
    popupAnchor: [0, -18],
  });
}

export type RoutePointKind = "DEPOT" | "SCHOOL" | "STOP" | "LANDMARK";
export type StopVisualStatus =
  | "ARRIVED_CONFIRMED"
  | "PASSED_UNCONFIRMED"
  | "UPCOMING"
  | "APPROACHING"
  | "DEFAULT";

export function createPointDivIcon({
  kind,
  status = "DEFAULT",
  isAssigned = false,
}: {
  kind: RoutePointKind;
  status?: StopVisualStatus;
  isAssigned?: boolean;
}): L.DivIcon {
  if (kind === "LANDMARK") {
    return L.divIcon({
      className: "ps10-landmark-marker",
      html: `<div style="display:flex;align-items:center;justify-content:center;width:18px;height:18px;border-radius:9999px;background:#64748B;border:1.5px solid #FFFFFF;box-shadow:0 1px 3px rgba(0,0,0,0.25);" aria-hidden="true">
        <svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z"/><line x1="4" x2="4" y1="22" y2="15"/></svg>
      </div>`,
      iconSize: [18, 18],
      iconAnchor: [9, 9],
      popupAnchor: [0, -10],
    });
  }

  if (kind === "DEPOT") {
    return L.divIcon({
      className: "ps10-depot-marker",
      html: `<div style="display:flex;align-items:center;justify-content:center;width:26px;height:26px;border-radius:8px;background:#163D91;border:2px solid #FFFFFF;box-shadow:0 2px 5px rgba(15,23,42,0.35);" aria-hidden="true">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 8.35V20a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V8.35A2 2 0 0 1 3.26 6.5l8-3.2a2 2 0 0 1 1.48 0l8 3.2A2 2 0 0 1 22 8.35Z"/><path d="M6 18h12"/><path d="M6 14h12"/></svg>
      </div>`,
      iconSize: [26, 26],
      iconAnchor: [13, 13],
      popupAnchor: [0, -14],
    });
  }

  if (kind === "SCHOOL") {
    return L.divIcon({
      className: "ps10-school-marker",
      html: `<div style="display:flex;align-items:center;justify-content:center;width:28px;height:28px;border-radius:8px;background:#16A34A;border:2px solid #FFFFFF;box-shadow:0 2px 5px rgba(15,23,42,0.35);" aria-hidden="true">
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 10v6M2 10l10-5 10 5-10 5z"/><path d="M6 12v5c3 3 9 3 12 0v-5"/></svg>
      </div>`,
      iconSize: [28, 28],
      iconAnchor: [14, 14],
      popupAnchor: [0, -15],
    });
  }

  // STOP
  let bg = "#64748B";
  let innerSvg = `<circle cx="12" cy="12" r="4" fill="#FFFFFF" stroke="none"/>`;
  const size = isAssigned ? 26 : 20;

  if (status === "ARRIVED_CONFIRMED") {
    bg = "#16A34A";
    innerSvg = `<polyline points="20 6 9 17 4 12" stroke="#FFFFFF" stroke-width="3" fill="none"/>`;
  } else if (status === "PASSED_UNCONFIRMED") {
    bg = "#D97706";
    innerSvg = `<line x1="12" y1="8" x2="12" y2="13" stroke="#FFFFFF" stroke-width="2.5"/><circle cx="12" cy="16.5" r="1.2" fill="#FFFFFF" stroke="none"/>`;
  } else if (isAssigned) {
    bg = "#2563EB";
    innerSvg = `<polygon points="12 4 14.5 9.2 20.2 10 16 14 17 19.7 12 17 7 19.7 8 14 3.8 10 9.5 9.2 12 4" fill="#FFFFFF" stroke="none"/>`;
  } else if (status === "APPROACHING") {
    bg = "#2563EB";
  }

  const ring = isAssigned ? "0 0 0 4px rgba(37, 99, 235, 0.28)" : "0 1px 4px rgba(0,0,0,0.3)";

  return L.divIcon({
    className: "ps10-stop-marker",
    html: `<div style="display:flex;align-items:center;justify-content:center;width:${size}px;height:${size}px;border-radius:9999px;background:${bg};border:2px solid #FFFFFF;box-shadow:${ring};" aria-hidden="true">
      <svg width="${size - 8}" height="${size - 8}" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${innerSvg}</svg>
    </div>`,
    iconSize: [size, size],
    iconAnchor: [size / 2, size / 2],
    popupAnchor: [0, -(size / 2 + 2)],
  });
}
