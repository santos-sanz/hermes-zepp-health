from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .paths import Paths, secure_file

DEFAULT_TIMEZONE = "Europe/Madrid"
DEFAULT_TIMES = ("12:00",)
TIME_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class ScheduleConfig:
    timezone: str = DEFAULT_TIMEZONE
    daily_times: tuple[str, ...] = DEFAULT_TIMES

    def __post_init__(self) -> None:
        try:
            ZoneInfo(self.timezone)
        except ZoneInfoNotFoundError as exc:
            raise ConfigError(f"Unknown IANA timezone: {self.timezone}") from exc
        if not self.daily_times:
            raise ConfigError("At least one daily time is required")
        bad = [value for value in self.daily_times if not TIME_RE.fullmatch(value)]
        if bad:
            raise ConfigError(f"Invalid time(s): {', '.join(bad)}; expected HH:MM")

    def normalized(self) -> "ScheduleConfig":
        return ScheduleConfig(self.timezone, tuple(sorted(set(self.daily_times))))

    def as_dict(self) -> dict[str, object]:
        normalized = self.normalized()
        return {"timezone": normalized.timezone, "daily_times": list(normalized.daily_times)}


def load_schedule(paths: Paths | None = None) -> ScheduleConfig:
    paths = paths or Paths.discover()
    paths.ensure()
    if not paths.config.exists():
        config = ScheduleConfig()
        save_schedule(config, paths)
        return config
    try:
        payload = json.loads(paths.config.read_text(encoding="utf-8"))
        return ScheduleConfig(payload["timezone"], tuple(payload["daily_times"])).normalized()
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise ConfigError(f"Invalid schedule configuration: {paths.config}") from exc


def save_schedule(config: ScheduleConfig, paths: Paths | None = None) -> None:
    paths = paths or Paths.discover()
    paths.ensure()
    config = config.normalized()
    _atomic_json(paths.config, config.as_dict())


def reset_schedule(paths: Paths | None = None) -> ScheduleConfig:
    config = ScheduleConfig()
    save_schedule(config, paths)
    return config


def _atomic_json(path: Path, payload: dict[str, object]) -> None:
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
        secure_file(path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def parse_iso(value: str | None, *, end: bool = False) -> int | None:
    if not value:
        return None
    normalized = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=ZoneInfo(DEFAULT_TIMEZONE))
    if len(value) == 10 and end:
        parsed = parsed.replace(hour=23, minute=59, second=59)
    return int(parsed.timestamp())
