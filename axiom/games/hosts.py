"""Platforms that run the games (Google Play Jeux pour PC).

Google Play Jeux pour PC installs under ``...\\Google\\Play Games\\`` and runs
games inside its emulator process. The exact process and window class names
are not documented, so detection combines several signals (install path,
known process names, window title) and the diagnostic tool lists every window
so the rules can be refined from real data.
"""

from __future__ import annotations

from .base import HostPlatform

GOOGLE_PLAY_GAMES = HostPlatform(
    id="google_play_games",
    display_name="Google Play Jeux",
    process_names=frozenset({"crosvm.exe", "client.exe", "service.exe",
                             "googleplaygames.exe", "bootstrapper.exe"}),
    exe_path_keywords=("\\google\\play games\\",),
    window_title_keywords=("google play jeux", "google play games"),
)
