"""Mouse input sent to the game window (Windows ``SendInput``).

Used only by the real-game action mode, which is off by default and must be
enabled by the user. Positions always come from what vision found in the
current frame, converted to screen pixels; nothing is hardcoded.

Safety: pressing Escape, or moving the mouse away from where AXIOM last put
it, raises :class:`UserInterrupt` before the next action.
"""

from __future__ import annotations

import ctypes
import logging
import sys
import time
from dataclasses import dataclass, field

from ..capture.win32 import Rect

log = logging.getLogger("axiom.actions.input")
IS_WINDOWS = sys.platform == "win32"


class ActionError(RuntimeError):
    pass


class UserInterrupt(ActionError):
    pass


def frame_to_screen(frame_w: int, frame_h: int, x: float, y: float,
                    client: Rect | None, window: Rect | None) -> tuple[int, int]:
    """Map a point of the captured frame to screen pixels.

    Depending on the capture method the frame shows either the client area
    (PrintWindow) or the whole window with its title bar (WGC, screen copy):
    the matching rectangle is the one whose size is closest to the frame.
    """
    candidates = [r for r in (client, window) if r is not None and r.width and r.height]
    if not candidates:
        raise ActionError("Position de la fenêtre du jeu inconnue.")
    best = min(candidates, key=lambda r: abs(r.width - frame_w) + abs(r.height - frame_h))
    sx, sy = best.width / frame_w, best.height / frame_h
    if abs(sx - sy) > 0.08:
        raise ActionError(f"Image ({frame_w}×{frame_h}) et fenêtre ({best.width}×{best.height}) "
                          "ne correspondent pas : redimensionnement en cours ?")
    px, py = int(round(best.left + x * sx)), int(round(best.top + y * sy))
    if not (best.left <= px < best.right and best.top <= py < best.bottom):
        raise ActionError("Point calculé hors de la fenêtre du jeu.")
    return px, py


@dataclass
class DryRunInput:
    """Records the actions instead of performing them (test mode)."""
    actions: list[tuple] = field(default_factory=list)

    def focus(self, hwnd: int) -> None:
        self.actions.append(("focus", hwnd))

    def check(self) -> None:
        pass

    def click(self, x: int, y: int) -> None:
        self.actions.append(("click", x, y))

    def scroll(self, x: int, y: int, notches: int, method: str = "drag", distance: int = 300) -> None:
        self.actions.append(("scroll", x, y, notches, method))

    def release(self) -> None:
        pass


if IS_WINDOWS:
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)

    INPUT_MOUSE = 0
    MOUSEEVENTF_MOVE = 0x0001
    MOUSEEVENTF_LEFTDOWN = 0x0002
    MOUSEEVENTF_LEFTUP = 0x0004
    MOUSEEVENTF_WHEEL = 0x0800
    MOUSEEVENTF_ABSOLUTE = 0x8000
    MOUSEEVENTF_VIRTUALDESK = 0x4000
    SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN, SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 76, 77, 78, 79

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                    ("dwExtraInfo", ctypes.POINTER(wintypes.ULONG))]

    class _U(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("pad", ctypes.c_byte * 32)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]

    def _send(flags: int, x: int = 0, y: int = 0, data: int = 0) -> None:
        vx = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
        vy = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
        vw = max(1, user32.GetSystemMetrics(SM_CXVIRTUALSCREEN) - 1)
        vh = max(1, user32.GetSystemMetrics(SM_CYVIRTUALSCREEN) - 1)
        mi = MOUSEINPUT(int((x - vx) * 65535 / vw), int((y - vy) * 65535 / vh),
                        ctypes.c_ulong(data & 0xFFFFFFFF).value,
                        flags | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK | MOUSEEVENTF_MOVE, 0, None)
        inp = INPUT(INPUT_MOUSE, _U(mi=mi))
        if user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT)) != 1:
            raise ActionError(f"SendInput refusé (erreur {ctypes.get_last_error()}). "
                              "Si le jeu est lancé en administrateur, lancez AXIOM en administrateur.")

    def _cursor() -> tuple[int, int]:
        p = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(p))
        return p.x, p.y

    class WinInput:
        """Real mouse input. The user's cursor is moved, then put back."""

        def __init__(self, takeover_px: int = 40):
            self.takeover_px = takeover_px
            self._expected: tuple[int, int] | None = None
            self._saved = _cursor()

        def check(self) -> None:
            self._check_takeover()

        def _check_takeover(self) -> None:
            if user32.GetAsyncKeyState(0x1B) & 0x8000:  # Escape, works while the game is in front
                raise UserInterrupt("Touche Échap : actions arrêtées.")
            if self._expected is None:
                return
            cx, cy = _cursor()
            if abs(cx - self._expected[0]) > self.takeover_px or abs(cy - self._expected[1]) > self.takeover_px:
                raise UserInterrupt("Souris déplacée par l'utilisateur : actions arrêtées.")

        def focus(self, hwnd: int) -> None:
            self._check_takeover()
            if user32.GetForegroundWindow() == hwnd:
                return
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            # Windows only lets a background process change the foreground window after input.
            user32.keybd_event(0x12, 0, 0, 0)          # ALT down
            ok = user32.SetForegroundWindow(hwnd)
            user32.keybd_event(0x12, 0, 0x0002, 0)     # ALT up
            time.sleep(0.25)
            if not ok and user32.GetForegroundWindow() != hwnd:
                raise ActionError("Impossible de mettre la fenêtre du jeu au premier plan.")

        def click(self, x: int, y: int) -> None:
            self._check_takeover()
            _send(0, x, y)
            time.sleep(0.05)
            _send(MOUSEEVENTF_LEFTDOWN, x, y)
            time.sleep(0.06)
            _send(MOUSEEVENTF_LEFTUP, x, y)
            self._expected = (x, y)

        def scroll(self, x: int, y: int, notches: int, method: str = "drag", distance: int = 300) -> None:
            """Scroll the content down. ``drag`` imitates a finger swipe (works in mobile games)."""
            self._check_takeover()
            if method == "wheel":
                _send(0, x, y)
                for _ in range(abs(notches)):
                    _send(MOUSEEVENTF_WHEEL, x, y, -120 if notches > 0 else 120)
                    time.sleep(0.05)
                self._expected = (x, y)
                return
            dy = -distance if notches > 0 else distance
            _send(0, x, y)
            _send(MOUSEEVENTF_LEFTDOWN, x, y)
            steps = 15
            for i in range(1, steps + 1):
                time.sleep(0.02)
                _send(0, x, y + dy * i // steps)
            time.sleep(0.12)  # stop before releasing: no fling
            _send(MOUSEEVENTF_LEFTUP, x, y + dy)
            self._expected = (x, y + dy)

        def release(self) -> None:
            """Put the user's cursor back where it was."""
            try:
                user32.SetCursorPos(*self._saved)
            except Exception:  # noqa: BLE001
                pass
else:
    class WinInput:  # type: ignore[no-redef]
        def __init__(self, *a, **k):
            raise ActionError("Les actions dans le jeu nécessitent Windows.")
