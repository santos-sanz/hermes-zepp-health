from __future__ import annotations

from datetime import datetime

import pytest

from hermes_zepp_health.config import ConfigError, ScheduleConfig, load_schedule
from hermes_zepp_health.schedule import get_schedule, next_run, restore_schedule, set_schedule


def test_default_schedule(paths):
    assert load_schedule(paths).as_dict() == {"timezone": "Europe/Madrid", "daily_times": ["12:00"]}
    assert paths.config.stat().st_mode & 0o777 == 0o600


def test_multiple_times_are_sorted_and_unique(paths, monkeypatch, tmp_path):
    monkeypatch.setattr("hermes_zepp_health.schedule.systemd_dir", lambda: tmp_path / "systemd")
    result = set_schedule(["20:00", "08:00", "20:00"], "Europe/Madrid", paths, run_systemctl=False)
    assert result["daily_times"] == ["08:00", "20:00"]
    text = (tmp_path / "systemd/hermes-zepp-health-sync.timer.d/schedule.conf").read_text()
    assert text.count("OnCalendar=*-*-*") == 2
    assert "Persistent=true" in text


@pytest.mark.parametrize("times", [[], ["24:00"], ["9:00"], ["12:60"]])
def test_invalid_times_do_not_replace_config(paths, monkeypatch, tmp_path, times):
    monkeypatch.setattr("hermes_zepp_health.schedule.systemd_dir", lambda: tmp_path / "systemd")
    original = paths.config.read_bytes() if paths.config.exists() else None
    with pytest.raises(ConfigError):
        set_schedule(times, "Europe/Madrid", paths, run_systemctl=False)
    if original is not None:
        assert paths.config.read_bytes() == original


def test_invalid_timezone(paths):
    with pytest.raises(ConfigError, match="Unknown"):
        set_schedule(["12:00"], "Mars/Olympus", paths, run_systemctl=False)


def test_dst_next_run_uses_local_noon():
    config = ScheduleConfig("Europe/Madrid", ("12:00",))
    before_summer = datetime.fromisoformat("2026-03-28T13:00:00+01:00")
    assert next_run(config, before_summer).startswith("2026-03-29T12:00:00+02:00")
    before_winter = datetime.fromisoformat("2026-10-24T13:00:00+02:00")
    assert next_run(config, before_winter).startswith("2026-10-25T12:00:00+01:00")


def test_schedule_change_does_not_touch_database(paths, monkeypatch, tmp_path):
    monkeypatch.setattr("hermes_zepp_health.schedule.systemd_dir", lambda: tmp_path / "systemd")
    paths.database.write_bytes(b"synthetic-database-sentinel")
    before = paths.database.read_bytes()
    set_schedule(["08:00", "20:00"], "Europe/Madrid", paths, run_systemctl=False)
    assert paths.database.read_bytes() == before
    restore_schedule(paths, run_systemctl=False)
    assert get_schedule(paths)["daily_times"] == ["12:00"]
