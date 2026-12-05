"""Sourced knowledge base for Monster Hunter: World / Iceborne.

Every entry carries its source and a `verified` flag: facts copied from a public
guide are `True`; guesses that still need a screenshot or an in-game check are
`False` and are listed by :func:`unverified_points`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

FOLDER = Path(__file__).resolve().parent


def _load(name: str) -> dict:
    with open(FOLDER / name, encoding="utf-8") as f:
        return json.load(f)


@dataclass(frozen=True)
class KnowledgeBase:
    weapons: dict
    monsters: dict
    mechanics: dict
    movesets: dict  # weapon id -> moveset document

    def weapon(self, weapon_id: str) -> dict | None:
        return next((w for w in self.weapons["weapons"] if w["id"] == weapon_id), None)

    def monster(self, monster_id: str) -> dict | None:
        return next((m for m in self.monsters["monsters"] if m["id"] == monster_id), None)

    def documented_monsters(self) -> list[dict]:
        return [m for m in self.monsters["monsters"] if m["details"]]

    def supported_weapons(self) -> list[dict]:
        return [w for w in self.weapons["weapons"] if w["supported"]]

    def unverified_points(self) -> list[str]:
        out = list(self.mechanics.get("unverified_to_check_in_game", []))
        out += [f"HUD : {e['fr']} — {e['fact']}" for e in self.mechanics["hud"]["elements"]
                if not e["verified"]]
        for wid, mv in self.movesets.items():
            out += [f"{wid} : {u}" for u in mv.get("unverified", [])]
        for m in self.documented_monsters():
            out += [f"{m['name_en']} : {u}" for u in m["details"].get("unverified", [])]
        return out


@lru_cache(maxsize=1)
def load() -> KnowledgeBase:
    return KnowledgeBase(weapons=_load("weapons.json"), monsters=_load("monsters.json"),
                         mechanics=_load("mechanics.json"),
                         movesets={"sword_and_shield": _load("sword_and_shield.json")})
