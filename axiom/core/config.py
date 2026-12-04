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

CONFIG_SCHEMA_VERSION = 1

CAPTURE_METHODS = ("auto", "wgc", "printwindow", "screen", "test")
LOG_LEVELS = ("DEBUG", "INFO", "WARNING")
STRATEGY_STYLES = ("balanced", "defensive", "aggressive", "counter", "economy", "adaptive")
SIM_OPPONENTS = ("random", "rusher", "axiom")
DEFAULT_DECK = ("hog_rider", "musketeer", "valkyrie", "fireball", "the_log", "ice_spirit",
                "cannon", "skeletons")
TASK_CATEGORIES = ("daily_gift", "rewards", "chests", "missions", "events", "pass", "upgrades")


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
class SimulationConfig:
    speed: float = 1.0
    max_matches: int = 20
    opponent: str = "rusher"


@dataclass
class TasksConfig:
    enabled_categories: dict[str, bool] = field(
        default_factory=lambda: {c: True for c in TASK_CATEGORIES})
    gold_budget: int = 0
    # Safety rules: these two are enforced in code and cannot be relaxed from the file.
    require_confirmation: bool = True
    allow_gems: bool = False


@dataclass
class StrategyConfig:
    style: str = "balanced"
    # Deck used by the simulator and the Deck page. Chosen by the user; it is
    # not read from the game (card recognition is not implemented).
    deck: list = field(default_factory=lambda: list(DEFAULT_DECK))


@dataclass
class InterfaceConfig:
    language: str = "fr"
    theme: str = "axiom-dark"
    splash_enabled: bool = True
    show_annotations: bool = True
    last_page: str = "home"


@dataclass
class ActionsConfig:
    # Real-game actions are opt-in. Enabling them is done in the UI after a warning.
    real_enabled: bool = False
    scroll_method: str = "drag"   # drag (swipe) | wheel


@dataclass
class UpdatesConfig:
    check_on_startup: bool = False


@dataclass
class AppConfig:
    schema_version: int = CONFIG_SCHEMA_VERSION
    capture: CaptureConfig = field(default_factory=CaptureConfig)
    analysis: AnalysisConfig = field(default_factory=AnalysisConfig)
    models: ModelsConfig = field(default_factory=ModelsConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    simulation: SimulationConfig = field(default_factory=SimulationConfig)
    tasks: TasksConfig = field(default_factory=TasksConfig)
    strategy: StrategyConfig = field(default_factory=StrategyConfig)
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

        s = self.simulation
        s.speed = float(_clamp(s.speed, 0.1, 100.0))
        s.max_matches = int(_clamp(s.max_matches, 1, 500))
        if s.opponent not in SIM_OPPONENTS:
            s.opponent = "rusher"

        t = self.tasks
        cats = {k: bool(v) for k, v in (t.enabled_categories or {}).items() if k in TASK_CATEGORIES}
        t.enabled_categories = {c: cats.get(c, True) for c in TASK_CATEGORIES}
        t.gold_budget = int(_clamp(t.gold_budget, 0, 10_000_000))
        t.require_confirmation = True
        t.allow_gems = False

        if self.strategy.style not in STRATEGY_STYLES:
            self.strategy.style = "balanced"
        d = self.strategy.deck
        if (not isinstance(d, list) or len(d) != 8 or len(set(map(str, d))) != 8
                or not all(isinstance(x, str) for x in d)):
            self.strategy.deck = list(DEFAULT_DECK)

        i = self.interface
        if i.language not in ("fr",):
            i.language = "fr"
        if i.theme not in ("axiom-dark",):
            i.theme = "axiom-dark"
        if self.actions.scroll_method not in ("drag", "wheel"):
            self.actions.scroll_method = "drag"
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
        self.config = _from_dict(AppConfig, data).validate()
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
