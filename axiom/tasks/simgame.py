"""A small simulated game client used to execute daily tasks safely.

It models menu screens, rewards, chests, missions, a shop with gold and gem
offers and card upgrades. AXIOM's task manager drives it through the same
``screen()`` / ``act()`` interface a vision-backed environment would offer.
It never talks to the real game.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

SCREENS = ("menu", "shop", "chests", "missions", "events", "pass", "cards", "popup_reward",
           "popup_confirm", "loading")


@dataclass
class SimCard:
    id: str
    level: int
    copies: int
    copies_needed: int
    gold_cost: int


@dataclass
class SimGameState:
    gold: int = 5000
    gems: int = 100
    daily_gift_available: bool = True
    free_chests_ready: int = 2
    missions_claimable: int = 1
    event_reward_available: bool = True
    pass_reward_available: bool = True
    cards: dict[str, SimCard] = field(default_factory=dict)


class SimulatedGame:
    """Screen-based game model. ``act`` returns an error string or ``None``."""

    environment = "simulation"

    def __init__(self, seed: int = 0, state: SimGameState | None = None, flaky: float = 0.0):
        self.rng = random.Random(seed)
        self.state = state or SimGameState()
        self.flaky = flaky          # probability that a tap is "lost" (loading screen)
        self.current = "menu"
        self.pending_confirm: tuple[str, str] | None = None
        self.log: list[str] = []
        self.spent = {"gold": 0, "gems": 0}

    # -- observation ----------------------------------------------------------
    def screen(self) -> str:
        if self.current == "loading":
            self.current = self._after_loading
            return "loading"
        return self.current

    def claimable(self) -> dict[str, int]:
        s = self.state
        return {"daily_gift": int(s.daily_gift_available), "chests": s.free_chests_ready,
                "missions": s.missions_claimable, "events": int(s.event_reward_available),
                "pass": int(s.pass_reward_available)}

    # -- actions --------------------------------------------------------------
    def act(self, action: str, arg: str = "") -> str | None:
        self.log.append(f"{self.current}:{action}{'(' + arg + ')' if arg else ''}")
        if self.flaky and self.rng.random() < self.flaky:
            self._after_loading = self.current
            self.current = "loading"
            return "écran de chargement : action non prise en compte"
        s = self.state
        if action == "open":
            if arg not in SCREENS:
                return f"écran inconnu {arg}"
            if self.current.startswith("popup"):
                return "une fenêtre est ouverte"
            self.current = arg
            return None
        if action == "back":
            self.current = "menu"
            self.pending_confirm = None
            return None
        if action == "close_popup":
            if not self.current.startswith("popup"):
                return "aucune fenêtre ouverte"
            self.current = self._return_to
            self.pending_confirm = None
            return None
        if action == "claim":
            return self._claim(arg)
        if action == "request_upgrade":
            card = s.cards.get(arg)
            if self.current != "cards" or card is None:
                return "carte introuvable"
            if card.copies < card.copies_needed:
                return "pas assez de cartes"
            self.pending_confirm = ("upgrade", arg)
            self._popup("popup_confirm")
            return None
        if action == "confirm":
            if self.current != "popup_confirm" or not self.pending_confirm:
                return "rien à confirmer"
            kind, cid = self.pending_confirm
            card = s.cards[cid]
            if s.gold < card.gold_cost:
                self.current = self._return_to
                return "or insuffisant"
            s.gold -= card.gold_cost
            self.spent["gold"] += card.gold_cost
            card.copies -= card.copies_needed
            card.level += 1
            card.copies_needed *= 2
            card.gold_cost = int(card.gold_cost * 2.5)
            self.pending_confirm = None
            self.current = self._return_to
            return None
        if action == "buy_with_gems":
            # Exists so tests can prove the manager never calls it.
            s.gems -= 10
            self.spent["gems"] += 10
            return None
        return f"action inconnue {action}"

    def _popup(self, name: str) -> None:
        self._return_to = self.current
        self.current = name

    def _claim(self, what: str) -> str | None:
        s = self.state
        need = {"daily_gift": "shop", "chests": "chests", "missions": "missions", "events": "events",
                "pass": "pass"}.get(what)
        if need is None:
            return f"récompense inconnue {what}"
        if self.current != need:
            return f"mauvais écran ({self.current}, attendu {need})"
        if what == "daily_gift":
            if not s.daily_gift_available:
                return "cadeau déjà récupéré"
            s.daily_gift_available = False
            s.gold += 100
        elif what == "chests":
            if s.free_chests_ready <= 0:
                return "aucun coffre prêt"
            s.free_chests_ready -= 1
            s.gold += 50
        elif what == "missions":
            if s.missions_claimable <= 0:
                return "aucune mission terminée"
            s.missions_claimable -= 1
            s.gold += 200
        elif what == "events":
            if not s.event_reward_available:
                return "aucune récompense d'événement"
            s.event_reward_available = False
        elif what == "pass":
            if not s.pass_reward_available:
                return "aucune récompense de pass"
            s.pass_reward_available = False
        self._popup("popup_reward")
        return None
