"""Automatisation page: the real-game routines available for the chosen game.

Clash Royale: crown farm by voluntary defeats. AFK Arena: nothing yet (the
screens must first be learnt from the user's captures).
"""

from __future__ import annotations

import logging
import threading
import time

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QHeaderView, QMessageBox, QPushButton,
                               QSpinBox, QTableWidget, QTableWidgetItem)

from ...core.logging import TASK
from ..components.widgets import Banner, Card, Page, label
from ..icons import icon
from ..themes import palette as P

log = logging.getLogger("axiom.ui.automation")

TASK_NAMES = {"crown_farm": "Farm de couronnes", "free_offer": "Offre gratuite (ancienne version)"}


def make_table(headers: list[str], stretch_last: bool = True) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    t.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
    t.setWordWrap(True)
    h = t.horizontalHeader()
    for i in range(len(headers)):
        h.setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
    if stretch_last:
        h.setSectionResizeMode(len(headers) - 1, QHeaderView.ResizeMode.Stretch)
    return t


def fill_table(t: QTableWidget, rows: list[list]) -> None:
    t.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            t.setItem(r, c, QTableWidgetItem(str(v)))
    t.resizeRowsToContents()
    t.setMinimumHeight(min(420, 40 + 30 * max(1, len(rows))))


class _ActionSignals(QObject):
    event = Signal(str)
    finished = Signal(object)


class AutomationPage(Page):
    title = "Automatisation"
    subtitle = "Actions dans le jeu réel, sur autorisation, pour le jeu choisi au lancement."
    icon_name = "tasks"
    key = "automation"

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self._runner = None
        self._runner_kind = ""
        self._act_rows: list[list] = []
        self._signals = _ActionSignals()
        self._signals.event.connect(self._act_event)
        self._signals.finished.connect(self._act_finished)
        prof = ctx.profile
        autos = tuple(getattr(prof, "automations", ()) or ())
        name = prof.display_name if prof else "—"

        safety = Card("Règles de sécurité (permanentes)")
        for text in ("Aucun achat avec de l'argent réel, aucune dépense de gemmes.",
                     "Rien n'est cliqué tant que « Autoriser les actions dans le jeu réel » n'est pas coché.",
                     "Arrêt immédiat : touche Échap, mouvement de la souris, bouton « Arrêter » ou Ctrl+Maj+X.",
                     "Durée et nombre d'actions limités ; « Tester » montre ce qui est reconnu sans cliquer."):
            safety.add(label(f"✓  {text}", wrap=True))
        row = QHBoxLayout()
        self.chk_real = QCheckBox("Autoriser les actions dans le jeu réel")
        self.chk_real.setChecked(ctx.config.actions.real_enabled)
        self.chk_real.toggled.connect(self._toggle_real)
        row.addWidget(self.chk_real)
        row.addStretch(1)
        safety.body.addLayout(row)
        self.body.addWidget(safety)

        self.b_test = self.b_run = self.b_stop = None
        if "crown_farm" in autos:
            self._build_farm()
        else:
            self.body.addWidget(Banner(
                f"Aucune automatisation n'existe encore pour {name}. Les écrans et les boutons du jeu "
                "doivent d'abord être appris à partir de vos captures (page Vision : enregistrez des "
                "captures et étiquetez-les). Rien ne sera cliqué dans ce jeu pour l'instant.",
                "info", f"{name} : en préparation"))

        logc = Card("Déroulement")
        self.act_status = label("", "Muted", wrap=True)
        logc.add(self.act_status)
        self.act_log = make_table(["Heure", "Étape"])
        logc.add(self.act_log)
        self.body.addWidget(logc)

        hist = Card("Historique des automatisations")
        self.hist_table = make_table(["Date", "Tâche", "Mode", "Résultat", "Détail"])
        hist.add(self.hist_table)
        self.body.addWidget(hist)
        self.body.addStretch(1)
        self._refresh()

    # -- Clash Royale: crown farm -------------------------------------------------------
    def _build_farm(self) -> None:
        a = self.ctx.config.actions
        card = Card("Farm de couronnes (défaites volontaires)",
                    "AXIOM touche « Combat », ne joue aucune carte, attend l'écran de fin, touche "
                    "« Rejouer », et revient au salon avec « OK » toutes les N parties. Les boutons sont "
                    "reconnus seuls sur l'image.")
        card.add(label("⚠  Chaque défaite coûte des trophées (environ −27 par partie) et donne une "
                       "victoire gratuite à l'adversaire. Les couronnes viennent du bonus du jeu. "
                       "Contraire aux conditions de Supercell : risque de sanction du compte.",
                       "Muted", wrap=True)).setStyleSheet(f"color: {P.WARNING};")
        row = QHBoxLayout()
        row.addWidget(label("Nombre de parties :", "Muted"))
        self.farm_games = QSpinBox()
        self.farm_games.setRange(1, 50)
        self.farm_games.setValue(a.farm_games)
        self.farm_games.valueChanged.connect(self._farm_settings)
        row.addWidget(self.farm_games)
        row.addWidget(label("Retour au salon toutes les", "Muted"))
        self.farm_lobby = QSpinBox()
        self.farm_lobby.setRange(1, 50)
        self.farm_lobby.setValue(a.farm_lobby_every)
        self.farm_lobby.valueChanged.connect(self._farm_settings)
        row.addWidget(self.farm_lobby)
        row.addWidget(label("parties", "Muted"))
        row.addStretch(1)
        card.body.addLayout(row)
        row2 = QHBoxLayout()
        self.b_test = QPushButton(icon("search", P.TEXT), " Tester (sans cliquer)")
        self.b_run = QPushButton(icon("play", P.TEXT), " Lancer le farm")
        self.b_run.setObjectName("Primary")
        self.b_stop = QPushButton(icon("stop", P.TEXT), " Arrêter")
        self.b_test.clicked.connect(lambda: self.run_real(dry=True))
        self.b_run.clicked.connect(lambda: self.run_real(dry=False))
        self.b_stop.clicked.connect(self.stop_real)
        for b in (self.b_test, self.b_run, self.b_stop):
            row2.addWidget(b)
        row2.addStretch(1)
        card.body.addLayout(row2)
        self.body.addWidget(card)

    def _farm_settings(self) -> None:
        self.ctx.config.actions.farm_games = self.farm_games.value()
        self.ctx.config.actions.farm_lobby_every = self.farm_lobby.value()
        self.ctx.save_config()

    # -- common --------------------------------------------------------------------------
    def _refresh(self) -> None:
        running = self._runner is not None
        if self.b_test is not None:
            self.b_test.setEnabled(not running)
            self.b_run.setEnabled(not running and self.ctx.config.actions.real_enabled)
            self.b_stop.setEnabled(running)
        if not running and not self.act_status.text().startswith("Résultat"):
            self.act_status.setText("Démarrez la capture du jeu (Accueil), puis « Tester ». Le test "
                                    "montre ce qu'AXIOM reconnaît sans rien cliquer.")

    def _toggle_real(self, on: bool) -> None:
        if on:
            ans = QMessageBox.warning(
                self, "Actions dans le jeu réel",
                "AXIOM va pouvoir cliquer dans le jeu à votre place.\n\nCe type d'automatisation est "
                "contraire aux conditions d'utilisation de l'éditeur du jeu : votre compte peut être "
                "suspendu ou banni.\n\nAXIOM ne dépense jamais de gemmes ni d'argent.\n\nActiver quand même ?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if ans != QMessageBox.StandardButton.Yes:
                self.chk_real.blockSignals(True)
                self.chk_real.setChecked(False)
                self.chk_real.blockSignals(False)
                return
        self.ctx.config.actions.real_enabled = on
        self.ctx.save_config()
        log.log(TASK, "Actions dans le jeu réel %s.", "AUTORISÉES" if on else "désactivées")
        self._refresh()

    def _frames(self):
        cap = self.ctx.capture
        if cap is None or not cap.running:
            return None, None
        st = cap.status()
        if st.test_source:
            return None, None
        _seq, frame, _ts = cap.latest()
        return frame, st.window

    @staticmethod
    def _rects(window):
        try:
            from ...capture import win32
            return win32.client_rect_screen(window.hwnd), win32.window_rect(window.hwnd)
        except Exception:  # noqa: BLE001
            return getattr(window, "client_rect", None), getattr(window, "rect", None)

    def run_real(self, dry: bool, kind: str = "crown_farm") -> None:
        from ...actions.input import ActionError, DryRunInput, WinInput
        from ...games.clash_royale.farm import CrownFarmRunner
        if self._runner is not None:
            return
        frame, _window = self._frames()
        if frame is None:
            self.act_status.setText("Aucune image du jeu : démarrez la capture depuis l'Accueil "
                                    "(la source de test ne compte pas).")
            return
        if not dry and not self.ctx.config.actions.real_enabled:
            return
        try:
            backend = DryRunInput() if dry else WinInput()
        except ActionError as exc:
            self.act_status.setText(str(exc))
            return
        self._act_rows = []
        self._runner = CrownFarmRunner(self._frames, backend, self._rects,
                                       on_event=self._signals.event.emit,
                                       scroll_method=self.ctx.config.actions.scroll_method,
                                       games=self.farm_games.value(), lobby_every=self.farm_lobby.value(),
                                       classifier=self.ctx.classifier)
        self._runner_kind = kind
        self.act_status.setText("Mode test : aucun clic envoyé…" if dry else
                                "En cours… (Échap ou bouger la souris pour arrêter)")
        self._refresh()
        runner = self._runner
        threading.Thread(target=lambda: self._signals.finished.emit(runner.run()),
                         name="axiom-real-actions", daemon=True).start()

    def stop_real(self) -> None:
        if self._runner is not None:
            self._runner.cancel.set()

    def _act_event(self, text: str) -> None:
        self._act_rows.insert(0, [time.strftime("%H:%M:%S"), text])
        fill_table(self.act_log, self._act_rows[:60])

    def _act_finished(self, rep) -> None:
        self._runner = None
        mode = "test" if rep.dry_run else "jeu réel"
        self.act_status.setText(f"Résultat ({mode}) : {rep.outcome}"
                                + (f" — {rep.error}" if rep.error else "")
                                + f" · {len(rep.clicks)} clic(s){' simulé(s)' if rep.dry_run else ''} "
                                  f"en {rep.duration_s:.1f} s")
        if self.ctx.db is not None:
            try:
                self.ctx.db.add_task_event(self._runner_kind, "test" if rep.dry_run else "real",
                                           rep.outcome, f"parties={rep.count} | " + " | ".join(rep.steps))
            except Exception:  # noqa: BLE001
                log.exception("Historique non enregistré")
        self._refresh_history()
        self._refresh()

    def _refresh_history(self) -> None:
        if self.ctx.db is None:
            return
        rows = [[time.strftime("%d/%m %H:%M:%S", time.localtime(e["ts"])),
                 TASK_NAMES.get(e["task_id"], e["task_id"]),
                 {"test": "test", "real": "jeu réel"}.get(e["environment"], e["environment"]),
                 e["state"], (e["detail"] or "")[:300]]
                for e in self.ctx.db.task_events(50)]
        fill_table(self.hist_table, rows)

    def on_shown(self) -> None:
        self._refresh_history()
        self._refresh()
