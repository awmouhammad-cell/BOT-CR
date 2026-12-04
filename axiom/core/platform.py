"""Platform helpers."""

from __future__ import annotations

import sys

IS_WINDOWS = sys.platform == "win32"
IS_FROZEN = bool(getattr(sys, "frozen", False))


def windows_build() -> int | None:
    """Return the Windows build number (22000+ is Windows 11), or None."""
    if not IS_WINDOWS:
        return None
    try:
        return sys.getwindowsversion().build  # type: ignore[attr-defined]
    except Exception:
        return None
