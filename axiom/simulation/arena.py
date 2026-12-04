"""AXIOM independent combat simulator.

A deliberately simplified two-lane real-time battle used to execute and
evaluate decisions safely, away from the real game. Units, towers, elixir,
card cycle, double/triple elixir and overtime are modelled; unit statistics
come from the APPROXIMATE ``sim`` parameters of the card knowledge base.
Results measure strategies *in this simulator only*.
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass, field
from typing import Protocol

from ..games.clash_royale.knowledge import CardInfo, CardKnowledge, default_knowledge
from ..intelligence.situation import (ARENA_H, ARENA_W, LANES, RIVER_HIGH, RIVER_LOW, Observation,
                                      SeenUnit, TowerState)

DT = 0.1
DECISION_INTERVAL = 0.4
REGULAR_TIME = 180.0
OVERTIME = 120.0
PRINCESS = dict(hp=3000.0, dps=110.0, range=7.5)
KING = dict(hp=4800.0, dps=110.0, range=7.0)


@dataclass
class Play:
    card_id: str
    x: float
    y: float


class Agent(Protocol):
    name: str

    def decide(self, obs: Observation) -> Play | None: ...


@dataclass
class Entity:
    owner: int
    card_id: str
    kind: str              # unit | building | tower
    x: float
    y: float
    hp: float
    max_hp: float
    dps: float
    range: float
    speed: float = 0.0
    flying: bool = False
    targets: str = "air_ground"
    splash: float = 0.0
    lifetime: float = 0.0
    deploy: float = 1.0
    name: str = ""
    active: bool = True    # king tower sleeps until activated
    target: "Entity | None" = None

    @property
    def alive(self) -> bool:
        return self.hp > 0

    @property
    def is_structure(self) -> bool:
        return self.kind in ("building", "tower")


@dataclass
class MatchResult:
    winner: int | None
    crowns: tuple[int, int]
    duration_s: float
    tower_hp: dict[str, float]
    plays: tuple[list[str], list[str]]
    decision_ms: list[float] = field(default_factory=list)
    decisions: list[dict] = field(default_factory=list)


def _dist(a: Entity, b: Entity) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


class Arena:
    def __init__(self, deck0: list[str], deck1: list[str], agents: tuple[Agent, Agent],
                 seed: int = 0, kb: CardKnowledge | None = None):
        self.kb = kb or default_knowledge()
        for d in (deck0, deck1):
            if len(d) != 8 or len(set(d)) != 8:
                raise ValueError("Un deck doit contenir 8 cartes différentes.")
            for c in d:
                if c not in self.kb:
                    raise ValueError(f"Carte inconnue : {c}")
        self.rng = random.Random(seed)
        self.agents = agents
        self.t = 0.0
        self.elixir = [5.0, 5.0]
        self.crowns = [0, 0]
        self.entities: list[Entity] = []
        self.plays: tuple[list[str], list[str]] = ([], [])
        self.enemy_plays: tuple[list, list] = ([], [])  # what each player has seen the other play
        self.decision_ms: list[float] = []
        self.decisions: list[dict] = []
        self.events: list[str] = []
        self.hands: list[list[str]] = []
        self.queues: list[list[str]] = []
        for d in (deck0, deck1):
            cards = list(d)
            self.rng.shuffle(cards)
            self.hands.append(cards[:4])
            self.queues.append(cards[4:])
        for owner in (0, 1):
            for name, x, y, spec in (("gauche", 3.5, 6.5, PRINCESS), ("droite", 14.5, 6.5, PRINCESS),
                                     ("roi", 9.0, 3.0, KING)):
                wx, wy = self._world(owner, x, y)
                self.entities.append(Entity(owner, "tower", "tower", wx, wy, spec["hp"], spec["hp"],
                                            spec["dps"], spec["range"], name=name, deploy=0.0,
                                            active=(name != "roi")))
        self._next_decision = [0.0, 0.0]
        self.finished = False
        self.winner: int | None = None

    # -- coordinates: player 1 sees a mirrored arena (its king at the bottom) ----------
    @staticmethod
    def _world(owner: int, x: float, y: float) -> tuple[float, float]:
        return (x, y) if owner == 0 else (x, ARENA_H - y)

    @staticmethod
    def _local(owner: int, x: float, y: float) -> tuple[float, float]:
        return (x, y) if owner == 0 else (x, ARENA_H - y)

    # -- state --------------------------------------------------------------------------
    @property
    def phase(self) -> str:
        if self.t < 120:
            return "normal"
        if self.t < REGULAR_TIME:
            return "double"
        if self.t < REGULAR_TIME + 60:
            return "overtime_double"
        return "overtime_triple"

    def towers(self, owner: int) -> list[Entity]:
        return [e for e in self.entities if e.kind == "tower" and e.owner == owner]

    def observation(self, owner: int) -> Observation:
        units = []
        for e in self.entities:
            if e.kind == "tower" or not e.alive:
                continue
            x, y = self._local(owner, e.x, e.y)
            units.append(SeenUnit(e.card_id, e.owner == owner, x, y, e.hp, e.max_hp, e.flying,
                                  e.kind == "building"))
        towers = [TowerState(e.name, e.owner == owner, max(0.0, e.hp), e.max_hp)
                  for e in self.entities if e.kind == "tower"]
        q = self.queues[owner]
        return Observation(self.t, self.phase, round(self.elixir[owner], 2), list(self.hands[owner]),
                           q[0] if q else None, units, towers, list(self.enemy_plays[owner]))

    # -- actions ------------------------------------------------------------------------
    def can_play(self, owner: int, play: Play) -> str | None:
        if play.card_id not in self.hands[owner]:
            return "carte absente de la main"
        card = self.kb.get(play.card_id)
        if self.elixir[owner] + 1e-6 < card.elixir:
            return "élixir insuffisant"
        if not (0 <= play.x <= ARENA_W and 0 <= play.y <= ARENA_H):
            return "hors de l'arène"
        if card.type != "spell" and card.id != "miner" and play.y >= RIVER_LOW:
            return "placement hors de votre moitié"
        return None

    def apply(self, owner: int, play: Play) -> str | None:
        err = self.can_play(owner, play)
        if err:
            return err
        card = self.kb.get(play.card_id)
        self.elixir[owner] -= card.elixir
        i = self.hands[owner].index(card.id)
        self.queues[owner].append(card.id)
        self.hands[owner][i] = self.queues[owner].pop(0)
        self.plays[owner].append(card.id)
        self.enemy_plays[1 - owner].append((round(self.t, 1), card.id))
        wx, wy = self._world(owner, play.x, play.y)
        self._spawn(owner, card, wx, wy)
        return None

    def _spawn(self, owner: int, card: CardInfo, x: float, y: float) -> None:
        s = card.sim
        if card.type == "spell":
            if s.get("spawn") == "goblins":
                gob = self.kb.get("goblins")
                self._spawn(owner, gob, x, y)
                return
            for e in self.entities:
                if e.owner != owner and e.alive and math.hypot(e.x - x, e.y - y) <= s.get("radius", 0) + 0.5:
                    if card.targets == "ground" and e.flying:
                        continue
                    dmg = s.get("damage", 0) * (s.get("tower_ratio", 0.3) if e.kind == "tower" else 1)
                    self._damage(e, dmg)
            return
        count = int(s.get("count", 1))
        for k in range(count):
            ang = 2 * math.pi * k / max(1, count)
            off = 0.0 if count == 1 else 0.6
            kind = "building" if card.type == "building" else "unit"
            self.entities.append(Entity(
                owner, card.id, kind, x + off * math.cos(ang), y + off * math.sin(ang),
                s["hp"], s["hp"], s["dps"], s["range"], s.get("speed", 0.0), card.flying,
                card.targets, s.get("splash", 0.0), s.get("lifetime", 0.0)))

    def _damage(self, e: Entity, amount: float) -> None:
        if e.kind == "tower" and e.name == "roi" and amount > 0:
            e.active = True
        e.hp -= amount

    # -- simulation ---------------------------------------------------------------------
    def _can_hit(self, a: Entity, b: Entity) -> bool:
        if b.owner == a.owner or not b.alive:
            return False
        if a.targets == "buildings" and not b.is_structure:
            return False
        if a.targets == "ground" and b.flying:
            return False
        return True

    def _choose_target(self, a: Entity) -> Entity | None:
        """Nearest hittable enemy in sight; otherwise the nearest enemy tower."""
        sight = a.range + 5.5
        in_sight, towers = [], []
        for b in self.entities:
            if self._can_hit(a, b):
                d = _dist(a, b)
                if d <= sight:
                    in_sight.append((d, b))
                elif b.kind == "tower":
                    towers.append((d, b))
        pool = in_sight or towers
        return min(pool, key=lambda p: p[0])[1] if pool else None

    def _move(self, a: Entity, tgt: Entity) -> None:
        tx, ty = tgt.x, tgt.y
        if not a.flying:
            own_side_low = a.y < RIVER_LOW
            tgt_side_low = ty < RIVER_LOW
            if own_side_low != tgt_side_low and not (RIVER_LOW <= a.y <= RIVER_HIGH and
                                                     min(abs(a.x - LANES["gauche"]), abs(a.x - LANES["droite"])) < 0.5):
                bx = LANES["gauche"] if abs(a.x - LANES["gauche"]) < abs(a.x - LANES["droite"]) else LANES["droite"]
                tx, ty = bx, (RIVER_LOW + RIVER_HIGH) / 2
        dx, dy = tx - a.x, ty - a.y
        d = math.hypot(dx, dy)
        if d > 1e-6:
            step = min(d, a.speed * DT)
            a.x += dx / d * step
            a.y += dy / d * step

    def step(self) -> None:
        if self.finished:
            return
        # decisions
        for owner in (0, 1):
            if self.t >= self._next_decision[owner]:
                self._next_decision[owner] = self.t + DECISION_INTERVAL
                agent = self.agents[owner]
                t0 = time.perf_counter()
                play = agent.decide(self.observation(owner))
                ms = (time.perf_counter() - t0) * 1000
                if owner == 0:
                    self.decision_ms.append(ms)
                if play is not None:
                    err = self.apply(owner, play)
                    if owner == 0:
                        dec = getattr(agent, "last_decision", None)
                        if dec is not None and err is None:
                            self.decisions.append({"t": round(self.t, 1), "card": play.card_id,
                                                   "explanation": dec.explanation,
                                                   "confidence": dec.confidence, "kind": dec.kind})
        # elixir
        rate = {"normal": 1, "double": 2, "overtime_double": 2, "overtime_triple": 3}[self.phase] / 2.8
        for owner in (0, 1):
            self.elixir[owner] = min(10.0, self.elixir[owner] + rate * DT)
        # entities
        for a in self.entities:
            if not a.alive:
                continue
            if a.deploy > 0:
                a.deploy -= DT
                continue
            if a.kind == "building" and a.lifetime > 0:
                a.hp -= a.max_hp / a.lifetime * DT
            if a.kind == "tower" and not a.active:
                continue
            if a.target is None or not a.target.alive or a.kind != "tower" and self.rng.random() < 0.2:
                a.target = self._choose_target(a)
            tgt = a.target
            if tgt is None:
                continue
            if a.kind == "tower" and _dist(a, tgt) > a.range:
                a.target = None
                continue
            if _dist(a, tgt) <= a.range + 0.5:
                dmg = a.dps * DT
                self._damage(tgt, dmg)
                if a.splash > 0:
                    for b in self.entities:
                        if b is not tgt and self._can_hit(a, b) and _dist(tgt, b) <= a.splash \
                                and b.kind != "tower":
                            self._damage(b, dmg)
            elif a.speed > 0:
                self._move(a, tgt)
        # deaths & crowns
        for e in self.entities:
            if e.kind == "tower" and e.hp <= 0 and e.max_hp > 0 and not getattr(e, "_dead", False):
                e._dead = True  # type: ignore[attr-defined]
                scorer = 1 - e.owner
                if e.name == "roi":
                    self.crowns[scorer] = 3
                    self._finish(scorer)
                else:
                    self.crowns[scorer] += 1
                    for k in self.towers(e.owner):
                        if k.name == "roi":
                            k.active = True
                self.events.append(f"{self.t:.1f}s tour {e.name} du joueur {e.owner} détruite")
        self.entities = [e for e in self.entities if e.alive or e.kind == "tower"]
        self.t += DT
        if not self.finished:
            if self.t >= REGULAR_TIME and self.crowns[0] != self.crowns[1]:
                self._finish(0 if self.crowns[0] > self.crowns[1] else 1)
            elif self.t >= REGULAR_TIME + OVERTIME:
                self._finish(None if self.crowns[0] == self.crowns[1]
                             else (0 if self.crowns[0] > self.crowns[1] else 1))

    def _finish(self, winner: int | None) -> None:
        self.finished = True
        self.winner = winner

    def run(self, max_time: float = REGULAR_TIME + OVERTIME + 1) -> MatchResult:
        while not self.finished and self.t < max_time:
            self.step()
        return self.result()

    def result(self) -> MatchResult:
        hp = {f"j{e.owner}-{e.name}": round(max(0.0, e.hp)) for e in self.entities if e.kind == "tower"}
        return MatchResult(self.winner, (self.crowns[0], self.crowns[1]), round(self.t, 1), hp,
                           (list(self.plays[0]), list(self.plays[1])), list(self.decision_ms),
                           list(self.decisions))
