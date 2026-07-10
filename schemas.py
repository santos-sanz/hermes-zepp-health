STATUS_SCHEMA = {
    "name": "zepp_health_status",
    "description": "Check Zepp synchronization health, freshness, stream coverage and next scheduled run.",
    "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
}

SYNC_SCHEMA = {
    "name": "zepp_health_sync",
    "description": "Run an immediate incremental Zepp synchronization, independently of the normal schedule.",
    "parameters": {
        "type": "object",
        "properties": {"days": {"type": "integer", "minimum": 1, "maximum": 30, "default": 3}},
        "additionalProperties": False,
    },
}

SCHEDULE_SCHEMA = {
    "name": "zepp_health_schedule",
    "description": "Get, set or reset the daily Zepp synchronization schedule.",
    "parameters": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["get", "set", "reset"]},
            "times": {"type": "array", "items": {"type": "string"}, "minItems": 1},
            "timezone": {"type": "string"},
        },
        "required": ["action"],
        "additionalProperties": False,
    },
}

CONTEXT_SCHEMA = {
    "name": "zepp_health_context",
    "description": "Compare the latest health window with a longer personal baseline after checking freshness and coverage.",
    "parameters": {
        "type": "object",
        "properties": {
            "days": {"type": "integer", "minimum": 1, "maximum": 30, "default": 7},
            "baseline_days": {"type": "integer", "minimum": 7, "maximum": 365, "default": 28},
        },
        "additionalProperties": False,
    },
}

QUERY_SCHEMA = {
    "name": "zepp_health_query",
    "description": "Query one stored metric for a date range without inventing unavailable data.",
    "parameters": {
        "type": "object",
        "properties": {
            "metric": {"type": "string", "minLength": 1},
            "start": {"type": "string", "description": "ISO date or datetime"},
            "end": {"type": "string", "description": "ISO date or datetime"},
            "limit": {"type": "integer", "minimum": 1, "maximum": 5000, "default": 500},
        },
        "required": ["metric"],
        "additionalProperties": False,
    },
}

WORKOUTS_SCHEMA = {
    "name": "zepp_health_workouts",
    "description": "Return workout history and aggregates for a period.",
    "parameters": {
        "type": "object",
        "properties": {
            "start": {"type": "string", "description": "ISO date or datetime"},
            "end": {"type": "string", "description": "ISO date or datetime"},
            "limit": {"type": "integer", "minimum": 1, "maximum": 1000, "default": 100},
        },
        "additionalProperties": False,
    },
}
