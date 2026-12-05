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

TASK_NAMES = {"crown_farm": "Farm de couronnes", "afk_campaign": "Campagne AFK Arena",
              "afk_daily": "Récompenses gratuites AFK Arena", "free_offer": "Offre gratuite (ancienne version)"}


def _crown_farm(frames, backend, rects, params, **k):
    from ...games.clash_royale.farm import CrownFarmRunner
    return CrownFarmRunner(frames, backend, rects, games=params["farm_games"],
                           lobby_every=params["farm_lobby_every"], **k)


def _afk_campaign(frames, backend, rects, params, **k):
    from ...games.afk_arena.routines import CampaignRunner
    k.pop("classifier", None)
    return CampaignRunner(frames, backend, rects, stages=params["afk_stages"],
                          retries=params["afk_retries"], unknown_dir=params.get("unknown_dir"), **k)


def _afk_daily(frames, backend, rects, params, **k):
    from ...games.afk_arena.routines import DailyRewardsRunner
    k.pop("classifier", None)
    return DailyRewardsRunner(frames, backend, rects, **k)


# key -> title, description, warning, [(config field, label, min, max, suffix)], run label, factory
SPECS = {
    "crown_farm": (
        "Farm de couronnes (défaites volontaires)",
        "AXIOM touche « Combat », ne joue aucune carte, attend l'écran de fin, touche « Rejouer », et "
        "revient au salon avec « OK » toutes les N parties. Les boutons sont reconnus seuls sur l'image.",
        "⚠  Chaque défaite coûte des trophées (environ −27 par partie) et donne une victoire gratuite à "
        "l'adversaire. Les couronnes viennent du bonus du jeu. Contraire aux conditions de Supercell : "
        "risque de sanction du compte.",
        [("farm_games", "Nombre de parties :", 1, 50, ""),
         ("farm_lobby_every", "Retour au salon toutes les", 1, 50, " parties")],
        "Lancer le farm", _crown_farm),
    "afk_campaign": (
        "Campagne : avancer automatiquement (contre l'ordinateur)",
        "AXIOM suit des règles simples (liste ci-dessous) : il touche le bouton qui correspond à l'écran "
        "affiché, et ne s'arrête pas sur un écran inhabituel. Les écrans inconnus sont enregistrés sur "
        "votre PC (dossier de données, datasets/afk_arena/inconnus) pour être appris ensuite.",
        "⚠  Automatiser des clics est contraire aux conditions de Lilith Games : risque de sanction du compte.",
        [("afk_stages", "Paliers à gagner :", 1, 200, ""),
         ("afk_retries", "Arrêter après N défaites de suite (0 = jamais) :", 0, 50, "")],
        "Lancer la campagne", _afk_campaign),
    "afk_daily": (
        "Récompenses gratuites du jour",
        "Depuis l'onglet Campagne : coffre AFK (« Récupérer »), récompense rapide GRATUITE, e-mails "
        "(« Tout récupérer »), cœurs d'amitié (« Envoyer et Recevoir »). Toute option qui affiche des "
        "diamants est refusée : AXIOM touche « Fermer ».",
        "⚠  Automatiser des clics est contraire aux conditions de Lilith Games : risque de sanction du compte.",
        [], "Récupérer maintenant", _afk_daily),
}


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

        self.buttons: dict[str, tuple[QPushButton, QPushButton, QPushButton]] = {}
        self.spins: dict[str, QSpinBox] = {}
        for key in autos:
            if key in SPECS:
                self._build_card(key)
        if not self.buttons:
            self.body.addWidget(Banner(
                f"Aucune automatisation n'existe encore pour {name}. Les écrans et les boutons du jeu "
                "doivent d'abord être appris à partir de vos captures. Rien ne sera cliqué dans ce jeu.",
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

    def _build_card(self, key: str) -> None:
        title, desc, warning, params, run_label, _factory = SPECS[key]
        a = self.ctx.config.actions
        card = Card(title, desc)
        card.add(label(warning, "Muted", wrap=True)).setStyleSheet(f"color: {P.WARNING};")
        if key == "afk_campaign":
            from ...games.afk_arena.routines import CAMPAIGN_RULES, UNKNOWN_RULE
            card.add(label("Règles du bot (dans l'ordre) :", "Muted"))
            for i, (_k, _a, text) in enumerate(CAMPAIGN_RULES, 1):
                card.add(label(f"  {i}. {text}", "Dim", wrap=True))
            card.add(label(f"  {len(CAMPAIGN_RULES) + 1}. {UNKNOWN_RULE}", "Dim", wrap=True))
        if params:
            row = QHBoxLayout()
            for field, text, lo, hi, suffix in params:
                row.addWidget(label(text, "Muted"))
                sp = QSpinBox()
                sp.setRange(lo, hi)
                sp.setValue(int(getattr(a, field)))
                if suffix:
                    sp.setSuffix(suffix)
                sp.valueChanged.connect(lambda v, f=field: self._param_changed(f, v))
                self.spins[field] = sp
                row.addWidget(sp)
            row.addStretch(1)
            card.body.addLayout(row)
        row2 = QHBoxLayout()
        b_test = QPushButton(icon("search", P.TEXT), " Tester (sans cliquer)")
        b_run = QPushButton(icon("play", P.TEXT), f" {run_label}")
        b_run.setObjectName("Primary")
        b_stop = QPushButton(icon("stop", P.TEXT), " Arrêter")
        b_test.clicked.connect(lambda: self.run_real(dry=True, kind=key))
        b_run.clicked.connect(lambda: self.run_real(dry=False, kind=key))
        b_stop.clicked.connect(self.stop_real)
        for b in (b_test, b_run, b_stop):
            row2.addWidget(b)
        row2.addStretch(1)
        card.body.addLayout(row2)
        self.buttons[key] = (b_test, b_run, b_stop)
        self.body.addWidget(card)

    def _param_changed(self, field: str, value: int) -> None:
        setattr(self.ctx.config.actions, field, int(value))
        self.ctx.save_config()

    # -- common --------------------------------------------------------------------------
    def _refresh(self) -> None:
        running = self._runner is not None
        for b_test, b_run, b_stop in self.buttons.values():
            b_test.setEnabled(not running)
            b_run.setEnabled(not running and self.ctx.config.actions.real_enabled)
            b_stop.setEnabled(running)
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

    def run_real(self, dry: bool, kind: str = "") -> None:
        from ...actions.input import ActionError, DryRunInput, WinInput
        kind = kind or next(iter(self.buttons), "")
        if self._runner is not None or kind not in SPECS:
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
        a = self.ctx.config.actions
        params = {f: int(getattr(a, f)) for f in ("farm_games", "farm_lobby_every", "afk_stages", "afk_retries")}
        params["unknown_dir"] = self.ctx.paths.dataset_dir / "afk_arena" / "inconnus"
        self._runner = SPECS[kind][5](self._frames, backend, self._rects, params,
                                      on_event=self._signals.event.emit, scroll_method=a.scroll_method,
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
                                           rep.outcome, f"nombre={rep.count} | " + " | ".join(rep.steps))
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
