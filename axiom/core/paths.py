"""Filesystem locations used by AXIOM.

User data never lives next to the code: on Windows it goes to
%APPDATA%\\AXIOM (configuration) and %LOCALAPPDATA%\\AXIOM (data, logs,
database, captures). A ``portable.txt`` file next to the executable, or the
``AXIOM_HOME`` environment variable, keeps everything in one folder instead.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from .platform import IS_FROZEN, IS_WINDOWS

APP_DIR_NAME = "AXIOM"


def resource_root() -> Path:
    """Folder holding read-only resources (assets/, configs/)."""
    if IS_FROZEN and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parents[2]


def resource_path(*parts: str) -> Path:
    return resource_root().joinpath(*parts)


def executable_dir() -> Path:
    if IS_FROZEN:
        return Path(sys.executable).resolve().parent
    return resource_root()


@dataclass(frozen=True)
class AppPaths:
    config_dir: Path
    data_dir: Path
    portable: bool = False

    @property
    def config_file(self) -> Path:
        return self.config_dir / "config.json"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def log_file(self) -> Path:
        return self.logs_dir / "axiom.log"

    @property
    def database_file(self) -> Path:
        return self.data_dir / "axiom.db"

    @property
    def captures_dir(self) -> Path:
        return self.data_dir / "captures"

    @property
    def dataset_dir(self) -> Path:
        return self.data_dir / "datasets"

    @property
    def models_dir(self) -> Path:
        return self.data_dir / "models"

    @property
    def diagnostics_dir(self) -> Path:
        return self.data_dir / "diagnostics"

    @property
    def lock_file(self) -> Path:
        return self.data_dir / "axiom.lock"

    def ensure(self) -> "AppPaths":
        for d in (self.config_dir, self.data_dir, self.logs_dir, self.captures_dir,
                  self.dataset_dir, self.models_dir, self.diagnostics_dir):
            d.mkdir(parents=True, exist_ok=True)
        return self


def resolve_paths(home: str | os.PathLike[str] | None = None) -> AppPaths:
    """Pick the configuration/data folders for this run."""
    override = home or os.environ.get("AXIOM_HOME")
    if override:
        root = Path(override).expanduser().resolve()
        return AppPaths(config_dir=root / "config", data_dir=root / "data", portable=True)

    if (executable_dir() / "portable.txt").exists():
        root = executable_dir() / "axiom_data"
        return AppPaths(config_dir=root / "config", data_dir=root / "data", portable=True)

    if IS_WINDOWS:
        roaming = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
        local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return AppPaths(config_dir=roaming / APP_DIR_NAME, data_dir=local / APP_DIR_NAME)

    xdg_config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    xdg_data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return AppPaths(config_dir=xdg_config / "axiom", data_dir=xdg_data / "axiom")
