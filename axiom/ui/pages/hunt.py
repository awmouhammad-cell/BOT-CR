"""Chasse (Monster Hunter: World): observation mode.

V0.1 only *reads* the screen: health and stamina bars with a confidence score,
plus an honest table of what is read and what is not yet. The bot does not send
any input to the game in this version.
"""

from __future__ import annotations

import logging
import time

from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ...capture.manager import CaptureState
from ...games.mhw import knowledge
from ...games.mhw.perception.hud import BAR_FR, BARS, MIN_CONFIDENCE, HudCalibration, HudTracker
from ...games.mhw.perception.status import IMPLEMENTED, INFO_ITEMS
from ..components.widgets import Banner, Card, Page, StatTile, VideoView, label
from ..icons import icon
from ..themes import palette as P
from .automation import fill_table, make_table

log = logging.getLogger("axiom.ui.hunt")

READ_HZ = 10.0


class HuntPage(Page):
    title = "Chasse"
    subtitle = "Monster Hunter: World — V0.1 : mode observation (lecture de l'écran uniquement)."
    icon_name = "hunt"
    key = "hunt"

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        data = ctx.paths.data_dir / "mhw"
        self.calibration_path = data / "hud_calibration.json"
        self.tracker = HudTracker(HudCalibration.load(self.calibration_path), data / "hud_references.json")
        self._next_read = 0.0
        self._reads = 0
        self._read_ms = 0.0

        self.body.addWidget(Banner(
            "Cette version observe seulement : elle ne touche ni au clavier, ni à la souris, ni à la "
            "mémoire du jeu. Le contrôle du personnage, la navigation et le combat viendront dans les "
            "versions suivantes (voir docs/mhw/ARCHITECTURE.md).", "info", "Mode observation"))

        top = QHBoxLayout()
        top.setSpacing(16)
        vc = Card("Aperçu en direct", shadow=False)
        self.video = VideoView("Capture arrêtée.\nLancez Monster Hunter: World (fenêtré sans bordure "
                               "conseillé), puis cliquez sur « Démarrer ».")
        self.video.setMinimumHeight(380)
        vc.add(self.video, 1)
        self.video_info = label("", "Dim")
        vc.add(self.video_info)
        top.addWidget(vc, 3)

        right = QVBoxLayout()
        right.setSpacing(16)
        ctl = Card("Contrôle")
        row = QHBoxLayout()
        self.btn_start = QPushButton(icon("play", P.TEXT), " Démarrer")
        self.btn_start.setObjectName("Primary")
        self.btn_stop = QPushButton(icon("stop", P.TEXT), " Arrêter")
        self.btn_stop.setObjectName("Danger")
        self.btn_reset = QPushButton(icon("refresh", P.TEXT), " Réapprendre les jauges")
        self.btn_reset.setToolTip("Oublie la longueur maximale apprise pour chaque jauge "
                                  "(à faire si le HUD ou la résolution a changé).")
        for b in (self.btn_start, self.btn_stop):
            row.addWidget(b)
        ctl.body.addLayout(row)
        ctl.add(self.btn_reset)
        self.state = label("Capture arrêtée", wrap=True)
        ctl.add(self.state)
        right.addWidget(ctl)

        tiles = QGridLayout()
        tiles.setSpacing(12)
        self.tiles = {b: StatTile(BAR_FR[b], "—", "") for b in BARS}
        self.t_speed = StatTile("Lecture", "—", f"max {READ_HZ:.0f} lectures/s")
        for i, t in enumerate((*self.tiles.values(), self.t_speed)):
            tiles.addWidget(t, 0, i)
        tw = QWidget()
        tw.setLayout(tiles)
        right.addWidget(tw)
        self.bar_notes = label("", "Dim", wrap=True)
        right.addWidget(self.bar_notes)
        right.addStretch(1)
        rw = QWidget()
        rw.setLayout(right)
        top.addWidget(rw, 2)
        self.body.addLayout(top)

        info = Card("Ce que l'IA lit à l'écran",
                    "« lu » = mesuré sur l'image dans cette version. « pas encore » = rien n'est "
                    "affiché ni deviné ; la colonne de droite dit ce qu'il faut pour le construire.")
        self.info_table = make_table(["Information", "État", "Valeur", "Méthode", "Il faut"])
        info.add(self.info_table)
        self.body.addWidget(info)

        kb = knowledge.load()
        kcard = Card("Base de connaissances (sources publiques)")
        mons = kb.monsters["monsters"]
        ice = sum(m["expansion"] == "iceborne" for m in mons)
        kcard.add(label(
            f"{len(kb.weapons['weapons'])} catégories d'armes · {len(mons)} grands monstres "
            f"({len(mons) - ice} du jeu de base, {ice} d'Iceborne) · fiches détaillées : "
            + ", ".join(m["name_en"] for m in kb.documented_monsters())
            + " · déplacements détaillés : " + ", ".join(kb.movesets) + ".", wrap=True))
        kcard.add(label("Armes prises en charge par le combat automatique : aucune pour l'instant "
                        "(l'épée et bouclier arrivera en premier).", "Muted", wrap=True))
        unv = kb.unverified_points()
        kcard.add(label(f"Points non vérifiés ({len(unv)}) :", "Muted"))
        kcard.add(label("\n".join(f"• {u}" for u in unv), "Dim", wrap=True))
        self.body.addWidget(kcard)
        self.body.addStretch(1)

        self.btn_start.clicked.connect(self._start)
        self.btn_stop.clicked.connect(self._stop)
        self.btn_reset.clicked.connect(self._reset)
        self._fill_info()

    # -- actions -------------------------------------------------------------
    def _start(self) -> None:
        if self.ctx.capture:
            self.ctx.capture.start()
            self.video.clear("Recherche de la fenêtre de Monster Hunter: World…")

    def _stop(self) -> None:
        if self.ctx.capture:
            self.ctx.capture.stop()
            self.video.clear("Capture arrêtée.")

    def _reset(self) -> None:
        self.tracker.reset()
        log.info("Jauges MHW : références oubliées, réapprentissage.")
        self._fill_info()

    def stop_real(self) -> None:
        """Emergency stop hook. V0.1 sends no input, so there is nothing to release."""

    # -- updates -------------------------------------------------------------
    def on_frame(self, seq: int, frame) -> None:
        now = time.monotonic()
        if now >= self._next_read:
            self._next_read = now + 1.0 / READ_HZ
            t0 = time.perf_counter()
            try:
                self.tracker.update(frame)
            except Exception as exc:  # noqa: BLE001 - logged, shown, never hidden
                log.error("Lecture du HUD impossible : %s", exc)
            self._read_ms = (time.perf_counter() - t0) * 1000
            self._reads += 1
            self._show_bars()
        overlays = []
        for st in self.tracker.last.values():
            if st.rect:
                color = P.SUCCESS if st.certain else P.WARNING
                overlays.append((st.rect, f"{BAR_FR[st.name]} {st.confidence:.0%}", color))
        self.video.overlays = overlays
        self.video.set_frame(frame)

    def _show_bars(self) -> None:
        notes = []
        for name in BARS:
            st = self.tracker.last.get(name)
            t = self.tiles[name]
            if st is None or not st.found:
                t.set("—", "non trouvée", P.TEXT_DIM)
            elif st.percent is None:
                t.set("?", f"{st.length_px} px · confiance {st.confidence:.0%}", P.WARNING)
            else:
                t.set(f"{st.percent:.0f} %", f"confiance {st.confidence:.0%}",
                      None if st.certain else P.WARNING)
            if st is not None and st.note:
                notes.append(f"{BAR_FR[name]} : {st.note}")
        notes.append("Le pourcentage est relatif à la plus longue jauge vue (ex. vie max après repas), "
                     "pas une valeur exacte de points de vie.")
        self.bar_notes.setText("\n".join(notes))
        self.t_speed.set(f"{self._read_ms:.0f} ms", f"{self._reads} lectures")
        self._fill_info()

    def _fill_info(self) -> None:
        rows = []
        for it in INFO_ITEMS:
            value = "—"
            st = self.tracker.last.get(it.key)
            if it.status == IMPLEMENTED and st is not None:
                if not st.found:
                    value = "non trouvée"
                elif st.percent is None:
                    value = f"{st.length_px} px (référence en apprentissage)"
                else:
                    value = (f"{st.percent:.0f} % · confiance {st.confidence:.0%}"
                             + ("" if st.confidence >= MIN_CONFIDENCE else " (incertain)"))
            rows.append([it.label, it.status, value, it.method, it.needs])
        fill_table(self.info_table, rows)

    def on_tick(self) -> None:
        cap = self.ctx.capture
        s = cap.status() if cap else None
        running = bool(cap and cap.running)
        self.btn_start.setEnabled(cap is not None and not running)
        self.btn_stop.setEnabled(running)
        if s is None:
            return
        text = s.state_label + (f"\n{s.error}" if s.error and s.state == CaptureState.ERROR else "")
        self.state.setText(text)
        if s.test_source:
            self.video.badge, self.video.badge_color = "SOURCE DE TEST — pas le jeu", P.WARNING
        else:
            self.video.badge = ""
        if not running and self.video.has_frame():
            self.video.clear("Capture arrêtée.")
        w, h = s.resolution
        if w and (w, h) != (1920, 1080):
            self.video_info.setText(f"Résolution {w} × {h} : la lecture est prévue pour 1920 × 1080 "
                                    "(les proportions sont utilisées, mais non vérifiées ailleurs).")
        elif w:
            self.video_info.setText(f"{s.frames_total} images · {s.capture_fps:.0f} FPS")
