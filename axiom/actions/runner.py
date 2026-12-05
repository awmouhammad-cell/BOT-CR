"""Base of every real-game routine: limits, stop, taps and the run report.

A routine reads frames from the capture, finds what it needs with built-in
templates and taps through an input backend (``WinInput`` in the game,
``DryRunInput`` in test mode). It stops on Escape, mouse movement, the Stop
button, its maximum duration or its maximum number of actions.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

from .input import ActionError, DryRunInput, UserInterrupt, frame_to_screen
from .targets import Target

log = logging.getLogger("axiom.actions.runner")
TASK = 23


def load_templates(folder: Path) -> dict[str, Target]:
    """Templates described by ``folder/templates.json`` (frame size each was cut from)."""
    import cv2
    meta = json.loads((folder / "templates.json").read_text(encoding="utf-8"))["templates"]
    out = {}
    for key, m in meta.items():
        img = cv2.imdecode(np.frombuffer((folder / f"{key}.png").read_bytes(), np.uint8),
                           cv2.IMREAD_COLOR)
        if img is None:
            raise RuntimeError(f"Modèle d'image manquant : {key}.png")
        out[key] = Target(key, img, int(m["frame_w"]), int(m["frame_h"]), 0.0)
    return out


@dataclass
class RunReport:
    dry_run: bool
    outcome: str = "en cours"     # terminé | échec | arrêté | terminé (test)
    steps: list[str] = field(default_factory=list)
    clicks: list[tuple[str, int, int]] = field(default_factory=list)
    error: str = ""
    duration_s: float = 0.0
    count: int = 0                # units of work completed (e.g. games finished)


class Runner:
    MAX_ACTIONS = 16
    MAX_DURATION_S = 75.0

    def __init__(self, frames: Callable[[], tuple[np.ndarray | None, object]], input_backend,
                 rects: Callable[[object], tuple] | None = None,
                 on_event: Callable[[str], None] | None = None, scroll_method: str = "drag",
                 settle_s: float = 1.0):
        self.frames = frames
        self.input = input_backend
        self.rects = rects or (lambda w: (getattr(w, "client_rect", None), getattr(w, "rect", None)))
        self.on_event = on_event or (lambda s: None)
        self.scroll_method = scroll_method
        self.settle_s = settle_s
        self.cancel = threading.Event()
        self.dry_run = isinstance(input_backend, DryRunInput)
        self._actions = 0
        self._t0 = 0.0

    def run(self) -> RunReport:
        raise NotImplementedError

    def _say(self, rep: RunReport, text: str) -> None:
        rep.steps.append(text)
        log.log(TASK, "[%s] %s", "test" if self.dry_run else "jeu réel", text)
        self.on_event(text)

    def _frame(self):
        if self.cancel.is_set():
            raise UserInterrupt("Arrêt demandé.")
        if time.monotonic() - self._t0 > self.MAX_DURATION_S:
            raise ActionError("Durée maximale dépassée.")
        self.input.check()
        frame, window = self.frames()
        if frame is None or window is None:
            raise ActionError("Plus d'image du jeu (capture arrêtée ?).")
        return frame, window

    def _wait_s(self, seconds: float) -> None:
        """Wait ``seconds`` (scaled by ``settle_s``), still reacting to Stop / Escape."""
        end = time.monotonic() + seconds * self.settle_s
        while time.monotonic() < end:
            if self.cancel.is_set():
                raise UserInterrupt("Arrêt demandé.")
            self.input.check()
            time.sleep(0.05)

    def _count(self) -> None:
        self._actions += 1
        if self._actions > self.MAX_ACTIONS:
            raise ActionError("Nombre maximal d'actions atteint.")

    def _tap(self, rep, frame, window, what: str, cx: float, cy: float) -> None:
        self._count()
        client, rect = self.rects(window)
        x, y = frame_to_screen(frame.shape[1], frame.shape[0], cx, cy, client, rect)
        self.input.click(x, y)
        rep.clicks.append((what, x, y))
        self._say(rep, f"{'Clic simulé' if self.dry_run else 'Clic'} : {what}")

    def _scroll(self, rep, frame, window, fraction: float) -> None:
        self._count()
        client, rect = self.rects(window)
        h, w = frame.shape[:2]
        x, y = frame_to_screen(w, h, w * 0.5, h * 0.62, client, rect)
        self.input.scroll(x, y, 1, self.scroll_method, distance=int(h * fraction))
