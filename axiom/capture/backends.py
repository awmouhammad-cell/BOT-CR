"""Capture backends.

=================  ==========================  =================  ===========
Backend            Technique                   Hidden behind      Minimised
                                               other windows
=================  ==========================  =================  ===========
``wgc``            Windows Graphics Capture    designed for it    no
``printwindow``    PrintWindow + full content  often (GPU apps    no
                                               may give black)
``screen``         copy of the screen area     no                 no
``test``           synthetic pattern (dev)     n/a                n/a
=================  ==========================  =================  ===========

These are the documented Windows behaviours; what actually works with
Google Play Jeux must be measured on the target PC (``main.py --capture-test``).

All backends return BGR ``uint8`` arrays that the caller owns.
"""

from __future__ import annotations

import logging
import threading
import time
from abc import ABC, abstractmethod

import numpy as np

from ..core.errors import CaptureError
from .win32 import IS_WINDOWS
from .windows import WindowInfo

log = logging.getLogger("axiom.capture.backends")


def is_black(frame: np.ndarray) -> bool:
    """True when the frame is (almost) uniformly black - a typical failed capture."""
    if frame is None or frame.size == 0:
        return True
    sample = frame[::8, ::8]
    return float(sample.max()) < 8.0


class CaptureBackend(ABC):
    name: str = "base"
    label: str = "Base"
    background_capable: str = "inconnu"

    def __init__(self) -> None:
        self.window: WindowInfo | None = None
        self.crop_to_client = True

    @classmethod
    def available(cls) -> tuple[bool, str]:
        """(available, reason) on this machine."""
        return True, ""

    @abstractmethod
    def open(self, window: WindowInfo | None) -> None: ...

    @abstractmethod
    def grab(self) -> np.ndarray | None:
        """Return a new frame, or None if no new frame is available yet."""

    def close(self) -> None:
        pass

    def on_resize(self) -> None:
        pass


# ---------------------------------------------------------------------------
class SyntheticBackend(CaptureBackend):
    """Moving test pattern used to exercise the pipeline without a game.

    It is never chosen automatically and the UI labels it "SOURCE DE TEST".
    """

    name = "test"
    label = "Source de test (synthétique)"
    background_capable = "n/a"

    def __init__(self, width: int = 540, height: int = 960) -> None:
        super().__init__()
        self.size = (width, height)
        self._t0 = time.monotonic()
        self.frozen = False  # tests can freeze the pattern

    def open(self, window: WindowInfo | None) -> None:
        self._t0 = time.monotonic()

    def grab(self) -> np.ndarray | None:
        w, h = self.size
        t = 0.0 if self.frozen else time.monotonic() - self._t0
        y = np.linspace(0, 1, h, dtype=np.float32)[:, None]
        x = np.linspace(0, 1, w, dtype=np.float32)[None, :]
        frame = np.empty((h, w, 3), dtype=np.uint8)
        frame[..., 0] = (40 + 60 * y + 0 * x).astype(np.uint8)              # B
        frame[..., 1] = (12 + 20 * x + 0 * y).astype(np.uint8)              # G
        frame[..., 2] = (18 + 40 * x * y).astype(np.uint8)                  # R
        # moving bar so motion/freeze detection can be verified
        pos = int((t * 120) % max(1, h - 40))
        frame[pos:pos + 40, :, :] = (246, 92, 139)
        cx = int(w / 2 + (w / 3) * np.sin(t * 1.7))
        frame[h // 2 - 30:h // 2 + 30, max(0, cx - 30):cx + 30] = (250, 139, 167)
        return frame


# ---------------------------------------------------------------------------
class _GdiSurface:
    """Reusable memory DC + bitmap for the GDI-based backends."""

    def __init__(self) -> None:
        self.size = (0, 0)
        self.mem_dc = None
        self.bitmap = None
        self.old = None
        self.ref_dc = None

    def ensure(self, ref_dc, width: int, height: int) -> None:
        from . import win32 as w
        if self.mem_dc and self.size == (width, height):
            return
        self.release()
        self.mem_dc = w.CreateCompatibleDC(ref_dc)
        self.bitmap = w.CreateCompatibleBitmap(ref_dc, width, height)
        if not self.mem_dc or not self.bitmap:
            self.release()
            raise CaptureError("Impossible d'allouer la surface de capture GDI.")
        self.old = w.SelectObject(self.mem_dc, self.bitmap)
        self.size = (width, height)

    def read(self) -> np.ndarray:
        import ctypes
        from . import win32 as w
        width, height = self.size
        bmi = w.BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(w.BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = width
        bmi.bmiHeader.biHeight = -height  # top-down
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0
        buf = np.empty((height, width, 4), dtype=np.uint8)
        lines = w.GetDIBits(self.mem_dc, self.bitmap, 0, height,
                            buf.ctypes.data_as(ctypes.c_void_p), ctypes.byref(bmi), 0)
        if lines != height:
            raise CaptureError("GetDIBits a échoué.")
        return np.ascontiguousarray(buf[:, :, :3])

    def release(self) -> None:
        if not IS_WINDOWS:
            return
        from . import win32 as w
        if self.mem_dc and self.old:
            w.SelectObject(self.mem_dc, self.old)
        if self.bitmap:
            w.DeleteObject(self.bitmap)
        if self.mem_dc:
            w.DeleteDC(self.mem_dc)
        self.mem_dc = self.bitmap = self.old = None
        self.size = (0, 0)


class PrintWindowBackend(CaptureBackend):
    name = "printwindow"
    label = "PrintWindow (rendu complet)"
    background_capable = "souvent (peut renvoyer une image noire pour les jeux GPU)"

    def __init__(self) -> None:
        super().__init__()
        self._surface = _GdiSurface()

    @classmethod
    def available(cls) -> tuple[bool, str]:
        return (IS_WINDOWS, "" if IS_WINDOWS else "Windows requis")

    def open(self, window: WindowInfo | None) -> None:
        if window is None:
            raise CaptureError("Aucune fenêtre à capturer.")
        self.window = window

    def grab(self) -> np.ndarray | None:
        from . import win32 as w
        hwnd = self.window.hwnd
        client = w.client_rect_screen(hwnd)
        if client is None or client.width < 2 or client.height < 2:
            raise CaptureError("Zone client de la fenêtre invalide (fenêtre minimisée ?).")
        win_dc = w.GetWindowDC(hwnd)
        if not win_dc:
            raise CaptureError("GetWindowDC a échoué.")
        try:
            self._surface.ensure(win_dc, client.width, client.height)
            flags = w.PW_RENDERFULLCONTENT | w.PW_CLIENTONLY
            if not w.PrintWindow(hwnd, self._surface.mem_dc, flags):
                raise CaptureError("PrintWindow a échoué.")
            return self._surface.read()
        finally:
            w.ReleaseDC(hwnd, win_dc)

    def close(self) -> None:
        self._surface.release()


class ScreenBackend(CaptureBackend):
    name = "screen"
    label = "Copie d'écran (fenêtre visible requise)"
    background_capable = "non (copie ce qui est affiché à l'écran)"

    def __init__(self) -> None:
        super().__init__()
        self._surface = _GdiSurface()

    @classmethod
    def available(cls) -> tuple[bool, str]:
        return (IS_WINDOWS, "" if IS_WINDOWS else "Windows requis")

    def open(self, window: WindowInfo | None) -> None:
        if window is None:
            raise CaptureError("Aucune fenêtre à capturer.")
        self.window = window

    def grab(self) -> np.ndarray | None:
        from . import win32 as w
        client = w.client_rect_screen(self.window.hwnd)
        if client is None or client.width < 2 or client.height < 2:
            raise CaptureError("Zone client de la fenêtre invalide (fenêtre minimisée ?).")
        screen_dc = w.GetDC(None)
        if not screen_dc:
            raise CaptureError("GetDC(écran) a échoué.")
        try:
            self._surface.ensure(screen_dc, client.width, client.height)
            if not w.BitBlt(self._surface.mem_dc, 0, 0, client.width, client.height,
                            screen_dc, client.left, client.top, w.SRCCOPY | w.CAPTUREBLT):
                raise CaptureError("BitBlt a échoué.")
            return self._surface.read()
        finally:
            w.ReleaseDC(None, screen_dc)

    def close(self) -> None:
        self._surface.release()


# ---------------------------------------------------------------------------
class WgcBackend(CaptureBackend):
    """Windows Graphics Capture through the ``windows-capture`` package (MIT).

    Frames are pushed by Windows on a native thread whenever the window content
    changes; we keep only the latest copy.
    """

    name = "wgc"
    label = "Windows Graphics Capture"
    background_capable = "oui si la fenêtre n'est pas minimisée"

    def __init__(self, capture_cursor: bool = False, draw_border: bool = False,
                 min_interval_ms: int | None = None) -> None:
        super().__init__()
        self.capture_cursor = capture_cursor
        self.draw_border = draw_border
        self.min_interval_ms = min_interval_ms
        self._lock = threading.Lock()
        self._latest: np.ndarray | None = None
        self._latest_seq = 0
        self._read_seq = 0
        self._closed = threading.Event()
        self._error: str = ""
        self._control = None
        self._crop: tuple[int, int, int, int] | None = None

    @classmethod
    def available(cls) -> tuple[bool, str]:
        if not IS_WINDOWS:
            return False, "Windows requis"
        try:
            import windows_capture  # noqa: F401
        except Exception as exc:
            return False, f"module windows-capture indisponible ({exc})"
        return True, ""

    def _compute_crop(self) -> None:
        self._crop = None
        if not self.crop_to_client or self.window is None:
            return
        from . import win32 as w
        frame_r = w.window_rect(self.window.hwnd)
        client = w.client_rect_screen(self.window.hwnd)
        if frame_r and client and client.width > 0 and client.height > 0:
            self._crop = (client.left - frame_r.left, client.top - frame_r.top,
                          client.width, client.height)

    def open(self, window: WindowInfo | None) -> None:
        if window is None:
            raise CaptureError("Aucune fenêtre à capturer.")
        from windows_capture import WindowsCapture

        self.window = window
        self._closed.clear()
        self._error = ""
        self._compute_crop()

        def build(draw_border):
            return WindowsCapture(cursor_capture=self.capture_cursor, draw_border=draw_border,
                                  minimum_update_interval=self.min_interval_ms,
                                  window_hwnd=int(window.hwnd))

        try:
            cap = build(self.draw_border)
        except Exception:
            # draw_border=False requires Windows 11; fall back to the system default.
            cap = build(None)

        backend = self

        @cap.event
        def on_frame_arrived(frame, control):
            try:
                buf = frame.frame_buffer
                img = np.array(buf[:, :, :3], copy=True)
                crop = backend._crop
                if crop is not None:
                    x, y, cw, ch = crop
                    if 0 <= x and 0 <= y and x + cw <= img.shape[1] and y + ch <= img.shape[0]:
                        img = np.ascontiguousarray(img[y:y + ch, x:x + cw])
                with backend._lock:
                    backend._latest = img
                    backend._latest_seq += 1
            except Exception as exc:  # never let an exception cross the native boundary
                backend._error = str(exc)

        @cap.event
        def on_closed():
            backend._closed.set()

        try:
            self._control = cap.start_free_threaded()
        except Exception as exc:
            raise CaptureError(f"Windows Graphics Capture n'a pas pu démarrer : {exc}",
                               "Vérifiez que Windows est à jour (Windows 10 1903+).") from exc

    def grab(self) -> np.ndarray | None:
        if self._error:
            err, self._error = self._error, ""
            raise CaptureError(f"Erreur WGC : {err}")
        if self._closed.is_set():
            raise CaptureError("La session Windows Graphics Capture s'est arrêtée.")
        if self._control is not None and self._control.is_finished():
            raise CaptureError("Le thread Windows Graphics Capture s'est terminé.")
        with self._lock:
            if self._latest_seq == self._read_seq or self._latest is None:
                return None
            self._read_seq = self._latest_seq
            return self._latest

    def on_resize(self) -> None:
        self._compute_crop()

    def close(self) -> None:
        ctrl, self._control = self._control, None
        if ctrl is not None:
            try:
                ctrl.stop()
                deadline = time.monotonic() + 2.0  # never wait forever on the native thread
                while not ctrl.is_finished() and time.monotonic() < deadline:
                    time.sleep(0.02)
                if not ctrl.is_finished():
                    log.warning("La session WGC ne s'est pas arrêtée en 2 s ; abandon de l'attente.")
            except Exception as exc:
                log.debug("Arrêt WGC : %s", exc)
        with self._lock:
            self._latest = None


BACKENDS: dict[str, type[CaptureBackend]] = {
    "wgc": WgcBackend,
    "printwindow": PrintWindowBackend,
    "screen": ScreenBackend,
    "test": SyntheticBackend,
}

AUTO_ORDER = ("wgc", "printwindow", "screen")


def backend_availability() -> dict[str, tuple[bool, str]]:
    return {name: cls.available() for name, cls in BACKENDS.items()}

