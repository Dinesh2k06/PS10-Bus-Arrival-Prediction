"""Reproducible script to register Day 4 ML model metadata & segment statistics in PostgreSQL."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import sys

from sqlalchemy import select

if (Path.cwd() / "app").exists():
    ROOT_DIR = Path.cwd()
else:
    ROOT_DIR = Path(__file__).resolve().parents[2]
    if str(ROOT_DIR / "backend") not in sys.path:
        sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.core.database import SessionLocal  # noqa: E402
from app.models import ModelVersion, Route, RouteStop, SegmentStatistic, Stop  # noqa: E402


def register_artifacts(
    artifacts_dir: Path,
    reports_dir: Path,
    test_mae_override: float | None = None,
) -> dict[str, int | str]:
    """Idempotently upsert ModelVersion and SegmentStatistic rows into PostgreSQL."""
    metadata = json.loads((artifacts_dir / "metadata.json").read_text(encoding="utf-8"))
    seg_stats = json.loads(
        (artifacts_dir / "segment_statistics.json").read_text(encoding="utf-8")
    )
    eval_path = reports_dir / "evaluation_report.json"
    eval_report = (
        json.loads(eval_path.read_text(encoding="utf-8")) if eval_path.exists() else {}
    )

    model_version_str = metadata["model_version"]
    if test_mae_override is not None:
        test_mae_min = float(test_mae_override)
    else:
        test_mae_min = float(
            eval_report.get("overall", {})
            .get("lgbm", {})
            .get("mae_min", metadata["val_mae_minutes"])
        )

    upserted_segments = 0
    with SessionLocal() as db:
        # 1. Upsert ModelVersion
        mv = db.scalar(
            select(ModelVersion).where(ModelVersion.version == model_version_str)
        )
        trained_at = datetime.fromisoformat(metadata["trained_at"])
        sha256 = metadata["checksums"]["lgbm_eta_model.txt"]
        artifact_path = str((artifacts_dir / "lgbm_eta_model.txt").as_posix())

        if mv is None:
            mv = ModelVersion(
                version=model_version_str,
                algorithm="LightGBM",
                artifact_path=artifact_path,
                artifact_sha256=sha256,
                val_mae_min=float(metadata["val_mae_minutes"]),
                test_mae_min=test_mae_min,
                is_active=False,
                trained_at=trained_at,
            )
            db.add(mv)
        else:
            mv.artifact_path = artifact_path
            mv.artifact_sha256 = sha256
            mv.val_mae_min = float(metadata["val_mae_minutes"])
            mv.test_mae_min = test_mae_min
            mv.trained_at = trained_at

        # 2. Build route_code -> ordered stop_ids lookup (supports V1 6-pt & V2 7-pt)
        depot_stop = db.scalar(select(Stop).where(Stop.stop_code == "STP-DEPOT"))
        school_stop = db.scalar(select(Stop).where(Stop.stop_code == "STP-SCHOOL"))
        routes = db.scalars(select(Route)).all()
        route_lookup: dict[str, tuple] = {}
        for r in routes:
            ordered_rs = db.scalars(
                select(RouteStop)
                .where(RouteStop.route_id == r.id)
                .order_by(RouteStop.stop_sequence.asc())
            ).all()
            pickup_ids = [rs.stop_id for rs in ordered_rs]
            route_lookup[r.route_code] = (r.id, pickup_ids)

        # 3. Upsert SegmentStatistic rows for exact 4-part keys (route|dir|seg_idx|tod)
        for key, stats in seg_stats.items():
            parts = key.split("|")
            if len(parts) != 4:
                continue
            route_code, direction, seg_idx_str, tod_bucket = parts
            if route_code not in route_lookup or not seg_idx_str.isdigit():
                continue

            route_id, pickup_ids = route_lookup[route_code]
            if direction == "MORNING":
                ordered = (
                    ([depot_stop.id] if depot_stop else [])
                    + pickup_ids
                    + ([school_stop.id] if school_stop else [])
                )
            else:
                ordered = ([school_stop.id] if school_stop else []) + list(
                    reversed(pickup_ids)
                )
            seg_idx = int(seg_idx_str)
            if seg_idx < 0 or seg_idx + 1 >= len(ordered):
                continue

            from_stop_id = ordered[seg_idx]
            to_stop_id = ordered[seg_idx + 1]

            existing = db.scalar(
                select(SegmentStatistic).where(
                    SegmentStatistic.route_id == route_id,
                    SegmentStatistic.from_stop_id == from_stop_id,
                    SegmentStatistic.to_stop_id == to_stop_id,
                    SegmentStatistic.direction == direction,
                    SegmentStatistic.tod_bucket == tod_bucket,
                    SegmentStatistic.model_version == model_version_str,
                )
            )
            if existing is None:
                db.add(
                    SegmentStatistic(
                        route_id=route_id,
                        from_stop_id=from_stop_id,
                        to_stop_id=to_stop_id,
                        direction=direction,
                        tod_bucket=tod_bucket,
                        avg_speed_kmh=float(stats["mean_speed_kmh"]),
                        median_speed_kmh=float(stats["median_speed_kmh"]),
                        median_travel_time_sec=float(stats["median_travel_time_sec"]),
                        median_dwell_sec=float(stats["median_dwell_sec"]),
                        sample_count=int(stats["sample_count"]),
                        model_version=model_version_str,
                    )
                )
            else:
                existing.avg_speed_kmh = float(stats["mean_speed_kmh"])
                existing.median_speed_kmh = float(stats["median_speed_kmh"])
                existing.median_travel_time_sec = float(stats["median_travel_time_sec"])
                existing.median_dwell_sec = float(stats["median_dwell_sec"])
                existing.sample_count = int(stats["sample_count"])

            upserted_segments += 1

        db.commit()

    return {
        "model_version": model_version_str,
        "segment_statistics_upserted": upserted_segments,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Register ML model metadata & segment statistics in PostgreSQL"
    )
    parser.add_argument(
        "--artifacts-dir", type=Path, default=ROOT_DIR / "artifacts" / "models"
    )
    parser.add_argument(
        "--reports-dir", type=Path, default=ROOT_DIR / "reports" / "ml"
    )
    parser.add_argument("--test-mae", type=float, default=None)
    args = parser.parse_args()

    result = register_artifacts(args.artifacts_dir, args.reports_dir, args.test_mae)
    print("Registered ML artifacts in PostgreSQL:", result)


if __name__ == "__main__":
    main()
