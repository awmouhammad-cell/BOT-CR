"""Upgrade prioritisation (rules, no learning).

Cards in the active deck come first, then lower levels (catching up is worth
more), then cheaper upgrades. Only upgrades that fit the gold budget are
proposed; gems are never considered.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class UpgradeOption:
    card_id: str
    level: int
    gold_cost: int
    in_deck: bool
    reason: str
    affordable: bool


def prioritize(cards: dict, deck: list[str], gold_available: int, gold_budget: int) -> list[UpgradeOption]:
    """``cards`` maps id -> object with level, copies, copies_needed, gold_cost."""
    limit = min(gold_available, gold_budget)
    ready = [c for c in cards.values() if c.copies >= c.copies_needed]
    ready.sort(key=lambda c: (c.id not in deck, c.level, c.gold_cost))
    out: list[UpgradeOption] = []
    remaining = limit
    for c in ready:
        in_deck = c.id in deck
        ok = c.gold_cost <= remaining
        if ok:
            remaining -= c.gold_cost
        why = ("dans votre deck" if in_deck else "hors deck") + f", niveau {c.level}, coût {c.gold_cost} or"
        if not ok:
            why += " — dépasse le budget restant"
        out.append(UpgradeOption(c.id, c.level, c.gold_cost, in_deck, why, ok))
    return out
