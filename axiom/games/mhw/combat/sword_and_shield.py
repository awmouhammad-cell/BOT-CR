"""Sword & Shield combos, translated from the documented controller inputs.

Source: Samurai Gamers « Sword and Shield Move List » (controller). Translation to
PC (assumed, standard MHW mapping): triangle → attack (left click), circle →
special (right click), triangle+circle → simultaneous action (mouse 4),
R2 → guard (mouse 5). The delays between inputs are NOT measured: they are
settings, to be tuned in the training area.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..control.input import Controller


@dataclass(frozen=True)
class Step:
    action: str
    hold_s: float = 0.08
    then_wait_s: float = 0.45


@dataclass(frozen=True)
class Combo:
    id: str
    label: str
    steps: tuple[Step, ...]
    note: str = ""


COMBOS: dict[str, Combo] = {c.id: c for c in (
    Combo("basic", "Combo de base (Avancée → Taille ×3)",
          (Step("simultaneous"), Step("attack"), Step("attack"), Step("attack", then_wait_s=0.6))),
    Combo("powerful", "Combo puissant (Latérale ×3, dernière maintenue)",
          (Step("special"), Step("special"), Step("special"), Step("special", hold_s=0.9, then_wait_s=0.6))),
    Combo("guard", "Garde 1,5 s", (Step("guard", hold_s=1.5, then_wait_s=0.2),)),
    Combo("backstep", "Pas en arrière (reculer + spéciale)", (), "géré par run_backstep"),
)}


def run_combo(ctl: Controller, combo_id: str, speed: float = 1.0) -> int:
    """Plays a combo; returns the number of inputs sent. Stops at once on Stopped."""
    if combo_id == "backstep":
        return run_backstep(ctl)
    n = 0
    for st in COMBOS[combo_id].steps:
        ctl.press(st.action, st.hold_s)
        n += 1
        ctl.wait(st.then_wait_s / max(0.25, speed))
    return n


def run_backstep(ctl: Controller) -> int:
    """« Stick back + circle »: hold back, press special, release."""
    ctl.hold("move_back")
    try:
        ctl.wait(0.05)
        ctl.press("special")
    finally:
        ctl.release("move_back")
    return 2
