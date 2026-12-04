"""Game profile abstraction.

A profile tells AXIOM how to find a game's window and (from V0.2) which
recognisers, knowledge base and strategy rules apply. Adding a game means
adding a sub-package with a profile; nothing else in AXIOM changes.
"""

from __future__ import annotations

from pathlib import Path

from dataclasses import dataclass, field

from ..capture.windows import ProcessInfo, WindowInfo

BROWSER_PROCESSES = frozenset({
    "chrome.exe", "msedge.exe", "firefox.exe", "opera.exe", "brave.exe", "vivaldi.exe",
    "explorer.exe", "discord.exe", "obs64.exe", "code.exe", "python.exe", "pythonw.exe",
})


@dataclass(frozen=True)
class HostPlatform:
    """Where the game runs (e.g. Google Play Jeux pour PC)."""
    id: str
    display_name: str
    process_names: frozenset[str]
    exe_path_keywords: tuple[str, ...]
    window_title_keywords: tuple[str, ...] = ()

    def matches_process(self, name: str, exe_path: str) -> bool:
        n = (name or "").lower()
        p = (exe_path or "").lower().replace("/", "\\")
        return n in self.process_names or any(k in p for k in self.exe_path_keywords)


@dataclass(frozen=True)
class WindowScore:
    window: WindowInfo
    score: int
    reasons: tuple[str, ...]


@dataclass
class GameProfile:
    id: str
    display_name: str
    host: HostPlatform
    title_keywords: tuple[str, ...]
    # Expected orientation helps rank candidates; None = unknown.
    portrait: bool | None = None
    min_score: int = 60
    planned_features: dict[str, str] = field(default_factory=dict)
    builtin_screen_model: "Path | None" = None

    def score_window(self, w: WindowInfo) -> WindowScore:
        score = 0
        reasons: list[str] = []
        title = (w.title or "").lower()
        proc = (w.process_name or "").lower()
        if any(k in title for k in self.title_keywords):
            score += 50
            reasons.append("titre correspondant")
        if self.host.matches_process(w.process_name, w.exe_path):
            score += 40
            reasons.append(f"processus {self.host.display_name}")
        if proc in BROWSER_PROCESSES:
            score -= 100
            reasons.append("processus exclu (navigateur/outil)")
        cw, ch = w.client_size
        if cw >= 200 and ch >= 200:
            score += 10
            reasons.append(f"taille {cw}×{ch}")
        elif not w.minimized:
            score -= 20
            reasons.append("fenêtre trop petite")
        if w.cloaked:
            score -= 30
            reasons.append("fenêtre masquée")
        return WindowScore(w, score, tuple(reasons))

    def host_processes(self, processes: list[ProcessInfo]) -> list[ProcessInfo]:
        return [p for p in processes if self.host.matches_process(p.name, p.exe_path)]
