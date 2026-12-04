"""Build the built-in Clash Royale screen model from labelled screenshots.

Usage:
    python scripts/build_cr_screens.py labels.json [video.mp4 start:end:label ...]

``labels.json`` maps image paths to labels (see axiom.vision.classifier.LABELS).
Only image *features* are stored (24x40 grayscale thumbnail + colour histogram),
never the screenshots. Accuracy is measured leaving out one source image (with
all its augmented variants) at a time, so it is not inflated by augmentation.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from axiom.vision.classifier import LABELS, ScreenClassifier, features  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "axiom" / "games" / "clash_royale" / "vision"


def variants(img: np.ndarray, rng: np.random.Generator, n: int = 6):
    yield img
    h, w = img.shape[:2]
    for _ in range(n):
        dx0, dx1 = rng.integers(0, int(w * 0.05) + 1, 2)
        dy0, dy1 = rng.integers(0, int(h * 0.04) + 1, 2)
        v = img[dy0:h - dy1, dx0:w - dx1].astype(np.float32)
        v = np.clip(v * rng.uniform(0.88, 1.12) + rng.uniform(-12, 12), 0, 255).astype(np.uint8)
        s = rng.uniform(0.8, 1.2)
        yield cv2.resize(v, (int(v.shape[1] * s), int(v.shape[0] * s)), interpolation=cv2.INTER_AREA)


def main(argv: list[str]) -> None:
    rng = np.random.default_rng(0)
    sources: list[tuple[np.ndarray, str]] = []
    for path, label in json.loads(Path(argv[0]).read_text(encoding="utf-8")).items():
        assert label in LABELS, label
        img = cv2.imread(path)
        if img is None:
            raise SystemExit(f"Image illisible : {path}")
        sources.append((img, label))
    if len(argv) > 2:
        cap = cv2.VideoCapture(argv[1])
        for spec in argv[2:]:
            a, b, label = spec.split(":")
            for t in np.arange(float(a), float(b), 1.0):
                cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
                ok, f = cap.read()
                if ok:
                    sources.append((f, label))
    X, y, g = [], [], []
    for gi, (img, label) in enumerate(sources):
        for v in variants(img, rng):
            X.append(features(v))
            y.append(label)
            g.append(gi)
    X, g = np.array(X), np.array(g)
    clf = ScreenClassifier()
    clf.fit(X, y)
    hits = 0
    for gi, (_, label) in enumerate(sources):
        keep = g != gi
        sub = ScreenClassifier()
        sub.X, sub.y = X[keep], [l for l, k in zip(y, keep) if k]
        hits += sub.predict_features(X[g == gi][0]).label == label
    clf.loo_accuracy = hits / len(sources)
    counts = {l: sum(1 for _, s in sources if s == l) for l in sorted({s for _, s in sources})}
    print(f"{len(sources)} images sources, {len(y)} exemples, précision (une image source retirée "
          f"à la fois) : {clf.loo_accuracy:.0%}", counts)
    path = clf.save(OUT)
    path.replace(OUT / "screens_builtin.npz")
    print("Écrit :", OUT / "screens_builtin.npz")


if __name__ == "__main__":
    main(sys.argv[1:])
