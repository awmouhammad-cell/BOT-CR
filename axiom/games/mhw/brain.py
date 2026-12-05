"""The hunting AI loop (V0.2: perception + survival).

One background thread: read the latest frame → perceive → decide → act. Priority
order: safety (stop key, game in front) > survival. Navigation and combat are
not in this loop yet. Every stop path releases all keys.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from .control.input import Controller, NotInFront, Stopped
from .survival import SurvivalPolicy
from .world import Perception, WorldState

log = logging.getLogger("axiom.mhw.brain")

TICK_S = 0.1


@dataclass
class BrainStatus:
    running: bool = False
    action: str = "—"
    reason: str = ""
    waiting_for_game: bool = False
    started: float = 0.0
    ticks: int = 0
    inputs: int = 0
    stopped_reason: str = ""
    history: deque = field(default_factory=lambda: deque(maxlen=30))  # (ts, text)


class HuntBrain:
    def __init__(self, frames: Callable[[], tuple[int, np.ndarray | None, float]],
                 perception: Perception, policy: SurvivalPolicy, ctl: Controller,
                 on_event: Callable[[str], None] = lambda _t: None):
        self.frames = frames
        self.perception = perception
        self.policy = policy
        self.ctl = ctl
        self.on_event = on_event
        self.status = BrainStatus()
        self.world: WorldState | None = None
        self._thread: threading.Thread | None = None
        self._last_seq = -1

    # -- lifecycle -----------------------------------------------------------
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self.ctl.cancel.clear()
        self.status = BrainStatus(running=True, started=time.time())
        self._thread = threading.Thread(target=self._run, name="axiom-mhw-brain", daemon=True)
        self._thread.start()
        self._event("IA démarrée (survie automatique).")

    def stop(self, reason: str = "arrêt demandé") -> None:
        self.ctl.stop()  # releases every key at once, from the calling thread too
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=2.0)
        if self.status.running:
            self.status.running = False
            self.status.stopped_reason = reason

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def _event(self, text: str) -> None:
        self.status.history.appendleft((time.time(), text))
        log.info("MHW : %s", text)
        try:
            self.on_event(text)
        except Exception:  # noqa: BLE001 - UI callback errors must not kill the loop
            log.exception("Rapport d'évènement impossible")

    # -- loop ----------------------------------------------------------------
    def _run(self) -> None:
        reason = "arrêt demandé"
        try:
            while True:
                t0 = time.monotonic()
                try:
                    self.step()
                    self.ctl.wait(max(0.0, TICK_S - (time.monotonic() - t0)))
                except NotInFront:
                    # Focus lost: a pause, not a stop (keys were released by the controller).
                    self.status.waiting_for_game = True
                    time.sleep(TICK_S)
                    if self.ctl.cancel.is_set() or self.ctl.stop_key():
                        raise Stopped("arrêt demandé") from None
        except Stopped as exc:
            reason = str(exc)
        except Exception as exc:  # noqa: BLE001 - shown in the UI and the journal
            reason = f"erreur : {exc}"
            log.exception("Boucle de l'IA MHW")
        finally:
            self.ctl.release_all()
        self.status.running = False
        self.status.stopped_reason = reason
        self._event(f"IA arrêtée ({reason}). Toutes les touches sont relâchées.")

    def step(self) -> None:
        """One perceive → decide → act cycle (public for tests)."""
        self.status.ticks += 1
        seq, frame, _ts = self.frames()
        if frame is None or seq == self._last_seq:
            return
        self._last_seq = seq
        self.world = self.perception.perceive(frame)
        if not self.ctl.foreground_ok():
            if not self.status.waiting_for_game:
                self._event("Jeu pas au premier plan : en attente, aucune touche envoyée.")
            self.status.waiting_for_game = True
            self.status.action, self.status.reason = "attendre", "le jeu n'est pas au premier plan"
            self.policy.pending = None
            return
        if self.status.waiting_for_game:
            self._event("Jeu de nouveau au premier plan.")
        self.status.waiting_for_game = False
        d = self.policy.decide(self.world)
        if d is None:
            p = self.policy.pending
            self.status.action = "vérifier le soin" if p else "observer"
            self.status.reason = (self.policy.last_note or "rien à faire") if not p else \
                "attente de la remontée de la vie" if p[0] == "heal" else "attente de la fin du poison"
            return
        self.status.action, self.status.reason = (
            "boire une potion" if d.kind == "heal" else "prendre un antidote"), d.reason
        try:
            self.ctl.press(d.action)
        except NotInFront:
            self.policy.pending = None
            raise
        self.status.inputs += 1
        self._event(f"{self.status.action} ({d.reason}) — touche « {self.ctl.bindings[d.action].label} »")
