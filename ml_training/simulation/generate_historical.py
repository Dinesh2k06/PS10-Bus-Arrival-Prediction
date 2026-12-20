"""Accelerated offline historical simulator generating 500 synthetic trips & CSV datasets.

Reuses synthetic Coimbatore routes from app.core.seed and movement math from app.services.geo.
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
import random
import sys
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "backend"))
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.core.seed import SYNTHETIC_ROUTES  # noqa: E402
from app.services.geo import haversine_km, interpolate_point  # noqa: E402
from ml_training.config import DATA_RAW_DIR, PipelineConfig  # noqa: E402

SCHOOL_COORD = (11.0168, 76.9558)
DEPOT_COORD = (11.0285, 76.9515)
IST = ZoneInfo("Asia/Kolkata")

SPEED_RANGES = {
    "NORMAL": (25.0, 45.0),
    "MODERATE": (15.0, 30.0),
    "HEAVY": (5.0, 15.0),
}


def _last_n_weekdays(end_date: date, n: int) -> list[date]:
    days: list[date] = []
    cur = end_date
    while len(days) < n:
        if cur.weekday() < 5:
            days.append(cur)
        cur -= timedelta(days=1)
    days.reverse()
    return days


def _build_static_tables(
    route_version: str = "v1",
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    routes_rows = []
    stops_rows = []
    geom_rows = []
    route_specs: dict[str, dict] = {}

    for r_idx, rdef in enumerate(SYNTHETIC_ROUTES):
        rcode = rdef["code"]
        route_id = f"route-{r_idx + 1:02d}"
        if route_version == "v2":
            pts: list[tuple[float, float]] = (
                [DEPOT_COORD] + [(s[2], s[3]) for s in rdef["stops"]] + [SCHOOL_COORD]
            )
        else:
            pts = [(s[2], s[3]) for s in rdef["stops"]] + [SCHOOL_COORD]

        cum_dist = [0.0]
        for i in range(len(pts) - 1):
            d_m = haversine_km(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1]) * 1000.0
            cum_dist.append(cum_dist[-1] + d_m)

        routes_rows.append(
            {
                "route_id": route_id,
                "route_code": rcode,
                "route_name": rdef["name"],
                "route_length_m": round(cum_dist[-1], 2),
            }
        )

        stop_ids = []
        if route_version == "v2":
            depot_sid = f"stop-{rcode.lower()}-depot"
            stop_ids.append(depot_sid)
            stops_rows.append(
                {
                    "stop_id": depot_sid,
                    "route_id": route_id,
                    "route_code": rcode,
                    "stop_order": 0,
                    "stop_name": "Coimbatore Central Bus Depot (Synthetic Origin)",
                    "latitude": DEPOT_COORD[0],
                    "longitude": DEPOT_COORD[1],
                    "stop_type": "DEPOT",
                }
            )
        for s_idx, (scode, sname, lat, lon) in enumerate(rdef["stops"], start=1):
            sid = f"stop-{rcode.lower()}-{s_idx}"
            stop_ids.append(sid)
            stops_rows.append(
                {
                    "stop_id": sid,
                    "route_id": route_id,
                    "route_code": rcode,
                    "stop_order": s_idx,
                    "stop_name": sname,
                    "latitude": lat,
                    "longitude": lon,
                    "stop_type": "PICKUP",
                }
            )
        school_sid = f"stop-{rcode.lower()}-school"
        stop_ids.append(school_sid)
        stops_rows.append(
            {
                "stop_id": school_sid,
                "route_id": route_id,
                "route_code": rcode,
                "stop_order": len(rdef["stops"]) + 1,
                "stop_name": "Coimbatore Synthetic Academy Campus",
                "latitude": SCHOOL_COORD[0],
                "longitude": SCHOOL_COORD[1],
                "stop_type": "SCHOOL",
            }
        )

        for g_idx, (lat, lon) in enumerate(pts):
            geom_rows.append(
                {
                    "route_id": route_id,
                    "route_code": rcode,
                    "coordinate_order": g_idx,
                    "latitude": lat,
                    "longitude": lon,
                    "cumulative_distance_m": round(cum_dist[g_idx], 2),
                }
            )

        route_specs[rcode] = {
            "route_id": route_id,
            "route_code": rcode,
            "waypoints": pts,
            "cumulative_distances_m": cum_dist,
            "stop_ids": stop_ids,
        }

    return (
        pd.DataFrame(routes_rows),
        pd.DataFrame(stops_rows),
        pd.DataFrame(geom_rows),
        route_specs,
    )


def generate_historical_datasets(
    cfg: PipelineConfig,
    output_dir: Path,
    end_date: date = date(2026, 12, 18),
) -> dict[str, int]:
    """Generate 500 synthetic historical trips and save raw CSV datasets."""
    output_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(cfg.seed)
    np_rng = np.random.default_rng(cfg.seed)

    routes_df, stops_df, geom_df, route_specs = _build_static_tables(
        route_version=cfg.route_version
    )
    operating_days = _last_n_weekdays(end_date, cfg.operating_days)

    trips_rows: list[dict] = []
    arrivals_rows: list[dict] = []
    gps_rows: list[dict] = []
    eval_meta_rows: list[dict] = []

    trip_counter = 0
    for op_date in operating_days:
        for bus_idx in range(cfg.num_buses):
            bus_id = f"BUS-0{bus_idx + 1}"
            rcode = f"RT-0{bus_idx + 1}"
            spec = route_specs[rcode]

            for direction in ("MORNING", "EVENING"):
                trip_counter += 1
                trip_id = f"hist-trip-{trip_counter:04d}"
                schedule_id = (
                    f"SCH-AM-0{bus_idx + 1}"
                    if direction == "MORNING"
                    else f"SCH-PM-0{bus_idx + 1}"
                )

                base_waypoints = list(spec["waypoints"])
                base_stop_ids = list(spec["stop_ids"])
                if direction == "EVENING":
                    if cfg.route_version == "v2":
                        # Evening preserves School -> Stop5..Stop1 (excluding Morning Depot)
                        waypoints = list(reversed(base_waypoints[1:]))
                        stop_ids = list(reversed(base_stop_ids[1:]))
                    else:
                        waypoints = list(reversed(base_waypoints))
                        stop_ids = list(reversed(base_stop_ids))
                    sched_dep_local = datetime.combine(op_date, time(15, 30), tzinfo=IST)
                else:
                    waypoints = base_waypoints
                    stop_ids = base_stop_ids
                    dep_t = time(7, 5) if cfg.route_version == "v2" else time(7, 15)
                    sched_dep_local = datetime.combine(op_date, dep_t, tzinfo=IST)

                sched_dep_utc = sched_dep_local.astimezone(timezone.utc)
                dep_delay_sec = rng.uniform(
                    cfg.departure_delay_min_sec, cfg.departure_delay_max_sec
                )
                actual_dep_utc = sched_dep_utc + timedelta(seconds=dep_delay_sec)

                # Choose primary traffic scenario (50% NORMAL, 30% MODERATE, 20% HEAVY)
                u = rng.random()
                if u < cfg.prob_normal:
                    primary_traffic = "NORMAL"
                elif u < cfg.prob_normal + cfg.prob_moderate:
                    primary_traffic = "MODERATE"
                else:
                    primary_traffic = "HEAVY"

                # Segment-level speed variation + evening slight slowdown
                seg_speeds: list[float] = []
                for _ in range(len(waypoints) - 1):
                    # Allow occasional within-trip traffic shift
                    seg_traffic = primary_traffic
                    if rng.random() < 0.20:
                        seg_traffic = rng.choice(["NORMAL", "MODERATE", "HEAVY"])
                    lo, hi = SPEED_RANGES[seg_traffic]
                    sp = rng.uniform(lo, hi)
                    if direction == "EVENING":
                        sp *= rng.uniform(0.90, 1.02)
                    seg_speeds.append(max(4.0, sp))

                # Outage window if this trip experiences a temporary GPS outage
                has_outage = rng.random() < cfg.outage_prob_per_trip
                outage_start_sec = rng.uniform(120.0, 600.0) if has_outage else -1.0
                outage_dur_sec = (
                    rng.uniform(cfg.outage_min_sec, cfg.outage_max_sec)
                    if has_outage
                    else 0.0
                )

                # Simulate movement in 10s steps
                cur_time = actual_dep_utc
                seg_idx = 0
                seg_prog = 0.0
                dwell_rem = 0.0
                micro_stop_rem = 0.0
                seq_num = 1
                prev_speed = 0.0

                # Stop 1 arrival = actual departure
                stop_arrival_times: dict[int, datetime] = {0: actual_dep_utc}
                stop_departure_times: dict[int, datetime] = {0: actual_dep_utc}

                # Record scheduled arrivals (7 min per stop)
                sched_arrivals = [
                    sched_dep_utc + timedelta(minutes=7 * i)
                    for i in range(len(waypoints))
                ]

                while seg_idx < len(waypoints) - 1:
                    elapsed_from_dep = (cur_time - actual_dep_utc).total_seconds()

                    if dwell_rem > 0.0:
                        inst_speed = 0.0
                        dwell_rem = max(0.0, dwell_rem - cfg.gps_interval_sec)
                        if dwell_rem == 0.0:
                            stop_departure_times[seg_idx] = cur_time + timedelta(
                                seconds=cfg.gps_interval_sec
                            )
                    elif micro_stop_rem > 0.0:
                        inst_speed = 0.0
                        micro_stop_rem = max(0.0, micro_stop_rem - cfg.gps_interval_sec)
                    else:
                        # Occasional temporary stationary period (traffic signal)
                        if rng.random() < 0.03:
                            micro_stop_rem = rng.uniform(10.0, 30.0)
                            inst_speed = 0.0
                        else:
                            target_sp = seg_speeds[seg_idx] * rng.uniform(0.88, 1.12)
                            # Smooth acceleration/deceleration
                            inst_speed = (
                                0.65 * target_sp + 0.35 * prev_speed
                                if prev_speed > 0
                                else target_sp * 0.7
                            )
                            inst_speed = max(2.0, min(inst_speed, 55.0))

                        dist_rem_km = inst_speed * (cfg.gps_interval_sec / 3600.0)
                        while dist_rem_km > 0.0 and seg_idx < len(waypoints) - 1:
                            p1, p2 = waypoints[seg_idx], waypoints[seg_idx + 1]
                            seg_len_km = max(
                                haversine_km(p1[0], p1[1], p2[0], p2[1]), 1e-6
                            )
                            rem_on_seg = seg_len_km * (1.0 - seg_prog)
                            if dist_rem_km < rem_on_seg:
                                seg_prog += dist_rem_km / seg_len_km
                                dist_rem_km = 0.0
                            else:
                                dist_rem_km -= rem_on_seg
                                seg_idx += 1
                                seg_prog = 0.0
                                stop_arrival_times[seg_idx] = cur_time + timedelta(
                                    seconds=cfg.gps_interval_sec
                                )
                                if seg_idx < len(waypoints) - 1:
                                    dwell_rem = rng.uniform(
                                        cfg.dwell_min_sec, cfg.dwell_max_sec
                                    )
                                    break
                                else:
                                    stop_departure_times[seg_idx] = stop_arrival_times[
                                        seg_idx
                                    ]

                    prev_speed = inst_speed

                    if seg_idx >= len(waypoints) - 1:
                        true_lat, true_lon = waypoints[-1]
                    else:
                        p1, p2 = waypoints[seg_idx], waypoints[seg_idx + 1]
                        true_lat, true_lon = interpolate_point(
                            p1[0], p1[1], p2[0], p2[1], seg_prog
                        )

                    # Observed GPS feed (subject to outages, missingness, noise, late, duplicates, invalid)
                    in_outage = (
                        has_outage
                        and outage_start_sec
                        <= elapsed_from_dep
                        < outage_start_sec + outage_dur_sec
                    )
                    if not in_outage and rng.random() >= cfg.missing_obs_prob:
                        obs_lat = true_lat + float(np_rng.normal(0.0, cfg.gps_noise_deg))
                        obs_lon = true_lon + float(np_rng.normal(0.0, cfg.gps_noise_deg))
                        obs_speed = max(
                            0.0,
                            round(inst_speed + float(np_rng.normal(0.0, 1.2)), 2),
                        )

                        # Invalid test observation injection
                        val_status = "ACCEPTED"
                        if rng.random() < cfg.invalid_obs_prob:
                            if rng.random() < 0.5:
                                obs_lat = 125.0  # Out of bounds
                            else:
                                obs_lat = true_lat + 1.5  # Implausible jump
                            val_status = "CANDIDATE_INVALID"

                        # Late observation delay on receipt_timestamp
                        receipt_delay_sec = rng.uniform(0.1, 1.5)
                        if rng.random() < cfg.late_obs_prob:
                            receipt_delay_sec = rng.uniform(25.0, 90.0)

                        rec_ts = cur_time + timedelta(seconds=receipt_delay_sec)
                        gps_rows.append(
                            {
                                "trip_id": trip_id,
                                "bus_id": bus_id,
                                "sequence_number": seq_num,
                                "latitude": round(obs_lat, 6),
                                "longitude": round(obs_lon, 6),
                                "speed_kmh": obs_speed,
                                "observation_timestamp": cur_time.isoformat(),
                                "receipt_timestamp": rec_ts.isoformat(),
                                "validation_status": val_status,
                            }
                        )

                        # Occasional duplicate observation
                        if rng.random() < cfg.duplicate_obs_prob:
                            gps_rows.append(
                                {
                                    "trip_id": trip_id,
                                    "bus_id": bus_id,
                                    "sequence_number": seq_num,
                                    "latitude": round(obs_lat, 6),
                                    "longitude": round(obs_lon, 6),
                                    "speed_kmh": obs_speed,
                                    "observation_timestamp": cur_time.isoformat(),
                                    "receipt_timestamp": (
                                        rec_ts + timedelta(seconds=2.0)
                                    ).isoformat(),
                                    "validation_status": val_status,
                                }
                            )
                        seq_num += 1

                    cur_time += timedelta(seconds=cfg.gps_interval_sec)

                actual_completion_utc = stop_arrival_times[len(waypoints) - 1]
                trips_rows.append(
                    {
                        "trip_id": trip_id,
                        "bus_id": bus_id,
                        "route_id": spec["route_id"],
                        "route_code": rcode,
                        "schedule_id": schedule_id,
                        "direction": direction,
                        "operating_date": op_date.isoformat(),
                        "scheduled_departure": sched_dep_utc.isoformat(),
                        "actual_departure": actual_dep_utc.isoformat(),
                        "actual_completion": actual_completion_utc.isoformat(),
                    }
                )
                eval_meta_rows.append(
                    {
                        "trip_id": trip_id,
                        "traffic_scenario": primary_traffic,
                        "departure_delay_sec": round(dep_delay_sec, 2),
                        "has_outage": has_outage,
                    }
                )

                for s_order, sid in enumerate(stop_ids, start=1):
                    idx = s_order - 1
                    arrivals_rows.append(
                        {
                            "trip_id": trip_id,
                            "stop_id": sid,
                            "stop_order": s_order,
                            "scheduled_arrival": sched_arrivals[idx].isoformat(),
                            "actual_arrival": stop_arrival_times[idx].isoformat(),
                            "actual_departure_from_stop": stop_departure_times.get(
                                idx, stop_arrival_times[idx]
                            ).isoformat(),
                        }
                    )

    routes_df.to_csv(output_dir / "routes.csv", index=False)
    stops_df.to_csv(output_dir / "stops.csv", index=False)
    geom_df.to_csv(output_dir / "route_geometry.csv", index=False)
    pd.DataFrame(trips_rows).to_csv(output_dir / "trips.csv", index=False)
    pd.DataFrame(gps_rows).to_csv(output_dir / "gps_history.csv", index=False)
    pd.DataFrame(arrivals_rows).to_csv(output_dir / "stop_arrivals.csv", index=False)
    pd.DataFrame(eval_meta_rows).to_csv(output_dir / "trip_eval_metadata.csv", index=False)

    return {
        "routes": len(routes_df),
        "stops": len(stops_df),
        "route_geometry": len(geom_df),
        "trips": len(trips_rows),
        "gps_history": len(gps_rows),
        "stop_arrivals": len(arrivals_rows),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic historical GPS datasets")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--days", type=int, default=50)
    parser.add_argument("--output-dir", type=Path, default=DATA_RAW_DIR)
    args = parser.parse_args()

    cfg = PipelineConfig(seed=args.seed, operating_days=args.days)
    counts = generate_historical_datasets(cfg, args.output_dir)
    print("Historical dataset generation complete:", counts)


if __name__ == "__main__":
    main()
