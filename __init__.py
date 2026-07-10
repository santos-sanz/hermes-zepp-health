"""Hermes plugin entry point."""

from pathlib import Path

if __package__:
    from .schemas import (
        CONTEXT_SCHEMA,
        QUERY_SCHEMA,
        SCHEDULE_SCHEMA,
        STATUS_SCHEMA,
        SYNC_SCHEMA,
        WORKOUTS_SCHEMA,
    )
    from .hermes_zepp_health.handlers import (
        context_handler,
        query_handler,
        schedule_handler,
        status_handler,
        sync_handler,
        workouts_handler,
    )
else:  # Direct execution/test collection outside the Hermes namespace.
    from schemas import (
        CONTEXT_SCHEMA,
        QUERY_SCHEMA,
        SCHEDULE_SCHEMA,
        STATUS_SCHEMA,
        SYNC_SCHEMA,
        WORKOUTS_SCHEMA,
    )
    from hermes_zepp_health.handlers import (
        context_handler,
        query_handler,
        schedule_handler,
        status_handler,
        sync_handler,
        workouts_handler,
    )


def register(ctx):
    tools = (
        ("zepp_health_status", STATUS_SCHEMA, status_handler),
        ("zepp_health_sync", SYNC_SCHEMA, sync_handler),
        ("zepp_health_schedule", SCHEDULE_SCHEMA, schedule_handler),
        ("zepp_health_context", CONTEXT_SCHEMA, context_handler),
        ("zepp_health_query", QUERY_SCHEMA, query_handler),
        ("zepp_health_workouts", WORKOUTS_SCHEMA, workouts_handler),
    )
    for name, schema, handler in tools:
        ctx.register_tool(name=name, toolset="zepp_health", schema=schema, handler=handler)
    ctx.register_skill(
        "health-advisor",
        Path(__file__).resolve().parent / "skills/health-advisor/SKILL.md",
        "Use fresh Zepp data responsibly for wellness, recovery and training advice.",
    )
