"""Trusted local artifact loader with SHA-256 checksum verification."""

import hashlib
import json
from pathlib import Path
from typing import Any

import lightgbm as lgb


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_trusted_artifacts(artifact_dir: Path) -> dict[str, Any]:
    """Load LightGBM native booster, metadata, feature schema, and segment stats."""
    metadata_path = artifact_dir / "metadata.json"
    if not metadata_path.exists():
        raise FileNotFoundError(f"Missing artifact metadata: {metadata_path}")

    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    checksums: dict[str, str] = metadata.get("checksums", {})

    model_path = artifact_dir / "lgbm_eta_model.txt"
    schema_path = artifact_dir / "feature_schema.json"
    stats_path = artifact_dir / "segment_statistics.json"
    ranges_path = artifact_dir / "uncertainty_ranges.json"

    for name, p in [
        ("lgbm_eta_model.txt", model_path),
        ("feature_schema.json", schema_path),
        ("segment_statistics.json", stats_path),
    ]:
        if not p.exists():
            raise FileNotFoundError(f"Missing required artifact file: {p}")
        expected = checksums.get(name)
        if expected and sha256_file(p) != expected:
            raise ValueError(f"Checksum mismatch for trusted artifact {name}")

    booster = lgb.Booster(model_file=str(model_path))
    feature_schema = json.loads(schema_path.read_text(encoding="utf-8"))
    segment_stats = json.loads(stats_path.read_text(encoding="utf-8"))
    uncertainty_ranges = (
        json.loads(ranges_path.read_text(encoding="utf-8"))
        if ranges_path.exists()
        else {}
    )

    return {
        "booster": booster,
        "metadata": metadata,
        "feature_schema": feature_schema,
        "segment_stats": segment_stats,
        "uncertainty_ranges": uncertainty_ranges,
    }
