"""Health and stamina bars read from the screen (top-left HUD).

What is known (sources in docs/mhw/RECHERCHE.md): the health bar sits at the top
left, the stamina bar under it and the sharpness gauge under both; the health bar
turns purple when poisoned. The default colours and region were *measured on a
public screenshot* of the game (pale green health bar, yellow stamina bar at
about 11.5 % of the height). They are a calibration (`HudCalibration`), stored in
a JSON file, and stay flagged `verified=False` until confirmed on the user's own
captures. The player's name, drawn above the bar, is never used.

Method: HSV colour segmentation inside the HUD region, then the thin, left-anchored
connected component of that colour is taken as the bar. Its length is compared to
the longest length seen so far for the same resolution (the "reference"). The
percentage is therefore "% of the longest bar seen", not an absolute HP value:
this is stated in the UI. Confidence combines shape, left anchor, stability and
calibration; values under `MIN_CONFIDENCE` are shown as uncertain, never as facts.
"""

from __future__ import annotations

import json
import logging
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger("axiom.mhw.hud")

MIN_CONFIDENCE = 0.5
BARS = ("health", "stamina")
BAR_FR = {"health": "Vie", "stamina": "Endurance", "poison": "Vie (empoisonné)"}
UNVERIFIED_FACTOR = 0.8


@dataclass
class BarColour:
    hsv_lo: tuple[int, int, int]
    hsv_hi: tuple[int, int, int]


@dataclass
class HudCalibration:
    """Where and in which colour to look. Default values are assumptions."""

    # Measured: health bar y ≈ 9-9.6 %, stamina ≈ 11.4-11.6 %, x ≈ 9-30 % (public screenshot).
    roi: tuple[float, float, float, float] = (0.0, 0.0, 0.40, 0.16)  # x0, y0, x1, y1 (fractions)
    colours: dict[str, BarColour] = field(default_factory=lambda: {
        "health": BarColour((40, 35, 90), (90, 255, 255)),    # measured H 65-72, S 50-80, V 130-165
        "stamina": BarColour((12, 45, 110), (36, 255, 255)),  # measured H 14-27, S 53-90, V 134-240
        "poison": BarColour((125, 50, 80), (160, 255, 255)),  # purple: documented, not measured
    })
    source: str = "mesuré sur une capture publique (pas encore sur votre jeu)"
    max_bar_height: float = 0.022  # fraction of frame height
    verified: bool = False  # True once confirmed on real screenshots

    @classmethod
    def load(cls, path: Path | None) -> "HudCalibration":
        cal = cls()
        if path is None or not path.exists():
            return cal
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            cal.roi = tuple(data.get("roi", cal.roi))
            for k, v in data.get("colours", {}).items():
                cal.colours[k] = BarColour(tuple(v["hsv_lo"]), tuple(v["hsv_hi"]))
            cal.max_bar_height = float(data.get("max_bar_height", cal.max_bar_height))
            cal.verified = bool(data.get("verified", False))
            cal.source = str(data.get("source", cal.source))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            log.error("Calibration HUD illisible (%s) : %s — valeurs par défaut utilisées.", path, exc)
            return cls()
        return cal

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = asdict(self)
        path.write_text(json.dumps(data, indent=1), encoding="utf-8")

    def roi_px(self, w: int, h: int) -> tuple[int, int, int, int]:
        x0, y0, x1, y1 = self.roi
        return int(x0 * w), int(y0 * h), max(int(x0 * w) + 1, int(x1 * w)), max(int(y0 * h) + 1, int(y1 * h))


@dataclass(frozen=True)
class BarReading:
    """One bar in one frame. `found=False` means: not seen (no value invented)."""

    name: str
    found: bool
    rect: tuple[int, int, int, int] | None = None  # x, y, w, h in frame pixels
    length_px: int = 0
    shape_score: float = 0.0


def read_bar(frame: np.ndarray, name: str, cal: HudCalibration, hsv_roi: np.ndarray | None = None,
             origin: tuple[int, int] = (0, 0)) -> BarReading:
    h, w = frame.shape[:2]
    if hsv_roi is None:
        x0, y0, x1, y1 = cal.roi_px(w, h)
        hsv_roi = cv2.cvtColor(frame[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
        origin = (x0, y0)
    col = cal.colours[name]
    mask = cv2.inRange(hsv_roi, np.array(col.hsv_lo, np.uint8), np.array(col.hsv_hi, np.uint8))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    max_h = max(3, int(cal.max_bar_height * h))
    min_w = max(3, int(0.004 * w))
    best: BarReading | None = None
    for i in range(1, n):
        x, y, bw, bh, area = (int(v) for v in stats[i])
        if bh < 2 or bh > max_h or bw < min_w:
            continue
        fill = area / float(bw * bh)
        if fill < 0.3:
            continue
        # Bars have soft edges and a pointed tip: the length is the widest row.
        rows = (labels[y:y + bh, x:x + bw] == i).sum(axis=1)
        length = int(rows.max())
        if length < min_w:
            continue
        aspect = length / float(bh)
        shape = min(1.0, fill / 0.5) * (1.0 if aspect >= 4 else 0.6)
        cand = BarReading(name, True, (x + origin[0], y + origin[1], bw, bh), length, shape)
        if best is None or bw * shape > best.length_px * best.shape_score:
            best = cand
    return best or BarReading(name, False)


@dataclass(frozen=True)
class BarState:
    name: str
    found: bool
    percent: float | None  # % of the longest bar seen; None when not readable
    confidence: float
    length_px: int
    reference_px: int
    rect: tuple[int, int, int, int] | None
    note: str
    poisoned: bool = False

    @property
    def certain(self) -> bool:
        return self.found and self.percent is not None and self.confidence >= MIN_CONFIDENCE


class HudTracker:
    """Follows the bars over time: left anchor, reference length, stability.

    The reference (longest stable length seen) is persisted per resolution so the
    percentage survives restarts. It can only grow, or be reset by the user.
    """

    STABLE_FRAMES = 3

    def __init__(self, calibration: HudCalibration | None = None, store: Path | None = None):
        self.cal = calibration or HudCalibration()
        self.store = store
        self.refs: dict[str, dict[str, int]] = {}  # resolution -> bar -> length
        self.anchors: dict[str, dict[str, int]] = {}  # resolution -> bar -> left x
        self.history: dict[str, deque[int]] = {b: deque(maxlen=8) for b in BARS}
        self.last: dict[str, BarState] = {}
        self.last_ts = 0.0
        self._load()

    # -- persistence ------------------------------------------------------------
    def _load(self) -> None:
        if self.store is None or not self.store.exists():
            return
        try:
            data = json.loads(self.store.read_text(encoding="utf-8"))
            self.refs = {k: {b: int(x) for b, x in v.items()} for k, v in data.get("refs", {}).items()}
            self.anchors = {k: {b: int(x) for b, x in v.items()} for k, v in data.get("anchors", {}).items()}
        except (OSError, ValueError, AttributeError) as exc:
            log.error("Références des jauges illisibles (%s) : %s", self.store, exc)

    def _save(self) -> None:
        if self.store is None:
            return
        try:
            self.store.parent.mkdir(parents=True, exist_ok=True)
            self.store.write_text(json.dumps({"refs": self.refs, "anchors": self.anchors}, indent=1),
                                  encoding="utf-8")
        except OSError as exc:
            log.error("Impossible d'enregistrer les références des jauges : %s", exc)

    def reset(self) -> None:
        self.refs.clear()
        self.anchors.clear()
        for h in self.history.values():
            h.clear()
        self.last.clear()
        self._save()

    # -- update -----------------------------------------------------------------
    def update(self, frame: np.ndarray) -> dict[str, BarState]:
        h, w = frame.shape[:2]
        res = f"{w}x{h}"
        x0, y0, x1, y1 = self.cal.roi_px(w, h)
        hsv = cv2.cvtColor(frame[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
        refs = self.refs.setdefault(res, {})
        anchors = self.anchors.setdefault(res, {})
        changed = False
        out: dict[str, BarState] = {}
        for name in BARS:
            r = read_bar(frame, name, self.cal, hsv, (x0, y0))
            poisoned = False
            if name == "health" and "poison" in self.cal.colours:
                p = read_bar(frame, "poison", self.cal, hsv, (x0, y0))
                # Only a purple bar on the health bar's own row counts (the sharpness gauge
                # can be purple too, a few rows lower).
                row_y = r.rect[1] if r.found else anchors.get("health_y")
                on_row = p.found and row_y is not None and abs(p.rect[1] - row_y) <= max(3, int(0.012 * h))
                if on_row and (not r.found or p.length_px > r.length_px):
                    r = BarReading("health", True, p.rect, p.length_px, p.shape_score)
                    poisoned = True
            hist = self.history[name]
            if not r.found:
                hist.clear()
                out[name] = BarState(name, False, None, 0.0, 0, refs.get(name, 0), None,
                                     "jauge non trouvée (couleur absente de la zone)")
                continue
            hist.append(r.length_px)
            left = r.rect[0]
            anchor = anchors.get(name)
            if anchor is None:
                anchor_score, note = 0.6, "première observation : position non confirmée"
            elif abs(left - anchor) <= max(2, int(0.006 * w)):
                anchor_score, note = 1.0, ""
            else:
                anchor_score, note = 0.25, "la barre ne commence pas où elle commençait"
            stable = (len(hist) >= self.STABLE_FRAMES
                      and max(list(hist)[-self.STABLE_FRAMES:]) - min(list(hist)[-self.STABLE_FRAMES:])
                      <= max(2, int(0.002 * w)))
            stability = 1.0 if stable else 0.7
            if stable and anchor_score >= 0.6:
                if anchor is None:
                    anchors[name] = left
                    if name == "health":
                        anchors["health_y"] = r.rect[1]
                    changed = True
                if r.length_px > refs.get(name, 0):
                    refs[name] = r.length_px
                    changed = True
            ref = refs.get(name, 0)
            percent = min(100.0, 100.0 * r.length_px / ref) if ref else None
            conf = r.shape_score * anchor_score * stability * (1.0 if self.cal.verified else UNVERIFIED_FACTOR)
            if not self.cal.verified:
                note = (note + " · " if note else "") + "couleurs non confirmées sur votre jeu"
            if percent is None:
                note = (note + " · " if note else "") + "référence en cours d'apprentissage"
            out[name] = BarState(name, True, percent, round(conf, 3), r.length_px, ref, r.rect, note,
                                 poisoned)
        if changed:
            self._save()
        self.last = out
        self.last_ts = time.time()
        return out
