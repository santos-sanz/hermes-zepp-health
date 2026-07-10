from __future__ import annotations

import json
from typing import Any, Callable

from . import analytics
from .alerts import maybe_alert
from .schedule import get_schedule, restore_schedule, set_schedule
from .secrets import redact
from .sync import Synchronizer


def _response(operation: Callable[[], dict[str, Any]]) -> str:
    try:
        return json.dumps(operation(), sort_keys=True, default=str)
    except Exception as exc:
        return json.dumps({"status": "error", "error": redact(str(exc))}, sort_keys=True)


def status_handler(args: dict[str, Any], **kwargs: Any) -> str:
    return _response(analytics.status)


def sync_handler(args: dict[str, Any], **kwargs: Any) -> str:
    def run() -> dict[str, Any]:
        result = Synchronizer().incremental(int(args.get("days", 3))).as_dict()
        result["alert"] = maybe_alert()
        return result

    return _response(run)


def schedule_handler(args: dict[str, Any], **kwargs: Any) -> str:
    def run() -> dict[str, Any]:
        action = args.get("action")
        if action == "get":
            return get_schedule()
        if action == "reset":
            return restore_schedule()
        if action == "set":
            times = args.get("times")
            if not isinstance(times, list) or not times:
                raise ValueError("times is required for schedule set")
            return set_schedule([str(value) for value in times], args.get("timezone"))
        raise ValueError("action must be get, set or reset")

    return _response(run)


def context_handler(args: dict[str, Any], **kwargs: Any) -> str:
    return _response(lambda: analytics.context(int(args.get("days", 7)), int(args.get("baseline_days", 28))))


def query_handler(args: dict[str, Any], **kwargs: Any) -> str:
    return _response(
        lambda: analytics.query(str(args["metric"]), args.get("start"), args.get("end"), int(args.get("limit", 500)))
    )


def workouts_handler(args: dict[str, Any], **kwargs: Any) -> str:
    return _response(lambda: analytics.workouts(args.get("start"), args.get("end"), int(args.get("limit", 100))))
