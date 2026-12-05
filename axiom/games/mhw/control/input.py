"""Sends keys and mouse buttons to the game; always able to release everything.

`Controller` is the only way the AI touches the game. It refuses to send anything
when stopped or when the game is not the foreground window, holds keys for a
bounded time, and `release_all()` lets go of every key and button it pressed
(called on stop, emergency stop and errors).
"""

from __future__ import annotations

import logging
import sys
import threading
import time
from typing import Callable, Protocol

from .bindings import Binding, Bindings

log = logging.getLogger("axiom.mhw.input")

MAX_HOLD_S = 5.0


class Stopped(RuntimeError):
    """Raised when the controller was stopped (user, emergency, game not in front)."""


class NotInFront(Stopped):
    """The game is not the foreground window: nothing was sent (not a stop)."""


class Backend(Protocol):
    def down(self, b: Binding) -> None: ...
    def up(self, b: Binding) -> None: ...


class DryRunBackend:
    """Records events instead of sending them (tests, « tester sans envoyer »)."""

    def __init__(self):
        self.events: list[tuple[str, str]] = []

    def down(self, b: Binding) -> None:
        self.events.append(("down", b.label))

    def up(self, b: Binding) -> None:
        self.events.append(("up", b.label))


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
    KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, KEYEVENTF_SCANCODE = 0x1, 0x2, 0x8
    MOUSE_FLAGS = {"LMB": (0x2, 0x4, 0), "RMB": (0x8, 0x10, 0), "MMB": (0x20, 0x40, 0),
                   "MB4": (0x80, 0x100, 1), "MB5": (0x80, 0x100, 2)}
    MOUSEEVENTF_WHEEL = 0x800
    ULONG_PTR = ctypes.c_size_t

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]

    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]

    def _send(inp: "INPUT") -> None:
        if user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT)) != 1:
            raise OSError(f"SendInput refusé (erreur {ctypes.get_last_error()}). Si le jeu est lancé "
                          "en administrateur, lancez AXIOM en administrateur aussi.")

    class WinBackend:
        """Physical keys (scan codes) and mouse buttons through SendInput."""

        def _key(self, b: Binding, up: bool) -> None:
            code = int(b.code)
            flags = KEYEVENTF_SCANCODE | (KEYEVENTF_KEYUP if up else 0)
            if code > 0xFF:  # extended key, stored as 0xE0xx
                flags |= KEYEVENTF_EXTENDEDKEY
            inp = INPUT(type=INPUT_KEYBOARD)
            inp.ki = KEYBDINPUT(0, code & 0xFF, flags, 0, 0)
            _send(inp)

        def _mouse(self, b: Binding, up: bool) -> None:
            inp = INPUT(type=INPUT_MOUSE)
            if b.code in ("WHEEL_UP", "WHEEL_DOWN"):
                if up:
                    return
                data = 120 if b.code == "WHEEL_UP" else -120
                inp.mi = MOUSEINPUT(0, 0, ctypes.c_ulong(data & 0xFFFFFFFF).value, MOUSEEVENTF_WHEEL, 0, 0)
            else:
                down_f, up_f, xdata = MOUSE_FLAGS[b.code]
                inp.mi = MOUSEINPUT(0, 0, xdata, up_f if up else down_f, 0, 0)
            _send(inp)

        def down(self, b: Binding) -> None:
            (self._key if b.kind == "key" else self._mouse)(b, False)

        def up(self, b: Binding) -> None:
            (self._key if b.kind == "key" else self._mouse)(b, True)

    def stop_key_pressed() -> bool:
        """Touche Fin (End): stops the AI even while the game has the focus."""
        return bool(user32.GetAsyncKeyState(0x23) & 0x8000)
else:
    WinBackend = None  # type: ignore[assignment]

    def stop_key_pressed() -> bool:
        return False


class Controller:
    def __init__(self, backend: Backend, bindings: Bindings,
                 foreground_ok: Callable[[], bool] = lambda: True,
                 stop_key: Callable[[], bool] = stop_key_pressed):
        self.backend = backend
        self.bindings = bindings
        self.foreground_ok = foreground_ok
        self.stop_key = stop_key
        self.cancel = threading.Event()
        self.held: dict[str, Binding] = {}
        self.sent = 0
        self._lock = threading.Lock()

    def check(self) -> None:
        if self.stop_key():
            self.cancel.set()
            self.release_all()
            raise Stopped("Touche Fin : arrêt immédiat.")
        if self.cancel.is_set():
            self.release_all()
            raise Stopped("Arrêt demandé.")
        if not self.foreground_ok():
            self.release_all()
            raise NotInFront("Le jeu n'est pas au premier plan : aucune touche envoyée.")

    def hold(self, action: str) -> None:
        self.check()
        b = self.bindings[action]
        with self._lock:
            if action in self.held:
                return
            self.backend.down(b)
            self.held[action] = b
            self.sent += 1

    def release(self, action: str) -> None:
        with self._lock:
            b = self.held.pop(action, None)
            if b is not None:
                self.backend.up(b)

    def press(self, action: str, hold_s: float = 0.08) -> None:
        hold_s = min(max(0.02, hold_s), MAX_HOLD_S)
        self.hold(action)
        try:
            self.wait(hold_s)
        finally:
            self.release(action)

    def wait(self, seconds: float) -> None:
        """Sleeps in small steps, checking the stop conditions."""
        end = time.monotonic() + seconds
        while True:
            left = end - time.monotonic()
            if left <= 0:
                return
            time.sleep(min(0.02, left))
            self.check()

    def release_all(self) -> None:
        with self._lock:
            for action, b in list(self.held.items()):
                try:
                    self.backend.up(b)
                except OSError as exc:
                    log.error("Relâchement de « %s » impossible : %s", action, exc)
            self.held.clear()

    def stop(self) -> None:
        self.cancel.set()
        self.release_all()
