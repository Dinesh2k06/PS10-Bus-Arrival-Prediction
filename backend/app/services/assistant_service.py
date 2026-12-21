"""Deterministic, rule-based Journey Assistant (no external LLM APIs)."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.schemas.journey import (
    AssistantQuickIntent,
    AssistantStatusCode,
    JourneyAssistantOut,
    JourneyPointOut,
    JourneySummaryOut,
    QuickQuestionAnswerOut,
)

IST = ZoneInfo("Asia/Kolkata")
SLOW_SPEED_RATIO = 0.5
MIN_HIST_SPEED_FOR_SLOW_KMH = 10.0
APPROACHING_DISTANCE_M = 500.0
STATIONARY_SPEED_KMH = 1.5
STATIONARY_MIN_DURATION_SEC = 30.0


def _journey_terms(journey_type: str) -> tuple[str, str, str]:
    if journey_type == "EVENING_DROPOFF":
        return ("evening drop-off journey", "drop-off stop", "travelling from school")
    return ("morning pickup journey", "pickup stop", "travelling towards school")


def build_journey_assistant(
    *,
    journey: JourneySummaryOut,
    route_points: list[JourneyPointOut],
    recent_speeds_with_ts: list[tuple[float, datetime]],
    hist_segment_speed_kmh: float | None,
    assigned_eta_predicted: datetime | None,
    assigned_eta_delay_min: float | None,
    assigned_eta_delayed: bool,
    near_verified_stop: bool,
    now: datetime | None = None,
) -> JourneyAssistantOut:
    """Derive deterministic assistant state & parent-friendly message from verified evidence."""
    ts_now = now or datetime.now(timezone.utc)
    journey_label, stop_label, direction_phrase = _journey_terms(journey.journey_type)
    assigned_point = next((p for p in route_points if p.is_assigned_stop), None)
    pred_avail = assigned_eta_predicted is not None

    def _make(
        code: AssistantStatusCode,
        key: str,
        reason: str,
        msg: str,
        params: dict | None = None,
        obs: list[str] | None = None,
    ) -> JourneyAssistantOut:
        return JourneyAssistantOut(
            status_code=code,
            message_key=key,
            tamil_message_key=f"ta.{key}",
            message_parameters=params or {},
            assistant_message=msg,
            reason_code=reason,
            updated_at=ts_now,
            supporting_observations=obs or [],
            gps_freshness=journey.gps_freshness,
            is_delayed=assigned_eta_delayed,
            delay_minutes=assigned_eta_delay_min,
            prediction_available=pred_avail,
        )

    if journey.trip_status == "CANCELLED":
        return _make(
            "TRIP_CANCELLED",
            "assistant.trip_cancelled",
            "TRIP_CANCELLED",
            f"This {journey_label} has been cancelled by the school administrator.",
        )

    if journey.trip_status == "COMPLETED":
        return _make(
            "TRIP_COMPLETED",
            "assistant.trip_completed",
            "DESTINATION_REACHED",
            f"Your bus has reached its final destination ({journey.destination}).",
            params={"destination": journey.destination},
        )

    if journey.trip_status == "SCHEDULED":
        return _make(
            "NOT_STARTED",
            "assistant.not_started",
            "TRIP_SCHEDULED",
            f"The {journey_label} has not started yet.",
        )

    if assigned_point is not None and assigned_point.status == "ARRIVED":
        return _make(
            "ASSIGNED_STOP_ARRIVED",
            "assistant.assigned_stop_arrived",
            "VERIFIED_STOP_ARRIVAL",
            f"Your bus has arrived at your assigned {stop_label} ({assigned_point.display_name}).",
            params={"stop_name": assigned_point.display_name},
            obs=["two_consecutive_geofence_observations"],
        )

    if assigned_point is not None and assigned_point.status == "PASSED":
        return _make(
            "ASSIGNED_STOP_ARRIVED",
            "assistant.assigned_stop_passed_unconfirmed",
            "PASSED_STOP_UNCONFIRMED",
            f"Your bus has passed your assigned {stop_label} ({assigned_point.display_name}). Arrival could not be confirmed.",
            params={"stop_name": assigned_point.display_name},
            obs=["verified_route_progress_beyond_stop"],
        )

    # Stale / outage / unavailable GPS: never describe current movement as verified fact
    if journey.gps_freshness == "STALE":
        return _make(
            "DEPARTED",
            "assistant.gps_stale",
            "GPS_STALE",
            "Live location updates are delayed. Showing an estimated arrival.",
            obs=[f"gps_freshness={journey.gps_freshness}"],
        )

    if journey.gps_freshness in ("EXTENDED_OUTAGE", "UNAVAILABLE"):
        return _make(
            "DEPARTED",
            "assistant.gps_unavailable",
            "GPS_OUTAGE",
            "Live location is unavailable. The last verified position is shown.",
            obs=[f"gps_freshness={journey.gps_freshness}"],
        )

    # LIVE GPS rules
    if (
        journey.remaining_distance_m is not None
        and 0.0 < journey.remaining_distance_m <= APPROACHING_DISTANCE_M
    ):
        return _make(
            "APPROACHING_ASSIGNED_STOP",
            "assistant.approaching_stop",
            "WITHIN_500M_OF_ASSIGNED_STOP",
            f"Your bus is approaching your {stop_label}. Please get ready.",
            params={"remaining_distance_m": round(journey.remaining_distance_m)},
            obs=[f"remaining_distance_m={round(journey.remaining_distance_m)}"],
        )

    cur_speed = journey.current_speed_kmh or 0.0
    if near_verified_stop and cur_speed <= 5.0:
        return _make(
            "WAITING_AT_STOP",
            "assistant.waiting_at_stop",
            "DWELLING_AT_VERIFIED_STOP",
            f"Your bus is waiting at a {stop_label}.",
            obs=[f"speed_kmh={cur_speed:.1f}"],
        )

    # Sustained stationary outside a verified stop (>= 30s)
    if len(recent_speeds_with_ts) >= 2:
        stationary = [s for s, _ in recent_speeds_with_ts if s <= STATIONARY_SPEED_KMH]
        if len(stationary) == len(recent_speeds_with_ts):
            span_sec = abs(
                (recent_speeds_with_ts[0][1] - recent_speeds_with_ts[-1][1]).total_seconds()
            )
            if span_sec >= STATIONARY_MIN_DURATION_SEC:
                return _make(
                    "TEMPORARILY_STOPPED",
                    "assistant.temporarily_stopped",
                    "STATIONARY_OUTSIDE_STOP",
                    "Your bus is temporarily stationary. We are monitoring its progress.",
                    obs=[f"stationary_span_sec={round(span_sec)}"],
                )

    # Sustained slow movement (< 50% of reliable historical segment speed)
    avg_spd = journey.recent_avg_speed_kmh
    if (
        len(recent_speeds_with_ts) >= 2
        and avg_spd is not None
        and hist_segment_speed_kmh is not None
        and hist_segment_speed_kmh >= MIN_HIST_SPEED_FOR_SLOW_KMH
        and avg_spd < hist_segment_speed_kmh * SLOW_SPEED_RATIO
    ):
        return _make(
            "MOVING_SLOWLY",
            "assistant.moving_slowly",
            "SUSTAINED_LOW_SPEED",
            "Your bus is moving slower than usual, which may affect its arrival time.",
            params={
                "recent_avg_speed_kmh": round(avg_spd, 1),
                "historical_speed_kmh": round(hist_segment_speed_kmh, 1),
            },
            obs=[
                f"recent_avg_speed_kmh={avg_spd:.1f}",
                f"hist_segment_speed_kmh={hist_segment_speed_kmh:.1f}",
            ],
        )

    if journey.progress_percent <= 5.0:
        return _make(
            "DEPARTED",
            "assistant.departed",
            "JOURNEY_STARTED",
            f"Your bus has started its {journey_label} ({direction_phrase}).",
        )

    return _make(
        "MOVING_NORMALLY",
        "assistant.moving_normally",
        "NORMAL_PROGRESSION",
        f"Your bus is travelling normally towards your {stop_label}.",
        obs=[f"progress_percent={journey.progress_percent:.1f}"],
    )


def answer_quick_question(
    *,
    intent: AssistantQuickIntent,
    journey: JourneySummaryOut,
    route_points: list[JourneyPointOut],
    assistant: JourneyAssistantOut,
    now: datetime | None = None,
) -> QuickQuestionAnswerOut:
    """Answer predefined parent quick questions strictly from authorised journey state."""
    ts_now = now or datetime.now(timezone.utc)
    assigned_point = next((p for p in route_points if p.is_assigned_stop), None)
    _, stop_label, _ = _journey_terms(journey.journey_type)

    if intent == "WHERE_IS_MY_BUS":
        if journey.last_passed_landmark:
            loc_phrase = f"past {journey.last_passed_landmark}"
        elif journey.last_verified_stop:
            loc_phrase = f"past {journey.last_verified_stop}"
        else:
            loc_phrase = f"near {journey.origin}"
        ans = (
            f"Bus {journey.bus_code} is currently {loc_phrase} "
            f"({journey.progress_percent:.0f}% of the route completed, GPS: {journey.gps_freshness})."
        )
        return QuickQuestionAnswerOut(
            intent=intent,
            answer=ans,
            message_key="qa.where_is_my_bus",
            tamil_message_key="ta.qa.where_is_my_bus",
            updated_at=ts_now,
        )

    if intent == "WHEN_WILL_IT_ARRIVE":
        if assigned_point and assigned_point.status == "ARRIVED" and assigned_point.actual_arrival:
            t_str = assigned_point.actual_arrival.astimezone(IST).strftime("%I:%M %p")
            ans = f"Your bus arrived at {assigned_point.display_name} at {t_str} IST."
        elif assigned_point and assigned_point.status == "PASSED":
            ans = f"Your bus has already passed {assigned_point.display_name}, but arrival could not be confirmed."
        elif assigned_point and assigned_point.predicted_arrival:
            t_str = assigned_point.predicted_arrival.astimezone(IST).strftime("%I:%M %p")
            ans = f"Estimated arrival at {assigned_point.display_name} is {t_str} IST."
        elif assigned_point and assigned_point.scheduled_arrival:
            t_str = assigned_point.scheduled_arrival.astimezone(IST).strftime("%I:%M %p")
            ans = f"Live arrival estimate is unavailable. Scheduled arrival is {t_str} IST."
        else:
            ans = "Arrival estimate is currently unavailable."
        return QuickQuestionAnswerOut(
            intent=intent,
            answer=ans,
            message_key="qa.when_will_it_arrive",
            tamil_message_key="ta.qa.when_will_it_arrive",
            updated_at=ts_now,
        )

    if intent == "WHY_IS_IT_LATE":
        if not assistant.is_delayed:
            ans = "Your bus is currently operating within its scheduled arrival window."
        elif assistant.status_code == "MOVING_SLOWLY":
            ans = (
                f"Estimated arrival is ~{max(1, round(assistant.delay_minutes or 0))} minutes "
                "later than scheduled; recent observed speeds are slower than historical segment averages."
            )
        else:
            ans = (
                f"Estimated arrival is ~{max(1, round(assistant.delay_minutes or 0))} minutes "
                "later than scheduled based on current route progress."
            )
        return QuickQuestionAnswerOut(
            intent=intent,
            answer=ans,
            message_key="qa.why_is_it_late",
            tamil_message_key="ta.qa.why_is_it_late",
            updated_at=ts_now,
        )

    if intent == "WHEN_SHOULD_I_GET_READY":
        if assigned_point and assigned_point.status == "ARRIVED":
            ans = f"Your bus has already arrived at your {stop_label}."
        elif assigned_point and assigned_point.status == "PASSED":
            ans = f"Your bus has already passed your {stop_label} ({assigned_point.display_name})."
        elif journey.remaining_distance_m is not None and journey.remaining_distance_m <= APPROACHING_DISTANCE_M:
            ans = f"Your bus is within {round(journey.remaining_distance_m)}m of your {stop_label}. Please be ready now."
        elif journey.stops_before_assigned_stop is not None:
            ans = (
                f"There are {journey.stops_before_assigned_stop} stop(s) remaining before your {stop_label} "
                f"({round(journey.remaining_distance_m or 0)}m away)."
            )
        else:
            ans = "Please monitor the live countdown for when the bus approaches your stop."
        return QuickQuestionAnswerOut(
            intent=intent,
            answer=ans,
            message_key="qa.when_should_i_get_ready",
            tamil_message_key="ta.qa.when_should_i_get_ready",
            updated_at=ts_now,
        )

    if intent == "WHY_IS_LOCATION_NOT_UPDATING":
        if journey.gps_freshness == "LIVE":
            ans = "Live GPS updates are arriving normally."
        else:
            ans = (
                f"GPS signal is currently {journey.gps_freshness}. "
                "We freeze the bus marker at its last verified position rather than inventing movement."
            )
        return QuickQuestionAnswerOut(
            intent=intent,
            answer=ans,
            message_key="qa.why_location_not_updating",
            tamil_message_key="ta.qa.why_location_not_updating",
            updated_at=ts_now,
        )

    if intent == "HAS_BUS_ARRIVED":
        if assigned_point and assigned_point.status == "ARRIVED":
            ans = f"Yes, verified arrival was confirmed at {assigned_point.display_name}."
        elif assigned_point and assigned_point.status == "PASSED":
            ans = f"Your bus has passed {assigned_point.display_name}, though arrival could not be confirmed due to missing GPS evidence."
        else:
            ans = f"No, verified arrival at your {stop_label} has not been confirmed yet."
        return QuickQuestionAnswerOut(
            intent=intent,
            answer=ans,
            message_key="qa.has_bus_arrived",
            tamil_message_key="ta.qa.has_bus_arrived",
            updated_at=ts_now,
        )

    # WHAT_IS_NEXT_STOP
    ans = (
        f"Next scheduled stop: {journey.next_stop}."
        if journey.next_stop
        else f"Heading towards final destination: {journey.destination}."
    )
    return QuickQuestionAnswerOut(
        intent=intent,
        answer=ans,
        message_key="qa.what_is_next_stop",
        tamil_message_key="ta.qa.what_is_next_stop",
        updated_at=ts_now,
    )
