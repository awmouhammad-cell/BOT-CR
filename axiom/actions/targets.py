"""Click targets taught by the user, and finding them in a frame.

A target is an image patch the user selected on one of their own captures
(for example the free offer in the shop). It is found again with multi-scale
template matching, so it follows the game window when it is resized.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

log = logging.getLogger("axiom.actions.targets")

TARGETS = {
    "shop_tab": ("Onglet Magasin", "L'icône du coffre « Magasin » dans la barre du bas."),
    "free_offer": ("Offre gratuite", "La case de l'offre GRATUITE dans « Affaires du jour », "
                   "quand elle n'est PAS encore récupérée (avec le mot Gratuit)."),
    "free_confirm": ("Bouton de confirmation", "Le bouton « Gratuit » / « Récupérer » de la fenêtre "
                     "qui s'ouvre après avoir touché l'offre."),
    "close": ("Fermer / OK", "Le bouton qui ferme la fenêtre de récompense (facultatif)."),
}
MIN_SCORE = 0.82


@dataclass
class Target:
    key: str
    image: np.ndarray       # BGR patch
    frame_w: int            # width of the frame it was taken from
    frame_h: int
    created: float

    @property
    def label(self) -> str:
        return TARGETS.get(self.key, (self.key,))[0]


@dataclass
class Match:
    score: float
    x: int
    y: int
    w: int
    h: int

    @property
    def center(self) -> tuple[float, float]:
        return self.x + self.w / 2, self.y + self.h / 2


class TargetStore:
    def __init__(self, folder: Path):
        self.folder = folder
        self._cache: dict[str, tuple[float, Target]] = {}

    def path(self, key: str) -> Path:
        return self.folder / f"{key}.png"

    def save(self, key: str, frame: np.ndarray, rect: tuple[int, int, int, int]) -> Target:
        import cv2
        x, y, w, h = (int(v) for v in rect)
        fh, fw = frame.shape[:2]
        x, y = max(0, x), max(0, y)
        w, h = min(w, fw - x), min(h, fh - y)
        if w < 12 or h < 12:
            raise ValueError("Zone trop petite : sélectionnez au moins 12×12 pixels.")
        patch = np.ascontiguousarray(frame[y:y + h, x:x + w, :3])
        self.folder.mkdir(parents=True, exist_ok=True)
        ok, buf = cv2.imencode(".png", patch)
        if not ok:
            raise RuntimeError("Encodage PNG impossible.")
        self.path(key).write_bytes(buf.tobytes())
        meta = {"frame_w": fw, "frame_h": fh, "created": time.time(), "rect": [x, y, w, h]}
        self.path(key).with_suffix(".json").write_text(json.dumps(meta), encoding="utf-8")
        self._cache.pop(key, None)
        return Target(key, patch, fw, fh, meta["created"])

    def load(self, key: str) -> Target | None:
        import cv2
        p = self.path(key)
        if not p.exists():
            self._cache.pop(key, None)
            return None
        mtime = p.stat().st_mtime
        hit = self._cache.get(key)
        if hit and hit[0] == mtime:
            return hit[1]
        try:
            img = cv2.imdecode(np.frombuffer(p.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
            meta = json.loads(p.with_suffix(".json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            log.error("Cible « %s » illisible : %s", key, exc)
            return None
        if img is None:
            return None
        t = Target(key, img, int(meta["frame_w"]), int(meta["frame_h"]), float(meta.get("created", 0)))
        self._cache[key] = (mtime, t)
        return t

    def delete(self, key: str) -> None:
        self._cache.pop(key, None)
        for p in (self.path(key), self.path(key).with_suffix(".json")):
            p.unlink(missing_ok=True)

    def all(self) -> dict[str, Target | None]:
        return {k: self.load(k) for k in TARGETS}


def find(frame: np.ndarray, target: Target, min_score: float = MIN_SCORE) -> Match | None:
    """Best match of ``target`` in ``frame`` (BGR), or None below ``min_score``."""
    import cv2
    img = frame[:, :, :3]
    fh, fw = img.shape[:2]
    base = fw / max(1, target.frame_w)
    best: Match | None = None
    for f in (1.0, 0.95, 1.05, 0.9, 1.1):
        s = base * f
        tw, th = int(round(target.image.shape[1] * s)), int(round(target.image.shape[0] * s))
        if tw < 8 or th < 8 or tw > fw or th > fh:
            continue
        tpl = cv2.resize(target.image, (tw, th), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
        res = cv2.matchTemplate(img, tpl, cv2.TM_CCOEFF_NORMED)
        _, score, _, loc = cv2.minMaxLoc(res)
        if best is None or score > best.score:
            best = Match(float(score), loc[0], loc[1], tw, th)
    if best is None or best.score < min_score:
        return None
    return best
