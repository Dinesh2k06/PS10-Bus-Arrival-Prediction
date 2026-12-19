# GPS Outage Fallback & Uncertainty Ranges (PS10 – Day 4)

## 1. Freshness Tiers (Prepared for Day 5 Runtime)
- **0–30s (`LIVE`):** Fresh-GPS LightGBM prediction.
- **> 30–120s (`STALE`):** Historical segment-speed baseline anchored to `last_observed_at`.
- **> 120–600s (`EXTENDED_OUTAGE`):** Low-confidence historical estimate + empirical uncertainty range.
- **> 600s (`UNAVAILABLE`):** ETA unavailable; display scheduled arrival time only.

## 2. Timestamp Anchoring
`compute_anchored_eta(last_observed_at, remaining_time_seconds)` anchors the predicted arrival to the **last verified GPS observation timestamp**, preventing the ETA from drifting forward on every UI refresh during an outage.

## 3. Held-Out Outage Evaluation & Empirical Range Coverage (75 Test Trips)
Empirical 10th–90th percentile residual bounds (`uncertainty_ranges.json`) were fitted on validation outages and evaluated on held-out test outages:

| Outage Duration | Fallback MAE (min) | Median AE (min) | Range Width (min) | Empirical Coverage |
| :--- | :--- | :--- | :--- | :--- |
| `30s` | `6.8591` | `3.0512` | `28.42` | `82.96%` |
| `60s` | `7.0865` | `3.1538` | `29.16` | `83.52%` |
| `120s` | `7.2416` | `3.3204` | `30.01` | `83.92%` |
| `300s` | `7.7272` | `3.7179` | `32.11` | `85.96%` |
| `600s` | `9.0874` | `5.1643` | `34.18` | `84.13%` |

*Note: Ranges are empirical approximations from synthetic outages and are not presented as guaranteed arrival windows.*
