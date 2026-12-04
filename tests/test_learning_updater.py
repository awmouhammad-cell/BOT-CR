import hashlib

import numpy as np
import pytest

from axiom.memory.database import Database
from axiom.updater.downloader import UpdateError, download_update, parse_sums
from axiom.vision.classifier import ScreenClassifier, features, train_from_database
from axiom.vision.dataset import save_png
from axiom.vision.states import GameState


def _img(rng, color):
    a = np.zeros((400, 240, 3), np.uint8)
    a[:] = color
    a[100:150, 50:190] = 255 - np.array(color, np.uint8)
    return np.clip(a.astype(int) + rng.integers(-20, 20, a.shape), 0, 255).astype(np.uint8)


def test_classifier_requires_enough_data():
    with pytest.raises(ValueError):
        ScreenClassifier().fit(np.zeros((2, 4)), ["shop", "shop"])


def test_classifier_learns_and_says_unknown(tmp_path):
    rng = np.random.default_rng(0)
    X = [features(_img(rng, (200, 60, 40))) for _ in range(4)] + \
        [features(_img(rng, (40, 180, 60))) for _ in range(4)]
    clf = ScreenClassifier()
    clf.fit(np.array(X), ["shop"] * 4 + ["battle"] * 4)
    assert clf.loo_accuracy == 1.0
    p = clf.predict(_img(rng, (200, 60, 40)))
    assert p.label == "shop" and p.state == GameState.SHOP
    clf.save(tmp_path)
    again = ScreenClassifier.load(tmp_path)
    assert again.predict(_img(rng, (40, 180, 60))).label == "battle"
    (tmp_path / "screen_classifier.npz").write_bytes(b"corrupt")
    assert ScreenClassifier.load(tmp_path) is None


def test_untrained_classifier_reports_unknown():
    p = ScreenClassifier().predict(np.zeros((40, 24, 3), np.uint8))
    assert p.label == "inconnu" and p.state == GameState.UNKNOWN


def test_train_from_database(tmp_path):
    rng = np.random.default_rng(1)
    db = Database(":memory:")
    db.migrate()
    for lab, col in (("main_menu", (90, 40, 160)), ("battle", (30, 160, 60))):
        for _ in range(3):
            path = save_png(_img(rng, col), tmp_path / "ds", lab)
            cid = db.add_dataset_capture("clash_royale", str(path), 240, 400, "test")
            db.set_capture_label(cid, lab)
    clf, msg = train_from_database(db, tmp_path / "models")
    assert clf.ready and "6 captures" in msg
    assert (tmp_path / "models" / "screen_classifier.npz").exists()


def test_parse_sums():
    h = "a" * 64
    assert parse_sums(f"﻿{h}  AXIOM-Setup.exe\n{'b' * 64} *x.zip\n") == {"AXIOM-Setup.exe": h,
                                                                             "x.zip": "b" * 64}


class _Resp:
    def __init__(self, data):
        self.data, self.pos, self.headers = data, 0, {"Content-Length": str(len(data))}

    def read(self, n=-1):
        if n < 0:
            n = len(self.data)
        out = self.data[self.pos:self.pos + n]
        self.pos += n
        return out

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_download_verifies_checksum(tmp_path, monkeypatch):
    payload = b"installer-bytes" * 1000
    good = hashlib.sha256(payload).hexdigest()
    import axiom.updater.downloader as dl

    def fake(sums):
        def _open(url, timeout):
            assert url.startswith("https://github.com/")
            return _Resp(sums.encode() if url.endswith("SUMS.txt") else payload)
        return _open

    monkeypatch.setattr(dl, "_open", fake(f"{good}  AXIOM-Setup.exe\n"))
    p = download_update("https://github.com/x/AXIOM-Setup.exe", "https://github.com/x/SHA256SUMS.txt",
                        tmp_path)
    assert p.read_bytes() == payload
    monkeypatch.setattr(dl, "_open", fake(f"{'0' * 64}  AXIOM-Setup.exe\n"))
    with pytest.raises(UpdateError):
        download_update("https://github.com/x/AXIOM-Setup.exe", "https://github.com/x/SHA256SUMS.txt",
                        tmp_path / "b")
    assert not list((tmp_path / "b").glob("*.exe"))


def test_download_refuses_foreign_urls(tmp_path):
    with pytest.raises(UpdateError):
        download_update("http://evil.example/AXIOM-Setup.exe", "https://github.com/x/SHA256SUMS.txt",
                        tmp_path)
