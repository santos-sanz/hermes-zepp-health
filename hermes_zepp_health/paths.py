from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Paths:
    data_dir: Path
    config_dir: Path
    hermes_env: Path

    @property
    def database(self) -> Path:
        return self.data_dir / "health.sqlite3"

    @property
    def session(self) -> Path:
        return self.data_dir / "session.json"

    @property
    def state(self) -> Path:
        return self.data_dir / "state.json"

    @property
    def config(self) -> Path:
        return self.config_dir / "config.json"

    @classmethod
    def discover(cls) -> "Paths":
        home = Path.home()
        return cls(
            data_dir=Path(os.environ.get("ZEPP_HEALTH_DATA_DIR", home / ".local/share/hermes-zepp-health")),
            config_dir=Path(os.environ.get("ZEPP_HEALTH_CONFIG_DIR", home / ".config/hermes-zepp-health")),
            hermes_env=Path(os.environ.get("HERMES_ENV_FILE", home / ".hermes/.env")),
        )

    def ensure(self) -> None:
        for directory in (self.data_dir, self.config_dir):
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            directory.chmod(0o700)


def secure_file(path: Path) -> None:
    if path.exists():
        path.chmod(0o600)
