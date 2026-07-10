from __future__ import annotations

import base64
import json
from datetime import date, datetime, time, timezone
from typing import Any, Iterable


def items(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [value for value in payload if isinstance(value, dict)]
    if not isinstance(payload, dict):
        return []
    for key in ("data", "items", "list", "result", "records", "event", "events"):
        value = payload.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
        if isinstance(value, dict):
            nested = items(value)
            if nested:
                return nested
    return [payload] if payload else []


def timestamp(item: dict[str, Any], fallback: date | None = None) -> int:
    for key in ("timestamp", "time", "date_time", "dateTime", "start_time", "startTime", "start", "date"):
        if key not in item or item[key] in (None, ""):
            continue
        value = item[key]
        if isinstance(value, (int, float)):
            return int(value / 1000 if value > 10_000_000_000 else value)
        text = str(value).replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(text)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return int(parsed.timestamp())
        except ValueError:
            continue
    day = fallback or date.today()
    return int(datetime.combine(day, time.min, tzinfo=timezone.utc).timestamp())


def device_identifier(item: dict[str, Any]) -> str:
    for key in ("device_id", "deviceId", "did", "mac", "serial", "deviceMac"):
        if item.get(key):
            return str(item[key])
    return "account"


def number(item: dict[str, Any], *keys: str) -> float | None:
    for key in keys:
        value: Any = item
        for part in key.split("."):
            if not isinstance(value, dict) or part not in value:
                value = None
                break
            value = value[part]
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
        if isinstance(value, str):
            try:
                return float(value)
            except ValueError:
                pass
    return None


def decoded_summary(item: dict[str, Any]) -> dict[str, Any]:
    raw = item.get("summary") or item.get("value") or item.get("data")
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str):
        return {}
    candidates = [raw]
    try:
        candidates.insert(0, base64.b64decode(raw).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        pass
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except (ValueError, TypeError):
            continue
    return {}


def numeric_leaves(value: Any, prefix: str = "") -> Iterable[tuple[str, float]]:
    if isinstance(value, dict):
        for key, item in value.items():
            child = f"{prefix}.{key}" if prefix else str(key)
            yield from numeric_leaves(item, child)
    elif isinstance(value, list):
        return
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        yield prefix, float(value)


def workout(item: dict[str, Any], sport_hint: str) -> dict[str, Any]:
    started = timestamp(item)
    return {
        "workout_key": str(item.get("trackid") or item.get("track_id") or item.get("id") or f"{sport_hint}:{started}"),
        "started_at": started,
        "sport": str(item.get("sport") or item.get("type") or item.get("sportType") or sport_hint),
        "duration_seconds": number(item, "duration", "duration_seconds", "runTime", "run_time"),
        "distance_meters": number(item, "distance", "distance_meters", "runDistance"),
        "calories": number(item, "calories", "calorie", "calorieNum"),
        "device_key": device_identifier(item),
        "payload": item,
    }
