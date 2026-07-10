from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .config import parse_iso
from .schedule import get_schedule
from .storage import HealthStore

CORE_METRICS = (
    "steps",
    "sleep_duration_minutes",
    "sleep_score",
    "heart_rate_bpm",
    "hrv_sdnn_ms",
    "readiness_score",
    "stress",
    "body_battery",
    "spo2_percent",
    "training_load.value",
    "vo2_max.value",
)


def status(store: HealthStore | None = None) -> dict[str, Any]:
    store = store or HealthStore()
    now = int(datetime.now(timezone.utc).timestamp())
    last = store.last_success()
    latest = store.latest_data()
    age_hours = round((now - latest) / 3600, 2) if latest else None
    return {
        "status": "fresh" if age_hours is not None and age_hours <= 48 else "stale" if latest else "never_synced",
        "last_success": last,
        "latest_data": latest,
        "freshness_hours": age_hours,
        "consecutive_failures": store.consecutive_failures(),
        "schedule": get_schedule(store.paths),
        "streams": store.statuses(),
    }


def context(days: int = 7, baseline_days: int = 28, store: HealthStore | None = None) -> dict[str, Any]:
    store = store or HealthStore()
    state = status(store)
    now = int(datetime.now(timezone.utc).timestamp())
    recent_start = now - days * 86400
    baseline_start = recent_start - baseline_days * 86400
    available = set(store.metrics())
    metrics: dict[str, Any] = {}
    for metric in CORE_METRICS:
        if metric not in available:
            continue
        recent = store.numeric_summary(metric, recent_start, now)
        baseline = store.numeric_summary(metric, baseline_start, recent_start - 1)
        delta = None
        if recent["average"] is not None and baseline["average"] not in (None, 0):
            delta = round((float(recent["average"]) - float(baseline["average"])) / float(baseline["average"]) * 100, 2)
        metrics[metric] = {"recent": recent, "baseline": baseline, "average_change_percent": delta}
    return {
        "freshness": state["status"],
        "freshness_hours": state["freshness_hours"],
        "coverage": state["streams"],
        "recent_days": days,
        "baseline_days": baseline_days,
        "metrics": metrics,
        "scope": "Wellness, recovery and training context only; not medical diagnosis or treatment.",
    }


def query(metric: str, start: str | None, end: str | None, limit: int, store: HealthStore | None = None) -> dict[str, Any]:
    store = store or HealthStore()
    rows = store.query(metric, parse_iso(start), parse_iso(end, end=True), limit)
    return {"metric": metric, "status": "supported" if rows else "empty", "records": rows}


def workouts(start: str | None, end: str | None, limit: int, store: HealthStore | None = None) -> dict[str, Any]:
    store = store or HealthStore()
    rows = store.workout_rows(parse_iso(start), parse_iso(end, end=True), limit)
    aggregate = {
        "count": len(rows),
        "duration_seconds": sum(row["duration_seconds"] or 0 for row in rows),
        "distance_meters": sum(row["distance_meters"] or 0 for row in rows),
        "calories": sum(row["calories"] or 0 for row in rows),
    }
    return {"status": "supported" if rows else "empty", "aggregate": aggregate, "workouts": rows}
