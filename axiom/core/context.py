"""Shared application context passed to every module and page."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from .config import AppConfig, ConfigStore
from .events import EventBus
from .logging import LogBuffer
from .paths import AppPaths


@dataclass
class AppContext:
    paths: AppPaths
    config_store: ConfigStore
    bus: EventBus
    log_buffer: LogBuffer
    options: dict[str, Any] = field(default_factory=dict)
    db: Any = None
    provider: Any = None
    profile: Any = None
    detector: Any = None
    capture: Any = None
    sysmon: Any = None
    state_machine: Any = None
    classifier: Any = None
    last_prediction: Any = None
    backend_availability: dict[str, tuple[bool, str]] = field(default_factory=dict)
    last_detection: Any = None
    started_at: float = field(default_factory=time.time)
    startup_warnings: list[str] = field(default_factory=list)

    @property
    def config(self) -> AppConfig:
        return self.config_store.config

    def save_config(self) -> None:
        self.config_store.save()
        self.bus.publish("config.changed")
