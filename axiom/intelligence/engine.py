"""AXIOM strategy engine (rules, scores and priorities).

Every decision carries its reasoning in plain French and a confidence level.
Estimated information (opponent elixir, cycle) is always worded as an
estimate. The engine only *proposes* plays; executing them happens in the
simulator, never in the real game.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..games.clash_royale.knowledge import CardInfo, CardKnowledge, default_knowledge
from .situation import (LANES, RIVER_LOW, EnemyEstimate, EnemyTracker, Observation, SeenUnit,
                        lane_of)


@dataclass(frozen=True)
class StyleProfile:
    key: str
    attack_threshold: float   # elixir needed before starting a push
    defense_weight: float
    trade_weight: float
    aggression: float
    support_bonus: float


STYLES = {
    "balanced": StyleProfile("balanced", 7.0, 1.0, 1.0, 1.0, 1.0),
    "defensive": StyleProfile("defensive", 9.0, 1.3, 1.0, 0.7, 1.0),
    "aggressive": StyleProfile("aggressive", 5.0, 0.9, 0.8, 1.4, 1.0),
    "counter": StyleProfile("counter", 8.0, 1.2, 1.0, 0.9, 1.6),
    "economy": StyleProfile("economy", 8.0, 1.0, 2.0, 0.9, 1.0),
    "adaptive": StyleProfile("adaptive", 7.0, 1.0, 1.0, 1.0, 1.0),
}


@dataclass
class Threat:
    lane: str
    units: list[SeenUnit]
    cost: float          # elixir value of the threat (from the knowledge base)
    hp: float
    flying: bool
    ground: bool
    max_hp: float
    swarm: bool
    targets_buildings: bool
    front_y: float       # closest point to my towers
    danger: float


@dataclass
class Decision:
    kind: str                 # defense | spell | attack | support | cycle | wait
    card_id: str | None
    x: float = 0.0
    y: float = 0.0
    score: float = 0.0
    confidence: float = 0.0
    explanation: str = ""
    alternatives: list[str] = field(default_factory=list)
    estimates_used: list[str] = field(default_factory=list)


class StrategyEngine:
    def __init__(self, style: str = "balanced", kb: CardKnowledge | None = None):
        self.kb = kb or default_knowledge()
        self.style_key = style if style in STYLES else "balanced"
        self.tracker = EnemyTracker()
        self.costs = {c.id: c.elixir for c in self.kb.all()}

    # -- helpers ------------------------------------------------------------------
    def card(self, cid: str) -> CardInfo:
        return self.kb.get(cid)

    def style(self, est: EnemyEstimate) -> StyleProfile:
        if self.style_key != "adaptive":
            return STYLES[self.style_key]
        known = [self.costs.get(c, 4) for c in est.known_cards]
        if len(known) >= 4:
            avg = sum(known) / len(known)
            if avg >= 4.3:
                return STYLES["defensive"]     # heavy opponent: defend, punish later
            if avg <= 3.2:
                return STYLES["aggressive"]    # light/cycle opponent: keep the pressure
        return STYLES["balanced"]

    def threats(self, obs: Observation) -> list[Threat]:
        groups: dict[str, list[SeenUnit]] = {}
        for u in obs.units:
            if u.mine:
                continue
            if u.is_building and u.y > RIVER_LOW + 1 and u.card_id not in ("x_bow", "mortar"):
                continue
            if u.y > 24 and not u.is_building:
                continue  # still far on the enemy side
            groups.setdefault(lane_of(u.x), []).append(u)
        out = []
        for lane, units in groups.items():
            seen_cards: dict[str, int] = {}
            for u in units:
                seen_cards[u.card_id] = seen_cards.get(u.card_id, 0) + 1
            cost = 0.0
            for cid, n in seen_cards.items():
                c = self.kb.cards.get(cid)
                per = (c.sim.get("count", 1) if c else 1) or 1
                cost += (c.elixir if c else 3) * min(1.0, n / per)
            hp = sum(u.hp for u in units)
            front = min(u.y for u in units)
            proximity = max(0.2, (32 - front) / 32) ** 2
            out.append(Threat(
                lane, units, round(cost, 1), hp, any(u.flying for u in units),
                any(not u.flying for u in units), sum(u.max_hp for u in units), len(units) >= 3,
                any((self.kb.cards.get(u.card_id) and self.kb.cards[u.card_id].targets == "buildings")
                    for u in units),
                front, cost * proximity * (1.6 if front < RIVER_LOW else 1.0)))
        return sorted(out, key=lambda t: -t.danger)

    def committed(self, obs: Observation, t: Threat) -> float:
        """Elixir value of my units already engaging threat ``t``."""
        total = 0.0
        for u in obs.units:
            if not u.mine or u.y > RIVER_LOW + 2:
                continue
            if lane_of(u.x) != t.lane and not u.is_building:
                continue
            reach = 13 if (u.is_building and t.targets_buildings) else 7
            if min(math.hypot(u.x - e.x, u.y - e.y) for e in t.units) > reach:
                continue
            c = self.kb.cards.get(u.card_id)
            if c:
                total += c.elixir / max(1, c.sim.get("count", 1)) * (u.hp / max(1.0, u.max_hp))
        return total

    # -- scoring ----------------------------------------------------------------------
    def defend_score(self, c: CardInfo, t: Threat, sty: StyleProfile) -> tuple[float, list[str]]:
        why: list[str] = []
        if c.type == "spell":
            return -99, why
        if t.flying and not t.ground and not c.hits_air:
            return -99, why
        if c.targets == "buildings":
            return -99, why
        score = 0.0
        if t.flying and c.hits_air:
            score += 2.0
            why.append("elle peut toucher les unités aériennes")
        if t.swarm and (c.has("splash") or c.has("swarm")):
            score += 2.0
            why.append("elle gère les groupes d'unités")
        if t.hp >= 2000 and c.has("tank_killer"):
            score += 3.0
            why.append("elle inflige de lourds dégâts aux unités résistantes")
        if t.targets_buildings and c.type == "building":
            score += 2.5
            why.append("un bâtiment détourne une unité qui cible les bâtiments")
        if t.targets_buildings and (c.has("swarm") or c.has("tank_killer")):
            score += 1.0
        trade = t.cost - c.elixir
        score += sty.trade_weight * trade * 0.8
        if trade > 0:
            why.append(f"échange d'élixir favorable (+{trade:.0f})")
        dps = c.sim.get("dps", 0) * c.sim.get("count", 1)
        score += min(2.0, dps * 6 / max(300.0, t.hp))  # can it kill the threat in time?
        return score * sty.defense_weight, why

    def spell_options(self, obs: Observation, hand: list[CardInfo], elixir: float) -> list[Decision]:
        out = []
        enemies = [u for u in obs.units if not u.mine]
        for c in hand:
            if c.type != "spell" or c.elixir > elixir or c.sim.get("radius", 0) <= 0:
                continue
            r = c.sim["radius"]
            dmg = c.sim["damage"]
            for center in enemies:
                hit = [u for u in enemies if math.hypot(u.x - center.x, u.y - center.y) <= r
                       and not (c.targets == "ground" and u.flying)]
                value = 0.0
                for u in hit:
                    k = self.kb.cards.get(u.card_id)
                    share = (k.elixir / max(1, k.sim.get("count", 1))) if k else 1
                    value += share * min(1.0, dmg / max(1.0, u.hp))
                if value >= c.elixir + 1:
                    cx = sum(u.x for u in hit) / len(hit)
                    cy = sum(u.y for u in hit) / len(hit)
                    out.append(Decision(
                        "spell", c.id, cx, cy, score=4 + value - c.elixir,
                        confidence=0.75,
                        explanation=(f"{len(hit)} unité(s) adverse(s) regroupée(s) valent environ "
                                     f"{value:.1f} élixir dans la zone de {c.label} ({c.elixir} élixir) : "
                                     f"sort rentable.")))
            # finishing a damaged enemy tower
            for t in obs.towers:
                if not t.mine and t.alive and t.hp <= dmg * c.sim.get("tower_ratio", 0.3):
                    tx = {"gauche": LANES["gauche"], "droite": LANES["droite"], "roi": 9.0}[t.name]
                    ty = 29.0 if t.name == "roi" else 25.5
                    out.append(Decision("spell", c.id, tx, ty, score=20, confidence=0.9,
                                        explanation=f"La tour {t.name} adverse n'a plus que {t.hp:.0f} PV : "
                                                    f"{c.label} suffit à la détruire."))
        return out

    # -- main entry -----------------------------------------------------------------------
    def decide(self, obs: Observation) -> Decision:
        est = self.tracker.update(obs, self.costs)
        sty = self.style(est)
        hand = [self.card(c) for c in obs.hand if c in self.kb]
        affordable = [c for c in hand if c.elixir <= obs.elixir + 1e-6]
        threshold = sty.attack_threshold - (2 if obs.phase != "normal" else 0)
        threats = self.threats(obs)

        candidates: list[Decision] = []
        candidates += self.spell_options(obs, hand, obs.elixir)

        # defense
        for t in threats[:2]:
            if t.front_y > 20 and not t.targets_buildings:
                continue
            committed = self.committed(obs, t)
            if committed >= t.cost * min(1.0, t.hp / max(1.0, t.max_hp)) * 0.8:
                continue  # enough of my units already handle this threat
            for c in affordable:
                s, why = self.defend_score(c, t, sty)
                if s <= -50:
                    continue
                lane_x = LANES[t.lane]
                if c.type == "building":
                    x, y = 9.0, 8.0
                    where = "au centre pour attirer la menace"
                else:
                    x = lane_x + (1.5 if t.lane == "gauche" else -1.5)
                    y = max(3.0, min(13.5, t.front_y - 3.0))
                    where = f"devant la menace, voie {t.lane}"
                urgency = t.danger
                kind_txt = ("aérienne" if t.flying and not t.ground else
                            "terrestre" if not t.flying else "mixte")
                expl = (f"Menace {kind_txt} détectée sur la voie {t.lane} (≈{t.cost:.0f} élixir, "
                        f"{t.hp:.0f} PV). {c.label} ({c.elixir} élixir) est retenue car "
                        f"{', '.join(why) if why else 'elle peut la contrer'}. Placement {where}.")
                candidates.append(Decision("defense", c.id, x, y, score=s + urgency,
                                           confidence=min(0.95, 0.5 + s / 10), explanation=expl))

        # support my own push (counter-attack)
        my_push = [u for u in obs.units if u.mine and not u.is_building and u.y > 10
                   and self.kb.cards.get(u.card_id)
                   and (self.kb.cards[u.card_id].has("win_condition") or self.kb.cards[u.card_id].has("tank")
                        or u.hp > 800)]
        if my_push and not threats:
            lead = max(my_push, key=lambda u: u.hp)
            for c in affordable:
                if c.type == "troop" and (c.has("support") or c.has("splash") or c.has("anti_air")) \
                        and obs.elixir - c.elixir >= 1:
                    candidates.append(Decision(
                        "support", c.id, lead.x, max(2.0, min(13.5, lead.y - 2.5)),
                        score=3 * sty.support_bonus, confidence=0.6,
                        explanation=(f"Une poussée alliée ({self.card(lead.card_id).label}) avance sur la voie "
                                     f"{lane_of(lead.x)} : {c.label} la soutient pour en tirer le maximum.")))

        # attack
        if not threats and obs.elixir >= threshold:
            wins = [c for c in affordable if c.has("win_condition")]
            for c in wins or []:
                lane, reason = self.attack_lane(obs, est)
                lx = LANES[lane]
                heavy = c.elixir >= 5 and c.type == "troop"
                y = 2.5 if heavy and obs.elixir < 10 else 13.5
                if c.id == "miner":
                    y = 25.5
                if c.type == "building":
                    y = 13.0
                expl = (f"Aucune menace immédiate et {obs.elixir:.0f} élixir disponibles "
                        f"(seuil {threshold:.0f} pour le style {sty.key}). Condition de victoire "
                        f"{c.label} engagée sur la voie {lane} : {reason}"
                        + (" Placée à l'arrière pour construire une poussée." if y < 5 else "."))
                used = ["élixir adverse (estimation)"] if "estimation" in reason else []
                candidates.append(Decision("attack", c.id, lx, y, score=2.5 * sty.aggression,
                                           confidence=0.55, explanation=expl, estimates_used=used))

        # avoid wasting elixir
        if obs.elixir >= 9.6 and not candidates and affordable:
            c = min(affordable, key=lambda k: (k.type == "spell", k.elixir))
            if c.type != "spell":
                candidates.append(Decision(
                    "cycle", c.id, 9.0, 2.5, score=1.0, confidence=0.6,
                    explanation=(f"Élixir au maximum ({obs.elixir:.1f}) : jouer {c.label} à l'arrière évite "
                                 f"de gaspiller de l'élixir et fait tourner le cycle.")))

        if not candidates:
            if threats:
                why = "aucune carte abordable ne contre efficacement la menace"
            elif obs.elixir < threshold:
                why = f"accumulation d'élixir ({obs.elixir:.1f}/{threshold:.0f}) avant d'attaquer"
            else:
                why = "aucune condition de victoire en main"
            return Decision("wait", None, explanation=f"Attente : {why}.", confidence=0.5)

        candidates.sort(key=lambda d: -d.score)
        best = candidates[0]
        if len(candidates) > 1:
            margin = best.score - candidates[1].score
            best.confidence = max(0.3, min(0.95, best.confidence * (0.8 + min(margin, 5) / 12)))
            best.alternatives = [f"{self.card(d.card_id).label} ({d.kind}, score {d.score:.1f})"
                                 for d in candidates[1:4] if d.card_id]
        best.confidence = round(best.confidence, 2)
        best.x = max(0.5, min(17.5, best.x))
        if self.card(best.card_id).type != "spell" and best.card_id != "miner":
            best.y = max(0.5, min(RIVER_LOW - 0.5, best.y))
        return best

    def attack_lane(self, obs: Observation, est: EnemyEstimate) -> tuple[str, str]:
        enemy = {t.name: t for t in obs.towers if not t.mine}
        alive = [n for n in ("gauche", "droite") if enemy.get(n) and enemy[n].alive]
        if len(alive) == 1:
            return alive[0], "une seule tour adverse reste sur ce côté."
        if alive:
            weakest = min(alive, key=lambda n: enemy[n].hp)
            if enemy[weakest].hp < enemy[weakest].max_hp * 0.85:
                return weakest, f"la tour {weakest} adverse est la plus endommagée ({enemy[weakest].hp:.0f} PV)."
        if est.elixir <= 3 and est.elixir_confidence >= 0.5:
            return "droite", (f"l'adversaire a probablement peu d'élixir (estimation ≈{est.elixir:.0f}, "
                              f"non observée).")
        return "droite", "les deux tours adverses sont intactes."


class AxiomAgent:
    """Simulator agent driven by the strategy engine."""

    def __init__(self, style: str = "balanced", kb: CardKnowledge | None = None):
        self.engine = StrategyEngine(style, kb)
        self.name = f"AXIOM ({style})"
        self.last_decision: Decision | None = None
        self.history: list[Decision] = []

    def decide(self, obs: Observation):
        from ..simulation.arena import Play
        d = self.engine.decide(obs)
        self.last_decision = d
        if d.card_id is None:
            return None
        self.history.append(d)
        return Play(d.card_id, d.x, d.y)
