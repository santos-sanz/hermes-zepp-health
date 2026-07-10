from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


class Context:
    def __init__(self):
        self.tools = []
        self.skills = []

    def register_tool(self, **kwargs):
        self.tools.append(kwargs)

    def register_skill(self, name, path, description):
        assert Path(path).exists()
        self.skills.append((name, path, description))


def test_plugin_registers_six_tools_and_skill():
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location(
        "hermes_zepp_plugin",
        root / "__init__.py",
        submodule_search_locations=[str(root)],
    )
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    context = Context()
    module.register(context)
    assert {tool["name"] for tool in context.tools} == {
        "zepp_health_status",
        "zepp_health_sync",
        "zepp_health_schedule",
        "zepp_health_context",
        "zepp_health_query",
        "zepp_health_workouts",
    }
    assert context.skills[0][0] == "health-advisor"
