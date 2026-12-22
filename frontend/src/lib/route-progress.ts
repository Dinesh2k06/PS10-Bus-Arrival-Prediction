export type LatLon = [number, number];

export interface RouteSplitResult {
  travelled: LatLon[];
  remaining: LatLon[];
  progressM: number;
  totalM: number;
  splitPoint: LatLon | null;
}

const EARTH_RADIUS_M = 6_371_000;

export function haversineMeters(a: LatLon, b: LatLon): number {
  const dLat = ((b[0] - a[0]) * Math.PI) / 180;
  const dLon = ((b[1] - a[1]) * Math.PI) / 180;
  const lat1 = (a[0] * Math.PI) / 180;
  const lat2 = (b[0] * Math.PI) / 180;
  const sinDLat = Math.sin(dLat / 2);
  const sinDLon = Math.sin(dLon / 2);
  const h =
    sinDLat * sinDLat +
    Math.cos(lat1) * Math.cos(lat2) * sinDLon * sinDLon;
  return 2 * EARTH_RADIUS_M * Math.atan2(Math.sqrt(h), Math.sqrt(1 - h));
}

export function cumulativeDistancesMeters(points: LatLon[]): number[] {
  if (points.length === 0) return [];
  const cum = [0];
  for (let i = 0; i < points.length - 1; i++) {
    cum.push(cum[i] + haversineMeters(points[i], points[i + 1]));
  }
  return cum;
}

export function projectPositionOntoRoute(
  points: LatLon[],
  pos: LatLon,
  cumM?: number[]
): { progressM: number; distanceToRouteM: number } {
  if (points.length < 2) {
    return { progressM: 0, distanceToRouteM: 0 };
  }
  const distances = cumM ?? cumulativeDistancesMeters(points);

  let bestDistM = Infinity;
  let bestProgressM = 0;

  for (let i = 0; i < points.length - 1; i++) {
    const a = points[i];
    const b = points[i + 1];
    const midLatRad = (((a[0] + b[0]) * 0.5) * Math.PI) / 180;
    const mPerDegLat = 111_132.92;
    const mPerDegLon = 111_412.84 * Math.cos(midLatRad);

    const abX = (b[1] - a[1]) * mPerDegLon;
    const abY = (b[0] - a[0]) * mPerDegLat;
    const apX = (pos[1] - a[1]) * mPerDegLon;
    const apY = (pos[0] - a[0]) * mPerDegLat;
    const abLenSq = abX * abX + abY * abY;

    const t =
      abLenSq > 1e-9
        ? Math.max(0, Math.min(1, (apX * abX + apY * abY) / abLenSq))
        : 0;

    const proj: LatLon = [
      a[0] + t * (b[0] - a[0]),
      a[1] + t * (b[1] - a[1]),
    ];
    const distM = haversineMeters(pos, proj);
    const segLenM = distances[i + 1] - distances[i];
    const progM = distances[i] + t * segLenM;

    if (distM < bestDistM) {
      bestDistM = distM;
      bestProgressM = progM;
    }
  }

  return { progressM: bestProgressM, distanceToRouteM: bestDistM };
}

export function splitRouteAtProgress(
  points: LatLon[],
  progressM: number,
  cumM?: number[]
): RouteSplitResult {
  if (points.length < 2) {
    return {
      travelled: [],
      remaining: points,
      progressM: 0,
      totalM: 0,
      splitPoint: null,
    };
  }

  const distances = cumM ?? cumulativeDistancesMeters(points);
  const totalM = distances[distances.length - 1] ?? 0;
  const clamped = Math.max(0, Math.min(totalM, progressM));

  if (clamped <= 1e-3) {
    return {
      travelled: [],
      remaining: points,
      progressM: 0,
      totalM,
      splitPoint: points[0],
    };
  }

  if (clamped >= totalM - 1e-3) {
    return {
      travelled: points,
      remaining: [],
      progressM: totalM,
      totalM,
      splitPoint: points[points.length - 1],
    };
  }

  let segIdx = 0;
  for (let i = 0; i < distances.length - 1; i++) {
    if (clamped <= distances[i + 1]) {
      segIdx = i;
      break;
    }
  }

  const segStart = distances[segIdx];
  const segEnd = distances[segIdx + 1];
  const segLen = segEnd - segStart;
  const t = segLen > 1e-6 ? Math.max(0, Math.min(1, (clamped - segStart) / segLen)) : 0;

  const a = points[segIdx];
  const b = points[segIdx + 1];
  const splitPoint: LatLon = [
    a[0] + t * (b[0] - a[0]),
    a[1] + t * (b[1] - a[1]),
  ];

  const travelled = [...points.slice(0, segIdx + 1), splitPoint];
  const remaining = [splitPoint, ...points.slice(segIdx + 1)];

  return {
    travelled,
    remaining,
    progressM: clamped,
    totalM,
    splitPoint,
  };
}

export function splitPolylineWithMonotonicProgress({
  points,
  pos,
  previousMaxProgressM = 0,
  isCompleted = false,
}: {
  points: LatLon[];
  pos: LatLon | null;
  previousMaxProgressM?: number;
  isCompleted?: boolean;
}): RouteSplitResult {
  const distances = cumulativeDistancesMeters(points);
  const totalM = distances[distances.length - 1] ?? 0;

  if (isCompleted && points.length >= 2) {
    return splitRouteAtProgress(points, totalM, distances);
  }

  if (!pos || points.length < 2) {
    return splitRouteAtProgress(points, previousMaxProgressM, distances);
  }

  const { progressM } = projectPositionOntoRoute(points, pos, distances);
  const monotonicProgressM = Math.max(previousMaxProgressM, progressM);
  return splitRouteAtProgress(points, monotonicProgressM, distances);
}
