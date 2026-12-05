"""AFK Arena routines: campaign progression and free daily rewards.

Everything is recognised with built-in templates cut from the user's videos
(buttons "Débuter", "Combat", "Niveau suivant", "Réessayer", "Récupérer",
"VICTOIRE", "DÉFAITE", the diamond icon...). Positions come from what is
found on the current frame, never from fixed coordinates.

Safety: before any tap on a button, AXIOM checks that no diamond icon is on
or next to it, so a paid action ("Utiliser 50 diamants", "Acheter X1800")
is never confirmed. The campaign is played against the computer only.
"""

from __future__ import annotations

import time
from functools import lru_cache
from pathlib import Path

import numpy as np

from ...actions.input import ActionError, UserInterrupt
from ...actions.runner import RunReport, Runner, load_templates
from ...actions.targets import Match, Target, find

VISION_DIR = Path(__file__).with_name("vision")
MIN = 0.85
# Small buttons are matched at full resolution; large ones on a half-size image
# (about 6x faster), with a slightly lower threshold measured on the videos
# (right screen >= 0.84, any other screen <= 0.75).
FULL_RES = frozenset({"fast_recuperer", "afk_recuperer", "diamond", "fermer"})
HALF_MIN = 0.80
BATTLE_TIMEOUT_S = 5 * 60
AUTO_ON_SATURATION = 100


@lru_cache(maxsize=1)
def templates() -> dict[str, Target]:
    return load_templates(VISION_DIR)


def match(frame: np.ndarray, key: str, min_score: float | None = None) -> Match | None:
    if key in FULL_RES:
        return find(frame, templates()[key], MIN if min_score is None else min_score)
    return find(frame, templates()[key], HALF_MIN if min_score is None else min_score, downscale=0.5)


def look(frame: np.ndarray, *keys: str, min_score: float | None = None) -> dict[str, Match]:
    """Matches above the threshold for the given template keys."""
    out = {}
    for k in keys:
        m = match(frame, k, min_score)
        if m is not None:
            out[k] = m
    return out


def paid_near(frame: np.ndarray, m: Match) -> bool:
    """True if a diamond icon is on or right next to the button ``m``."""
    pad_x, pad_y = int(m.w * 0.6), int(m.h * 0.6)
    region = (m.x - pad_x, m.y - pad_y, m.x + m.w + pad_x, m.y + m.h + pad_y)
    return find(frame, templates()["diamond"], 0.82, region) is not None


def auto_is_on(frame: np.ndarray, pause: Match) -> bool:
    """AUTO button (same row as the pause button, on the right): orange when on, grey when off."""
    import cv2
    w = frame.shape[1]
    s = pause.w
    cx, cy = pause.x + pause.w / 2 + w * 0.627, pause.y + pause.h / 2
    x0, y0 = int(cx - s * 0.36), int(cy - s * 0.36)
    roi = frame[max(0, y0):y0 + int(s * 0.72), max(0, x0):x0 + int(s * 0.72), :3]
    if roi.size == 0:
        return True
    return float(cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)[..., 1].mean()) > AUTO_ON_SATURATION


def campaign_screen(frame: np.ndarray) -> str:
    """Which campaign screen is shown (popups first: the screen behind stays visible)."""
    v = look(frame, "victoire", "defaite", "levelup")
    if "victoire" in v:
        return "victory"
    if "defaite" in v:
        return "defeat"
    if "levelup" in v:
        return "levelup"
    v = look(frame, "afk_title", "fast_title", "pause", "debuter")
    v.update(look(frame, "combat", min_score=0.72))      # pressed button scores a little lower
    for key, name in (("afk_title", "popup"), ("fast_title", "popup"), ("pause", "battle"),
                      ("combat", "prepare"), ("debuter", "campaign")):
        if key in v:
            return name
    return "unknown"


class _AfkRunner(Runner):
    def _press(self, rep, frame, window, key: str, what: str, min_score: float | None = None) -> bool:
        """Tap template ``key`` if visible and not a paid button. Returns False if not visible."""
        m = match(frame, key, min_score)
        if m is None:
            return False
        if paid_near(frame, m):
            raise ActionError(f"« {what} » affiche un prix en diamants : refusé.")
        self._tap(rep, frame, window, what, *m.center)
        return True

    def _until(self, keys: tuple[str, ...], seconds: float = 8.0):
        """Wait until one of ``keys`` is visible; returns (frame, window, key) or (frame, window, None)."""
        end = time.monotonic() + seconds * max(self.settle_s, 0.05)
        while True:
            frame, window = self._frame()
            v = look(frame, *keys)
            if v:
                return frame, window, next(k for k in keys if k in v)
            if time.monotonic() >= end:
                return frame, window, None
            self._wait_s(0.4)

    def _finish(self, rep, exc: BaseException | None) -> RunReport:
        if isinstance(exc, UserInterrupt):
            rep.outcome, rep.error = "arrêté", str(exc)
            self._say(rep, f"{exc}")
        elif exc is not None:
            rep.outcome, rep.error = "échec", str(exc)
            self._say(rep, f"Échec : {exc}")
        return rep


class CampaignRunner(_AfkRunner):
    """Plays campaign stages against the computer with the game's own AUTO mode.

    Débuter → Combat → (AUTO) → VICTOIRE → Niveau suivant → Combat → ...
    On a defeat: "Réessayer" up to ``retries`` times, then stop.
    """

    def __init__(self, *a, stages: int = 5, retries: int = 1, **k):
        super().__init__(*a, **k)
        self.stages = max(1, int(stages))
        self.retries = max(0, int(retries))
        self.MAX_DURATION_S = self.stages * (self.retries + 1) * (BATTLE_TIMEOUT_S + 60) + 120
        self.MAX_ACTIONS = self.stages * (self.retries + 1) * 6 + 20
        self.won = 0
        self.lost = 0

    def run(self) -> RunReport:
        rep = RunReport(self.dry_run)
        self._t0 = time.monotonic()
        try:
            templates()
            frame, window = self._frame()
            self.input.focus(getattr(window, "hwnd", 0))
            screen = campaign_screen(frame)
            if self.dry_run:
                names = {"campaign": "écran Campagne (bouton Débuter)", "prepare": "préparation (bouton Combat)",
                         "battle": "combat en cours", "victory": "VICTOIRE", "defeat": "DÉFAITE",
                         "levelup": "montée de niveau", "popup": "fenêtre de récompenses",
                         "unknown": "écran non reconnu"}
                self._say(rep, f"Mode test : {names[screen]}. Aucun clic envoyé.")
                rep.outcome = "terminé (test)"
                return rep
            if screen == "unknown":
                raise ActionError("Ouvrez l'onglet Campagne du jeu (bouton « Débuter » visible), puis relancez.")
            streak = 0              # defeats in a row on the current stage
            last_progress = time.monotonic()
            auto_checked = False
            stop_after_screen = False
            while True:
                frame, window = self._frame()
                screen = campaign_screen(frame)
                now = time.monotonic()
                if screen == "victory":
                    self.won += 1
                    streak = 0
                    auto_checked = False
                    self._say(rep, f"Victoire ({self.won}/{self.stages}).")
                    if self.won >= self.stages:
                        m = look(frame, "victoire")["victoire"]
                        self._tap(rep, frame, window, "continuer", *m.center)
                        stop_after_screen = True
                    elif not self._press(rep, frame, window, "niveau_suivant", "Niveau suivant"):
                        m = look(frame, "victoire")["victoire"]
                        self._tap(rep, frame, window, "continuer", *m.center)
                    last_progress = now
                    self._wait_s(3.0)
                elif screen == "defeat":
                    self.lost += 1
                    streak += 1
                    auto_checked = False
                    if streak > self.retries:
                        self._say(rep, f"Défaite {streak} fois de suite sur ce palier : équipe trop faible, arrêt.")
                        m = look(frame, "defaite")["defaite"]
                        self._tap(rep, frame, window, "continuer", *m.center)
                        stop_after_screen = True
                    else:
                        self._say(rep, f"Défaite : nouvel essai ({streak}/{self.retries}).")
                        if not self._press(rep, frame, window, "reessayer", "Réessayer"):
                            raise ActionError("Bouton « Réessayer » introuvable.")
                    last_progress = now
                    self._wait_s(3.0)
                elif stop_after_screen and screen in ("campaign", "prepare"):
                    break
                elif screen == "levelup":
                    m = look(frame, "levelup")["levelup"]
                    self._tap(rep, frame, window, "montée de niveau (continuer)", *m.center)
                    self._wait_s(2.0)
                elif screen == "prepare":
                    self._press(rep, frame, window, "combat", "Combat", min_score=0.72)
                    last_progress = now
                    self._wait_s(3.0)
                elif screen == "campaign":
                    self._press(rep, frame, window, "debuter", "Débuter")
                    last_progress = now
                    self._wait_s(3.0)
                elif screen == "battle":
                    if not auto_checked and now - last_progress > 4 * self.settle_s:
                        auto_checked = True
                        pause = look(frame, "pause")["pause"]
                        if not auto_is_on(frame, pause):
                            w = frame.shape[1]
                            self._tap(rep, frame, window, "AUTO (activer le combat automatique)",
                                      pause.x + pause.w / 2 + w * 0.627, pause.y + pause.h / 2)
                    self._wait_s(1.0)
                elif screen == "popup":
                    raise ActionError("Fenêtre de récompenses ouverte : fermez-la, puis relancez.")
                else:
                    self._wait_s(1.0)
                if time.monotonic() - last_progress > BATTLE_TIMEOUT_S:
                    raise ActionError("Aucun résultat de combat depuis 5 minutes : arrêt par sécurité.")
            rep.outcome = "terminé"
            self._say(rep, f"Campagne : {self.won} victoire(s), {self.lost} défaite(s).")
            return rep
        except (UserInterrupt, ActionError, RuntimeError) as exc:
            return self._finish(rep, exc)
        finally:
            rep.count = self.won
            rep.duration_s = time.monotonic() - self._t0
            try:
                self.input.release()
            except Exception:  # noqa: BLE001
                pass


class DailyRewardsRunner(_AfkRunner):
    """Free rewards from the Campaign screen: AFK chest, free fast rewards, mail, friends' hearts."""

    MAX_ACTIONS = 30
    MAX_DURATION_S = 150.0
    STEPS = ("afk", "fast", "mail", "friends")

    def __init__(self, *a, steps: tuple[str, ...] = STEPS, **k):
        super().__init__(*a, **k)
        self.steps = tuple(s for s in self.STEPS if s in steps)
        self.done: list[str] = []

    def run(self) -> RunReport:
        rep = RunReport(self.dry_run)
        self._t0 = time.monotonic()
        try:
            templates()
            frame, window = self._frame()
            self.input.focus(getattr(window, "hwnd", 0))
            here = look(frame, "debuter", "fast_icon", "email_icon", "amis_icon")
            if self.dry_run:
                seen = ", ".join({"debuter": "Débuter", "fast_icon": "Récompenses rapides",
                                  "email_icon": "E-mail", "amis_icon": "Amis"}[k] for k in here) or "rien"
                self._say(rep, f"Mode test : reconnu sur l'écran : {seen}. Aucun clic envoyé.")
                rep.outcome = "terminé (test)"
                return rep
            if "debuter" not in here:
                raise ActionError("Ouvrez l'onglet Campagne du jeu (bouton « Débuter » visible), puis relancez.")
            for step in self.steps:
                getattr(self, f"_{step}")(rep)
                self._back_to_campaign(rep)
            rep.outcome = "terminé"
            self._say(rep, "Récompenses gratuites : " + (", ".join(self.done) or "rien à récupérer") + ".")
            return rep
        except (UserInterrupt, ActionError, RuntimeError) as exc:
            return self._finish(rep, exc)
        finally:
            rep.count = len(self.done)
            rep.duration_s = time.monotonic() - self._t0
            try:
                self.input.release()
            except Exception:  # noqa: BLE001
                pass

    # -- steps ---------------------------------------------------------------------------
    def _afk(self, rep) -> None:
        frame, window = self._frame()
        deb = look(frame, "debuter")["debuter"]
        cx, cy = deb.center
        self._tap(rep, frame, window, "coffre AFK", cx, cy - frame.shape[1] * 0.15)
        frame, window, key = self._until(("afk_title",), 6)
        if key is None:
            self._say(rep, "Coffre AFK : la fenêtre ne s'est pas ouverte.")
            return
        self._wait_s(0.8)
        frame, window = self._frame()
        if self._press(rep, frame, window, "afk_recuperer", "Récupérer (récompenses AFK)"):
            self.done.append("coffre AFK")
            self._wait_s(2.5)
        else:
            self._press(rep, frame, window, "fermer", "Fermer")

    def _fast(self, rep) -> None:
        frame, window = self._frame()
        if not self._press(rep, frame, window, "fast_icon", "Récompenses rapides"):
            self._say(rep, "Bouton « Récompenses rapides » introuvable.")
            return
        claimed = False
        for _ in range(8):
            frame, window, key = self._until(("fast_title", "debuter"), 5)
            if key == "debuter":
                return
            if key is None:          # reward window: tap its empty top to continue
                self._tap(rep, frame, window, "continuer", frame.shape[1] * 0.5, frame.shape[0] * 0.1)
                self._wait_s(1.5)
                continue
            self._wait_s(0.6)
            frame, window = self._frame()
            free = match(frame, "fast_recuperer")
            if free is not None and not claimed and not paid_near(frame, free):
                self._tap(rep, frame, window, "Récupérer (récompense rapide gratuite)", *free.center)
                self.done.append("récompense rapide gratuite")
                claimed = True
                self._wait_s(2.5)
                continue
            if not claimed:
                self._say(rep, "Récompense rapide gratuite déjà utilisée aujourd'hui (la suite coûte des "
                               "diamants : refusé).")
            self._press(rep, frame, window, "fermer", "Fermer")
            self._wait_s(1.5)
            return
        raise ActionError("Récompenses rapides : écran inattendu.")

    def _mail(self, rep) -> None:
        frame, window = self._frame()
        if not self._press(rep, frame, window, "email_icon", "E-mail"):
            self._say(rep, "Bouton « E-mail » introuvable.")
            return
        frame, window, key = self._until(("tout_recuperer",), 6)
        if key is None:
            self._say(rep, "E-mail : écran non reconnu.")
            return
        self._press(rep, frame, window, "tout_recuperer", "Tout récupérer (e-mails)")
        self.done.append("e-mails")
        self._wait_s(2.5)
        frame, window = self._frame()
        if not look(frame, "mail_title", "back"):     # reward window over the mail list
            self._tap(rep, frame, window, "continuer", frame.shape[1] * 0.5, frame.shape[0] * 0.1)
            self._wait_s(1.5)

    def _friends(self, rep) -> None:
        frame, window = self._frame()
        if not self._press(rep, frame, window, "amis_icon", "Amis"):
            self._say(rep, "Bouton « Amis » introuvable.")
            return
        frame, window, key = self._until(("envoyer_recevoir",), 6)
        if key is None:
            self._say(rep, "Amis : écran non reconnu.")
            return
        self._press(rep, frame, window, "envoyer_recevoir", "Envoyer et Recevoir (cœurs d'amitié)")
        self.done.append("cœurs d'amitié")
        self._wait_s(2.0)

    def _back_to_campaign(self, rep) -> None:
        for _ in range(4):
            frame, window, key = self._until(("debuter",), 2.5)
            if key is not None:
                return
            if not self._press(rep, frame, window, "back", "Retour"):
                self._tap(rep, frame, window, "continuer", frame.shape[1] * 0.5, frame.shape[0] * 0.1)
            self._wait_s(1.5)
        raise ActionError("Impossible de revenir à l'écran Campagne.")
