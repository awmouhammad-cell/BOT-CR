"""Screen classifier learned from captures labelled by the user.

This is real, local learning: a k-nearest-neighbours model on simple image
features (a small grayscale thumbnail plus a colour histogram). It knows
*only* the screens the user labelled, it is measured by leave-one-out
accuracy on those same captures, and it answers "inconnu" when unsure.
No pre-trained model is shipped.
"""

from __future__ import annotations

import json
import logging
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .states import GameState

log = logging.getLogger("axiom.vision.classifier")

# Labels the user can assign, mapped to the state machine.
LABELS = {
    "main_menu": GameState.MAIN_MENU, "shop": GameState.SHOP, "chests": GameState.REWARDS,
    "missions": GameState.MISSIONS, "events": GameState.EVENTS, "pass": GameState.PASS,
    "deck": GameState.DECK, "loading": GameState.LOADING, "matchmaking": GameState.MATCHMAKING,
    "battle": GameState.BATTLE, "victory": GameState.VICTORY, "defeat": GameState.DEFEAT,
    "other": GameState.UNKNOWN,
}
LABELS_FR = {
    "main_menu": "Menu principal", "shop": "Boutique", "chests": "Coffres / récompenses",
    "missions": "Missions", "events": "Événements", "pass": "Pass", "deck": "Deck / cartes",
    "loading": "Chargement", "matchmaking": "Recherche de partie", "battle": "Combat",
    "victory": "Victoire", "defeat": "Défaite", "other": "Autre",
}
MIN_PER_LABEL = 3
MIN_LABELS = 2
THUMB = (24, 40)  # (w, h): portrait-friendly


def features(frame_bgr: np.ndarray) -> np.ndarray:
    import cv2

    img = frame_bgr[:, :, :3] if frame_bgr.ndim == 3 else cv2.cvtColor(frame_bgr, cv2.COLOR_GRAY2BGR)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    thumb = cv2.resize(gray, THUMB, interpolation=cv2.INTER_AREA).astype(np.float32).ravel() / 255.0
    thumb = (thumb - thumb.mean()) / (thumb.std() + 1e-6)
    hsv = cv2.cvtColor(cv2.resize(img, (64, 64), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1, 2], None, [8, 4, 4], [0, 180, 0, 256, 0, 256]).ravel()
    hist = hist / (hist.sum() + 1e-6)
    return np.concatenate([thumb * 0.15, hist * 4.0]).astype(np.float32)


def load_image(path: str | Path) -> np.ndarray | None:
    import cv2

    try:
        data = np.frombuffer(Path(path).read_bytes(), np.uint8)
    except OSError:
        return None
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


@dataclass
class Prediction:
    label: str            # "inconnu" if unsure
    confidence: float
    state: GameState
    votes: dict[str, int]

    @property
    def label_fr(self) -> str:
        return LABELS_FR.get(self.label, "Inconnu")


class ScreenClassifier:
    def __init__(self, k: int = 3, min_confidence: float = 0.6):
        self.k = k
        self.min_confidence = min_confidence
        self.X: np.ndarray | None = None
        self.y: list[str] = []
        self.trained_at: float | None = None
        self.loo_accuracy: float | None = None

    @property
    def ready(self) -> bool:
        return self.X is not None and len(self.y) > 0

    @staticmethod
    def check_data(labels: list[str]) -> str | None:
        counts = Counter(labels)
        usable = [l for l, n in counts.items() if n >= MIN_PER_LABEL]
        if len(usable) < MIN_LABELS:
            return (f"Données insuffisantes : il faut au moins {MIN_PER_LABEL} captures étiquetées "
                    f"pour au moins {MIN_LABELS} écrans différents (actuellement : "
                    + (", ".join(f"{LABELS_FR.get(l, l)} {n}" for l, n in counts.items()) or "aucune")
                    + ").")
        return None

    def fit(self, X: np.ndarray, y: list[str]) -> None:
        problem = self.check_data(y)
        if problem:
            raise ValueError(problem)
        self.X = np.asarray(X, np.float32)
        self.y = list(y)
        self.trained_at = time.time()
        self.loo_accuracy = self._leave_one_out()

    def _vote(self, d: np.ndarray, exclude: int | None = None) -> tuple[str, float, dict[str, int]]:
        if exclude is not None:
            d = d.copy()
            d[exclude] = np.inf
        k = min(self.k, int(np.isfinite(d).sum()))
        idx = np.argsort(d)[:k]
        votes = Counter(self.y[i] for i in idx)
        label, n = votes.most_common(1)[0]
        return label, n / k, dict(votes)

    def _distances(self, f: np.ndarray) -> np.ndarray:
        return np.linalg.norm(self.X - f[None, :], axis=1)

    def _leave_one_out(self) -> float:
        hits = 0
        for i in range(len(self.y)):
            label, _, _ = self._vote(self._distances(self.X[i]), exclude=i)
            hits += label == self.y[i]
        return hits / len(self.y)

    def predict_features(self, f: np.ndarray) -> Prediction:
        if not self.ready:
            return Prediction("inconnu", 0.0, GameState.UNKNOWN, {})
        label, conf, votes = self._vote(self._distances(f))
        if conf < self.min_confidence:
            return Prediction("inconnu", conf, GameState.UNKNOWN, votes)
        return Prediction(label, conf, LABELS.get(label, GameState.UNKNOWN), votes)

    def predict(self, frame: np.ndarray) -> Prediction:
        return self.predict_features(features(frame))

    # -- persistence ----------------------------------------------------------
    source = "modèle"

    def save(self, folder: Path) -> Path:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "screen_classifier.npz"
        meta = {"k": self.k, "min_confidence": self.min_confidence, "labels": self.y,
                "trained_at": self.trained_at, "loo_accuracy": self.loo_accuracy, "format": 1}
        with open(path, "wb") as fh:
            np.savez_compressed(fh, X=self.X, meta=np.array(json.dumps(meta)))
        return path

    @classmethod
    def load(cls, folder: Path, name: str = "screen_classifier.npz") -> "ScreenClassifier | None":
        path = folder / name
        if not path.exists():
            return None
        try:
            with np.load(path, allow_pickle=False) as data:
                meta = json.loads(str(data["meta"]))
                c = cls(meta["k"], meta["min_confidence"])
                c.X = data["X"].astype(np.float32)
                c.y = list(meta["labels"])
                c.trained_at = meta.get("trained_at")
                c.loo_accuracy = meta.get("loo_accuracy")
            return c
        except Exception as exc:  # noqa: BLE001 - a corrupt model must not crash the app
            log.error("Modèle d'écrans illisible (%s) : %s", path, exc)
            return None


def load_default(models_dir: Path, builtin: Path | None) -> "ScreenClassifier | None":
    """The user's trained model if any, else the built-in model shipped with the game profile."""
    user = ScreenClassifier.load(models_dir)
    if user is not None:
        user.source = "votre modèle (captures intégrées + les vôtres)"
        return user
    if builtin is not None and builtin.exists():
        b = ScreenClassifier.load(builtin.parent, builtin.name)
        if b is not None:
            b.source = "modèle intégré (captures de référence)"
        return b
    return None


def game_models_dir(models_dir: Path, game_id: str) -> Path:
    """Each game has its own trained model (Clash Royale keeps the original location)."""
    return models_dir if game_id == "clash_royale" else models_dir / game_id


def train_from_database(db, models_dir: Path, base: "ScreenClassifier | None" = None,
                        game_id: str = "clash_royale") -> tuple[ScreenClassifier, str]:
    rows = db.query("SELECT id, file_path, label FROM dataset_captures WHERE label IS NOT NULL "
                    "AND label != '' AND kind = 'dataset' AND (game_id = ? OR (game_id IS NULL AND ? = "
                    "'clash_royale'))", (game_id, game_id))
    X, y, missing = [], [], 0
    for r in rows:
        if r["label"] not in LABELS:
            continue
        img = load_image(r["file_path"])
        if img is None:
            missing += 1
            continue
        X.append(features(img))
        y.append(r["label"])
    clf = ScreenClassifier()
    if not y:
        raise ValueError("Aucune capture étiquetée : enregistrez des captures avec une étiquette.")
    allX, ally = list(X), list(y)
    if base is not None and base.ready:
        allX += list(base.X)
        ally += list(base.y)
    clf.fit(np.array(allX), ally)
    # Accuracy on the user's own captures, each predicted without itself.
    hits = 0
    for i in range(len(y)):
        label, _, _ = clf._vote(clf._distances(clf.X[i]), exclude=i)
        hits += label == y[i]
    clf.loo_accuracy = hits / len(y)
    clf.save(models_dir)
    msg = (f"Modèle entraîné sur vos {len(y)} captures ({len(set(y))} écrans)"
           + (f" + {len(base.y)} exemples intégrés" if base is not None and base.ready else "")
           + f". Précision mesurée sur vos captures (chacune retirée à son tour) : {clf.loo_accuracy:.0%}.")
    if missing:
        msg += f" {missing} fichier(s) introuvable(s) ignoré(s)."
    return clf, msg
