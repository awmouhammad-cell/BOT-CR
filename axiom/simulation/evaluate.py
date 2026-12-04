"""Evaluate an AXIOM strategy style in the independent simulator.

Results describe the behaviour of the engine *in this simplified simulator*
against baseline bots. They are not a prediction of results in the real game.
"""

from __future__ import annotations

import statistics
import time
from dataclasses import dataclass, field
from typing import Callable

from ..games.clash_royale.knowledge import CardKnowledge, default_knowledge
from ..intelligence.deck import DEFAULT_DECK
from ..intelligence.engine import AxiomAgent
from .agents import RandomAgent, RusherAgent
from .arena import Arena, MatchResult

OPPONENT_DECK = ["giant", "wizard", "mini_pekka", "arrows", "minions", "knight", "baby_dragon", "zap"]

OPPONENT_LABELS = {
    "random": "Bot aléatoire",
    "rusher": "Bot fonceur",
    "axiom": "AXIOM (équilibré)",
}


def make_opponent(key: str, seed: int, kb: CardKnowledge):
    if key == "random":
        return RandomAgent(seed, kb)
    if key == "rusher":
        return RusherAgent(seed, kb)
    if key == "axiom":
        return AxiomAgent("balanced", kb)
    raise ValueError(f"Adversaire inconnu : {key}")


@dataclass
class Evaluation:
    style: str
    opponent: str
    deck: list[str]
    opponent_deck: list[str]
    results: list[MatchResult] = field(default_factory=list)
    seeds: list[int] = field(default_factory=list)
    elapsed_s: float = 0.0
    cancelled: bool = False

    @property
    def wins(self) -> int:
        return sum(r.winner == 0 for r in self.results)

    @property
    def losses(self) -> int:
        return sum(r.winner == 1 for r in self.results)

    @property
    def draws(self) -> int:
        return sum(r.winner is None for r in self.results)

    def summary(self, app_version: str | None = None) -> dict:
        ms = [m for r in self.results for m in r.decision_ms]
        return {
            "app_version": app_version, "style": self.style, "opponent": self.opponent,
            "deck": self.deck, "opponent_deck": self.opponent_deck,
            "matches": len(self.results), "wins": self.wins, "losses": self.losses,
            "draws": self.draws,
            "win_rate": self.wins / len(self.results) if self.results else None,
            "avg_duration_s": round(statistics.fmean(r.duration_s for r in self.results), 1)
            if self.results else None,
            "avg_decision_ms": round(statistics.fmean(ms), 3) if ms else None,
            "max_decision_ms": round(max(ms), 3) if ms else None,
        }

    def match_rows(self) -> list[dict]:
        return [{"seed": s, "winner": r.winner, "crowns": r.crowns, "duration_s": r.duration_s,
                 "plays": r.plays[0]} for s, r in zip(self.seeds, self.results)]


def evaluate(style: str, opponent: str = "rusher", matches: int = 20,
             deck: list[str] | None = None, opponent_deck: list[str] | None = None,
             seed: int = 0, kb: CardKnowledge | None = None,
             progress: Callable[[int, int, MatchResult], None] | None = None,
             cancel: Callable[[], bool] | None = None) -> Evaluation:
    kb = kb or default_knowledge()
    deck = list(deck or DEFAULT_DECK)
    opp_deck = list(opponent_deck or OPPONENT_DECK)
    ev = Evaluation(style, opponent, deck, opp_deck)
    t0 = time.perf_counter()
    for i in range(matches):
        if cancel and cancel():
            ev.cancelled = True
            break
        s = seed + i
        arena = Arena(deck, opp_deck, (AxiomAgent(style, kb), make_opponent(opponent, s, kb)),
                      seed=s, kb=kb)
        r = arena.run()
        ev.results.append(r)
        ev.seeds.append(s)
        if progress:
            progress(i + 1, matches, r)
    ev.elapsed_s = time.perf_counter() - t0
    return ev
