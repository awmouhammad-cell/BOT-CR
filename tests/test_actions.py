import numpy as np
import pytest

from axiom.actions.input import ActionError, DryRunInput, frame_to_screen
from axiom.actions.routines import RoutineRunner
from axiom.actions.targets import TargetStore, find
from axiom.capture.win32 import Rect


def _screen(seed, free=True):
    rng = np.random.default_rng(seed)
    f = rng.integers(0, 255, (1000, 560, 3), dtype=np.uint8)
    f[900:990, 10:100] = (40, 200, 230)            # "shop tab"
    f[920:950, 30:80] = (10, 10, 10)
    if free:
        f[300:400, 30:180] = (60, 220, 60)         # "free offer"
        f[330:370, 60:150] = (250, 250, 250)
    return f


class Win:
    hwnd = 1
    client_rect = Rect(100, 140, 660, 1140)
    rect = Rect(92, 100, 668, 1148)


@pytest.fixture
def store(tmp_path):
    s = TargetStore(tmp_path)
    ref = _screen(0)
    s.save("shop_tab", ref, (10, 900, 90, 90))
    s.save("free_offer", ref, (30, 300, 150, 100))
    return s


def test_frame_to_screen_picks_matching_rect():
    # frame = client area
    assert frame_to_screen(560, 1000, 10, 20, Win.client_rect, Win.rect) == (110, 160)
    # frame = whole window (WGC)
    assert frame_to_screen(576, 1048, 0, 0, Win.client_rect, Win.rect) == (92, 100)
    with pytest.raises(ActionError):
        frame_to_screen(560, 1000, 10, 20, None, None)
    with pytest.raises(ActionError):
        frame_to_screen(1000, 1000, 10, 20, Win.client_rect, None)


def test_find_survives_resize_and_rejects_absent(store):
    import cv2
    small = cv2.resize(_screen(1), (504, 900))
    m = find(small, store.load("free_offer"))
    assert m is not None and m.score > 0.82
    assert find(_screen(2, free=False), store.load("free_offer")) is None


def test_routine_clicks_taught_targets_only(store):
    inp = DryRunInput()
    rep = RoutineRunner(store, lambda: (_screen(3), Win()), inp).run()
    assert rep.outcome == "terminé"
    assert [c[0] for c in rep.clicks] == ["shop_tab", "free_offer"]
    clicks = [a for a in inp.actions if a[0] == "click"]
    for _, x, y in clicks:
        assert 100 <= x < 660 and 140 <= y < 1140


def test_routine_scrolls_then_gives_up_when_nothing_free(store):
    import axiom.actions.routines as r
    steps = [r.Step("shop_tab", "click", timeout_s=0.2),
             r.Step("free_offer", "scroll_click", max_scrolls=2, timeout_s=0.1,
                    end_if_missing="rien de gratuit")]
    inp = DryRunInput()
    rep = RoutineRunner(store, lambda: (_screen(4, free=False), Win()), inp).run(steps)
    assert rep.outcome == "rien à faire"
    assert sum(a[0] == "scroll" for a in inp.actions) == 2
    assert [c[0] for c in rep.clicks] == ["shop_tab"]


def test_routine_refuses_without_taught_targets(tmp_path):
    rep = RoutineRunner(TargetStore(tmp_path), lambda: (_screen(5), Win()), DryRunInput()).run()
    assert rep.outcome == "échec" and "non apprises" in rep.error
    assert rep.clicks == []


def test_routine_stops_on_cancel(store):
    runner = RoutineRunner(store, lambda: (None, Win()), DryRunInput())
    runner.cancel.set()
    rep = runner.run()
    assert rep.outcome in ("échec", "arrêté") and rep.clicks == []


@pytest.mark.skipif(__import__("sys").platform != "win32", reason="Windows uniquement")
def test_windows_input_backend_loads_without_clicking():
    from axiom.actions.input import WinInput
    w = WinInput()
    w.check()      # Escape not pressed, no expected cursor yet
    w.release()    # puts the cursor back where it was
