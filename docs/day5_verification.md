# Day 5 Manual End-to-End Verification Guide

1. **Admin Login & Simulator Start:** Sign in at `http://localhost:3000/login` as `admin@ps10-demo.example` (`SEED_ADMIN_PASSWORD`), open `/admin/simulator`, and start `BUS-01` (`SCH-AM-01`).
2. **Parent Live Countdown:** In an incognito window, sign in as `parent1@ps10-demo.example` (`SEED_PARENT_PASSWORD`) at `http://localhost:3000/parent`. Verify the arrival card displays `HH:MM:SS` countdown updating every second, expected arrival clock time, scheduled pickup, and `SSE: Connected` + `GPS: LIVE`.
3. **Traffic Sensitivity:** In `/admin/simulator`, switch `BUS-01` traffic from `NORMAL` to `HEAVY`. Verify the parent ETA updates via SSE `eta_update`.
4. **GPS Outage & Fallback:** Disconnect GPS on `BUS-01`. Verify after 30s (`STALE`: `"Location update delayed. Showing an estimated arrival."`), after 120s (`EXTENDED_OUTAGE`: `"Live location unavailable. Arrival estimate may change."`), and after 600s (`UNAVAILABLE`: `"Unable to estimate arrival. Scheduled pickup: [time]."`).
5. **GPS Recovery:** Reconnect GPS and verify automatic recovery back to `GPS: LIVE` and LightGBM predictions.
6. **Delay, Arrival & Completion Notifications:** Trigger a >5 min delay and let `BUS-01` dwell at the assigned stop and complete its route. Verify one `DELAY`, one `ARRIVAL`, and one `COMPLETION` notification appear in the Parent Notification Centre, mark one as read, and verify `parent2@ps10-demo.example` cannot access `parent1`'s notifications (`404`).
