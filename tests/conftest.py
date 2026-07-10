from __future__ import annotations

from pathlib import Path

import pytest

from hermes_zepp_health.paths import Paths


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    value = Paths(tmp_path / "data", tmp_path / "config", tmp_path / ".hermes/.env")
    value.ensure()
    value.hermes_env.parent.mkdir(parents=True, mode=0o700)
    value.hermes_env.write_text("ZEPP_EMAIL=synthetic@example.test\nZEPP_PASSWORD=synthetic-password\n", encoding="utf-8")
    value.hermes_env.chmod(0o600)
    return value
