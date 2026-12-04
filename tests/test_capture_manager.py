"""Capture manager scenarios with fake backends (no real Windows needed)."""

import time

import numpy as np
import pytest

from axiom.capture import manager as M
from axiom.capture.backends import CaptureBackend
from axiom.capture.detector import GameDetector
from axiom.capture.win32 import Rect
from axiom.capture.windows import ProcessInfo, StaticWindowProvider, WindowInfo
from axiom.core.config import CaptureConfig
from axiom.core.errors import CaptureError
from axiom.games.clash_royale.profile import CLASH_ROYALE


class Feed:
    """Shared control for the fake backends."""
    mode = "moving"   # moving | static | black | fail
    n = 0


class FakeBackend(CaptureBackend):
    name = "fake"
    label = "Fake"

    def open(self, window):
        if Feed.mode == "fail_open":
            raise CaptureError("refus")

    def grab(self):
        if Feed.mode == "fail":
            raise CaptureError("perdu")
        Feed.n += 1
        f = np.zeros((96, 54, 3), np.uint8)
        if Feed.mode == "black":
            return f
        f[:] = 60
        if Feed.mode == "moving":
            f[(Feed.n * 3) % 90:(Feed.n * 3) % 90 + 6] = 250
        return f


class BlackBackend(FakeBackend):
    name = "blk"

    def grab(self):
        return np.zeros((96, 54, 3), np.uint8)


class BrokenBackend(FakeBackend):
    name = "broken"

    def open(self, window):
        raise CaptureError("indisponible")


def gpg_window(hwnd=7, minimized=False):
    return WindowInfo(hwnd, "Clash Royale", "C", 1, "crosvm.exe", r"c:\google\play games\x.exe",
                      Rect(0, 0, 54, 126), Rect(0, 30, 54, 126), minimized=minimized)


@pytest.fixture
def setup(monkeypatch):
    Feed.mode = "moving"
    monkeypatch.setitem(M.BACKENDS, "fake", FakeBackend)
    monkeypatch.setitem(M.BACKENDS, "blk", BlackBackend)
    monkeypatch.setitem(M.BACKENDS, "broken", BrokenBackend)
    monkeypatch.setattr(M, "AUTO_ORDER", ("broken", "blk", "fake"))
    monkeypatch.setattr(M.CaptureManager, "FIRST_FRAME_TIMEOUT", 0.3)
    provider = StaticWindowProvider([gpg_window()], [ProcessInfo(1, "crosvm.exe", "")])
    provider.foreground = 999  # another window is in front (Alt+Tab)
    cfg = CaptureConfig(target_fps=60, reconnect_interval_s=0.5, freeze_threshold_s=2.0)
    mgr = M.CaptureManager(lambda: cfg, provider, GameDetector(provider, CLASH_ROYALE))
    events = []
    mgr.bus.subscribe("*", lambda e: events.append(e.topic))
    yield mgr, provider, cfg, events
    mgr.stop()


def wait_for(pred, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.02)
    return False


def test_fallback_and_background_frames(setup):
    mgr, provider, cfg, events = setup
    mgr.start()
    assert wait_for(lambda: mgr.status().state == M.CaptureState.CAPTURING)
    s = mgr.status()
    assert s.backend == "fake"  # broken skipped, black one rejected
    assert s.attempts["broken"].startswith("échec") and s.attempts["blk"] == "image noire"
    assert wait_for(lambda: mgr.status().background_frames > 10)
    assert mgr.status().game_foreground is False
    seq, frame, _ = mgr.latest()
    assert frame is not None and frame.shape == (96, 54, 3)


def test_window_closed_then_reconnect(setup):
    mgr, provider, cfg, events = setup
    mgr.start()
    assert wait_for(lambda: mgr.status().state == M.CaptureState.CAPTURING)
    provider.remove(7)
    assert wait_for(lambda: mgr.status().state == M.CaptureState.WINDOW_CLOSED)
    assert mgr.latest()[1] is None  # stale image dropped
    provider.windows.append(gpg_window(hwnd=8))
    assert wait_for(lambda: mgr.status().state == M.CaptureState.CAPTURING)
    assert mgr.status().window.hwnd == 8
    assert "capture.window_closed" in events


def test_minimized_and_restored(setup):
    mgr, provider, cfg, events = setup
    mgr.start()
    assert wait_for(lambda: mgr.status().state == M.CaptureState.CAPTURING)
    provider.update(7, minimized=True)
    assert wait_for(lambda: mgr.status().state == M.CaptureState.MINIMIZED)
    provider.update(7, minimized=False)
    assert wait_for(lambda: mgr.status().state == M.CaptureState.CAPTURING)


def test_resize_detected(setup):
    mgr, provider, cfg, events = setup
    mgr.start()
    assert wait_for(lambda: mgr.status().state == M.CaptureState.CAPTURING)
    provider.update(7, client_rect=Rect(0, 30, 108, 222))
    assert wait_for(lambda: "capture.resized" in events)


def test_freeze_detection(setup):
    mgr, provider, cfg, events = setup
    mgr.start()
    assert wait_for(lambda: mgr.status().state == M.CaptureState.CAPTURING)
    Feed.mode = "static"
    assert wait_for(lambda: mgr.status().frozen, timeout=6)
    Feed.mode = "moving"
    assert wait_for(lambda: not mgr.status().frozen)
    assert "capture.frozen" in events and "capture.unfrozen" in events


def test_repeated_errors_recover(setup):
    mgr, provider, cfg, events = setup
    mgr.start()
    assert wait_for(lambda: mgr.status().state == M.CaptureState.CAPTURING)
    Feed.mode = "fail"
    assert wait_for(lambda: mgr.status().state == M.CaptureState.ERROR)
    Feed.mode = "moving"
    # "fake" was marked failed for this window; only black/broken remain -> black candidate used
    assert wait_for(lambda: mgr.status().state == M.CaptureState.CAPTURING)


def test_pause_resume_stop(setup):
    mgr, provider, cfg, events = setup
    mgr.start()
    assert wait_for(lambda: mgr.status().state == M.CaptureState.CAPTURING)
    mgr.pause()
    assert wait_for(lambda: mgr.status().state == M.CaptureState.PAUSED)
    n = mgr.status().frames_total
    time.sleep(0.3)
    assert mgr.status().frames_total == n
    mgr.resume()
    assert wait_for(lambda: mgr.status().frames_total > n)
    mgr.stop()
    assert not mgr.running and mgr.status().state == M.CaptureState.STOPPED


def test_searching_when_no_game(setup):
    mgr, provider, cfg, events = setup
    provider.windows = []
    mgr.start()
    assert wait_for(lambda: mgr.status().state == M.CaptureState.SEARCHING)
    time.sleep(0.3)
    assert mgr.status().frames_total == 0


def test_synthetic_source():
    cfg = CaptureConfig(method="test", target_fps=60)
    provider = StaticWindowProvider()
    mgr = M.CaptureManager(lambda: cfg, provider, GameDetector(provider, CLASH_ROYALE))
    mgr.start()
    try:
        assert wait_for(lambda: mgr.status().frames_total > 5)
        assert mgr.status().test_source
    finally:
        mgr.stop()
