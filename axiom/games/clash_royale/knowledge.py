"""Local, extensible card knowledge base.

Built-in cards live in ``cards.json`` next to this file. Users can add or
override cards without touching the code by creating ``cards_custom.json``
(same format) in their AXIOM data folder.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

log = logging.getLogger("axiom.games.knowledge")

BUILTIN = Path(__file__).with_name("cards.json")
VALID_TYPES = {"troop", "spell", "building"}
VALID_TARGETS = {"ground", "air_ground", "buildings"}


@dataclass(frozen=True)
class CardInfo:
    id: str
    name: str
    name_fr: str
    elixir: int
    type: str
    flying: bool
    targets: str
    roles: tuple[str, ...]
    sim: dict = field(default_factory=dict, hash=False, compare=False)

    @property
    def label(self) -> str:
        return self.name_fr or self.name

    @property
    def hits_air(self) -> bool:
        return self.targets == "air_ground"

    def has(self, role: str) -> bool:
        return role in self.roles


def _parse(raw: dict, source: str) -> CardInfo:
    cost = int(raw["elixir"])
    if not 1 <= cost <= 10:
        raise ValueError(f"coût invalide {cost}")
    if raw["type"] not in VALID_TYPES:
        raise ValueError(f"type invalide {raw['type']}")
    if raw["targets"] not in VALID_TARGETS:
        raise ValueError(f"cibles invalides {raw['targets']}")
    return CardInfo(id=str(raw["id"]), name=str(raw["name"]), name_fr=str(raw.get("name_fr") or ""),
                    elixir=cost, type=raw["type"], flying=bool(raw.get("flying", False)),
                    targets=raw["targets"], roles=tuple(raw.get("roles", ())),
                    sim=dict(raw.get("sim") or {}))


class CardKnowledge:
    def __init__(self, cards: dict[str, CardInfo]):
        self.cards = cards

    @classmethod
    def load(cls, custom: Path | None = None) -> "CardKnowledge":
        cards: dict[str, CardInfo] = {}
        for path in [BUILTIN] + ([custom] if custom and custom.exists() else []):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                log.error("Base de cartes illisible (%s) : %s", path, exc)
                continue
            for raw in data.get("cards", []):
                try:
                    c = _parse(raw, str(path))
                    cards[c.id] = c
                except (KeyError, ValueError, TypeError) as exc:
                    log.warning("Carte ignorée dans %s : %s (%s)", path.name, raw.get("id"), exc)
        return cls(cards)

    def get(self, card_id: str) -> CardInfo:
        return self.cards[card_id]

    def __contains__(self, card_id: str) -> bool:
        return card_id in self.cards

    def all(self) -> list[CardInfo]:
        return sorted(self.cards.values(), key=lambda c: (c.elixir, c.label))

    def find(self, name: str) -> CardInfo | None:
        n = name.strip().lower()
        for c in self.cards.values():
            if n in (c.id, c.name.lower(), c.name_fr.lower()):
                return c
        return None


@lru_cache(maxsize=1)
def default_knowledge() -> CardKnowledge:
    return CardKnowledge.load()
