"""Input helpers shared by every real-game routine."""
import numpy as np
import pytest

from axiom.actions.input import ActionError, frame_to_screen
from axiom.capture.win32 import Rect

W, H = 541, 1020


def _bg(seed=0):
    rng = np.random.default_rng(seed)
    f = np.full((H, W, 3), (120, 110, 100), np.uint8)
    return np.clip(f.astype(int) + rng.integers(-15, 15, f.shape), 0, 255).astype(np.uint8)


class Win:
    hwnd = 1
    client_rect = Rect(0, 0, W, H)
    rect = Rect(-8, -30, W + 8, H + 8)


def test_frame_to_screen_picks_matching_rect():
    assert frame_to_screen(560, 1000, 10, 20, Rect(100, 140, 660, 1140), Rect(92, 100, 668, 1148)) == (110, 160)
    assert frame_to_screen(576, 1048, 0, 0, Rect(100, 140, 660, 1140), Rect(92, 100, 668, 1148)) == (92, 100)
    with pytest.raises(ActionError):
        frame_to_screen(560, 1000, 10, 20, None, None)


@pytest.mark.skipif(__import__("sys").platform != "win32", reason="Windows uniquement")
def test_windows_input_backend_loads_without_clicking():
    from axiom.actions.input import WinInput
    w = WinInput()
    w.check()
    w.release()
