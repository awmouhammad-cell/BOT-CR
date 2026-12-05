"""Detects the host platform (Google Play Jeux, Steam) and the game window."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

from ..games.base import GameProfile, WindowScore
from .windows import ProcessInfo, WindowInfo, WindowProvider

log = logging.getLogger("axiom.capture.detector")


@dataclass
class DetectionResult:
    platform_supported: bool
    host_running: bool
    host_processes: list[ProcessInfo]
    host_windows: list[WindowInfo]
    game_window: WindowInfo | None
    candidates: list[WindowScore]
    ts: float = field(default_factory=time.time)
    error: str = ""
    host_name: str = "Google Play Jeux"

    @property
    def game_found(self) -> bool:
        return self.game_window is not None

    def summary(self) -> str:
        if not self.platform_supported:
            return "Détection indisponible : Windows requis."
        if self.error:
            return f"Erreur de détection : {self.error}"
        host = f"{self.host_name} détecté" if self.host_running else f"{self.host_name} non détecté"
        game = (f"fenêtre du jeu : {self.game_window.describe()}" if self.game_window
                else "fenêtre du jeu introuvable")
        return f"{host} ; {game}"


class GameDetector:
    def __init__(self, provider: WindowProvider, profile: GameProfile):
        self.provider = provider
        self.profile = profile

    def detect(self, pinned_title: str | None = None) -> DetectionResult:
        if not getattr(self.provider, "supported", False):
            return DetectionResult(False, False, [], [], None, [])
        try:
            windows = self.provider.list_windows()
            processes = self.provider.list_processes()
        except Exception as exc:
            log.exception("Échec de l'énumération des fenêtres")
            return DetectionResult(True, False, [], [], None, [], error=str(exc),
                                   host_name=self.profile.host.display_name)

        host_procs = self.profile.host_processes(processes)
        host_windows = [w for w in windows
                        if self.profile.host.matches_process(w.process_name, w.exe_path)]

        if pinned_title and pinned_title != "auto":
            pinned = [w for w in windows if w.title == pinned_title]
            ranked = [WindowScore(w, 1000, ("fenêtre choisie manuellement",)) for w in pinned]
            game = pinned[0] if pinned else None
        else:
            ranked = sorted((self.profile.score_window(w) for w in windows),
                            key=lambda s: s.score, reverse=True)
            ranked = [s for s in ranked if s.score > 0][:10]
            game = ranked[0].window if ranked and ranked[0].score >= self.profile.min_score else None

        return DetectionResult(True, bool(host_procs or host_windows), host_procs, host_windows,
                               game, ranked, host_name=self.profile.host.display_name)
