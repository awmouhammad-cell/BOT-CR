"""Typed application configuration stored as JSON.

Unknown keys are ignored, missing keys take their default value and
out-of-range values are clamped, so an old or hand-edited file never prevents
AXIOM from starting. A file that cannot be parsed is kept aside (renamed
``config.json.corrupt-<timestamp>``) rather than deleted.
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import asdict, dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any

log = logging.getLogger("axiom.core.config")

CONFIG_SCHEMA_VERSION = 2

CAPTURE_METHODS = ("auto", "wgc", "printwindow", "screen", "test")
LOG_LEVELS = ("DEBUG", "INFO", "WARNING")
GAMES = ("clash_royale", "afk_arena", "mhw")


@dataclass
class CaptureConfig:
    method: str = "auto"
    # "auto" = let the game profile find the window; otherwise a window title to pin.
    target_window: str = "auto"
    target_fps: int = 30
    freeze_threshold_s: float = 10.0
    reconnect_interval_s: float = 3.0
    crop_to_client: bool = True
    capture_cursor: bool = False
    draw_border: bool = False


@dataclass
class AnalysisConfig:
    analysis_fps: int = 5
    use_gpu: bool = True
    cpu_threads: int = 0  # 0 = automatic


@dataclass
class ModelsConfig:
    models_dir: str = ""  # empty = default user models folder


@dataclass
class LoggingConfig:
    level: str = "INFO"
    persist_errors: bool = True


@dataclass
class InterfaceConfig:
    language: str = "fr"
    theme: str = "axiom-dark"
    splash_enabled: bool = True
    show_annotations: bool = True
    last_page: str = "home"
    remember_game: bool = False   # skip the game chooser at launch


@dataclass
class ActionsConfig:
    # Real-game actions are opt-in. Enabling them is done in the UI after a warning.
    real_enabled: bool = False
    scroll_method: str = "drag"   # drag (swipe) | wheel
    farm_games: int = 5
    farm_lobby_every: int = 5
    afk_stages: int = 10
    afk_retries: int = 0          # stop after N defeats in a row; 0 = never


@dataclass
class UpdatesConfig:
    check_on_startup: bool = True


@dataclass
class AppConfig:
    schema_version: int = CONFIG_SCHEMA_VERSION
    game: str = ""                # chosen at launch; "" = ask
    capture: CaptureConfig = field(default_factory=CaptureConfig)
    analysis: AnalysisConfig = field(default_factory=AnalysisConfig)
    models: ModelsConfig = field(default_factory=ModelsConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    interface: InterfaceConfig = field(default_factory=InterfaceConfig)
    updates: UpdatesConfig = field(default_factory=UpdatesConfig)
    actions: ActionsConfig = field(default_factory=ActionsConfig)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def validate(self) -> "AppConfig":
        """Clamp values to safe ranges. Returns self."""
        c = self.capture
        if c.method not in CAPTURE_METHODS:
            c.method = "auto"
        c.target_fps = int(_clamp(c.target_fps, 1, 60))
        c.freeze_threshold_s = float(_clamp(c.freeze_threshold_s, 2.0, 600.0))
        c.reconnect_interval_s = float(_clamp(c.reconnect_interval_s, 0.5, 60.0))
        if not isinstance(c.target_window, str) or not c.target_window.strip():
            c.target_window = "auto"

        a = self.analysis
        a.analysis_fps = int(_clamp(a.analysis_fps, 1, 30))
        a.cpu_threads = int(_clamp(a.cpu_threads, 0, 64))

        if self.logging.level not in LOG_LEVELS:
            self.logging.level = "INFO"

        if self.game not in GAMES:
            self.game = ""

        i = self.interface
        if i.language not in ("fr",):
            i.language = "fr"
        if i.theme not in ("axiom-dark",):
            i.theme = "axiom-dark"
        if self.actions.scroll_method not in ("drag", "wheel"):
            self.actions.scroll_method = "drag"
        self.actions.farm_games = int(_clamp(self.actions.farm_games, 1, 50))
        self.actions.farm_lobby_every = int(_clamp(self.actions.farm_lobby_every, 1, 50))
        self.actions.afk_stages = int(_clamp(self.actions.afk_stages, 1, 200))
        self.actions.afk_retries = int(_clamp(self.actions.afk_retries, 0, 50))
        self.schema_version = CONFIG_SCHEMA_VERSION
        return self


def _clamp(value: Any, lo: float, hi: float) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        v = lo
    if v != v:  # NaN
        v = lo
    return max(lo, min(hi, v))


def _from_dict(cls: type, data: Any) -> Any:
    """Build dataclass ``cls`` from ``data``, ignoring unknown keys and bad types."""
    obj = cls()
    if not isinstance(data, dict):
        return obj
    for f in fields(cls):
        if f.name not in data:
            continue
        current = getattr(obj, f.name)
        raw = data[f.name]
        if is_dataclass(current):
            setattr(obj, f.name, _from_dict(type(current), raw))
        elif isinstance(current, bool):
            if isinstance(raw, bool):
                setattr(obj, f.name, raw)
        elif isinstance(current, (int, float)):
            if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                setattr(obj, f.name, type(current)(raw))
        elif isinstance(current, str):
            if isinstance(raw, str):
                setattr(obj, f.name, raw)
        elif isinstance(current, dict):
            if isinstance(raw, dict):
                setattr(obj, f.name, dict(raw))
        else:
            setattr(obj, f.name, raw)
    return obj


class ConfigStore:
    """Loads and saves :class:`AppConfig` atomically."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.config = AppConfig()

    def load(self) -> AppConfig:
        if not self.path.exists():
            self.config = AppConfig().validate()
            self.save()
            log.info("Configuration par défaut créée : %s", self.path)
            return self.config
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            backup = self.path.with_name(f"{self.path.name}.corrupt-{int(time.time())}")
            try:
                os.replace(self.path, backup)
            except OSError:
                backup = None
            log.warning("Configuration illisible (%s). Valeurs par défaut utilisées ; "
                        "ancien fichier conservé : %s", exc, backup)
            self.config = AppConfig().validate()
            self.save()
            return self.config
        self.config = _from_dict(AppConfig, data)
        if int(data.get("schema_version") or 1) < 2:
            # v2: update check at startup on by default (it was off and easy to miss)
            self.config.updates.check_on_startup = True
        self.config.validate()
        return self.config

    def save(self) -> None:
        self.config.validate()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.config.to_dict(), indent=2, ensure_ascii=False),
                       encoding="utf-8")
        os.replace(tmp, self.path)

    def reset(self) -> AppConfig:
        self.config = AppConfig().validate()
        self.save()
        log.info("Paramètres restaurés aux valeurs par défaut.")
        return self.config
