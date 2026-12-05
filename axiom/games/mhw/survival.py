"""Survival: drink a potion when health is low, an antidote when poisoned.

Closed loop: after each potion the AI checks on the screen that health went up.
If it does not (no potion in the shortcut, wrong key, animation interrupted)
twice in a row, healing is switched off with the reason shown, instead of
pressing the key forever. Nothing is done on an uncertain reading.

Item use relies on the in-game keyboard shortcuts (keys 1-8): the user puts a
potion in one shortcut and an antidote in another (V0.2 does not read the
item bar yet).
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from .world import WorldState


@dataclass
class SurvivalSettings:
    heal_below: float = 45.0        # % of the longest health bar seen
    heal_action: str = "slot1"
    cure_poison: bool = True
    antidote_action: str = "slot2"
    verify_s: float = 4.0           # potion animation + regeneration (unmeasured: adjustable)
    min_gain: float = 4.0           # % health that must come back
    cooldown_s: float = 6.0
    max_failures: int = 2


@dataclass(frozen=True)
class Decision:
    action: str
    kind: str      # "heal" / "antidote"
    reason: str


class SurvivalPolicy:
    def __init__(self, settings: SurvivalSettings | None = None, clock=time.monotonic):
        self.s = settings or SurvivalSettings()
        self.clock = clock
        self.pending: tuple[str, float, float] | None = None  # kind, hp before, deadline
        self.failures = {"heal": 0, "antidote": 0}
        self.disabled: dict[str, str] = {}
        self.next_allowed = 0.0
        self.stats = {"heal": 0, "heal_ok": 0, "antidote": 0, "antidote_ok": 0}
        self.last_note = ""

    def _verify(self, w: WorldState, now: float) -> None:
        kind, before, deadline = self.pending
        hp = w.hp()
        if kind == "heal":
            ok = hp is not None and hp >= before + self.s.min_gain
        else:
            ok = w.poisoned() is False
        if ok:
            self.stats[f"{kind}_ok"] += 1
            self.failures[kind] = 0
            self.pending = None
            self.last_note = "soin confirmé à l'écran" if kind == "heal" else "poison soigné"
        elif now >= deadline:
            self.failures[kind] += 1
            self.pending = None
            self.last_note = ("la vie n'est pas remontée" if kind == "heal"
                              else "toujours empoisonné")
            if self.failures[kind] >= self.s.max_failures:
                what = "potion" if kind == "heal" else "antidote"
                key = self.s.heal_action if kind == "heal" else self.s.antidote_action
                self.disabled[kind] = (f"{self.failures[kind]} essais sans effet : vérifiez qu'un(e) "
                                       f"{what} est dans le raccourci « {key} » et la touche dans "
                                       "Paramètres → Touches.")

    def decide(self, w: WorldState) -> Decision | None:
        now = self.clock()
        if self.pending is not None:
            self._verify(w, now)
            return None
        if now < self.next_allowed:
            return None
        hp = w.hp()
        if self.s.cure_poison and "antidote" not in self.disabled and w.poisoned():
            self._start("antidote", hp or 0.0, now)
            return Decision(self.s.antidote_action, "antidote", "jauge de vie violette (empoisonné)")
        if hp is not None and hp < self.s.heal_below and "heal" not in self.disabled:
            self._start("heal", hp, now)
            return Decision(self.s.heal_action, "heal",
                            f"vie {hp:.0f} % < seuil {self.s.heal_below:.0f} %")
        return None

    def _start(self, kind: str, hp: float, now: float) -> None:
        self.stats[kind] += 1
        self.pending = (kind, hp, now + self.s.verify_s)
        self.next_allowed = now + self.s.cooldown_s

    def reset(self) -> None:
        self.pending = None
        self.failures = {"heal": 0, "antidote": 0}
        self.disabled.clear()
