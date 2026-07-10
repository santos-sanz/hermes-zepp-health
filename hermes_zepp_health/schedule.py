from __future__ import annotations

import shutil
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .config import ScheduleConfig, load_schedule, reset_schedule, save_schedule
from .paths import Paths

UNIT = "hermes-zepp-health-sync.timer"


def systemd_dir() -> Path:
    return Path.home() / ".config/systemd/user"


def install_units(plugin_root: Path | None = None) -> dict[str, object]:
    root = plugin_root or Path(__file__).resolve().parent.parent
    target = systemd_dir()
    target.mkdir(parents=True, exist_ok=True, mode=0o700)
    for name in ("hermes-zepp-health-sync.service", "hermes-zepp-health-sync.timer"):
        shutil.copyfile(root / "systemd" / name, target / name)
        (target / name).chmod(0o600)
    return apply_schedule(load_schedule())


def apply_schedule(config: ScheduleConfig, *, run_systemctl: bool = True) -> dict[str, object]:
    dropin_dir = systemd_dir() / f"{UNIT}.d"
    dropin_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = dropin_dir / "schedule.conf"
    lines = ["[Timer]", "OnCalendar="]
    lines.extend(f"OnCalendar=*-*-* {value}:00 {config.timezone}" for value in config.daily_times)
    lines.extend(["Persistent=true", "AccuracySec=1min", "RandomizedDelaySec=0", ""])
    temporary = target.with_suffix(".tmp")
    temporary.write_text("\n".join(lines), encoding="utf-8")
    temporary.chmod(0o600)
    temporary.replace(target)
    applied = False
    error = None
    if run_systemctl:
        try:
            subprocess.run(["systemctl", "--user", "daemon-reload"], check=True, capture_output=True, text=True)
            subprocess.run(["systemctl", "--user", "enable", "--now", UNIT], check=True, capture_output=True, text=True)
            subprocess.run(["systemctl", "--user", "restart", UNIT], check=True, capture_output=True, text=True)
            applied = True
        except (OSError, subprocess.CalledProcessError):
            error = "systemd user manager is unavailable"
    return {**config.as_dict(), "systemd_applied": applied, "systemd_error": error, "next_run": next_run(config)}


def set_schedule(times: list[str], timezone: str | None = None, paths: Paths | None = None, *, run_systemctl: bool = True) -> dict[str, object]:
    paths = paths or Paths.discover()
    current = load_schedule(paths)
    config = ScheduleConfig(timezone or current.timezone, tuple(times)).normalized()
    save_schedule(config, paths)
    return apply_schedule(config, run_systemctl=run_systemctl)


def restore_schedule(paths: Paths | None = None, *, run_systemctl: bool = True) -> dict[str, object]:
    config = reset_schedule(paths)
    return apply_schedule(config, run_systemctl=run_systemctl)


def get_schedule(paths: Paths | None = None) -> dict[str, object]:
    config = load_schedule(paths)
    result = config.as_dict()
    result["next_run"] = next_run(config)
    return result


def next_run(config: ScheduleConfig, now: datetime | None = None) -> str:
    zone = ZoneInfo(config.timezone)
    current = now.astimezone(zone) if now else datetime.now(zone)
    candidates = []
    for offset in (0, 1):
        day = current.date() + timedelta(days=offset)
        for value in config.daily_times:
            hour, minute = map(int, value.split(":"))
            candidate = datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone)
            if candidate > current:
                candidates.append(candidate)
    return min(candidates).isoformat()
