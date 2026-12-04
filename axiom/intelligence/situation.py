"""What the strategy engine sees.

The same structures are filled by the simulator today and by the vision
pipeline later. Every quantity that is *estimated* (opponent elixir, cycle,
deck) lives in :class:`EnemyEstimate` and is never mixed with observations.

Coordinates are in arena tiles from the player's own perspective:
x ∈ [0, 18] (left → right), y ∈ [0, 32] with the player's king at y≈3 and the
river at y ∈ [15, 17]. Left lane x≈3.5, right lane x≈14.5.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

ARENA_W, ARENA_H = 18.0, 32.0
RIVER_LOW, RIVER_HIGH = 15.0, 17.0
LANES = {"gauche": 3.5, "droite": 14.5}


def lane_of(x: float) -> str:
    return "gauche" if x < ARENA_W / 2 else "droite"


@dataclass(frozen=True)
class SeenUnit:
    card_id: str
    mine: bool
    x: float
    y: float
    hp: float
    max_hp: float
    flying: bool
    is_building: bool = False


@dataclass(frozen=True)
class TowerState:
    name: str          # "roi", "gauche", "droite"
    mine: bool
    hp: float
    max_hp: float

    @property
    def alive(self) -> bool:
        return self.hp > 0


@dataclass
class Observation:
    """Directly observed facts (simulator or, later, vision)."""
    time_s: float
    phase: str                      # normal | double | overtime_double | overtime_triple
    elixir: float
    hand: list[str]
    next_card: str | None
    units: list[SeenUnit]
    towers: list[TowerState]
    enemy_plays: list[tuple[float, str]]  # (time, card_id) of cards seen played by the opponent
    source: str = "simulation"

    def tower(self, name: str, mine: bool) -> TowerState | None:
        for t in self.towers:
            if t.name == name and t.mine == mine:
                return t
        return None


@dataclass
class EnemyEstimate:
    """Estimates derived from observations. Never presented as certain."""
    elixir: float
    elixir_confidence: float
    known_cards: list[str] = field(default_factory=list)
    likely_in_hand: list[str] = field(default_factory=list)
    deck_complete: bool = False


class EnemyTracker:
    """Estimates the opponent's elixir and cycle from the cards seen played."""

    def __init__(self, start_elixir: float = 5.0):
        self.start = start_elixir
        self.seen: deque[str] = deque(maxlen=64)
        self.known: list[str] = []
        self._last_t = 0.0
        self._elixir = start_elixir
        self._processed = 0

    @staticmethod
    def regen_rate(phase: str) -> float:
        base = 1 / 2.8
        return base * {"normal": 1, "double": 2, "overtime_double": 2, "overtime_triple": 3}.get(phase, 1)

    def update(self, obs: Observation, costs: dict[str, int]) -> EnemyEstimate:
        dt = max(0.0, obs.time_s - self._last_t)
        self._last_t = obs.time_s
        self._elixir = min(10.0, self._elixir + dt * self.regen_rate(obs.phase))
        for t, card in obs.enemy_plays[self._processed:]:
            self._elixir = max(0.0, self._elixir - costs.get(card, 4))
            self.seen.append(card)
            if card not in self.known:
                self.known.append(card)
        self._processed = len(obs.enemy_plays)
        # Cycle: with 8 known cards, the 4 most recently played are not in hand.
        likely: list[str] = []
        if len(self.known) >= 8:
            recent = list(self.seen)[-4:]
            likely = [c for c in self.known if c not in recent]
        conf = 0.8 if len(self.seen) >= 2 else 0.5
        return EnemyEstimate(round(self._elixir, 1), conf, list(self.known), likely,
                             len(self.known) >= 8)
