"""Minimal, read-only Win32 bindings (ctypes) used for window discovery and capture.

Nothing here touches the game process: we only enumerate top-level windows,
query their geometry and ask Windows to render their content.
"""

from __future__ import annotations

import ctypes
import sys
from dataclasses import dataclass

IS_WINDOWS = sys.platform == "win32"


@dataclass(frozen=True)
class Rect:
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return max(0, self.right - self.left)

    @property
    def height(self) -> int:
        return max(0, self.bottom - self.top)

    def as_tuple(self) -> tuple[int, int, int, int]:
        return (self.left, self.top, self.right, self.bottom)


if IS_WINDOWS:
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    dwmapi = ctypes.WinDLL("dwmapi")

    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _sig(fn, restype, *argtypes):
        fn.restype = restype
        fn.argtypes = list(argtypes)
        return fn

    EnumWindows = _sig(user32.EnumWindows, wintypes.BOOL, WNDENUMPROC, wintypes.LPARAM)
    GetWindowTextLengthW = _sig(user32.GetWindowTextLengthW, ctypes.c_int, wintypes.HWND)
    GetWindowTextW = _sig(user32.GetWindowTextW, ctypes.c_int, wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    GetClassNameW = _sig(user32.GetClassNameW, ctypes.c_int, wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    GetWindowThreadProcessId = _sig(user32.GetWindowThreadProcessId, wintypes.DWORD,
                                    wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    IsWindow = _sig(user32.IsWindow, wintypes.BOOL, wintypes.HWND)
    IsWindowVisible = _sig(user32.IsWindowVisible, wintypes.BOOL, wintypes.HWND)
    IsIconic = _sig(user32.IsIconic, wintypes.BOOL, wintypes.HWND)
    GetWindowRect = _sig(user32.GetWindowRect, wintypes.BOOL, wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    GetClientRect = _sig(user32.GetClientRect, wintypes.BOOL, wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    ClientToScreen = _sig(user32.ClientToScreen, wintypes.BOOL, wintypes.HWND, ctypes.POINTER(wintypes.POINT))
    GetForegroundWindow = _sig(user32.GetForegroundWindow, wintypes.HWND)
    GetWindow = _sig(user32.GetWindow, wintypes.HWND, wintypes.HWND, wintypes.UINT)
    GetDC = _sig(user32.GetDC, wintypes.HDC, wintypes.HWND)
    GetWindowDC = _sig(user32.GetWindowDC, wintypes.HDC, wintypes.HWND)
    ReleaseDC = _sig(user32.ReleaseDC, ctypes.c_int, wintypes.HWND, wintypes.HDC)
    PrintWindow = _sig(user32.PrintWindow, wintypes.BOOL, wintypes.HWND, wintypes.HDC, wintypes.UINT)

    CreateCompatibleDC = _sig(gdi32.CreateCompatibleDC, wintypes.HDC, wintypes.HDC)
    CreateCompatibleBitmap = _sig(gdi32.CreateCompatibleBitmap, wintypes.HBITMAP,
                                  wintypes.HDC, ctypes.c_int, ctypes.c_int)
    SelectObject = _sig(gdi32.SelectObject, wintypes.HGDIOBJ, wintypes.HDC, wintypes.HGDIOBJ)
    DeleteObject = _sig(gdi32.DeleteObject, wintypes.BOOL, wintypes.HGDIOBJ)
    DeleteDC = _sig(gdi32.DeleteDC, wintypes.BOOL, wintypes.HDC)
    BitBlt = _sig(gdi32.BitBlt, wintypes.BOOL, wintypes.HDC, ctypes.c_int, ctypes.c_int,
                  ctypes.c_int, ctypes.c_int, wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD)

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                    ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                    ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]

    class BITMAPINFO(ctypes.Structure):
        _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]

    GetDIBits = _sig(gdi32.GetDIBits, ctypes.c_int, wintypes.HDC, wintypes.HBITMAP, wintypes.UINT,
                     wintypes.UINT, ctypes.c_void_p, ctypes.POINTER(BITMAPINFO), wintypes.UINT)

    DwmGetWindowAttribute = _sig(dwmapi.DwmGetWindowAttribute, ctypes.c_long, wintypes.HWND,
                                 wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
    DwmSetWindowAttribute = _sig(dwmapi.DwmSetWindowAttribute, ctypes.c_long, wintypes.HWND,
                                 wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)

    SRCCOPY = 0x00CC0020
    CAPTUREBLT = 0x40000000
    PW_CLIENTONLY = 0x1
    PW_RENDERFULLCONTENT = 0x2
    DWMWA_CLOAKED = 14
    DWMWA_EXTENDED_FRAME_BOUNDS = 9
    GW_OWNER = 4

    def window_text(hwnd: int) -> str:
        n = GetWindowTextLengthW(hwnd)
        if n <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(n + 1)
        GetWindowTextW(hwnd, buf, n + 1)
        return buf.value

    def class_name(hwnd: int) -> str:
        buf = ctypes.create_unicode_buffer(256)
        GetClassNameW(hwnd, buf, 256)
        return buf.value

    def window_pid(hwnd: int) -> int:
        pid = wintypes.DWORD(0)
        GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(pid.value)

    def window_rect(hwnd: int) -> Rect | None:
        """Visible frame bounds (DWM), falling back to GetWindowRect."""
        r = wintypes.RECT()
        if DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r),
                                 ctypes.sizeof(r)) == 0:
            return Rect(r.left, r.top, r.right, r.bottom)
        if GetWindowRect(hwnd, ctypes.byref(r)):
            return Rect(r.left, r.top, r.right, r.bottom)
        return None

    def client_rect_screen(hwnd: int) -> Rect | None:
        """Client area in screen coordinates (physical pixels)."""
        r = wintypes.RECT()
        if not GetClientRect(hwnd, ctypes.byref(r)):
            return None
        p = wintypes.POINT(0, 0)
        if not ClientToScreen(hwnd, ctypes.byref(p)):
            return None
        return Rect(p.x, p.y, p.x + r.right, p.y + r.bottom)

    def is_cloaked(hwnd: int) -> bool:
        v = wintypes.DWORD(0)
        if DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(v), ctypes.sizeof(v)) == 0:
            return v.value != 0
        return False

    def enum_top_level_windows() -> list[int]:
        handles: list[int] = []

        @WNDENUMPROC
        def _cb(hwnd, _lparam):
            handles.append(int(hwnd))
            return True

        EnumWindows(_cb, 0)
        return handles

    def set_dark_title_bar(hwnd: int, caption_rgb: tuple[int, int, int] | None = None) -> None:
        """Dark title bar (Windows 10 20H1+) and caption colour (Windows 11)."""
        on = ctypes.c_int(1)
        DwmSetWindowAttribute(hwnd, 20, ctypes.byref(on), ctypes.sizeof(on))
        if caption_rgb is not None:
            r, g, b = caption_rgb
            colorref = wintypes.DWORD(r | (g << 8) | (b << 16))
            DwmSetWindowAttribute(hwnd, 35, ctypes.byref(colorref), ctypes.sizeof(colorref))

    def enable_dpi_awareness() -> None:
        """Per-monitor DPI awareness so window coordinates are physical pixels."""
        try:
            user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
            user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
        except Exception:
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
            except Exception:
                pass
else:  # pragma: no cover - non-Windows stubs
    def enum_top_level_windows() -> list[int]:
        return []

    def enable_dpi_awareness() -> None:
        return None

    def set_dark_title_bar(hwnd: int, caption_rgb=None) -> None:
        return None
