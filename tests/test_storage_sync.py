from __future__ import annotations

from datetime import date

from hermes_zepp_health.storage import HealthStore
from hermes_zepp_health.sync import Synchronizer


class SyntheticClient:
    def __init__(self, paths):
        self.paths = paths

    def devices(self):
        return [{"device_id": "SYNTHETIC-DEVICE", "model": "Synthetic Watch"}]

    def band_data(self, start, end):
        return [{"date": "2026-07-01", "device_id": "SYNTHETIC-DEVICE", "summary": {"stp": {"ttl": 8000, "dis": 6200, "cal": 420}, "slp": {"ttl": 430, "dp": 90, "lt": 270, "score": 82}}}]

    def heart_rate(self, start, end):
        return [{"timestamp": 1782864000, "value": 61, "device_id": "SYNTHETIC-DEVICE"}]

    def weights(self, start, end):
        return []

    def watch_statistic(self, statistic, start, end):
        return []

    def generic_events(self, event_type, data_type, start, end):
        return []

    def user_events(self, event_type, data_type, start, end):
        return []

    def workouts(self, sport, start, end):
        if sport == "all":
            return [{"id": "synthetic-workout", "timestamp": 1782864000, "sport": "run", "duration": 1800, "distance": 5000, "calories": 350}]
        return []


def test_storage_deduplication_and_idempotent_sync(paths):
    store = HealthStore(paths)
    sync = Synchronizer(SyntheticClient(paths), store)
    first = sync.sync_range(date(2026, 7, 1), date(2026, 7, 1), "test")
    second = sync.sync_range(date(2026, 7, 1), date(2026, 7, 1), "test")
    rows = store.query("steps", None, None, 10)
    workouts = store.workout_rows(None, None, 10)
    assert first.status == second.status == "success"
    assert len(rows) == 1
    assert len(workouts) == 1
    assert rows[0]["value"] == 8000
    assert paths.database.stat().st_mode & 0o777 == 0o600


def test_unique_key_includes_device(paths):
    store = HealthStore(paths)
    store.upsert_observation("steps", 100, 10, device_key="watch")
    store.upsert_observation("steps", 100, 20, device_key="strap")
    store.upsert_observation("steps", 100, 30, device_key="watch")
    assert len(store.query("steps", None, None, 10)) == 2


def test_backfill_uses_thirty_day_chunks(paths):
    class RecordingSynchronizer(Synchronizer):
        def __init__(self):
            self.ranges = []

        def sync_range(self, start, end, kind):
            from hermes_zepp_health.sync import SyncResult

            self.ranges.append((start, end))
            return SyncResult("success", kind, start.isoformat(), end.isoformat(), 0, {})

    sync = RecordingSynchronizer()
    result = sync.backfill(date(2026, 1, 1), date(2026, 3, 5), 30)
    assert result["status"] == "success"
    assert sync.ranges == [
        (date(2026, 1, 1), date(2026, 1, 30)),
        (date(2026, 1, 31), date(2026, 3, 1)),
        (date(2026, 3, 2), date(2026, 3, 5)),
    ]
