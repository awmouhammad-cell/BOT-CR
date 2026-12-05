"""Sharpness colour (melee weapons), from the small gauge under the stamina bar.

The seven colours, worst to best: red, orange, yellow, green, blue, white, purple.
Position measured on two low-resolution public screenshots only (purple and white
gauges): the reading is therefore always marked uncertain (confidence ≤ 0.4) and
no decision uses it until it is calibrated on your captures.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

LEVELS = ("red", "orange", "yellow", "green", "blue", "white", "purple")
LEVEL_FR = {"red": "rouge", "orange": "orange", "yellow": "jaune", "green": "vert", "blue": "bleu",
            "white": "blanc", "purple": "violet"}
UNCALIBRATED_CAP = 0.4


def classify_hsv(h: float, s: float, v: float) -> str | None:
    if v < 90:
        return None
    if s < 60:
        return "white" if v > 170 else None
    if h < 7 or h > 172:
        return "red"
    if h < 17:
        return "orange"
    if h < 35:
        return "yellow"
    if h < 88:
        return "green"
    if h < 130:
        return "blue"
    return "purple"


@dataclass(frozen=True)
class SharpnessReading:
    level: str | None
    confidence: float
    rect: tuple[int, int, int, int] | None


@dataclass
class SharpnessCalibration:
    roi: tuple[float, float, float, float] = (0.06, 0.10, 0.20, 0.17)
    verified: bool = False


def read_sharpness(frame: np.ndarray, stamina_rect: tuple[int, int, int, int] | None,
                   cal: SharpnessCalibration | None = None) -> SharpnessReading:
    """The gauge is searched just under the stamina bar (measured: 2-3 % of the height lower)."""
    cal = cal or SharpnessCalibration()
    h, w = frame.shape[:2]
    if stamina_rect is None:
        return SharpnessReading(None, 0.0, None)
    bottom = stamina_rect[1] + stamina_rect[3]
    x0, y0, x1, y1 = int(cal.roi[0] * w), int(cal.roi[1] * h), int(cal.roi[2] * w), int(cal.roi[3] * h)
    hsv = cv2.cvtColor(frame[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
    # Gauge pixels: bright, either coloured or white.
    mask = ((hsv[..., 2] > 110) & ((hsv[..., 1] > 70) | (hsv[..., 2] > 180))).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    best = None
    for i in range(1, n):
        x, y, bw, bh, area = (int(v) for v in stats[i])
        if bw < 0.02 * w or bh > 0.025 * h or bw < 3 * bh or area < 0.4 * bw * bh:
            continue
        top = y + y0
        if not bottom <= top <= bottom + 0.03 * h:
            continue
        if best is None or area > best[4]:
            best = (x, y, bw, bh, area, i)
    if best is None:
        return SharpnessReading(None, 0.0, None)
    x, y, bw, bh, _, i = best
    px = hsv[labels == i]
    votes: dict[str, int] = {}
    for hh, ss, vv in px[:: max(1, len(px) // 400)]:
        c = classify_hsv(float(hh), float(ss), float(vv))
        if c:
            votes[c] = votes.get(c, 0) + 1
    if not votes:
        return SharpnessReading(None, 0.0, (x + x0, y + y0, bw, bh))
    level = max(votes, key=votes.get)
    share = votes[level] / sum(votes.values())
    conf = share if cal.verified else min(share, UNCALIBRATED_CAP)
    return SharpnessReading(level, round(conf, 3), (x + x0, y + y0, bw, bh))
