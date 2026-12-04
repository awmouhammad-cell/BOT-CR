"""Baseline opponents for evaluating AXIOM in the simulator."""

from __future__ import annotations

import random

from ..games.clash_royale.knowledge import CardKnowledge, default_knowledge
from ..intelligence.situation import LANES, Observation
from .arena import Play


class RandomAgent:
    """Plays a random affordable card at a random legal spot, at random moments."""

    name = "Aléatoire"

    def __init__(self, seed: int = 0, kb: CardKnowledge | None = None, rate: float = 0.35):
        self.rng = random.Random(seed)
        self.kb = kb or default_knowledge()
        self.rate = rate

    def decide(self, obs: Observation) -> Play | None:
        if self.rng.random() > self.rate:
            return None
        cards = [c for c in obs.hand if self.kb.get(c).elixir <= obs.elixir]
        if not cards:
            return None
        c = self.kb.get(self.rng.choice(cards))
        if c.type == "spell":
            enemies = [u for u in obs.units if not u.mine]
            if not enemies:
                return None
            u = self.rng.choice(enemies)
            return Play(c.id, u.x, u.y)
        return Play(c.id, self.rng.uniform(1, 17), self.rng.uniform(2, 14))


class RusherAgent:
    """Naive bot: waits for full elixir then sends the most expensive card to the bridge."""

    name = "Fonceur"

    def __init__(self, seed: int = 0, kb: CardKnowledge | None = None):
        self.kb = kb or default_knowledge()
        self.rng = random.Random(seed)

    def decide(self, obs: Observation) -> Play | None:
        if obs.elixir < 9.5:
            return None
        troops = [self.kb.get(c) for c in obs.hand if self.kb.get(c).type != "spell"
                  and self.kb.get(c).elixir <= obs.elixir]
        if not troops:
            return None
        c = max(troops, key=lambda k: k.elixir)
        lane = self.rng.choice(list(LANES.values()))
        return Play(c.id, lane, 13.5)


OPPONENTS = {"random": RandomAgent, "rusher": RusherAgent}
