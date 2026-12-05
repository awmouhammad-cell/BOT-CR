"""World model: everything the AI believes, with a confidence and an age.

Decisions only read a `WorldState`, never the image. A value whose confidence is
under `MIN_CONFIDENCE` is treated as unknown.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

from .perception.hud import MIN_CONFIDENCE, BarState, HudTracker
from .perception.minimap import AlertReading, MinimapReader
from .perception.sharpness import SharpnessReading, read_sharpness


@dataclass
class WorldState:
    ts: float = field(default_factory=time.time)
    health: BarState | None = None
    stamina: BarState | None = None
    alert: AlertReading | None = None
    sharpness: SharpnessReading | None = None

    def hp(self) -> float | None:
        """Health %, or None when not known with enough confidence."""
        h = self.health
        return h.percent if h is not None and h.certain else None

    def poisoned(self) -> bool | None:
        h = self.health
        if h is None or not h.found or h.confidence < MIN_CONFIDENCE:
            return None
        return h.poisoned

    def in_danger(self) -> bool | None:
        a = self.alert
        if a is None or a.confidence < MIN_CONFIDENCE:
            return None
        return a.level in ("yellow", "red")


class Perception:
    """Runs every reader on one frame (about 2-3 ms in 1080p)."""

    def __init__(self, hud: HudTracker, minimap: MinimapReader | None = None):
        self.hud = hud
        self.minimap = minimap or MinimapReader()

    def perceive(self, frame: np.ndarray) -> WorldState:
        bars = self.hud.update(frame)
        st = bars.get("stamina")
        return WorldState(health=bars.get("health"), stamina=st, alert=self.minimap.read(frame),
                          sharpness=read_sharpness(frame, st.rect if st is not None else None))
