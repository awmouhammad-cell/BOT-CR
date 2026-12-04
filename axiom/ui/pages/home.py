"""Accueil: live view, statuses, metrics and capture controls."""

from __future__ import annotations

import time

from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ...capture.manager import CaptureState
from ...vision.states import GameState
from ..components.widgets import Card, Page, StatTile, VideoView, fmt_duration, label
from ..icons import icon
from ..themes import palette as P

STATE_COLORS = {
    CaptureState.CAPTURING: P.SUCCESS, CaptureState.PAUSED: P.WARNING,
    CaptureState.SEARCHING: P.SECONDARY, CaptureState.CONNECTING: P.SECONDARY,
    CaptureState.MINIMIZED: P.WARNING, CaptureState.WINDOW_CLOSED: P.WARNING,
    CaptureState.ERROR: P.ERROR, CaptureState.STOPPED: P.TEXT_DIM,
}


class KeyValueGrid(QWidget):
    def __init__(self, keys: list[tuple[str, str]], parent=None):
        super().__init__(parent)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(7)
        self.values: dict[str, QLabel] = {}
        for row, (key, title) in enumerate(keys):
            grid.addWidget(label(title, "Muted"), row, 0)
            v = label("—", wrap=True)
            grid.addWidget(v, row, 1)
            self.values[key] = v
        grid.setColumnStretch(1, 1)

    def set(self, key: str, text: str, color: str | None = None) -> None:
        lb = self.values[key]
        lb.setText(text)
        lb.setStyleSheet(f"color: {color};" if color else "")


class HomePage(Page):
    title = "Accueil"
    subtitle = "Vue d'ensemble en temps réel : capture, état du jeu et ressources."
    icon_name = "home"
    key = "home"

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        top = QHBoxLayout()
        top.setSpacing(16)

        video_card = Card("Aperçu en direct", shadow=False)
        self.video = VideoView("Capture arrêtée.\nCliquez sur « Démarrer » pour rechercher "
                               "Clash Royale dans Google Play Jeux.")
        self.video.setMinimumHeight(420)
        video_card.add(self.video, 1)
        self.video_info = label("", "Dim")
        video_card.add(self.video_info)
        top.addWidget(video_card, 3)

        right = QVBoxLayout()
        right.setSpacing(16)
        ctl = Card("Contrôle de la capture")
        row = QHBoxLayout()
        self.btn_start = QPushButton(icon("play", P.TEXT), " Démarrer")
        self.btn_start.setObjectName("Primary")
        self.btn_pause = QPushButton(icon("pause", P.TEXT), " Pause")
        self.btn_stop = QPushButton(icon("stop", P.TEXT), " Arrêter")
        self.btn_stop.setObjectName("Danger")
        self.btn_start.setToolTip("Recherche la fenêtre du jeu et démarre la capture (Ctrl+Entrée).")
        self.btn_pause.setToolTip("Suspend la lecture des images sans fermer la connexion.")
        self.btn_stop.setToolTip("Arrête la capture et libère les ressources (Ctrl+Maj+X).")
        for b in (self.btn_start, self.btn_pause, self.btn_stop):
            row.addWidget(b)
        ctl.body.addLayout(row)
        self.state_label = label("Capture arrêtée", wrap=True)
        ctl.add(self.state_label)
        ctl.add(label("AXIOM observe uniquement : aucune action n'est envoyée au jeu.", "Dim", wrap=True))
        right.addWidget(ctl)

        st = Card("État")
        self.kv = KeyValueGrid([
            ("software", "Logiciel"), ("host", "Google Play Jeux"), ("game", "Clash Royale"),
            ("method", "Méthode de capture"), ("resolution", "Résolution réelle"),
            ("foreground", "Jeu au premier plan"), ("background", "Images en arrière-plan"),
            ("gamestate", "État du jeu"),
        ])
        st.add(self.kv)
        right.addWidget(st)
        right.addStretch(1)
        rw = QWidget()
        rw.setLayout(right)
        top.addWidget(rw, 2)
        self.body.addLayout(top)

        metrics = QGridLayout()
        metrics.setSpacing(12)
        self.t_uptime = StatTile("Fonctionnement")
        self.t_cfps = StatTile("FPS capture")
        self.t_afps = StatTile("Écran reconnu", "—", "aucun modèle entraîné")
        self.t_lat = StatTile("Confiance", "—", "modèle d'écrans")
        self.t_cpu = StatTile("CPU")
        self.t_gpu = StatTile("GPU")
        self.t_ram = StatTile("RAM")
        for i, t in enumerate((self.t_uptime, self.t_cfps, self.t_afps, self.t_lat,
                               self.t_cpu, self.t_gpu, self.t_ram)):
            metrics.addWidget(t, 0, i)
        self.body.addLayout(metrics)

        last = Card("Dernières informations")
        self.kv_last = KeyValueGrid([("obs", "Dernière observation"),
                                     ("decision", "Dernière décision stratégique"),
                                     ("error", "Dernière erreur")])
        last.add(self.kv_last)
        self.body.addWidget(last)
        self.body.addStretch(1)

        self.btn_start.clicked.connect(self._start)
        self.btn_pause.clicked.connect(self._pause)
        self.btn_stop.clicked.connect(self._stop)
        self.kv_last.set("decision", "Aucune dans le jeu réel (le moteur ne joue qu'en simulation, "
                                     "page Stratégie).", P.TEXT_DIM)

    # -- actions -------------------------------------------------------------
    def _start(self) -> None:
        if self.ctx.capture:
            self.ctx.capture.start()
            self.video.clear("Recherche de la fenêtre du jeu…")

    def _pause(self) -> None:
        cap = self.ctx.capture
        if cap and cap.running:
            if cap.status().state == CaptureState.PAUSED:
                cap.resume()
            else:
                cap.pause()

    def _stop(self) -> None:
        if self.ctx.capture:
            self.ctx.capture.stop()
            self.video.clear("Capture arrêtée.")

    # -- updates -------------------------------------------------------------
    def on_frame(self, seq: int, frame) -> None:
        self.video.set_frame(frame)

    def on_tick(self) -> None:
        ctx = self.ctx
        cap = ctx.capture
        s = cap.status() if cap else None
        running = bool(cap and cap.running)
        self.btn_start.setEnabled(cap is not None and (not running or s.state == CaptureState.PAUSED))
        self.btn_start.setText(" Reprendre" if running and s.state == CaptureState.PAUSED else " Démarrer")
        self.btn_pause.setEnabled(running and s.state != CaptureState.PAUSED)
        self.btn_stop.setEnabled(running)

        warn = len(ctx.startup_warnings)
        self.kv.set("software", "Opérationnel" + (f" ({warn} avertissement(s) au démarrage)" if warn else ""),
                    P.SUCCESS if not warn else P.WARNING)

        det = (s.detection if s and s.detection else None) or ctx.last_detection
        if det is None:
            self.kv.set("host", "Non vérifié", P.TEXT_DIM)
            self.kv.set("game", "Non vérifié", P.TEXT_DIM)
        elif not det.platform_supported:
            self.kv.set("host", "Détection impossible (Windows requis)", P.WARNING)
            self.kv.set("game", "Détection impossible (Windows requis)", P.WARNING)
        else:
            self.kv.set("host", "Détecté" if det.host_running else "Non détecté",
                        P.SUCCESS if det.host_running else P.WARNING)
            if det.game_window:
                w = det.game_window
                self.kv.set("game", f"Fenêtre trouvée : « {w.title} »"
                            + (" (minimisée)" if w.minimized else ""), P.SUCCESS)
            else:
                self.kv.set("game", "Fenêtre introuvable", P.WARNING)

        if s is None:
            return
        color = STATE_COLORS.get(s.state, P.TEXT_MUTED)
        text = s.state_label
        if s.error and s.state == CaptureState.ERROR:
            text += f"\n{s.error}"
        self.state_label.setText(text)
        self.state_label.setStyleSheet(f"color: {color};")

        if s.test_source:
            self.video.badge, self.video.badge_color = "SOURCE DE TEST — pas le jeu", P.WARNING
        elif s.frozen:
            self.video.badge, self.video.badge_color = f"IMAGE INCHANGÉE ({s.unchanged_s:.0f} s)", P.WARNING
        elif s.black_frame:
            self.video.badge, self.video.badge_color = "IMAGE NOIRE", P.WARNING
        else:
            self.video.badge = ""
        if not running and self.video.has_frame():
            self.video.clear("Capture arrêtée.")
        elif s.state in (CaptureState.MINIMIZED, CaptureState.WINDOW_CLOSED, CaptureState.ERROR,
                         CaptureState.SEARCHING) and self.video.has_frame():
            self.video.clear(s.state_label)
        elif running and not self.video.has_frame():
            self.video.placeholder = s.state_label + (f"\n\n{s.error}" if s.error else "")
            self.video.update()

        self.kv.set("method", s.backend_label or "—")
        w, h = s.resolution
        self.kv.set("resolution", f"{w} × {h}" if w else "—")
        if s.game_foreground is None:
            self.kv.set("foreground", "—")
        else:
            self.kv.set("foreground", "Oui" if s.game_foreground else "Non (arrière-plan)")
        self.kv.set("background", f"{s.background_frames} image(s) reçue(s) jeu en arrière-plan"
                    if s.frames_total else "—",
                    P.SUCCESS if s.background_frames else None)
        self.video_info.setText(
            f"{s.frames_total} images · dernière : "
            f"{time.strftime('%H:%M:%S', time.localtime(s.last_frame_ts)) if s.last_frame_ts else '—'}")

        sm = ctx.state_machine
        if sm is not None:
            snap = sm.current
            reason = snap.reason
            if snap.state == GameState.UNKNOWN and (ctx.classifier is None or not ctx.classifier.ready):
                reason = "aucun modèle d'écrans entraîné (page Vision)"
            self.kv.set("gamestate", f"{snap.label} — {reason}",
                        P.WARNING if snap.state in (GameState.FROZEN, GameState.WINDOW_CLOSED) else P.TEXT_MUTED)

        pred = ctx.last_prediction
        if pred is not None and running:
            self.t_afps.set(pred.label_fr, f"max {ctx.config.analysis.analysis_fps} analyses/s")
            self.t_lat.set(f"{pred.confidence:.0%}", "votes des plus proches voisins")
        else:
            self.t_afps.set("—", "aucun modèle entraîné" if ctx.classifier is None else "capture arrêtée")
            self.t_lat.set("—", "modèle d'écrans")
        self.t_uptime.set(fmt_duration(time.time() - ctx.started_at))
        self.t_cfps.set(f"{s.capture_fps:.0f}" if running else "—",
                        f"cible {ctx.config.capture.target_fps} FPS")
        sample = getattr(ctx, "last_sample", None)
        if sample is not None:
            self.t_cpu.set(f"{sample.cpu_system:.0f} %" if sample.cpu_system is not None else "—",
                           f"AXIOM : {sample.cpu_process:.1f} %" if sample.cpu_process is not None else "")
            self.t_ram.set(f"{sample.ram_used_gb:.1f} Go" if sample.ram_used_gb is not None else "—",
                           f"AXIOM : {sample.process_ram_mb:.0f} Mo" if sample.process_ram_mb else "")
            if sample.gpu_util is not None:
                self.t_gpu.set(f"{sample.gpu_util:.0f} %",
                               f"VRAM {sample.gpu_mem_used_mb / 1000:.1f}/{sample.gpu_mem_total_mb / 1000:.1f} Go")
            else:
                self.t_gpu.set("—", ctx.sysmon.gpu_status if ctx.sysmon else "")

        obs = ctx.log_buffer.last_where(
            lambda e: e.source.startswith(("capture", "vision")) and e.levelno >= 20)
        if obs:
            self.kv_last.set("obs", f"{time.strftime('%H:%M:%S', time.localtime(obs.ts))} — {obs.message}")
        err = ctx.log_buffer.last_of_level(("ERROR",))
        if err:
            self.kv_last.set("error", f"{time.strftime('%H:%M:%S', time.localtime(err.ts))} — "
                                      f"{err.source}: {err.message}", P.ERROR)
        else:
            self.kv_last.set("error", "Aucune", P.SUCCESS)
