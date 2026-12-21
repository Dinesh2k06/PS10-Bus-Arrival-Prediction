# Route-by-Route Schedule Audit (Stored Geometry & V2 Training Stats)

All distances are computed from stored `route_geometry` coordinates in PostgreSQL (synthetic Coimbatore routes).

## Morning Routes (Current: `07:05:00 -> 07:50:00`, 45 min)

| Schedule | Route | Total km | Seg 0 (Depot→Stop 1) | Current Seg 0 Req Speed | Hist Med Speeds | Recommended Dep→End (30s buf/seg) | Status |
| :--- | :--- | ---: | ---: | ---: | ---: | :--- | :--- |
| `SCH-AM-01` | `RT-01` | 18.09 | 5.67 km (10m) | 34.0 km/h | 22.6–24.8 km/h | `06:55:00 -> 07:50:00` (55m) | Feasible |
| `SCH-AM-02` | `RT-02` | 30.16 | 14.87 km (10m) | **89.2 km/h** | 20.2–24.8 km/h | `06:20:00 -> 07:50:00` (90m) | **Unrealistic Seg 0** |
| `SCH-AM-03` | `RT-03` | 15.24 | 5.47 km (10m) | 32.8 km/h | 21.8–25.0 km/h | `07:02:00 -> 07:50:00` (48m) | Feasible |
| `SCH-AM-04` | `RT-04` | 24.45 | 12.27 km (10m) | **73.6 km/h** | 17.2–23.9 km/h | `06:28:00 -> 07:50:00` (82m) | **Unrealistic Seg 0** |
| `SCH-AM-05` | `RT-05` | 20.01 | 7.32 km (10m) | **43.9 km/h** (Seg 2: **44.4 km/h**) | 18.6–24.8 km/h | `06:48:00 -> 07:50:00` (62m) | **Unrealistic Seg 0 & 2** |

## Evening Routes (Current: `15:30:00 -> 16:05:00`, 35 min)

| Schedule | Route | Total km | Max Seg Req Speed | Hist Med Speeds | Recommended Dep→End (30s buf/seg) | Status |
| :--- | :--- | ---: | ---: | ---: | :--- | :--- |
| `SCH-PM-01` | `RT-01` | 12.42 | 23.7 km/h | 17.8–20.7 km/h | `15:30:00 -> 16:17:00` (47m) | Feasible |
| `SCH-PM-02` | `RT-02` | 15.29 | 34.3 km/h (Seg 4) | 21.7–24.2 km/h | `15:30:00 -> 16:17:00` (47m) | Feasible |
| `SCH-PM-03` | `RT-03` | 9.76 | 19.6 km/h | 19.6–22.8 km/h | `15:30:00 -> 16:06:00` (36m) | Feasible |
| `SCH-PM-04` | `RT-04` | 12.18 | 29.2 km/h | 20.6–24.5 km/h | `15:30:00 -> 16:11:00` (41m) | Feasible |
| `SCH-PM-05` | `RT-05` | 12.69 | **44.4 km/h** (Seg 3) | 21.2–24.2 km/h | `15:30:00 -> 16:11:00` (41m) | **Unrealistic Seg 3** |
