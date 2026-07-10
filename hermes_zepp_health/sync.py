from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Callable

from .client import ZeppAPIError, ZeppClient, ZeppUnauthorized, ZeppUnavailable
from .normalize import decoded_summary, device_identifier, items, number, numeric_leaves, timestamp, workout
from .secrets import redact
from .storage import HealthStore

GENERIC_STREAMS = {
    "readiness": ("readiness", "watch_score"),
    "daily_health": ("DailyHealth", "summary"),
    "body_battery": ("Charge", "real_data"),
    "stress": ("Charge", "stress_data"),
    "hrv": ("hrv_sdnn", "real_data"),
    "hrv_rmssd": ("HRVRMSSD", "real_data"),
    "respiratory_rate": ("RespiratoryRate", "real_data"),
    "temperature": ("readiness", "watch_score"),
}
USER_STREAMS = {
    "pai": ("PaiHealthInfo", None),
    "spo2": ("blood_oxygen", "click"),
}
SPORTS = ("all", "run", "walking", "ride", "swimming", "hiking", "strength_training", "free_training")
CANONICAL = {
    "readiness": (("score", "readinessScore", "readiness_score"), "readiness_score", "score"),
    "body_battery": (("value", "charge", "bodyBattery", "body_battery"), "body_battery", "score"),
    "stress": (("value", "stress", "stressScore", "stress_score"), "stress", "score"),
    "hrv": (("value", "sdnn", "hrv"), "hrv_sdnn_ms", "ms"),
    "hrv_rmssd": (("value", "rmssd"), "hrv_rmssd_ms", "ms"),
    "respiratory_rate": (("value", "rate", "respiratoryRate"), "respiratory_rate", "breaths/min"),
    "pai": (("value", "pai", "totalPai"), "pai", "score"),
    "spo2": (("value", "spo2", "oxygen", "bloodOxygen"), "spo2_percent", "%"),
    "temperature": (("skinTempCalibrated", "skinTemperature", "temperature"), "skin_temperature", "C"),
}


@dataclass
class SyncResult:
    status: str
    kind: str
    start: str
    end: str
    records: int
    streams: dict[str, str]

    def as_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


class Synchronizer:
    def __init__(self, client: ZeppClient | None = None, store: HealthStore | None = None):
        self.client = client or ZeppClient()
        self.store = store or HealthStore(self.client.paths)

    def incremental(self, days: int = 3) -> SyncResult:
        end = date.today()
        return self.sync_range(end - timedelta(days=max(1, days) - 1), end, "incremental")

    def backfill(self, start: date, end: date | None = None, chunk_days: int = 30) -> dict[str, Any]:
        end = end or date.today()
        cursor = start
        total = 0
        chunks = []
        while cursor <= end:
            chunk_end = min(cursor + timedelta(days=chunk_days - 1), end)
            result = self.sync_range(cursor, chunk_end, "backfill")
            total += result.records
            chunks.append({"start": result.start, "end": result.end, "records": result.records})
            cursor = chunk_end + timedelta(days=1)
        return {"status": "success", "start": start.isoformat(), "end": end.isoformat(), "records": total, "chunks": chunks}

    def sync_range(self, start: date, end: date, kind: str) -> SyncResult:
        run_id = self.store.begin_run(kind)
        total = 0
        statuses: dict[str, str] = {}
        try:
            self._devices()
            operations: list[tuple[str, Callable[[], Any], Callable[[Any, str, date], int]]] = [
                ("activity", lambda: self.client.band_data(start, end), self._band),
                ("sleep", lambda: self.client.band_data(start, end), self._band_sleep),
                ("heart_rate", lambda: self.client.heart_rate(start, end), self._heart_rate),
                ("measurements", lambda: self.client.weights(start, end), self._measurements),
                ("training_load", lambda: self.client.watch_statistic("SPORT_LOAD", start, end), self._events),
                ("vo2_max", lambda: self.client.watch_statistic("VO2_MAX", start, end), self._events),
            ]
            for stream, (event_type, data_type) in GENERIC_STREAMS.items():
                operations.append((stream, lambda et=event_type, dt=data_type: self.client.generic_events(et, dt, start, end), self._events))
            for stream, (event_type, data_type) in USER_STREAMS.items():
                operations.append((stream, lambda et=event_type, dt=data_type: self.client.user_events(et, dt, start, end), self._events))
            for stream, fetch, normalizer in operations:
                count, status = self._run_stream(stream, fetch, normalizer, start)
                total += count
                statuses[stream] = status
            count, status = self._run_workouts(start, end)
            total += count
            statuses["workouts"] = status
            self.store.finish_run(run_id, "success", total)
            return SyncResult("success", kind, start.isoformat(), end.isoformat(), total, statuses)
        except Exception as exc:
            self.store.finish_run(run_id, "failed", total, str(redact(str(exc))))
            try:
                from .alerts import maybe_alert

                maybe_alert(self.store, self.client.paths)
            except Exception:
                pass
            raise

    def _run_stream(self, stream: str, fetch: Callable[[], Any], normalizer: Callable[[Any, str, date], int], fallback: date) -> tuple[int, str]:
        try:
            payload = fetch()
            count = normalizer(payload, stream, fallback)
            status = "supported" if count else "empty"
            self.store.set_stream_status(stream, status, count)
            return count, status
        except ZeppUnauthorized:
            self.store.set_stream_status(stream, "unauthorized")
            return 0, "unauthorized"
        except ZeppUnavailable as exc:
            self.store.set_stream_status(stream, "unavailable", detail=str(redact(str(exc))))
            return 0, "unavailable"
        except ZeppAPIError as exc:
            self.store.set_stream_status(stream, "unavailable", detail=str(redact(str(exc))))
            return 0, "unavailable"

    def _devices(self) -> None:
        try:
            for item in items(self.client.devices()):
                identifier = device_identifier(item)
                if identifier != "account":
                    self.store.upsert_device(identifier, str(item.get("model") or item.get("deviceName") or "unknown"))
        except (ZeppUnavailable, ZeppUnauthorized):
            return

    def _device_key(self, item: dict[str, Any]) -> str:
        identifier = device_identifier(item)
        return "account" if identifier == "account" else hashlib.sha256(identifier.encode()).hexdigest()[:24]

    def _band(self, payload: Any, stream: str, fallback: date) -> int:
        count = 0
        for item in items(payload):
            summary = decoded_summary(item)
            steps = number(summary, "stp.ttl", "steps", "step")
            distance = number(summary, "stp.dis", "distance")
            calories = number(summary, "stp.cal", "calories", "calorie")
            observed = timestamp(item, fallback)
            device = self._device_key(item)
            for metric, value, unit in (
                ("steps", steps, "count"),
                ("distance_meters", distance, "m"),
                ("active_calories", calories, "kcal"),
            ):
                if value is not None:
                    count += self.store.upsert_observation(metric, observed, value, unit=unit, device_key=device, payload=summary)
        return count

    def _band_sleep(self, payload: Any, stream: str, fallback: date) -> int:
        count = 0
        for item in items(payload):
            summary = decoded_summary(item)
            sleep = summary.get("slp") if isinstance(summary.get("slp"), dict) else summary
            duration = number(sleep, "duration", "ttl", "total", "totalSleep")
            deep = number(sleep, "dp", "deep", "deepSleep")
            light = number(sleep, "lt", "light", "lightSleep")
            score = number(sleep, "score", "sleepScore")
            observed = timestamp(item, fallback)
            device = self._device_key(item)
            for metric, value, unit in (
                ("sleep_duration_minutes", duration, "min"),
                ("sleep_deep_minutes", deep, "min"),
                ("sleep_light_minutes", light, "min"),
                ("sleep_score", score, "score"),
            ):
                if value is not None:
                    count += self.store.upsert_observation(metric, observed, value, unit=unit, device_key=device, payload=sleep)
        return count

    def _heart_rate(self, payload: Any, stream: str, fallback: date) -> int:
        count = 0
        for item in items(payload):
            value = number(item, "value", "heartRate", "heart_rate", "bpm")
            if value and 20 <= value <= 260:
                count += self.store.upsert_observation("heart_rate_bpm", timestamp(item, fallback), value, unit="bpm", device_key=self._device_key(item), payload=item)
        return count

    def _measurements(self, payload: Any, stream: str, fallback: date) -> int:
        count = 0
        for item in items(payload):
            observed = timestamp(item, fallback)
            for metric, keys, unit in (
                ("weight_kg", ("weight", "weightKg"), "kg"),
                ("body_fat_percent", ("bodyFat", "body_fat"), "%"),
                ("bmi", ("bmi",), None),
            ):
                value = number(item, *keys)
                if value is not None:
                    count += self.store.upsert_observation(metric, observed, value, unit=unit, payload=item)
        return count

    def _events(self, payload: Any, stream: str, fallback: date) -> int:
        count = 0
        for item in items(payload):
            observed = timestamp(item, fallback)
            body = item.get("value") if isinstance(item.get("value"), dict) else item
            canonical = CANONICAL.get(stream)
            if canonical:
                keys, metric, unit = canonical
                value = number(body, *keys)
                if value is not None:
                    if stream == "temperature" and abs(value) > 100:
                        value /= 100
                    count += self.store.upsert_observation(metric, observed, value, unit=unit, device_key=self._device_key(item), payload=item)
            for path, value in numeric_leaves(body):
                if path and path.lower() not in {"timestamp", "time", "userid", "user_id", "id"}:
                    count += self.store.upsert_observation(f"{stream}.{path}", observed, value, device_key=self._device_key(item), payload=item)
        return count

    def _run_workouts(self, start: date, end: date) -> tuple[int, str]:
        total = 0
        available = False
        for sport in SPORTS:
            try:
                payload = self.client.workouts(sport, start, end)
                available = True
                for item in items(payload):
                    total += self.store.upsert_workout(workout(item, sport))
                if sport == "all" and items(payload):
                    break
            except (ZeppUnavailable, ZeppUnauthorized):
                continue
        status = "supported" if total else "empty" if available else "unavailable"
        self.store.set_stream_status("workouts", status, total)
        return total, status
