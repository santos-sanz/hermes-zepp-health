from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .paths import Paths, secure_file

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS devices (
    device_key TEXT PRIMARY KEY,
    model TEXT,
    source TEXT NOT NULL DEFAULT 'zepp',
    first_seen INTEGER NOT NULL,
    last_seen INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS observations (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL DEFAULT 'zepp',
    device_key TEXT NOT NULL DEFAULT 'account',
    metric TEXT NOT NULL,
    observed_at INTEGER NOT NULL,
    value_num REAL,
    value_text TEXT,
    unit TEXT,
    payload_json TEXT,
    UNIQUE(source, device_key, metric, observed_at)
);
CREATE INDEX IF NOT EXISTS observations_metric_time ON observations(metric, observed_at);
CREATE TABLE IF NOT EXISTS workouts (
    source TEXT NOT NULL DEFAULT 'zepp',
    device_key TEXT NOT NULL DEFAULT 'account',
    workout_key TEXT NOT NULL,
    started_at INTEGER NOT NULL,
    sport TEXT,
    duration_seconds REAL,
    distance_meters REAL,
    calories REAL,
    payload_json TEXT,
    PRIMARY KEY(source, device_key, workout_key)
);
CREATE INDEX IF NOT EXISTS workouts_started_at ON workouts(started_at);
CREATE TABLE IF NOT EXISTS stream_status (
    stream TEXT PRIMARY KEY,
    status TEXT NOT NULL CHECK(status IN ('supported','empty','unauthorized','unavailable')),
    detail TEXT,
    checked_at INTEGER NOT NULL,
    records INTEGER NOT NULL DEFAULT 0,
    latest_at INTEGER
);
CREATE TABLE IF NOT EXISTS sync_runs (
    id INTEGER PRIMARY KEY,
    started_at INTEGER NOT NULL,
    finished_at INTEGER,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    records INTEGER NOT NULL DEFAULT 0,
    error TEXT
);
"""


class HealthStore:
    def __init__(self, paths: Paths | None = None):
        self.paths = paths or Paths.discover()
        self.paths.ensure()
        self.path = self.paths.database
        with self.connect() as database:
            database.executescript(SCHEMA)
        secure_file(self.path)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        database = sqlite3.connect(self.path)
        database.row_factory = sqlite3.Row
        try:
            yield database
            database.commit()
        finally:
            database.close()
            secure_file(self.path)
            secure_file(Path(f"{self.path}-wal"))
            secure_file(Path(f"{self.path}-shm"))

    def begin_run(self, kind: str) -> int:
        with self.connect() as db:
            cursor = db.execute(
                "INSERT INTO sync_runs(started_at, kind, status) VALUES (?, ?, 'running')",
                (_now(), kind),
            )
            return int(cursor.lastrowid)

    def finish_run(self, run_id: int, status: str, records: int, error: str | None = None) -> None:
        with self.connect() as db:
            db.execute(
                "UPDATE sync_runs SET finished_at=?, status=?, records=?, error=? WHERE id=?",
                (_now(), status, records, error, run_id),
            )

    def upsert_observation(
        self,
        metric: str,
        observed_at: int,
        value: Any,
        *,
        unit: str | None = None,
        device_key: str = "account",
        payload: Any = None,
    ) -> int:
        value_num = float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None
        value_text = None if value_num is not None or value is None else str(value)
        with self.connect() as db:
            cursor = db.execute(
                """
                INSERT INTO observations(source,device_key,metric,observed_at,value_num,value_text,unit,payload_json)
                VALUES ('zepp',?,?,?,?,?,?,?)
                ON CONFLICT(source,device_key,metric,observed_at) DO UPDATE SET
                  value_num=excluded.value_num,value_text=excluded.value_text,unit=excluded.unit,payload_json=excluded.payload_json
                """,
                (device_key, metric, observed_at, value_num, value_text, unit, _json(payload)),
            )
            return 1 if cursor.rowcount else 0

    def upsert_workout(self, workout: dict[str, Any]) -> int:
        payload = workout.get("payload")
        key = str(workout.get("workout_key") or _hash(_json(payload) or str(workout)))
        with self.connect() as db:
            cursor = db.execute(
                """
                INSERT INTO workouts(source,device_key,workout_key,started_at,sport,duration_seconds,distance_meters,calories,payload_json)
                VALUES ('zepp',?,?,?,?,?,?,?,?)
                ON CONFLICT(source,device_key,workout_key) DO UPDATE SET
                  started_at=excluded.started_at,sport=excluded.sport,duration_seconds=excluded.duration_seconds,
                  distance_meters=excluded.distance_meters,calories=excluded.calories,payload_json=excluded.payload_json
                """,
                (
                    workout.get("device_key", "account"),
                    key,
                    workout["started_at"],
                    workout.get("sport"),
                    workout.get("duration_seconds"),
                    workout.get("distance_meters"),
                    workout.get("calories"),
                    _json(payload),
                ),
            )
            return 1 if cursor.rowcount else 0

    def upsert_device(self, raw_identifier: str, model: str | None) -> str:
        device_key = _hash(raw_identifier)[:24]
        now = _now()
        with self.connect() as db:
            db.execute(
                """INSERT INTO devices(device_key,model,first_seen,last_seen) VALUES(?,?,?,?)
                ON CONFLICT(device_key) DO UPDATE SET model=excluded.model,last_seen=excluded.last_seen""",
                (device_key, model, now, now),
            )
        return device_key

    def set_stream_status(self, stream: str, status: str, records: int = 0, detail: str | None = None) -> None:
        with self.connect() as db:
            latest = db.execute(
                "SELECT MAX(observed_at) AS value FROM observations WHERE metric=? OR metric LIKE ?",
                (stream, f"{stream}.%"),
            ).fetchone()["value"]
            if stream == "workouts":
                latest = db.execute("SELECT MAX(started_at) AS value FROM workouts").fetchone()["value"]
            db.execute(
                """INSERT INTO stream_status(stream,status,detail,checked_at,records,latest_at) VALUES(?,?,?,?,?,?)
                ON CONFLICT(stream) DO UPDATE SET status=excluded.status,detail=excluded.detail,
                  checked_at=excluded.checked_at,records=excluded.records,latest_at=COALESCE(excluded.latest_at,stream_status.latest_at)""",
                (stream, status, detail, _now(), records, latest),
            )

    def query(self, metric: str, start: int | None, end: int | None, limit: int) -> list[dict[str, Any]]:
        clauses = ["metric = ?"]
        values: list[Any] = [metric]
        if start is not None:
            clauses.append("observed_at >= ?")
            values.append(start)
        if end is not None:
            clauses.append("observed_at <= ?")
            values.append(end)
        values.append(limit)
        with self.connect() as db:
            rows = db.execute(
                f"SELECT metric,observed_at,value_num,value_text,unit FROM observations WHERE {' AND '.join(clauses)} ORDER BY observed_at DESC LIMIT ?",
                values,
            ).fetchall()
        return [_public_row(row) for row in rows]

    def workout_rows(self, start: int | None, end: int | None, limit: int) -> list[dict[str, Any]]:
        clauses = ["1=1"]
        values: list[Any] = []
        if start is not None:
            clauses.append("started_at >= ?")
            values.append(start)
        if end is not None:
            clauses.append("started_at <= ?")
            values.append(end)
        values.append(limit)
        with self.connect() as db:
            rows = db.execute(
                f"SELECT workout_key,started_at,sport,duration_seconds,distance_meters,calories FROM workouts WHERE {' AND '.join(clauses)} ORDER BY started_at DESC LIMIT ?",
                values,
            ).fetchall()
        return [dict(row) for row in rows]

    def statuses(self) -> list[dict[str, Any]]:
        with self.connect() as db:
            rows = db.execute("SELECT stream,status,detail,checked_at,records,latest_at FROM stream_status ORDER BY stream").fetchall()
        return [dict(row) for row in rows]

    def last_success(self) -> int | None:
        with self.connect() as db:
            row = db.execute("SELECT MAX(finished_at) AS value FROM sync_runs WHERE status='success'").fetchone()
        return row["value"]

    def latest_data(self) -> int | None:
        with self.connect() as db:
            observation = db.execute("SELECT MAX(observed_at) AS value FROM observations").fetchone()["value"]
            workout = db.execute("SELECT MAX(started_at) AS value FROM workouts").fetchone()["value"]
        values = [value for value in (observation, workout) if value is not None]
        return max(values) if values else None

    def consecutive_failures(self) -> int:
        with self.connect() as db:
            rows = db.execute("SELECT status FROM sync_runs WHERE status!='running' ORDER BY id DESC LIMIT 20").fetchall()
        count = 0
        for row in rows:
            if row["status"] == "success":
                break
            count += 1
        return count

    def numeric_summary(self, metric: str, start: int, end: int) -> dict[str, float | int | None]:
        with self.connect() as db:
            row = db.execute(
                """SELECT COUNT(*) AS samples,AVG(value_num) AS average,MIN(value_num) AS minimum,
                MAX(value_num) AS maximum,SUM(value_num) AS total FROM observations
                WHERE metric=? AND observed_at BETWEEN ? AND ? AND value_num IS NOT NULL""",
                (metric, start, end),
            ).fetchone()
        return dict(row)

    def metrics(self) -> list[str]:
        with self.connect() as db:
            rows = db.execute("SELECT DISTINCT metric FROM observations ORDER BY metric").fetchall()
        return [row["metric"] for row in rows]


def _now() -> int:
    return int(datetime.now(timezone.utc).timestamp())


def _json(payload: Any) -> str | None:
    if payload is None:
        return None
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _public_row(row: sqlite3.Row) -> dict[str, Any]:
    output = dict(row)
    output["value"] = output.pop("value_num") if output["value_num"] is not None else output.pop("value_text")
    output.pop("value_text", None)
    return output
