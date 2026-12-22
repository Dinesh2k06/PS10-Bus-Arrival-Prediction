import assert from "node:assert/strict";
import test from "node:test";
import {
  cumulativeDistancesMeters,
  splitPolylineWithMonotonicProgress,
} from "../src/lib/route-progress.ts";

// Synthetic morning route: Depot -> Stop 1 (long 10 km segment) -> Stop 2 -> School
const MORNING_ROUTE = [
  [11.0000, 76.9000], // Depot
  [11.0000, 76.9910], // Stop 1 (~10 km east)
  [11.0200, 76.9910], // Stop 2
  [11.0400, 77.0100], // School
];

// Synthetic evening route: School -> Drop-off 1 -> Drop-off 2
const EVENING_ROUTE = [
  [11.0400, 77.0100], // School
  [11.0200, 76.9910], // Drop-off 1
  [11.0000, 76.9910], // Drop-off 2
];

test("bus at depot before departure keeps entire route untravelled (blue)", () => {
  const res = splitPolylineWithMonotonicProgress({
    points: MORNING_ROUTE,
    pos: null,
    previousMaxProgressM: 0,
  });
  assert.equal(res.travelled.length, 0);
  assert.equal(res.remaining.length, MORNING_ROUTE.length);
  assert.equal(res.progressM, 0);
});

test("bus travelling depot->stop1 past midpoint splits within segment 0 without marking stop1 travelled", () => {
  const busPos = [11.0000, 76.96825];
  const res = splitPolylineWithMonotonicProgress({
    points: MORNING_ROUTE,
    pos: busPos,
    previousMaxProgressM: 0,
  });

  assert.equal(res.travelled.length, 2);
  assert.deepEqual(res.travelled[0], MORNING_ROUTE[0]);
  assert.ok(Math.abs(res.travelled[1][1] - busPos[1]) < 1e-4);

  assert.equal(res.remaining.length, 4);
  assert.deepEqual(res.remaining[1], MORNING_ROUTE[1]);
  assert.deepEqual(res.remaining[3], MORNING_ROUTE[3]);
});

test("bus between intermediate stops splits precisely between Stop 1 and Stop 2", () => {
  const busPos = [11.0120, 76.9910];
  const res = splitPolylineWithMonotonicProgress({
    points: MORNING_ROUTE,
    pos: busPos,
    previousMaxProgressM: 0,
  });

  assert.equal(res.travelled.length, 3);
  assert.equal(res.remaining.length, 3);
});

test("evening route splits School -> Drop-off 1 -> Drop-off 2 in evening direction", () => {
  const busPos = [11.0300, 77.0005];
  const res = splitPolylineWithMonotonicProgress({
    points: EVENING_ROUTE,
    pos: busPos,
    previousMaxProgressM: 0,
  });
  assert.equal(res.travelled.length, 2);
  assert.equal(res.remaining.length, 3);
  assert.deepEqual(res.remaining[2], EVENING_ROUTE[2]);
});

test("prevents backward progress from late or noisy GPS observations", () => {
  const forwardPos = [11.0000, 76.9700];
  const step1 = splitPolylineWithMonotonicProgress({
    points: MORNING_ROUTE,
    pos: forwardPos,
    previousMaxProgressM: 0,
  });

  const latePos = [11.0000, 76.9200];
  const step2 = splitPolylineWithMonotonicProgress({
    points: MORNING_ROUTE,
    pos: latePos,
    previousMaxProgressM: step1.progressM,
  });

  assert.equal(step2.progressM, step1.progressM);
  assert.deepEqual(step2.splitPoint, step1.splitPoint);
});

test("completed trip marks entire route as travelled", () => {
  const cum = cumulativeDistancesMeters(MORNING_ROUTE);
  const res = splitPolylineWithMonotonicProgress({
    points: MORNING_ROUTE,
    pos: MORNING_ROUTE[2],
    previousMaxProgressM: cum[2],
    isCompleted: true,
  });
  assert.equal(res.travelled.length, MORNING_ROUTE.length);
  assert.equal(res.remaining.length, 0);
  assert.equal(res.progressM, res.totalM);
});
