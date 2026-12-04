"""Saving frames to disk (manual captures and dataset collection).

``cv2.imwrite`` cannot handle non-ASCII paths on Windows, so frames are
encoded in memory and written with Python's file API.
"""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np


def save_png(frame: np.ndarray, folder: Path, prefix: str) -> Path:
    import cv2

    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S") + f"-{int((time.time() % 1) * 1000):03d}"
    path = folder / f"{prefix}-{stamp}.png"
    ok, buf = cv2.imencode(".png", frame)
    if not ok:
        raise RuntimeError("Encodage PNG impossible.")
    path.write_bytes(buf.tobytes())
    return path
