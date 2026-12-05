"""Image targets (small UI elements) and finding them in a frame.

Multi-scale template matching, so targets follow the game window when it is
resized.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np

log = logging.getLogger("axiom.actions.targets")

MIN_SCORE = 0.82


@dataclass
class Target:
    key: str
    image: np.ndarray       # BGR patch
    frame_w: int            # width of the frame it was taken from
    frame_h: int
    created: float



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


FACTORS = (1.0, 0.95, 1.05, 0.9, 1.1, 0.85, 1.15, 0.8, 1.2)


def find(frame: np.ndarray, target: Target, min_score: float = MIN_SCORE,
         region: tuple[int, int, int, int] | None = None, downscale: float = 1.0) -> Match | None:
    """Best match of ``target`` in ``frame`` (BGR), or None below ``min_score``.

    ``region`` (x0, y0, x1, y1) restricts the search; the match is returned in
    frame coordinates. ``downscale`` < 1 searches a reduced image (much faster,
    for large templates).
    """
    import cv2
    ox = oy = 0
    if region is not None:
        x0, y0, x1, y1 = (int(v) for v in region)
        x0, y0 = max(0, x0), max(0, y0)
        x1, y1 = min(frame.shape[1], x1), min(frame.shape[0], y1)
        if x1 - x0 < 8 or y1 - y0 < 8:
            return None
        ox, oy = x0, y0
        img = frame[y0:y1, x0:x1, :3]
        scale_ref = frame.shape[1]
    else:
        img = frame[:, :, :3]
        scale_ref = img.shape[1]
    k = 1.0
    if downscale < 1.0:
        k = downscale
        img = cv2.resize(img, (max(1, int(img.shape[1] * k)), max(1, int(img.shape[0] * k))),
                         interpolation=cv2.INTER_AREA)
    fh, fw = img.shape[:2]
    base = scale_ref * k / max(1, target.frame_w)
    best: Match | None = None
    for f in FACTORS:
        s = base * f
        tw, th = int(round(target.image.shape[1] * s)), int(round(target.image.shape[0] * s))
        if tw < 8 or th < 8 or tw > fw or th > fh:
            continue
        tpl = cv2.resize(target.image, (tw, th), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
        res = cv2.matchTemplate(img, tpl, cv2.TM_CCOEFF_NORMED)
        _, score, _, loc = cv2.minMaxLoc(res)
        if best is None or score > best.score:
            best = Match(float(score), int(loc[0] / k) + ox, int(loc[1] / k) + oy, int(tw / k), int(th / k))
    if best is None or best.score < min_score:
        return None
    return best
