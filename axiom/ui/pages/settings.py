"""Paramètres, plus the window diagnostic dialog."""

from __future__ import annotations

import logging
import sys
import threading

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout,
                               QHBoxLayout, QHeaderView, QMessageBox, QPushButton, QSpinBox,
                               QTableWidget, QTableWidgetItem, QVBoxLayout)

from ...capture.backends import BACKENDS
from ...core.logging import set_verbosity
from ...tools.diagnostics import diagnostic_report
from ..components.widgets import Card, Page, label
from ..icons import icon
from ..themes import palette as P

log = logging.getLogger("axiom.ui.settings")

METHOD_LABELS = {
    "auto": "Automatique (WGC → PrintWindow → écran)",
    "wgc": "Windows Graphics Capture",
    "printwindow": "PrintWindow",
    "screen": "Copie d'écran (fenêtre visible requise)",
    "test": "Source de test (synthétique, pas le jeu)",
}


class DiagnosticDialog(QDialog):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Diagnostic des fenêtres — AXIOM")
        self.resize(980, 560)
        lay = QVBoxLayout(self)
        lay.addWidget(label("Liste des fenêtres visibles et score de correspondance avec Clash Royale. "
                            "Copiez le rapport pour le transmettre si la détection échoue.", "Muted",
                            wrap=True))
        det = ctx.detector.detect(ctx.config.capture.target_window) if ctx.detector else None
        windows = ctx.provider.list_windows() if ctx.provider else []
        t = QTableWidget(len(windows), 6)
        t.setHorizontalHeaderLabels(["Score", "Titre", "Processus", "Classe", "Taille client", "État"])
        t.verticalHeader().setVisible(False)
        t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        scores = {s.window.hwnd: s.score for s in (det.candidates if det else [])}
        prof = ctx.profile
        for i, w in enumerate(sorted(windows, key=lambda w: -(prof.score_window(w).score if prof else 0))):
            sc = prof.score_window(w).score if prof else scores.get(w.hwnd, 0)
            cw, ch = w.client_size
            state = "minimisée" if w.minimized else ("masquée" if w.cloaked else "visible")
            for j, v in enumerate((sc, w.title, w.process_name, w.class_name, f"{cw}×{ch}", state)):
                item = QTableWidgetItem(str(v))
                if det and det.game_window and w.hwnd == det.game_window.hwnd:
                    item.setForeground(Qt.GlobalColor.green)
                t.setItem(i, j, item)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        t.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(t, 1)
        if not windows:
            lay.addWidget(label("Aucune fenêtre listée (la détection nécessite Windows).", "Muted"))
        row = QHBoxLayout()
        b_copy = QPushButton("Copier le rapport")
        b_copy.setObjectName("Primary")
        b_close = QPushButton("Fermer")
        b_copy.clicked.connect(lambda: (QGuiApplication.clipboard().setText(diagnostic_report(ctx)),
                                        b_copy.setText("Rapport copié ✓")))
        b_close.clicked.connect(self.accept)
        row.addStretch(1)
        row.addWidget(b_copy)
        row.addWidget(b_close)
        lay.addLayout(row)


class _UpdateSignals(QObject):
    done = Signal(object)
    progress = Signal(int, int)
    downloaded = Signal(object, str)   # path or None, error message


class SettingsPage(Page):
    title = "Paramètres"
    subtitle = "Les modifications sont enregistrées avec « Enregistrer »."
    icon_name = "settings"
    key = "settings"

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self._update_signals = _UpdateSignals()
        self._update_signals.done.connect(self._update_done)
        self._update_signals.progress.connect(self._update_progress)
        self._update_signals.downloaded.connect(self._update_downloaded)
        self._update_info = None

        # --- game -----------------------------------------------------------------
        game = Card("Jeu", "Choisi au lancement d'AXIOM.")
        grow = QHBoxLayout()
        grow.addWidget(label(f"Jeu actuel : {ctx.profile.display_name if ctx.profile else '—'}"))
        self.chk_ask_game = QCheckBox("Demander le jeu à chaque lancement")
        self.chk_ask_game.setChecked(not ctx.config.interface.remember_game)
        self.chk_ask_game.toggled.connect(self._ask_game_changed)
        grow.addWidget(self.chk_ask_game)
        b_switch = QPushButton(icon("refresh", P.TEXT), " Changer de jeu (redémarre AXIOM)")
        b_switch.clicked.connect(self._switch_game)
        grow.addWidget(b_switch)
        grow.addStretch(1)
        game.body.addLayout(grow)
        self.body.addWidget(game)

        # --- Monster Hunter keys ---------------------------------------------------
        self.keys_editor = None
        if ctx.profile is not None and ctx.profile.id == "mhw":
            from ..components.key_bindings import BindingsEditor, shared_bindings
            keys = Card("Touches — Monster Hunter: World",
                        "Clavier et souris uniquement. Réglez ici les mêmes touches que dans le jeu "
                        "(Options → Commandes). Par défaut : commandes PC d'Iceborne (Shacknews) "
                        "en AZERTY. Touche Fin : arrêt immédiat de l'IA, même dans le jeu.")
            self.keys_editor = BindingsEditor(shared_bindings(ctx))
            keys.add(self.keys_editor)
            self.body.addWidget(keys)

        # --- capture --------------------------------------------------------------
        cap = Card("Capture")
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        form.setHorizontalSpacing(20)
        form.setVerticalSpacing(10)
        wrow = QHBoxLayout()
        self.window_combo = QComboBox()
        self.window_combo.setMinimumWidth(320)
        b_refresh = QPushButton(icon("refresh", P.TEXT), "")
        b_refresh.setToolTip("Actualiser la liste des fenêtres")
        b_refresh.clicked.connect(self._fill_windows)
        b_diag = QPushButton(icon("diagnostic", P.TEXT), " Diagnostic")
        b_diag.clicked.connect(lambda: DiagnosticDialog(self.ctx, self).exec())
        wrow.addWidget(self.window_combo, 1)
        wrow.addWidget(b_refresh)
        wrow.addWidget(b_diag)
        form.addRow("Fenêtre du jeu", wrow)
        self.method = QComboBox()
        for k, v in METHOD_LABELS.items():
            ok, why = BACKENDS[k].available() if k != "auto" else (True, "")
            self.method.addItem(v + ("" if ok else f" — indisponible ({why})"), k)
        form.addRow("Méthode de capture", self.method)
        self.fps = QSpinBox()
        self.fps.setRange(1, 60)
        self.fps.setSuffix(" images/s")
        form.addRow("Fréquence de capture", self.fps)
        self.freeze = QDoubleSpinBox()
        self.freeze.setRange(2, 600)
        self.freeze.setSuffix(" s")
        form.addRow("Alerte image figée après", self.freeze)
        self.reconnect = QDoubleSpinBox()
        self.reconnect.setRange(0.5, 60)
        self.reconnect.setSuffix(" s")
        form.addRow("Intervalle de reconnexion", self.reconnect)
        self.crop = QCheckBox("Capturer uniquement la zone de jeu (sans barre de titre)")
        form.addRow("", self.crop)
        self.cursor = QCheckBox("Inclure le curseur de la souris")
        form.addRow("", self.cursor)
        self.border = QCheckBox("Afficher la bordure de capture Windows (WGC)")
        form.addRow("", self.border)
        cap.body.addLayout(form)
        self.body.addWidget(cap)

        # --- analysis / models ------------------------------------------------------
        an = Card("Analyse et modèles", "Fréquence d'analyse du modèle d'écrans. Les options GPU "
                  "et threads sont réservées aux futurs modèles de détection (non utilisées).")
        f2 = QFormLayout()
        f2.setHorizontalSpacing(20)
        self.afps = QSpinBox()
        self.afps.setRange(1, 30)
        self.afps.setSuffix(" analyses/s")
        f2.addRow("Fréquence d'analyse", self.afps)
        self.gpu = QCheckBox("Utiliser l'accélération GPU si disponible (repli CPU sinon)")
        f2.addRow("GPU", self.gpu)
        gpu_info = ctx.sysmon.gpu_status if ctx.sysmon else "non détecté"
        f2.addRow("", label(f"GPU détecté : {gpu_info}", "Dim", wrap=True))
        self.threads = QSpinBox()
        self.threads.setRange(0, 64)
        self.threads.setSpecialValueText("Automatique")
        f2.addRow("Threads CPU", self.threads)
        f2.addRow("Modèles", label(f"Dossier : {ctx.paths.models_dir}\nAucun modèle entraîné n'est "
                                   f"fourni pour l'instant.", "Muted", wrap=True))
        an.body.addLayout(f2)
        self.body.addWidget(an)

        # --- logging / interface / updates --------------------------------------------
        misc = Card("Journal, interface et mises à jour")
        f3 = QFormLayout()
        f3.setHorizontalSpacing(20)
        self.level = QComboBox()
        for k, v in (("DEBUG", "Détaillé (DEBUG)"), ("INFO", "Normal (INFO)"),
                     ("WARNING", "Avertissements et erreurs uniquement")):
            self.level.addItem(v, k)
        f3.addRow("Niveau de détail des journaux", self.level)
        self.lang = QComboBox()
        self.lang.addItem("Français", "fr")
        self.lang.setToolTip("D'autres langues pourront être ajoutées ultérieurement.")
        f3.addRow("Langue", self.lang)
        self.theme = QComboBox()
        self.theme.addItem("AXIOM Dark (noir et violet)", "axiom-dark")
        f3.addRow("Thème", self.theme)
        self.splash = QCheckBox("Afficher l'animation de démarrage")
        f3.addRow("Démarrage", self.splash)
        urow = QHBoxLayout()
        self.check_updates = QCheckBox("Vérifier au démarrage")
        self.b_update = QPushButton(icon("refresh", P.TEXT), " Vérifier maintenant")
        self.b_update.clicked.connect(self.check_updates_now)
        urow.addWidget(self.check_updates)
        urow.addWidget(self.b_update)
        self.b_download = QPushButton(icon("download", P.TEXT), " Télécharger et installer")
        self.b_download.setObjectName("Primary")
        self.b_download.setVisible(False)
        self.b_download.clicked.connect(self.download_update)
        urow.addWidget(self.b_download)
        urow.addStretch(1)
        f3.addRow("Mises à jour", urow)
        self.update_label = label("Les mises à jour sont téléchargées depuis GitHub Releases, "
                                  "vérifiées (SHA-256) puis installées uniquement après votre accord.",
                                  "Dim", wrap=True)
        f3.addRow("", self.update_label)
        misc.body.addLayout(f3)
        self.body.addWidget(misc)

        # --- paths --------------------------------------------------------------------
        paths = Card("Emplacements")
        for title, p in (("Configuration", ctx.paths.config_dir), ("Données", ctx.paths.data_dir),
                         ("Journaux", ctx.paths.logs_dir)):
            r = QHBoxLayout()
            r.addWidget(label(f"{title} : {p}", "Muted"), 1)
            b = QPushButton(icon("folder", P.TEXT), "")
            b.clicked.connect(lambda _=False, p=p: QDesktopServices.openUrl(QUrl.fromLocalFile(str(p))))
            r.addWidget(b)
            paths.body.addLayout(r)
        self.body.addWidget(paths)

        actions = QHBoxLayout()
        b_reset = QPushButton("Restaurer les paramètres par défaut")
        b_reset.setObjectName("Danger")
        b_reset.clicked.connect(self._reset)
        self.b_save = QPushButton(icon("save", P.TEXT), " Enregistrer")
        self.b_save.setObjectName("Primary")
        self.b_save.clicked.connect(self.save)
        self.saved_label = label("", "Dim")
        actions.addWidget(b_reset)
        actions.addStretch(1)
        actions.addWidget(self.saved_label)
        actions.addWidget(self.b_save)
        self.body.addLayout(actions)
        self.body.addStretch(1)
        self.load()

    # -- data binding ------------------------------------------------------------------
    def _fill_windows(self) -> None:
        current = self.ctx.config.capture.target_window
        self.window_combo.clear()
        self.window_combo.addItem("Automatique (recommandé)", "auto")
        titles = []
        if self.ctx.provider is not None:
            try:
                titles = sorted({w.title for w in self.ctx.provider.list_windows() if w.title})
            except Exception as exc:
                log.warning("Liste des fenêtres indisponible : %s", exc)
        if current != "auto" and current not in titles:
            titles.insert(0, current)
        for t in titles:
            self.window_combo.addItem(t, t)
        idx = self.window_combo.findData(current)
        self.window_combo.setCurrentIndex(max(0, idx))

    def _select(self, combo: QComboBox, value) -> None:
        idx = combo.findData(value)
        combo.setCurrentIndex(max(0, idx))

    def load(self) -> None:
        c = self.ctx.config
        self._fill_windows()
        self._select(self.method, c.capture.method)
        self.fps.setValue(c.capture.target_fps)
        self.freeze.setValue(c.capture.freeze_threshold_s)
        self.reconnect.setValue(c.capture.reconnect_interval_s)
        self.crop.setChecked(c.capture.crop_to_client)
        self.cursor.setChecked(c.capture.capture_cursor)
        self.border.setChecked(c.capture.draw_border)
        self.afps.setValue(c.analysis.analysis_fps)
        self.gpu.setChecked(c.analysis.use_gpu)
        self.threads.setValue(c.analysis.cpu_threads)
        self._select(self.level, c.logging.level)
        self.splash.setChecked(c.interface.splash_enabled)
        self.check_updates.setChecked(c.updates.check_on_startup)

    def save(self) -> None:
        c = self.ctx.config
        before = (c.capture.method, c.capture.target_window, c.capture.crop_to_client,
                  c.capture.capture_cursor, c.capture.draw_border)
        c.capture.target_window = self.window_combo.currentData() or "auto"
        c.capture.method = self.method.currentData()
        c.capture.target_fps = self.fps.value()
        c.capture.freeze_threshold_s = self.freeze.value()
        c.capture.reconnect_interval_s = self.reconnect.value()
        c.capture.crop_to_client = self.crop.isChecked()
        c.capture.capture_cursor = self.cursor.isChecked()
        c.capture.draw_border = self.border.isChecked()
        c.analysis.analysis_fps = self.afps.value()
        c.analysis.use_gpu = self.gpu.isChecked()
        c.analysis.cpu_threads = self.threads.value()
        c.logging.level = self.level.currentData()
        c.interface.splash_enabled = self.splash.isChecked()
        c.updates.check_on_startup = self.check_updates.isChecked()
        try:
            self.ctx.save_config()
        except OSError as exc:
            log.error("Enregistrement des paramètres impossible : %s", exc)
            self.saved_label.setText("Échec de l'enregistrement (voir le Journal)")
            return
        set_verbosity(c.logging.level)
        after = (c.capture.method, c.capture.target_window, c.capture.crop_to_client,
                 c.capture.capture_cursor, c.capture.draw_border)
        if after != before and self.ctx.capture and self.ctx.capture.running:
            self.ctx.capture.restart()
            log.info("Capture relancée avec les nouveaux paramètres.")
        log.info("Paramètres enregistrés.")
        self.saved_label.setText("Paramètres enregistrés ✓")

    def _reset(self) -> None:
        if QMessageBox.question(self, "Restaurer les paramètres",
                                "Rétablir tous les paramètres par défaut ?\n"
                                "Vos données (historique, captures) ne sont pas supprimées.") \
                != QMessageBox.StandardButton.Yes:
            return
        self.ctx.config_store.reset()
        self.ctx.bus.publish("config.changed")
        set_verbosity(self.ctx.config.logging.level)
        self.load()
        if self.ctx.capture and self.ctx.capture.running:
            self.ctx.capture.restart()
        self.saved_label.setText("Paramètres par défaut restaurés ✓")

    # -- updates -------------------------------------------------------------------------
    def check_updates_now(self, ask: bool = False) -> None:
        from ...updater.checker import check_latest
        self._ask_update = ask
        self.b_update.setEnabled(False)
        self.update_label.setText("Vérification en cours…")
        threading.Thread(target=lambda: self._update_signals.done.emit(check_latest()),
                         name="axiom-update-check", daemon=True).start()

    def _update_done(self, info) -> None:
        self.b_update.setEnabled(True)
        color = {"available": P.SUCCESS, "error": P.WARNING}.get(info.status, P.TEXT_MUTED)
        self._update_info = info
        can = info.status == "available" and bool(info.installer_url) and sys.platform == "win32"
        self.b_download.setVisible(can)
        extra = ""
        if info.status == "available" and not can:
            extra = "\nTéléchargez-la depuis la page GitHub Releases."
        self.update_label.setText(info.message + extra)
        self.update_label.setStyleSheet(f"color: {color};")
        log.info("Mises à jour : %s", info.message)
        if can and getattr(self, "_ask_update", False):
            self._ask_update = False
            ans = QMessageBox.question(
                self, "Mise à jour disponible",
                f"{info.message}\n\nTélécharger, vérifier et installer maintenant ?\n"
                "(Vos paramètres et données sont conservés.)")
            if ans == QMessageBox.StandardButton.Yes:
                self.download_update()

    def download_update(self) -> None:
        from ...updater.downloader import UpdateError, download_update
        info = self._update_info
        if info is None:
            return
        self.b_download.setEnabled(False)
        self.update_label.setText("Téléchargement en cours…")
        folder = self.ctx.paths.data_dir / "updates"

        def work():
            try:
                path = download_update(info.installer_url, info.sums_url, folder,
                                       progress=lambda d, t: self._update_signals.progress.emit(d, t))
                self._update_signals.downloaded.emit(path, "")
            except (UpdateError, OSError) as exc:
                self._update_signals.downloaded.emit(None, str(exc))
            except Exception as exc:  # noqa: BLE001
                self._update_signals.downloaded.emit(None, f"Erreur inattendue : {exc}")

        threading.Thread(target=work, name="axiom-update-download", daemon=True).start()

    def _update_progress(self, done: int, total: int) -> None:
        mb = done / 1e6
        self.update_label.setText(f"Téléchargement : {mb:.1f} Mo" + (f" / {total / 1e6:.1f} Mo" if total else ""))

    def _update_downloaded(self, path, error: str) -> None:
        self.b_download.setEnabled(True)
        if path is None:
            self.update_label.setText(f"Mise à jour impossible : {error}")
            self.update_label.setStyleSheet(f"color: {P.ERROR};")
            log.error("Mise à jour impossible : %s", error)
            return
        self.update_label.setText(f"Installateur vérifié (SHA-256) : {path}")
        answer = QMessageBox.question(
            self, "Installer la mise à jour",
            f"La version {self._update_info.latest} a été téléchargée et vérifiée.\n\n"
            "AXIOM va se fermer et lancer l'installateur. Vos paramètres et données sont conservés.\n\n"
            "Installer maintenant ?")
        if answer != QMessageBox.StandardButton.Yes:
            self.update_label.setText(f"Installation reportée. Installateur conservé : {path}")
            return
        from ...updater.downloader import UpdateError, launch_installer
        try:
            launch_installer(path)
        except (UpdateError, OSError) as exc:
            self.update_label.setText(f"Lancement de l'installateur impossible : {exc}")
            return
        log.info("Installateur lancé, fermeture d'AXIOM.")
        self.window().close()

    def _ask_game_changed(self, on: bool) -> None:
        self.ctx.config.interface.remember_game = not on
        self.ctx.save_config()

    def _switch_game(self) -> None:
        pages = getattr(self.window(), "pages", {})
        tasks = pages.get("automation") or pages.get("hunt")
        if tasks is not None and getattr(tasks, "_runner", None) is not None:
            QMessageBox.information(self, "Changer de jeu", "Arrêtez d'abord l'automatisation en cours.")
            return
        self.ctx.config.interface.remember_game = False
        self.ctx.save_config()
        self.ctx.options["restart"] = True
        log.info("Changement de jeu : redémarrage d'AXIOM.")
        self.window().close()

    def on_shown(self) -> None:
        self.saved_label.setText("")
