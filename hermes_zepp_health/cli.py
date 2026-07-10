from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path

from . import analytics
from .alerts import maybe_alert
from .auth import ZeppAuthenticator
from .config import DEFAULT_TIMEZONE
from .paths import Paths
from .schedule import get_schedule, install_units, restore_schedule, set_schedule
from .secrets import redact
from .storage import HealthStore
from .sync import Synchronizer


def parser() -> argparse.ArgumentParser:
    command = argparse.ArgumentParser(prog="hermes-zepp-health")
    subcommands = command.add_subparsers(dest="command", required=True)
    auth = subcommands.add_parser("auth")
    auth_sub = auth.add_subparsers(dest="auth_command", required=True)
    auth_sub.add_parser("test")
    backfill = subcommands.add_parser("backfill")
    backfill.add_argument("--from-date", type=date.fromisoformat, default=date.today() - timedelta(days=3650))
    backfill.add_argument("--to-date", type=date.fromisoformat, default=date.today())
    backfill.add_argument("--chunk-days", type=int, default=30)
    sync = subcommands.add_parser("sync")
    sync.add_argument("--days", type=int, default=3)
    schedule = subcommands.add_parser("schedule")
    schedule_sub = schedule.add_subparsers(dest="schedule_command", required=True)
    schedule_sub.add_parser("get")
    set_parser = schedule_sub.add_parser("set")
    set_parser.add_argument("--at", action="append", required=True)
    set_parser.add_argument("--timezone")
    reset = schedule_sub.add_parser("reset")
    reset.add_argument("--timezone", default=DEFAULT_TIMEZONE)
    subcommands.add_parser("status")
    context = subcommands.add_parser("context")
    context.add_argument("--days", type=int, default=7)
    context.add_argument("--baseline-days", type=int, default=28)
    query = subcommands.add_parser("query")
    query.add_argument("metric")
    query.add_argument("--start")
    query.add_argument("--end")
    query.add_argument("--limit", type=int, default=500)
    workouts = subcommands.add_parser("workouts")
    workouts.add_argument("--start")
    workouts.add_argument("--end")
    workouts.add_argument("--limit", type=int, default=100)
    install = subcommands.add_parser("install-systemd")
    install.add_argument("--plugin-root", type=Path)
    subcommands.add_parser("doctor")
    return command


def execute(args: argparse.Namespace) -> dict[str, object]:
    if args.command == "auth":
        session = ZeppAuthenticator().authenticate()
        return {"status": "success", "user_id": "[REDACTED]", "region": session.region}
    if args.command == "backfill":
        if args.chunk_days < 1 or args.chunk_days > 30:
            raise ValueError("chunk-days must be between 1 and 30")
        result = Synchronizer().backfill(args.from_date, args.to_date, args.chunk_days)
        result["alert"] = maybe_alert()
        return result
    if args.command == "sync":
        result = Synchronizer().incremental(args.days).as_dict()
        result["alert"] = maybe_alert()
        return result
    if args.command == "schedule":
        if args.schedule_command == "get":
            return get_schedule()
        if args.schedule_command == "set":
            return set_schedule(args.at, args.timezone)
        return restore_schedule()
    if args.command == "status":
        return analytics.status()
    if args.command == "context":
        return analytics.context(args.days, args.baseline_days)
    if args.command == "query":
        return analytics.query(args.metric, args.start, args.end, args.limit)
    if args.command == "workouts":
        return analytics.workouts(args.start, args.end, args.limit)
    if args.command == "install-systemd":
        return install_units(args.plugin_root)
    if args.command == "doctor":
        return doctor()
    raise RuntimeError("Unknown command")


def doctor() -> dict[str, object]:
    paths = Paths.discover()
    paths.ensure()
    checks: dict[str, object] = {
        "data_directory": {"path": str(paths.data_dir), "mode": oct(paths.data_dir.stat().st_mode & 0o777)},
        "config_directory": {"path": str(paths.config_dir), "mode": oct(paths.config_dir.stat().st_mode & 0o777)},
        "env_file": {"path": str(paths.hermes_env), "exists": paths.hermes_env.exists()},
        "schedule": get_schedule(paths),
    }
    if paths.hermes_env.exists():
        checks["env_file"]["mode"] = oct(paths.hermes_env.stat().st_mode & 0o777)  # type: ignore[index]
    if paths.database.exists():
        checks["database"] = {"path": str(paths.database), "mode": oct(paths.database.stat().st_mode & 0o777)}
        HealthStore(paths)
    return {"status": "ok", "checks": checks}


def main(argv: list[str] | None = None) -> int:
    try:
        result = execute(parser().parse_args(argv))
        print(json.dumps(result, indent=2, sort_keys=True, default=str))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "error", "error": redact(str(exc))}, sort_keys=True), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
