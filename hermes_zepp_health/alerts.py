from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import requests

from .paths import Paths
from .secrets import load_env_file
from .storage import HealthStore


def maybe_alert(store: HealthStore | None = None, paths: Paths | None = None) -> dict[str, object]:
    paths = paths or Paths.discover()
    store = store or HealthStore(paths)
    load_env_file(paths.hermes_env)
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_ids = [value.strip() for value in os.environ.get("TELEGRAM_ALLOWED_USERS", "").split(",") if value.strip()]
    if not token or not chat_ids:
        return {"sent": False, "reason": "telegram_not_configured"}
    now = int(datetime.now(timezone.utc).timestamp())
    last = store.latest_data()
    failures = store.consecutive_failures()
    stale_hours = (now - last) / 3600 if last else None
    reason = "failures" if failures >= 3 else "stale" if stale_hours is not None and stale_hours > 48 else None
    if not reason:
        return {"sent": False, "reason": "healthy"}
    state = _load_state(paths.state)
    if state.get("last_alert_reason") == reason and now - int(state.get("last_alert_at", 0)) < 86400:
        return {"sent": False, "reason": "throttled"}
    message = (
        "Hermes Zepp Health: three or more consecutive synchronization failures."
        if reason == "failures"
        else "Hermes Zepp Health: the local dataset is more than 48 hours out of date."
    )
    sent = False
    for chat_id in chat_ids:
        try:
            response = requests.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={"chat_id": chat_id, "text": message},
                timeout=15,
            )
            response.raise_for_status()
            sent = True
        except requests.RequestException:
            continue
    if sent:
        _save_state(paths.state, {"last_alert_reason": reason, "last_alert_at": now})
    return {"sent": sent, "reason": reason}


def _load_state(path: Path) -> dict[str, object]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_state(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload), encoding="utf-8")
    temporary.chmod(0o600)
    temporary.replace(path)
