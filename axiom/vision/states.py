"""Game states and a hysteresis state machine.

The machine only switches state when an observation is confirmed several
times in a row with enough confidence, and it falls back to ``UNKNOWN`` when
the current state stops being confirmed. It therefore can neither flicker nor
stay stuck forever in a wrong state.
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass
from enum import Enum


class GameState(str, Enum):
    LOADING = "loading"
    MAIN_MENU = "main_menu"
    SHOP = "shop"
    CARD_COLLECTION = "card_collection"
    DECK = "deck"
    MISSIONS = "missions"
    REWARDS = "rewards"
    PASS = "pass"
    EVENTS = "events"
    MATCHMAKING = "matchmaking"
    BATTLE_START = "battle_start"
    BATTLE = "battle"
    DOUBLE_ELIXIR = "double_elixir"
    TRIPLE_ELIXIR = "triple_elixir"
    OVERTIME = "overtime"
    BATTLE_END = "battle_end"
    VICTORY = "victory"
    DEFEAT = "defeat"
    DRAW = "draw"
    CONNECTION_ERROR = "connection_error"
    FROZEN = "frozen"
    WINDOW_CLOSED = "window_closed"
    UNKNOWN = "unknown"


STATE_LABELS_FR = {
    GameState.LOADING: "Écran de chargement", GameState.MAIN_MENU: "Menu principal",
    GameState.SHOP: "Boutique", GameState.CARD_COLLECTION: "Collection de cartes",
    GameState.DECK: "Écran du deck", GameState.MISSIONS: "Missions",
    GameState.REWARDS: "Récompenses", GameState.PASS: "Pass", GameState.EVENTS: "Événements",
    GameState.MATCHMAKING: "Recherche de partie", GameState.BATTLE_START: "Début de combat",
    GameState.BATTLE: "Combat en cours", GameState.DOUBLE_ELIXIR: "Double élixir",
    GameState.TRIPLE_ELIXIR: "Triple élixir", GameState.OVERTIME: "Prolongation",
    GameState.BATTLE_END: "Fin de combat", GameState.VICTORY: "Victoire",
    GameState.DEFEAT: "Défaite", GameState.DRAW: "Égalité",
    GameState.CONNECTION_ERROR: "Erreur de connexion", GameState.FROZEN: "Jeu figé",
    GameState.WINDOW_CLOSED: "Fenêtre fermée", GameState.UNKNOWN: "État inconnu",
}


@dataclass(frozen=True)
class StateObservation:
    state: GameState
    confidence: float  # 0..1
    source: str        # which recogniser produced it
    ts: float = 0.0


@dataclass
class StateSnapshot:
    state: GameState
    confidence: float
    since: float
    reason: str

    @property
    def label(self) -> str:
        return STATE_LABELS_FR[self.state]


class GameStateMachine:
    """Hysteresis-based state tracker.

    * ``confirm_count`` consecutive observations of a new state (each with
      ``confidence >= min_confidence``) are needed to switch to it;
    * if the current state has not been confirmed for ``stale_after_s``
      seconds the machine reports ``UNKNOWN`` instead of keeping stale data;
    * capture facts (window closed / frozen) are authoritative and switch
      immediately.
    """

    AUTHORITATIVE = {GameState.WINDOW_CLOSED, GameState.FROZEN}

    def __init__(self, confirm_count: int = 3, min_confidence: float = 0.6,
                 stale_after_s: float = 5.0, history: int = 200):
        self.confirm_count = confirm_count
        self.min_confidence = min_confidence
        self.stale_after_s = stale_after_s
        now = time.time()
        self._current = StateSnapshot(GameState.UNKNOWN, 0.0, now, "aucune observation")
        self._last_confirm = now
        self._candidate: GameState | None = None
        self._candidate_hits = 0
        self.history: deque[StateSnapshot] = deque(maxlen=history)

    @property
    def current(self) -> StateSnapshot:
        return self._current

    def _switch(self, state: GameState, confidence: float, reason: str, now: float) -> None:
        if state != self._current.state:
            self.history.append(self._current)
            self._current = StateSnapshot(state, confidence, now, reason)
        else:
            self._current.confidence = confidence
            self._current.reason = reason
        self._last_confirm = now

    def observe(self, obs: StateObservation) -> StateSnapshot:
        now = obs.ts or time.time()
        if obs.state in self.AUTHORITATIVE:
            self._candidate, self._candidate_hits = None, 0
            self._switch(obs.state, 1.0, f"constaté par {obs.source}", now)
            return self._current

        if obs.confidence < self.min_confidence or obs.state == GameState.UNKNOWN:
            return self.tick(now)

        if obs.state == self._current.state:
            self._candidate, self._candidate_hits = None, 0
            self._switch(obs.state, obs.confidence, f"confirmé par {obs.source}", now)
            return self._current

        if obs.state == self._candidate:
            self._candidate_hits += 1
        else:
            self._candidate, self._candidate_hits = obs.state, 1
        if self._candidate_hits >= self.confirm_count:
            self._switch(obs.state, obs.confidence,
                         f"{self._candidate_hits} observations concordantes ({obs.source})", now)
            self._candidate, self._candidate_hits = None, 0
        return self.tick(now)

    def tick(self, now: float | None = None) -> StateSnapshot:
        now = now or time.time()
        if (self._current.state not in (GameState.UNKNOWN, *self.AUTHORITATIVE)
                and now - self._last_confirm > self.stale_after_s):
            self.history.append(self._current)
            self._current = StateSnapshot(
                GameState.UNKNOWN, 0.0, now,
                f"« {self._current.label} » non confirmé depuis {self.stale_after_s:.0f} s")
        return self._current

    def clear_capture_fact(self, reason: str) -> StateSnapshot:
        """Leave WINDOW_CLOSED / FROZEN once the capture recovered."""
        if self._current.state in self.AUTHORITATIVE:
            self.history.append(self._current)
            self._current = StateSnapshot(GameState.UNKNOWN, 0.0, time.time(), reason)
        return self._current
