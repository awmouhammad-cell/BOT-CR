"""Window and process discovery.

``WindowProvider`` is the abstraction the rest of AXIOM uses; the Windows
implementation relies on Win32 enumeration plus psutil for process names and
paths. Tests use :class:`StaticWindowProvider`.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field, replace
from typing import Protocol

from .win32 import IS_WINDOWS, Rect

log = logging.getLogger("axiom.capture.windows")


@dataclass(frozen=True)
class WindowInfo:
    hwnd: int
    title: str
    class_name: str
    pid: int
    process_name: str
    exe_path: str
    rect: Rect | None
    client_rect: Rect | None
    visible: bool = True
    minimized: bool = False
    cloaked: bool = False

    @property
    def client_size(self) -> tuple[int, int]:
        r = self.client_rect
        return (r.width, r.height) if r else (0, 0)

    def describe(self) -> str:
        w, h = self.client_size
        flags = []
        if self.minimized:
            flags.append("minimisée")
        if not self.visible:
            flags.append("invisible")
        if self.cloaked:
            flags.append("masquée (cloaked)")
        extra = f" [{', '.join(flags)}]" if flags else ""
        return (f"\"{self.title}\" — {self.process_name or '?'} (PID {self.pid}), "
                f"classe {self.class_name}, client {w}×{h}{extra}")


@dataclass(frozen=True)
class ProcessInfo:
    pid: int
    name: str
    exe_path: str


@dataclass
class WindowState:
    """Live state of a tracked window, refreshed by the capture worker."""
    exists: bool
    minimized: bool = False
    visible: bool = True
    client_rect: Rect | None = None
    extra: dict = field(default_factory=dict)


class WindowProvider(Protocol):
    supported: bool

    def list_windows(self) -> list[WindowInfo]: ...
    def list_processes(self) -> list[ProcessInfo]: ...
    def window_state(self, hwnd: int) -> WindowState: ...
    def foreground_hwnd(self) -> int | None: ...


class Win32WindowProvider:
    supported = IS_WINDOWS

    def __init__(self) -> None:
        self._proc_cache: dict[int, tuple[str, str]] = {}
        self._own_pid = os.getpid()

    def _process(self, pid: int) -> tuple[str, str]:
        if pid in self._proc_cache:
            return self._proc_cache[pid]
        name, exe = "", ""
        try:
            import psutil
            p = psutil.Process(pid)
            name = p.name()
            try:
                exe = p.exe()
            except (psutil.AccessDenied, psutil.ZombieProcess, OSError):
                exe = ""
        except Exception:
            pass
        if len(self._proc_cache) > 2048:
            self._proc_cache.clear()
        self._proc_cache[pid] = (name, exe)
        return name, exe

    def list_windows(self, include_hidden: bool = False) -> list[WindowInfo]:
        if not IS_WINDOWS:
            return []
        from . import win32 as w

        result = []
        for hwnd in w.enum_top_level_windows():
            try:
                visible = bool(w.IsWindowVisible(hwnd))
                if not include_hidden and not visible:
                    continue
                # PID first: GetWindowText on a window of *this* process sends a
                # cross-thread WM_GETTEXT to the Qt thread, which must be avoided.
                pid = w.window_pid(hwnd)
                if pid == self._own_pid:
                    continue
                title = w.window_text(hwnd)
                if not title and not include_hidden:
                    continue
                name, exe = self._process(pid)
                result.append(WindowInfo(
                    hwnd=hwnd, title=title, class_name=w.class_name(hwnd), pid=pid,
                    process_name=name, exe_path=exe, rect=w.window_rect(hwnd),
                    client_rect=w.client_rect_screen(hwnd), visible=visible,
                    minimized=bool(w.IsIconic(hwnd)), cloaked=w.is_cloaked(hwnd)))
            except Exception as exc:  # a window can vanish during enumeration
                log.debug("Fenêtre %s ignorée : %s", hwnd, exc)
        return result

    def list_processes(self) -> list[ProcessInfo]:
        try:
            import psutil
        except ImportError:
            return []
        out = []
        for p in psutil.process_iter(["pid", "name", "exe"]):
            info = p.info
            out.append(ProcessInfo(info.get("pid") or 0, info.get("name") or "",
                                   info.get("exe") or ""))
        return out

    def window_state(self, hwnd: int) -> WindowState:
        if not IS_WINDOWS:
            return WindowState(exists=False)
        from . import win32 as w
        if not w.IsWindow(hwnd):
            return WindowState(exists=False)
        return WindowState(exists=True, minimized=bool(w.IsIconic(hwnd)),
                           visible=bool(w.IsWindowVisible(hwnd)),
                           client_rect=w.client_rect_screen(hwnd),
                           extra={"window_rect": w.window_rect(hwnd)})

    def foreground_hwnd(self) -> int | None:
        if not IS_WINDOWS:
            return None
        from . import win32 as w
        h = w.GetForegroundWindow()
        return int(h) if h else None


class StaticWindowProvider:
    """In-memory provider for tests and non-Windows development."""

    supported = True

    def __init__(self, windows: list[WindowInfo] | None = None,
                 processes: list[ProcessInfo] | None = None):
        self.windows = list(windows or [])
        self.processes = list(processes or [])
        self.foreground: int | None = None

    def list_windows(self, include_hidden: bool = False) -> list[WindowInfo]:
        return list(self.windows)

    def list_processes(self) -> list[ProcessInfo]:
        return list(self.processes)

    def window_state(self, hwnd: int) -> WindowState:
        for w in self.windows:
            if w.hwnd == hwnd:
                return WindowState(exists=True, minimized=w.minimized, visible=w.visible,
                                   client_rect=w.client_rect)
        return WindowState(exists=False)

    def foreground_hwnd(self) -> int | None:
        return self.foreground

    # test helpers
    def remove(self, hwnd: int) -> None:
        self.windows = [w for w in self.windows if w.hwnd != hwnd]

    def update(self, hwnd: int, **changes) -> None:
        self.windows = [replace(w, **changes) if w.hwnd == hwnd else w for w in self.windows]


def default_window_provider() -> WindowProvider:
    return Win32WindowProvider() if IS_WINDOWS else StaticWindowProvider()
