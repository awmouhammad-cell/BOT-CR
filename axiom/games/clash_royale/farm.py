"""Clash Royale: crown farming by playing nothing and losing.

The bot never plays a card. It starts a battle, waits for the end screen,
taps "Rejouer" (or "OK" to go back to the main menu every N games) and
repeats. Each defeat costs trophies; the opponent simply gets a free win.

Buttons are recognised with built-in templates cut from real screenshots
("Combat", "Rejouer", "OK"). Limits: number of games, time per game, number
of actions. Stop: Escape, moving the mouse, the Stop button or Ctrl+Shift+X.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from ...actions.input import ActionError, UserInterrupt
from ...actions.targets import find
from .shop import FreeOfferRunner, RunReport, templates

GAME_TIMEOUT_S = 8 * 60       # matchmaking + 3 min + overtime + end screen, with margin
STUCK_TAP_S = 45              # unknown screen for this long outside a battle: tap to continue


@dataclass
class FarmScreen:
    end: bool = False
    menu: bool = False
    rejouer: object = None
    ok: object = None
    combat: object = None


def read_screen(frame) -> FarmScreen:
    t = templates()
    h = frame.shape[0]
    low = (0, int(h * 0.55), frame.shape[1], h)
    s = FarmScreen()
    s.rejouer = find(frame, t["rejouer"], 0.80, low)
    s.ok = find(frame, t["ok_button"], 0.70, low)
    s.end = s.rejouer is not None and s.ok is not None
    if not s.end:
        s.combat = find(frame, t["combat_button"], 0.80, low)
        s.menu = s.combat is not None
    return s


class CrownFarmRunner(FreeOfferRunner):
    def __init__(self, *a, games: int = 5, lobby_every: int = 5, classifier=None, **k):
        super().__init__(*a, **k)
        self.games = max(1, int(games))
        self.lobby_every = max(1, int(lobby_every))
        self.classifier = classifier
        self.MAX_DURATION_S = self.games * GAME_TIMEOUT_S + 120
        self.MAX_ACTIONS = self.games * 6 + 10
        self.done = 0

    def run(self) -> RunReport:  # type: ignore[override]
        rep = RunReport(self.dry_run)
        self._t0 = time.monotonic()
        try:
            templates()
            frame, window = self._frame()
            self.input.focus(getattr(window, "hwnd", 0))
            if self.dry_run:
                s = read_screen(frame)
                where = ("écran de fin (Rejouer / OK)" if s.end else
                         "menu principal (bouton Combat)" if s.menu else "écran non reconnu (combat en cours ?)")
                self._say(rep, f"Mode test : {where}. Aucun clic envoyé.")
                rep.outcome = "terminé (test)"
                return rep
            last_progress = time.monotonic()
            last_tap_unknown = 0.0
            in_battle_reported = False
            while self.done < self.games:
                frame, window = self._frame()
                s = read_screen(frame)
                now = time.monotonic()
                if s.end:
                    self.done += 1
                    in_battle_reported = False
                    self._say(rep, f"Partie {self.done}/{self.games} terminée.")
                    if self.done >= self.games or self.done % self.lobby_every == 0:
                        self._tap(rep, frame, window, "OK (retour au salon)", *s.ok.center)
                    else:
                        self._tap(rep, frame, window, "Rejouer", *s.rejouer.center)
                    last_progress = now
                    self._wait_s(3.0)
                    continue
                if s.menu:
                    self._tap(rep, frame, window, "Combat", *s.combat.center)
                    last_progress = now
                    in_battle_reported = False
                    self._wait_s(3.0)
                    continue
                if not in_battle_reported and now - last_progress > 8:
                    self._say(rep, "Combat en cours : AXIOM ne joue aucune carte et attend la fin.")
                    in_battle_reported = True
                if now - last_progress > GAME_TIMEOUT_S:
                    raise ActionError("Aucun écran de fin depuis 8 minutes : arrêt par sécurité.")
                if now - last_progress > STUCK_TAP_S and now - last_tap_unknown > 10 and self._reward_screen(frame):
                    h, w = frame.shape[:2]
                    self._tap(rep, frame, window, "écran de récompense (continuer)", w * 0.5, h * 0.3)
                    last_tap_unknown = now
                self._wait_s(1.0)
            # after the last OK, wait for the main menu
            end = time.monotonic() + 30
            while time.monotonic() < end:
                frame, window = self._frame()
                if read_screen(frame).menu:
                    break
                self._wait_s(1.0)
            rep.outcome = "terminé"
            self._say(rep, f"{self.done} partie(s) jouée(s) sans rien faire. Retour au salon.")
            return rep
        except UserInterrupt as exc:
            rep.outcome, rep.error = "arrêté", str(exc)
            self._say(rep, f"{exc} ({self.done} partie(s) terminée(s))")
            return rep
        except (ActionError, RuntimeError) as exc:
            rep.outcome, rep.error = "échec", str(exc)
            self._say(rep, f"Échec : {exc} ({self.done} partie(s) terminée(s))")
            return rep
        finally:
            rep.duration_s = time.monotonic() - self._t0
            try:
                self.input.release()
            except Exception:  # noqa: BLE001
                pass

    def _wait_s(self, seconds: float) -> None:
        end = time.monotonic() + seconds * (self.settle_s / 1.0)
        while time.monotonic() < end:
            if self.cancel.is_set():
                raise UserInterrupt("Arrêt demandé.")
            self.input.check()
            time.sleep(0.05)

    def _reward_screen(self, frame) -> bool:
        if self.classifier is None:
            return False
        try:
            p = self.classifier.predict(frame)
        except Exception:  # noqa: BLE001
            return False
        return p.label == "chests" and p.confidence >= 0.66
