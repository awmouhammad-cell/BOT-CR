"""Real-game routines built from targets the user taught.

The only routine today is "free shop gift": open the shop, scroll until the
free offer taught by the user appears, tap it, tap the confirmation, close.
Every tap requires the target to be recognised in the *current* frame with a
high score; if it is not, nothing is clicked. Limits: number of actions,
scrolls and total time. Test mode performs the whole search but sends no
input. Gems and real money: there is no step that can spend them, and the
routine refuses to start if a target was not taught.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from .input import ActionError, DryRunInput, UserInterrupt, frame_to_screen
from .targets import TargetStore, find

log = logging.getLogger("axiom.actions")
TASK = 23


@dataclass
class Step:
    target: str
    action: str            # "click" | "scroll_click"
    optional: bool = False
    timeout_s: float = 4.0
    max_scrolls: int = 0
    end_if_missing: str = ""   # message: routine ends normally if the target is absent


FREE_GIFT = [
    Step("shop_tab", "click", timeout_s=5.0),
    Step("free_offer", "scroll_click", max_scrolls=6, timeout_s=2.5,
         end_if_missing="aucune offre gratuite visible dans la boutique (déjà récupérée ?)"),
    Step("free_confirm", "click", optional=True, timeout_s=4.0),
    Step("close", "click", optional=True, timeout_s=3.0),
]
REQUIRED = {"shop_tab", "free_offer"}


@dataclass
class RunReport:
    dry_run: bool
    outcome: str = "en cours"        # terminé | rien à faire | échec | arrêté
    steps: list[str] = field(default_factory=list)
    clicks: list[tuple[str, int, int, float]] = field(default_factory=list)  # target, x, y, score
    error: str = ""
    duration_s: float = 0.0


class RoutineRunner:
    """Runs a routine against live frames. ``frames()`` returns (frame, window_info)."""

    MAX_ACTIONS = 12
    MAX_DURATION_S = 60.0

    def __init__(self, store: TargetStore, frames: Callable[[], tuple[np.ndarray | None, object]],
                 input_backend, rects: Callable[[object], tuple] | None = None,
                 on_event: Callable[[str], None] | None = None, scroll_method: str = "drag"):
        self.store = store
        self.frames = frames
        self.input = input_backend
        self.rects = rects or (lambda w: (getattr(w, "client_rect", None), getattr(w, "rect", None)))
        self.on_event = on_event or (lambda s: None)
        self.scroll_method = scroll_method
        self.cancel = threading.Event()
        self.dry_run = isinstance(input_backend, DryRunInput)

    def _say(self, rep: RunReport, text: str) -> None:
        rep.steps.append(text)
        log.log(TASK, "[%s] %s", "test" if self.dry_run else "jeu réel", text)
        self.on_event(text)

    def _wait_find(self, key: str, timeout: float):
        target = self.store.load(key)
        end = time.monotonic() + timeout
        while True:
            if self.cancel.is_set():
                raise UserInterrupt("Arrêt demandé.")
            self.input.check()
            frame, window = self.frames()
            if frame is not None:
                m = find(frame, target)
                if m is not None:
                    return m, frame, window
            if time.monotonic() >= end:
                return None, frame, window
            time.sleep(0.2)

    def _point(self, frame, window, x, y) -> tuple[int, int]:
        client, rect = self.rects(window)
        return frame_to_screen(frame.shape[1], frame.shape[0], x, y, client, rect)

    def run(self, steps: list[Step] = FREE_GIFT) -> RunReport:
        rep = RunReport(self.dry_run)
        t0 = time.monotonic()
        missing = [k for k in REQUIRED if self.store.load(k) is None]
        if missing:
            rep.outcome = "échec"
            rep.error = ("Cibles non apprises : " + ", ".join(missing)
                         + ". Apprenez-les dans la page Vision.")
            self._say(rep, rep.error)
            return rep
        actions = 0
        try:
            frame, window = self.frames()
            if frame is None or window is None:
                raise ActionError("Aucune image du jeu : démarrez la capture.")
            self.input.focus(getattr(window, "hwnd", 0))
            for step in steps:
                if time.monotonic() - t0 > self.MAX_DURATION_S:
                    raise ActionError("Durée maximale dépassée.")
                if self.store.load(step.target) is None:
                    if step.optional:
                        continue
                    raise ActionError(f"Cible « {step.target} » non apprise.")
                label = self.store.load(step.target).label
                m, frame, window = self._wait_find(step.target, step.timeout_s)
                scrolls = 0
                while m is None and step.action == "scroll_click" and scrolls < step.max_scrolls:
                    if frame is None:
                        break
                    h, w = frame.shape[:2]
                    x, y = self._point(frame, window, w / 2, h * 0.6)
                    self.input.scroll(x, y, 1, self.scroll_method, distance=int(h * 0.3))
                    scrolls += 1
                    actions += 1
                    self._say(rep, f"Défilement vers le bas ({scrolls}/{step.max_scrolls}) pour chercher « {label} »")
                    time.sleep(0.6)
                    m, frame, window = self._wait_find(step.target, 1.0)
                if m is None:
                    if step.end_if_missing:
                        rep.outcome = "rien à faire"
                        self._say(rep, f"« {label} » introuvable : {step.end_if_missing}")
                        return rep
                    if step.optional:
                        self._say(rep, f"« {label} » non affiché : étape ignorée")
                        continue
                    raise ActionError(f"« {label} » introuvable à l'écran.")
                cx, cy = m.center
                x, y = self._point(frame, window, cx, cy)
                actions += 1
                if actions > self.MAX_ACTIONS:
                    raise ActionError("Nombre maximal d'actions atteint.")
                self.input.click(x, y)
                rep.clicks.append((step.target, x, y, m.score))
                verb = "Clic simulé" if self.dry_run else "Clic"
                self._say(rep, f"{verb} sur « {label} » (ressemblance {m.score:.0%})")
                if self.dry_run and step.action == "scroll_click":
                    self._say(rep, "Mode test : les fenêtres qui suivent un vrai clic ne peuvent pas "
                                   "être vérifiées sans cliquer.")
                    break
                time.sleep(0.9)
            rep.outcome = "terminé"
            return rep
        except UserInterrupt as exc:
            rep.outcome, rep.error = "arrêté", str(exc)
            self._say(rep, str(exc))
            return rep
        except ActionError as exc:
            rep.outcome, rep.error = "échec", str(exc)
            self._say(rep, f"Échec : {exc}")
            return rep
        finally:
            rep.duration_s = time.monotonic() - t0
            try:
                self.input.release()
            except Exception:  # noqa: BLE001
                pass
