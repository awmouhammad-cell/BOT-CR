"""Combat state from the coloured ring around the minimap.

Documented (Samurai Gamers, your examples): white = the hunter has been spotted,
yellow = a monster is fighting, red = the hunter is targeted. Measured on public
screenshots: minimap centre ≈ (13.3 % W, 82 % H), radius ≈ 7.4 % W; red ring 23-40 %
of the ring pixels, 0 % without a ring; white glow ≈ 99 %. Yellow was not seen
on any screenshot: its colour range is assumed.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

ALERT_FR = {"none": "aucun (calme)", "white": "repéré", "yellow": "combat en cours",
            "red": "ciblé par le monstre"}


@dataclass
class MinimapCalibration:
    center: tuple[float, float] = (0.133, 0.82)   # fractions of width, height
    radius: float = 0.074                          # fraction of width
    bands: tuple[tuple[float, float], ...] = ((0.90, 0.97), (0.97, 1.04), (1.04, 1.12), (1.12, 1.22))
    threshold: dict = None  # type: ignore[assignment]
    verified: bool = False

    def __post_init__(self):
        if self.threshold is None:
            self.threshold = {"red": 0.15, "yellow": 0.15, "white": 0.35}


@dataclass(frozen=True)
class AlertReading:
    level: str            # none / white / yellow / red
    confidence: float
    fractions: dict       # colour -> best band fraction
    center_px: tuple[int, int]
    radius_px: int

    @property
    def label(self) -> str:
        return ALERT_FR[self.level]


class MinimapReader:
    def __init__(self, cal: MinimapCalibration | None = None):
        self.cal = cal or MinimapCalibration()
        self._masks: dict[tuple[int, int], tuple] = {}

    def _geometry(self, w: int, h: int):
        key = (w, h)
        if key not in self._masks:
            cx, cy = int(self.cal.center[0] * w), int(self.cal.center[1] * h)
            r = self.cal.radius * w
            r_out = int(r * self.cal.bands[-1][1]) + 2
            x0, y0 = max(0, cx - r_out), max(0, cy - r_out)
            x1, y1 = min(w, cx + r_out), min(h, cy + r_out)
            yy, xx = np.mgrid[y0:y1, x0:x1]
            d = np.hypot(xx - cx, yy - cy)
            masks = [(d >= lo * r) & (d < hi * r) for lo, hi in self.cal.bands]
            self._masks[key] = ((x0, y0, x1, y1), masks, (cx, cy), int(r))
        return self._masks[key]

    def read(self, frame: np.ndarray) -> AlertReading:
        h, w = frame.shape[:2]
        (x0, y0, x1, y1), masks, center, r = self._geometry(w, h)
        hsv = cv2.cvtColor(frame[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
        hue, sat, val = hsv[..., 0], hsv[..., 1], hsv[..., 2]
        colours = {
            "red": ((hue < 10) | (hue > 165)) & (sat > 90) & (val > 80),
            "yellow": (hue >= 18) & (hue <= 35) & (sat > 90) & (val > 130),
            "white": (sat < 40) & (val > 190),
        }
        # The map itself can be white near its edge: white only counts outside the circle.
        bands = self.cal.bands
        fr = {c: max(float(m[b].mean()) for b, (lo, _hi) in zip(masks, bands)
                     if b.any() and (c != "white" or lo >= 1.0)) for c, m in colours.items()}
        th = self.cal.threshold
        scores = {c: fr[c] / th[c] for c in fr}
        best = max(scores, key=scores.get)
        if scores[best] < 1.0:
            conf = 1.0 - scores[best]  # far below every threshold = surely no ring
            level = "none"
        else:
            level = best
            conf = min(1.0, scores[best] / 2)
        conf *= 1.0 if self.cal.verified else 0.8
        return AlertReading(level, round(conf, 3), {k: round(v, 3) for k, v in fr.items()}, center, r)
