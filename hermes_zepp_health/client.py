from __future__ import annotations

import random
import time
import uuid
from datetime import date, datetime, time as day_time, timedelta, timezone
from typing import Any

import requests

from .auth import SessionData, ZeppAuthenticator
from .paths import Paths


class ZeppAPIError(RuntimeError):
    pass


class ZeppUnauthorized(ZeppAPIError):
    pass


class ZeppUnavailable(ZeppAPIError):
    pass


class ZeppClient:
    def __init__(
        self,
        paths: Paths | None = None,
        http: requests.Session | None = None,
        timeout: int = 30,
        max_attempts: int = 4,
    ):
        self.paths = paths or Paths.discover()
        self.http = http or requests.Session()
        self.auth = ZeppAuthenticator(self.paths, self.http, timeout)
        self.session = self.auth.load()
        self.timeout = timeout
        self.max_attempts = max_attempts

    def ensure_session(self, force: bool = False) -> SessionData:
        if force or self.session is None:
            self.session = self.auth.authenticate()
        return self.session

    @property
    def base_url(self) -> str:
        return f"https://{self.ensure_session().api_host}"

    def request_json(self, method: str, path: str, *, params: dict[str, Any] | None = None) -> Any:
        refreshed = False
        last_error: Exception | None = None
        for attempt in range(self.max_attempts):
            session = self.ensure_session(force=False)
            headers = {
                "apptoken": session.app_token,
                "appname": "com.huami.midong",
                "appplatform": "ios_phone",
                "v": "2.0",
                "vn": "10.2.5",
                "cv": "1722_10.2.5",
                "vb": "202604132257",
                "User-Agent": "Zepp/10.2.5 (iPhone; iOS 26.3.1; Scale/3.00)",
                "Accept": "*/*",
                "lang": "en",
                "timezone": "UTC",
            }
            query = {"r": str(uuid.uuid4()).upper(), **(params or {})}
            try:
                response = self.http.request(
                    method,
                    f"https://{session.api_host}{path}",
                    headers=headers,
                    params=query,
                    timeout=self.timeout,
                )
            except requests.RequestException as exc:
                last_error = exc
                if attempt + 1 == self.max_attempts:
                    break
                self._backoff(attempt)
                continue
            if response.status_code in (401, 403):
                if not refreshed:
                    self.ensure_session(force=True)
                    refreshed = True
                    continue
                raise ZeppUnauthorized(f"Zepp denied access to this data stream (HTTP {response.status_code})")
            if response.status_code == 429 or response.status_code >= 500:
                last_error = ZeppUnavailable(f"Temporary Zepp error (HTTP {response.status_code})")
                if attempt + 1 == self.max_attempts:
                    break
                retry_after = response.headers.get("Retry-After")
                if retry_after and retry_after.isdigit():
                    time.sleep(min(int(retry_after), 60))
                else:
                    self._backoff(attempt)
                continue
            if response.status_code in (404, 405):
                raise ZeppUnavailable(f"Zepp endpoint is unavailable (HTTP {response.status_code})")
            try:
                response.raise_for_status()
                return response.json()
            except (requests.RequestException, ValueError) as exc:
                raise ZeppAPIError(f"Invalid Zepp API response (HTTP {response.status_code})") from exc
        raise ZeppUnavailable("Zepp request failed after exponential retries") from last_error

    def devices(self) -> Any:
        session = self.ensure_session()
        return self.request_json("GET", f"/users/{session.user_id}/devices")

    def band_data(self, start: date, end: date) -> Any:
        session = self.ensure_session()
        return self.request_json(
            "GET",
            "/v1/data/band_data.json",
            params={
                "userid": session.user_id,
                "from_date": start.isoformat(),
                "to_date": end.isoformat(),
                "query_type": "detail",
                "byteLength": 8,
                "device_type": 0,
            },
        )

    def heart_rate(self, start: date, end: date) -> Any:
        session = self.ensure_session()
        return self._paged(
            f"/users/{session.user_id}/heartRate",
            {"startTime": _seconds(start), "endTime": _seconds(end + timedelta(days=1)) - 1, "limit": 1000, "type": 2},
            cursor_field="startTime",
            millisecond_cursor=False,
        )

    def weights(self, start: date, end: date) -> Any:
        session = self.ensure_session()
        return self._paged(
            f"/users/{session.user_id}/members/-1/weightRecords",
            {"fromTime": _seconds(start), "toTime": _seconds(end + timedelta(days=1)) - 1, "limit": 300, "isForward": 1},
            cursor_field="fromTime",
            millisecond_cursor=False,
        )

    def watch_statistic(self, statistic: str, start: date, end: date) -> Any:
        session = self.ensure_session()
        return self.request_json(
            "GET",
            f"/v2/watch/users/{session.user_id}/WatchSportStatistics/{statistic}",
            params={"startDay": start.isoformat(), "endDay": end.isoformat(), "limit": 900, "isReverse": "true"},
        )

    def generic_events(self, event_type: str, data_type: str, start: date, end: date) -> Any:
        return self._paged(
            "/v2/users/me/events",
            {"eventType": event_type, "subType": data_type, "from": _milliseconds(start), "to": _milliseconds(end + timedelta(days=1)) - 1, "limit": 200, "reverse": 0},
            cursor_field="from",
            millisecond_cursor=True,
        )

    def user_events(self, event_type: str, data_type: str | None, start: date, end: date) -> Any:
        session = self.ensure_session()
        params = {"eventType": event_type, "from": _milliseconds(start), "to": _milliseconds(end + timedelta(days=1)) - 1, "limit": 2000, "reverse": 0, "userId": session.user_id}
        if data_type:
            params["subType"] = data_type
        return self._paged(
            f"/users/{session.user_id}/events",
            params,
            cursor_field="from",
            millisecond_cursor=True,
        )

    def workouts(self, sport: str, start: date, end: date) -> Any:
        session = self.ensure_session()
        return self.request_json(
            "GET",
            f"/v1/sport/{sport}/history.json",
            params={
                "userid": session.user_id,
                "startTrackId": _milliseconds(start),
                "stopTrackId": _milliseconds(end + timedelta(days=1)) - 1,
                "need_sub_data": 1,
                "type": "",
            },
        )

    @staticmethod
    def _backoff(attempt: int) -> None:
        time.sleep(min((2**attempt) + random.random(), 30))

    def _paged(
        self,
        path: str,
        params: dict[str, Any],
        *,
        cursor_field: str,
        millisecond_cursor: bool,
        max_pages: int = 100,
    ) -> list[dict[str, Any]]:
        collected: list[dict[str, Any]] = []
        current = dict(params)
        limit = int(current.get("limit", 1000))
        for _ in range(max_pages):
            payload = self.request_json("GET", path, params=current)
            page = _payload_items(payload)
            collected.extend(page)
            if len(page) < limit:
                break
            values = [_record_time(item, milliseconds=millisecond_cursor) for item in page]
            values = [value for value in values if value is not None]
            if not values:
                break
            next_cursor = max(values) + 1
            if next_cursor <= int(current[cursor_field]):
                break
            current[cursor_field] = next_cursor
        return collected


def _seconds(value: date) -> int:
    return int(datetime.combine(value, day_time.min, tzinfo=timezone.utc).timestamp())


def _milliseconds(value: date) -> int:
    return _seconds(value) * 1000


def _payload_items(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("data", "items", "list", "records", "events"):
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
            if isinstance(value, dict):
                nested = _payload_items(value)
                if nested:
                    return nested
    return []


def _record_time(item: dict[str, Any], *, milliseconds: bool) -> int | None:
    for key in ("timestamp", "time", "date_time", "dateTime", "start_time", "startTime", "date"):
        value = item.get(key)
        if value in (None, ""):
            continue
        if isinstance(value, (int, float)):
            numeric = int(value)
        else:
            try:
                numeric = int(float(str(value)))
            except ValueError:
                try:
                    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
                    if parsed.tzinfo is None:
                        parsed = parsed.replace(tzinfo=timezone.utc)
                    numeric = int(parsed.timestamp())
                except ValueError:
                    continue
        if milliseconds and numeric < 10_000_000_000:
            numeric *= 1000
        if not milliseconds and numeric > 10_000_000_000:
            numeric //= 1000
        return numeric
    return None
