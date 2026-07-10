from __future__ import annotations

import os
import re
from pathlib import Path

from .paths import Paths, secure_file

SENSITIVE_KEY = re.compile(r"(?:pass|token|secret|email|device|mac|serial|userid|user_id)", re.I)


def load_env_file(path: Path) -> None:
    if not path.exists():
        return
    secure_file(path)
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("\"").strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def credentials(paths: Paths | None = None) -> tuple[str, str]:
    paths = paths or Paths.discover()
    load_env_file(paths.hermes_env)
    email = os.environ.get("ZEPP_EMAIL", "").strip()
    password = os.environ.get("ZEPP_PASSWORD", "")
    if not email or not password:
        raise RuntimeError(f"ZEPP_EMAIL and ZEPP_PASSWORD must be set in {paths.hermes_env}")
    return email, password


def redact(value: object) -> object:
    if isinstance(value, dict):
        return {key: "[REDACTED]" if SENSITIVE_KEY.search(str(key)) else redact(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact(item) for item in value)
    if isinstance(value, str):
        value = re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "[REDACTED]", value)
        value = re.sub(r"(?i)(token|password|secret)=([^&\s]+)", r"\1=[REDACTED]", value)
        value = re.sub(r"(?i)(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", "[REDACTED]", value)
        return value
    return value
