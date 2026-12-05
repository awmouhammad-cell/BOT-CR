"""Game actions and the keys that trigger them, editable in AXIOM's settings.

Defaults: the PC controls listed by Shacknews (updated for Iceborne, "Type 1"),
written for an AZERTY keyboard as the user asked. Keys are stored as *physical*
keys (scan codes), so what is sent is the key the user pressed in the editor,
whatever the keyboard layout. Mouse buttons are stored by name.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("axiom.mhw.bindings")

SOURCE = "https://www.shacknews.com/article/106612/pc-keyboard-controls-and-key-bindings-monster-hunter-world"

MOUSE_BUTTONS = {"LMB": "Clic gauche", "RMB": "Clic droit", "MMB": "Clic molette",
                 "MB4": "Bouton souris 4", "MB5": "Bouton souris 5",
                 "WHEEL_UP": "Molette haut", "WHEEL_DOWN": "Molette bas"}


@dataclass(frozen=True)
class Binding:
    kind: str           # "key" or "mouse"
    code: int | str     # scan code (key) or a MOUSE_BUTTONS name (mouse)
    label: str          # what the user sees ("Z", "Espace", "Clic gauche")

    def to_json(self) -> dict:
        return {"kind": self.kind, "code": self.code, "label": self.label}

    @classmethod
    def from_json(cls, d: dict) -> "Binding":
        kind = d["kind"]
        if kind == "key":
            code = int(d["code"])
            if not 0 < code < 0x200:
                raise ValueError(f"code de touche invalide : {code}")
        elif kind == "mouse":
            code = str(d["code"])
            if code not in MOUSE_BUTTONS:
                raise ValueError(f"bouton de souris inconnu : {code}")
        else:
            raise ValueError(f"type inconnu : {kind}")
        return cls(kind, code, str(d.get("label") or code))


def key(code: int, label: str) -> Binding:
    return Binding("key", code, label)


def mouse(name: str) -> Binding:
    return Binding("mouse", name, MOUSE_BUTTONS[name])


@dataclass(frozen=True)
class Action:
    id: str
    label: str
    default: Binding
    group: str


# Scan codes (set 1) of the physical keys. AZERTY labels; QWERTY name in comments when different.
ACTIONS: tuple[Action, ...] = (
    Action("move_forward", "Avancer", key(0x11, "Z"), "Déplacement"),         # W
    Action("move_back", "Reculer", key(0x1F, "S"), "Déplacement"),
    Action("move_left", "Gauche", key(0x1E, "Q"), "Déplacement"),             # A
    Action("move_right", "Droite", key(0x20, "D"), "Déplacement"),
    Action("dash", "Courir (maintenir)", key(0x2A, "Maj"), "Déplacement"),
    Action("dodge", "Esquiver / s'accroupir", key(0x39, "Espace"), "Déplacement"),
    Action("focus_camera", "Centrer caméra / cible", key(0x10, "A"), "Déplacement"),  # Q
    Action("attack", "Attaque normale", mouse("LMB"), "Combat"),
    Action("special", "Attaque spéciale", mouse("RMB"), "Combat"),
    Action("guard", "Garde / action spéciale d'arme", mouse("MB5"), "Combat"),
    Action("simultaneous", "Action simultanée", mouse("MB4"), "Combat"),
    Action("use_item", "Utiliser l'objet / rengainer", key(0x12, "E"), "Objets"),
    Action("item_left", "Objet précédent", mouse("WHEEL_UP"), "Objets"),
    Action("item_right", "Objet suivant", mouse("WHEEL_DOWN"), "Objets"),
    Action("display_items", "Afficher les objets (maintenir)", key(0x1D, "Ctrl"), "Objets"),
    *(Action(f"slot{i}", f"Raccourci {i}", key(0x01 + i, str(i)), "Objets") for i in range(1, 9)),
    *(Action(f"radial{i}", f"Menu radial {i}", key(0x3A + i, f"F{i}"), "Objets") for i in range(1, 5)),
    Action("interact", "Interagir / récolter / dépecer", key(0x21, "F"), "Autres"),
    Action("map", "Carte", key(0x27, "M"), "Autres"),
    Action("menu", "Menu", key(0x01, "Échap"), "Autres"),
)
# On AZERTY, the key labelled Q sits where QWERTY has A (0x1E), A where QWERTY has Q (0x10),
# and M where QWERTY has ';' (0x27). Digits 1-8 are the top row (scan codes 0x02-0x09).
ACTION_IDS = {a.id: a for a in ACTIONS}


class Bindings:
    """Current key for every action, persisted in JSON (data folder)."""

    def __init__(self, path: Path | None = None):
        self.path = path
        self.map: dict[str, Binding] = {a.id: a.default for a in ACTIONS}
        self.error = ""
        self._load()

    def _load(self) -> None:
        if self.path is None or not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            for k, v in data.items():
                if k in ACTION_IDS:
                    self.map[k] = Binding.from_json(v)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            self.error = f"Touches illisibles ({self.path.name}) : {exc} — touches par défaut utilisées."
            log.error(self.error)
            self.map = {a.id: a.default for a in ACTIONS}

    def save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({k: b.to_json() for k, b in self.map.items()}, indent=1,
                                        ensure_ascii=False), encoding="utf-8")

    def __getitem__(self, action_id: str) -> Binding:
        return self.map[action_id]

    def set(self, action_id: str, binding: Binding) -> None:
        if action_id not in ACTION_IDS:
            raise KeyError(action_id)
        self.map[action_id] = binding

    def reset(self) -> None:
        self.map = {a.id: a.default for a in ACTIONS}

    def conflicts(self) -> list[tuple[str, str]]:
        """Pairs of actions sharing the same key (allowed in game, but worth showing)."""
        seen: dict[tuple, str] = {}
        out = []
        for a in ACTIONS:
            b = self.map[a.id]
            k = (b.kind, b.code)
            if k in seen:
                out.append((seen[k], a.id))
            else:
                seen[k] = a.id
        return out
