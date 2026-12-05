"""Deck, Stratégie and Tâches quotidiennes pages.

Everything shown here comes from code that really runs: the card knowledge
base, the deck analysis rules, the strategy engine executed in the
independent simulator, and the task manager executed in the simulated game.
Nothing here reads or acts on the real game.
"""

from __future__ import annotations

import logging
import random
import threading
import time

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QGridLayout, QHBoxLayout,
                               QHeaderView, QMessageBox, QProgressBar, QPushButton, QSpinBox,
                               QTableWidget, QTableWidgetItem)

from ... import __version__
from ...core.config import DEFAULT_DECK
from ...core.logging import STRATEGY, TASK
from ...games.clash_royale.knowledge import default_knowledge
from ...intelligence.deck import analyze_deck, validate_deck
from ..components.widgets import Banner, Card, Page, StatTile, label
from ..icons import icon
from ..themes import palette as P

log = logging.getLogger("axiom.ui.game")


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


def fill_table(t: QTableWidget, rows: list[list], colors: dict[int, str] | None = None) -> None:
    t.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            item = QTableWidgetItem(str(v))
            if colors and r in colors and c == 0:
                item.setForeground(Qt.GlobalColor.white)
            t.setItem(r, c, item)
    t.resizeRowsToContents()
    t.setMinimumHeight(min(420, 40 + 30 * max(1, len(rows))))


# ======================================================================================
class DeckPage(Page):
    title = "Deck"
    subtitle = "Composition et analyse du deck utilisé par le simulateur."
    icon_name = "deck"
    key = "deck"

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self.kb = default_knowledge()
        self.body.addWidget(Banner(
            "La lecture automatique du deck depuis l'écran du jeu n'est pas encore disponible. "
            "Choisissez vos 8 cartes ci-dessous : elles servent à l'analyse et au simulateur.",
            "info", "Deck choisi manuellement"))

        pick = Card("Vos 8 cartes", f"Base de connaissances locale : {len(self.kb.cards)} cartes "
                    "(coûts et rôles publics ; à vérifier après chaque équilibrage du jeu).")
        grid = QGridLayout()
        grid.setSpacing(10)
        self.combos: list[QComboBox] = []
        for i in range(8):
            cb = QComboBox()
            for c in self.kb.all():
                cb.addItem(f"{c.label}  ·  {c.elixir} élixir", c.id)
            self.combos.append(cb)
            grid.addWidget(cb, i // 4, i % 4)
        pick.body.addLayout(grid)
        row = QHBoxLayout()
        self.b_save = QPushButton(icon("save", P.TEXT), " Enregistrer et analyser")
        self.b_save.setObjectName("Primary")
        self.b_save.clicked.connect(self.save_deck)
        b_reset = QPushButton("Deck d'exemple")
        b_reset.clicked.connect(lambda: self.set_deck(list(DEFAULT_DECK)))
        row.addWidget(self.b_save)
        row.addWidget(b_reset)
        row.addStretch(1)
        pick.body.addLayout(row)
        self.status = label("", "Muted", wrap=True)
        pick.add(self.status)
        self.body.addWidget(pick)

        tiles = QHBoxLayout()
        self.t_avg = StatTile("Coût moyen")
        self.t_cycle = StatTile("Cycle de 4 cartes")
        self.t_arch = StatTile("Archétype")
        self.t_wc = StatTile("Conditions de victoire")
        for t in (self.t_avg, self.t_cycle, self.t_arch, self.t_wc):
            tiles.addWidget(t)
        self.body.addLayout(tiles)

        cols = QHBoxLayout()
        self.c_strong = Card("Forces")
        self.c_weak = Card("Faiblesses")
        self.c_syn = Card("Synergies et remarques")
        for c in (self.c_strong, self.c_weak, self.c_syn):
            cols.addWidget(c, 1)
        self.body.addLayout(cols)
        self.body.addWidget(label("Analyse par règles à partir des rôles des cartes : ce n'est pas une "
                                  "mesure de performance dans le jeu réel.", "Dim", wrap=True))
        self.body.addStretch(1)
        self.set_deck(list(ctx.config.strategy.deck))
        for cb in self.combos:
            cb.currentIndexChanged.connect(self.refresh)

    def deck(self) -> list[str]:
        return [cb.currentData() for cb in self.combos]

    def set_deck(self, ids: list[str]) -> None:
        for cb, cid in zip(self.combos, ids):
            i = cb.findData(cid)
            if i >= 0:
                cb.setCurrentIndex(i)
        self.refresh()

    def save_deck(self) -> None:
        ids = self.deck()
        problems = validate_deck(ids, self.kb)
        if problems:
            self.status.setText(" ".join(problems))
            self.status.setStyleSheet(f"color: {P.WARNING};")
            return
        self.ctx.config.strategy.deck = ids
        self.ctx.save_config()
        self.status.setText("Deck enregistré ✓ (utilisé par le simulateur et la page Stratégie)")
        self.status.setStyleSheet(f"color: {P.SUCCESS};")
        log.log(STRATEGY, "Deck enregistré : %s", ", ".join(self.kb.get(c).label for c in ids))
        self.refresh()

    def _fill(self, card: Card, items: list[str], empty: str) -> None:
        for w in getattr(card, "_items", []):
            card.body.removeWidget(w)
            w.deleteLater()
        card._items = [card.add(label(("•  " + text) if items else text, "Muted" if items else "Dim",
                                      wrap=True)) for text in items or [empty]]

    def refresh(self) -> None:
        ids = self.deck()
        problems = validate_deck(ids, self.kb)
        if problems:
            for t in (self.t_avg, self.t_cycle, self.t_arch, self.t_wc):
                t.set("—", "deck incomplet")
            self.status.setText(" ".join(problems))
            self.status.setStyleSheet(f"color: {P.WARNING};")
            for c in (self.c_strong, self.c_weak, self.c_syn):
                self._fill(c, [], "—")
            return
        if ids != list(self.ctx.config.strategy.deck):
            self.status.setText("Modifications non enregistrées.")
            self.status.setStyleSheet(f"color: {P.TEXT_MUTED};")
        r = analyze_deck(ids, self.kb)
        self.t_avg.set(f"{r.avg_cost:.1f}", "élixir par carte")
        self.t_cycle.set(str(r.cycle_cost), "élixir (4 moins chères)")
        self.t_arch.set(r.archetype, r.archetype_note[:60] + ("…" if len(r.archetype_note) > 60 else ""))
        self.t_wc.set(str(len(r.win_conditions)), ", ".join(r.win_conditions) or "aucune")
        self._fill(self.c_strong, r.strengths, "Aucune force particulière détectée.")
        self._fill(self.c_weak, r.weaknesses, "Aucune faiblesse évidente détectée.")
        self._fill(self.c_syn, r.synergies + r.warnings, "Aucune synergie détectée.")



# ======================================================================================
STYLE_LABELS = {
    "balanced": ("Équilibré", "Compromis entre défense et attaque."),
    "defensive": ("Défensif", "Priorité à la protection des tours et aux échanges positifs."),
    "aggressive": ("Agressif", "Pression constante sur les tours adverses."),
    "counter": ("Contre-attaque", "Défendre efficacement puis contre-attaquer avec les survivants."),
    "economy": ("Économie d'élixir", "Avantage d'élixir avant tout."),
    "adaptive": ("Adaptatif", "Ajuste le style selon le deck adverse estimé."),
}
KIND_LABELS = {"defense": "Défense", "spell": "Sort", "attack": "Attaque", "support": "Soutien",
               "cycle": "Cycle", "wait": "Attente"}


class _SimSignals(QObject):
    progress = Signal(int, int, str)
    finished = Signal(object, str)


class StrategyPage(Page):
    title = "Stratégie"
    subtitle = "Moteur de décision par règles et scores, évalué dans le simulateur indépendant."
    icon_name = "strategy"
    key = "strategy"

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self._signals = _SimSignals()
        self._signals.progress.connect(self._on_progress)
        self._signals.finished.connect(self._on_finished)
        self._cancel = threading.Event()
        self._busy = False

        self.body.addWidget(Banner(
            "Le moteur stratégique fonctionne et explique chacune de ses décisions, mais il ne joue "
            "que dans le simulateur d'AXIOM (arène simplifiée, statistiques approximatives). Il ne "
            "joue jamais dans le vrai jeu, et ses résultats en simulation ne prédisent pas vos "
            "résultats réels.", "info", "Exécution en simulation uniquement"))

        style = Card("Style stratégique")
        grid = QGridLayout()
        grid.setSpacing(10)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        for i, (key, (name, desc)) in enumerate(STYLE_LABELS.items()):
            b = QPushButton(f"{name}\n{desc}")
            b.setCheckable(True)
            b.setMinimumHeight(64)
            b.setStyleSheet(
                f"QPushButton {{ text-align: left; padding: 10px 14px; }}"
                f"QPushButton:checked {{ border: 1px solid {P.PRIMARY}; "
                f"background: rgba(139,92,246,0.18); }}")
            b.setChecked(ctx.config.strategy.style == key)
            b.setProperty("style_key", key)
            self.group.addButton(b)
            grid.addWidget(b, i // 3, i % 3)
        self.group.buttonClicked.connect(self._style_changed)
        style.body.addLayout(grid)
        self.body.addWidget(style)

        ev = Card("Évaluation en simulation", "Joue des parties complètes entre AXIOM (votre deck, "
                  "page Deck) et un adversaire de référence. Résultats enregistrés dans Statistiques.")
        row = QHBoxLayout()
        row.addWidget(label("Adversaire :", "Muted"))
        self.opponent = QComboBox()
        from ...simulation.evaluate import OPPONENT_LABELS
        for k, v in OPPONENT_LABELS.items():
            self.opponent.addItem(v, k)
        self.opponent.setCurrentIndex(max(0, self.opponent.findData(ctx.config.simulation.opponent)))
        row.addWidget(self.opponent)
        row.addWidget(label("Parties :", "Muted"))
        self.matches = QSpinBox()
        self.matches.setRange(1, 500)
        self.matches.setValue(ctx.config.simulation.max_matches)
        row.addWidget(self.matches)
        self.b_eval = QPushButton(icon("play", P.TEXT), " Lancer l'évaluation")
        self.b_eval.setObjectName("Primary")
        self.b_eval.clicked.connect(self.start_evaluation)
        self.b_match = QPushButton(icon("strategy", P.TEXT), " Partie commentée")
        self.b_match.clicked.connect(lambda: self.start_evaluation(commented=True))
        self.b_cancel = QPushButton(icon("stop", P.TEXT), " Annuler")
        self.b_cancel.setEnabled(False)
        self.b_cancel.clicked.connect(self._cancel.set)
        for b in (self.b_eval, self.b_match, self.b_cancel):
            row.addWidget(b)
        row.addStretch(1)
        ev.body.addLayout(row)
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        ev.add(self.progress)
        self.result = label("Aucune évaluation lancée pendant cette session.", "Muted", wrap=True)
        ev.add(self.result)
        self.body.addWidget(ev)

        tiles = QHBoxLayout()
        self.t_rate = StatTile("Victoires (simulation)")
        self.t_score = StatTile("V / D / N")
        self.t_dur = StatTile("Durée moyenne")
        self.t_ms = StatTile("Temps de décision")
        for t in (self.t_rate, self.t_score, self.t_dur, self.t_ms):
            tiles.addWidget(t)
        self.body.addLayout(tiles)

        hist = Card("Décisions expliquées", "Décisions d'AXIOM pendant la dernière partie commentée "
                    "(ou la première partie de la dernière évaluation).")
        self.table = make_table(["Temps", "Type", "Carte", "Confiance", "Explication"])
        hist.add(self.table)
        self.body.addWidget(hist)
        self.body.addStretch(1)

    def _style_changed(self, button) -> None:
        key = button.property("style_key")
        self.ctx.config.strategy.style = key
        self.ctx.save_config()
        log.log(STRATEGY, "Style stratégique sélectionné : %s", STYLE_LABELS[key][0])

    # -- evaluation ------------------------------------------------------------------------
    def start_evaluation(self, commented: bool = False) -> None:
        if self._busy:
            return
        from ...simulation.evaluate import evaluate
        style = self.ctx.config.strategy.style
        opponent = self.opponent.currentData()
        n = 1 if commented else self.matches.value()
        deck = list(self.ctx.config.strategy.deck)
        problems = validate_deck(deck)
        if problems:
            self.result.setText("Deck invalide (page Deck) : " + " ".join(problems))
            return
        self.ctx.config.simulation.opponent = opponent
        if not commented:
            self.ctx.config.simulation.max_matches = n
        self.ctx.save_config()
        self._busy = True
        self._cancel.clear()
        for b in (self.b_eval, self.b_match):
            b.setEnabled(False)
        self.b_cancel.setEnabled(True)
        self.progress.setVisible(True)
        self.progress.setRange(0, n)
        self.progress.setValue(0)
        seed = random.randrange(1_000_000)
        log.log(STRATEGY, "Évaluation en simulation : style %s contre %s, %d partie(s)",
                STYLE_LABELS[style][0], self.opponent.currentText(), n)

        def work():
            try:
                ev = evaluate(style, opponent, n, deck=deck, seed=seed,
                              progress=lambda i, tot, r: self._signals.progress.emit(
                                  i, tot, {0: "victoire", 1: "défaite"}.get(r.winner, "égalité")),
                              cancel=self._cancel.is_set)
                self._signals.finished.emit(ev, "")
            except Exception as exc:  # noqa: BLE001 - reported in the UI and the journal
                log.exception("Évaluation en simulation interrompue")
                self._signals.finished.emit(None, str(exc))

        threading.Thread(target=work, name="axiom-sim-eval", daemon=True).start()

    def _on_progress(self, i: int, total: int, last: str) -> None:
        self.progress.setValue(i)
        self.result.setText(f"Partie {i}/{total} terminée ({last})…")

    def _on_finished(self, ev, error: str) -> None:
        self._busy = False
        for b in (self.b_eval, self.b_match):
            b.setEnabled(True)
        self.b_cancel.setEnabled(False)
        self.progress.setVisible(False)
        if ev is None:
            self.result.setText(f"Erreur pendant la simulation : {error}")
            self.result.setStyleSheet(f"color: {P.ERROR};")
            return
        self.result.setStyleSheet("")
        s = ev.summary(__version__)
        if not ev.results:
            self.result.setText("Évaluation annulée avant la première partie.")
            return
        if self.ctx.db is not None:
            try:
                self.ctx.db.add_sim_run(s, ev.match_rows())
            except Exception as exc:  # noqa: BLE001
                log.error("Résultats de simulation non enregistrés : %s", exc)
        self.show_summary(s, ev)
        first = ev.results[0]
        rows = [[f"{d['t']:.1f} s", KIND_LABELS.get(d["kind"], d["kind"]),
                 default_knowledge().get(d["card"]).label if d["card"] in default_knowledge() else d["card"],
                 f"{d['confidence']:.0%}", d["explanation"]] for d in first.decisions]
        fill_table(self.table, rows)
        msg = (f"{s['matches']} partie(s) en {ev.elapsed_s:.1f} s{' (annulée)' if ev.cancelled else ''} : "
               f"{s['wins']} victoire(s), {s['losses']} défaite(s), {s['draws']} égalité(s) "
               f"contre « {self.opponent.currentText()} ».")
        self.result.setText(msg)
        log.log(STRATEGY, "Évaluation terminée : %s", msg)

    def show_summary(self, s: dict, ev=None) -> None:
        rate = s.get("win_rate")
        self.t_rate.set(f"{rate:.0%}" if rate is not None else "—", f"sur {s['matches']} partie(s)",
                        P.SUCCESS if rate and rate >= 0.5 else None)
        self.t_score.set(f"{s['wins']} / {s['losses']} / {s['draws']}", "victoires / défaites / nuls")
        self.t_dur.set(f"{s['avg_duration_s']:.0f} s" if s["avg_duration_s"] else "—", "temps simulé")
        self.t_ms.set(f"{s['avg_decision_ms']:.2f} ms" if s["avg_decision_ms"] is not None else "—",
                      f"max {s['max_decision_ms']:.1f} ms" if s["max_decision_ms"] is not None else "")


# ======================================================================================
class _ActionSignals(QObject):
    event = Signal(str)
    finished = Signal(object)


class TasksPage(Page):
    title = "Tâches quotidiennes"
    subtitle = "Liste guidée pour le jeu réel ; exécution automatique uniquement dans le jeu simulé."
    icon_name = "tasks"
    key = "tasks"

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        from ...tasks.manager import TaskManager
        self._manager_cls = TaskManager

        self.body.addWidget(Banner(
            "Par défaut, AXIOM ne clique jamais dans le vrai jeu : il donne la liste des tâches à "
            "suivre et peut les exécuter dans un jeu simulé. Une seule action réelle existe, "
            "désactivée par défaut : récupérer l'offre gratuite de la boutique, reconnue "
            "automatiquement.", "info", "Actions dans le jeu réel : sur autorisation"))

        safety = Card("Règles de sécurité (permanentes)")
        for text in ("Aucun achat avec de l'argent réel — jamais.",
                     "Aucune dépense de gemmes : l'action est bloquée dans le code.",
                     "Confirmation obligatoire et budget d'or pour toute amélioration."):
            safety.add(label(f"✓  {text}", wrap=True))
        brow = QHBoxLayout()
        brow.addWidget(label("Budget d'or maximal pour les améliorations :", "Muted"))
        self.budget = QSpinBox()
        self.budget.setRange(0, 10_000_000)
        self.budget.setSingleStep(1000)
        self.budget.setValue(ctx.config.tasks.gold_budget)
        self.budget.setSuffix(" or")
        self.budget.valueChanged.connect(self._budget_changed)
        brow.addWidget(self.budget)
        brow.addStretch(1)
        safety.body.addLayout(brow)
        self.body.addWidget(safety)

        manual = Card("Jeu réel : liste à suivre", "Cochez au fur et à mesure (non enregistré).")
        self.manual_box = manual
        self.body.addWidget(manual)

        sim = Card("Jeu simulé : exécution automatique",
                   "Un faux client (boutique, coffres, missions, événements, pass, cartes) avec des "
                   "récompenses tirées au hasard et des écrans de chargement aléatoires.")
        row = QHBoxLayout()
        self.b_run = QPushButton(icon("play", P.TEXT), " Exécuter les tâches en simulation")
        self.b_run.setObjectName("Primary")
        self.b_run.clicked.connect(self.run_simulation)
        row.addWidget(self.b_run)
        row.addStretch(1)
        sim.body.addLayout(row)
        self.sim_info = label("", "Muted", wrap=True)
        sim.add(self.sim_info)
        self.sim_table = make_table(["Tâche", "Activée", "État", "Tentatives", "Détail"])
        sim.add(self.sim_table)
        self.body.addWidget(sim)
        self._build_real_actions()

        hist = Card("Historique des tâches")
        self.hist_table = make_table(["Date", "Tâche", "État", "Détail"])
        hist.add(self.hist_table)
        self.body.addWidget(hist)
        self.body.addStretch(1)
        self._build_manual()

    def _manager(self, confirm=None):
        return self._manager_cls(dict(self.ctx.config.tasks.enabled_categories),
                                 self.ctx.config.tasks.gold_budget, confirm,
                                 list(self.ctx.config.strategy.deck), self.ctx.db)

    def _build_manual(self) -> None:
        lay = self.manual_box.body
        m = self._manager()
        for t in m.tasks:
            enabled = self.ctx.config.tasks.enabled_categories.get(t.category, True)
            cb = QCheckBox(f"{t.name}" + ("" if enabled else "  (désactivée)"))
            cb.setChecked(False)
            cb.setEnabled(enabled)
            cb.toggled.connect(lambda on, t=t: on and log.log(TASK, "Jeu réel — fait par l'utilisateur : %s",
                                                               t.name))
            self.manual_box.add(cb)
            self.manual_box.add(label("    " + "  →  ".join(t.manual_steps), "Dim", wrap=True))
        en = QHBoxLayout()
        en.addWidget(label("Catégories surveillées :", "Muted"))
        for t in m.tasks:
            c = QCheckBox(t.name.split(" ")[0] if len(t.name) > 22 else t.name)
            c.setChecked(self.ctx.config.tasks.enabled_categories.get(t.category, True))
            c.toggled.connect(lambda on, k=t.category: self._toggle(k, on))
            en.addWidget(c)
        en.addStretch(1)
        lay.addLayout(en)

    def _toggle(self, key: str, on: bool) -> None:
        self.ctx.config.tasks.enabled_categories[key] = on
        self.ctx.save_config()
        log.log(TASK, "Catégorie « %s » %s.", key, "activée" if on else "désactivée")

    def _budget_changed(self, value: int) -> None:
        self.ctx.config.tasks.gold_budget = value
        self.ctx.save_config()

    def _confirm(self, text: str) -> bool:
        ans = QMessageBox.question(self, "Confirmer la dépense (jeu simulé)",
                                   text + "\n\nCette dépense concerne uniquement le jeu simulé.")
        return ans == QMessageBox.StandardButton.Yes

    # -- real game actions (opt-in) -------------------------------------------------------
    def _build_real_actions(self) -> None:
        self._act_signals = _ActionSignals()
        self._act_signals.event.connect(self._act_event)
        self._act_signals.finished.connect(self._act_finished)
        self._runner = None
        card = Card("Jeu réel : récupérer l'offre gratuite de la boutique (facultatif)",
                    "AXIOM reconnaît seul le bouton Magasin, descend jusqu'à « Affaires du jour » et "
                    "touche la première offre seulement si elle n'est pas récupérée et n'affiche aucun "
                    "prix en or ou en gemmes. Arrêt : touche Échap, ou bougez la souris.")
        card.add(label("⚠  Automatiser des clics dans Clash Royale est contraire aux conditions de "
                       "Supercell : votre compte peut être sanctionné. Vous en prenez le risque.",
                       "Muted", wrap=True)).setStyleSheet(f"color: {P.WARNING};")
        row = QHBoxLayout()
        self.chk_real = QCheckBox("Autoriser les actions dans le jeu réel")
        self.chk_real.setChecked(self.ctx.config.actions.real_enabled)
        self.chk_real.toggled.connect(self._toggle_real)
        row.addWidget(self.chk_real)
        row.addWidget(label("Défilement :", "Muted"))
        self.scroll_combo = QComboBox()
        self.scroll_combo.addItem("Glisser (comme un doigt)", "drag")
        self.scroll_combo.addItem("Molette de la souris", "wheel")
        self.scroll_combo.setCurrentIndex(max(0, self.scroll_combo.findData(self.ctx.config.actions.scroll_method)))
        self.scroll_combo.currentIndexChanged.connect(self._scroll_changed)
        row.addWidget(self.scroll_combo)
        row.addStretch(1)
        card.body.addLayout(row)
        row2 = QHBoxLayout()
        self.b_test = QPushButton(icon("search", P.TEXT), " Tester (sans cliquer)")
        self.b_real = QPushButton(icon("play", P.TEXT), " Récupérer le gratuit maintenant")
        self.b_real.setObjectName("Primary")
        self.b_stop = QPushButton(icon("stop", P.TEXT), " Arrêter")
        self.b_stop.setEnabled(False)
        self.b_test.clicked.connect(lambda: self.run_real(dry=True))
        self.b_real.clicked.connect(lambda: self.run_real(dry=False))
        self.b_stop.clicked.connect(self.stop_real)
        for b in (self.b_test, self.b_real, self.b_stop):
            row2.addWidget(b)
        row2.addStretch(1)
        card.body.addLayout(row2)
        self.act_status = label("", "Muted", wrap=True)
        card.add(self.act_status)
        self.act_log = make_table(["Heure", "Étape"])
        card.add(self.act_log)
        self._act_rows: list[list] = []
        self.body.addWidget(card)
        self._build_farm()
        self._refresh_real()

    def _build_farm(self) -> None:
        card = Card("Jeu réel : farm de couronnes par défaites volontaires (facultatif)",
                    "AXIOM touche « Combat », ne joue aucune carte, attend l'écran de fin, touche "
                    "« Rejouer », et revient au salon avec « OK » toutes les N parties. Les boutons sont "
                    "reconnus seuls sur l'image. Arrêt : touche Échap, bougez la souris, ou « Arrêter ».")
        card.add(label("⚠  Chaque défaite coûte des trophées (environ −27 par partie) et donne une "
                       "victoire gratuite à l'adversaire. Les couronnes gagnées dépendent du jeu (bonus de "
                       "couronnes), pas d'AXIOM. Contraire aux conditions de Supercell : risque de "
                       "sanction du compte.", "Muted", wrap=True)).setStyleSheet(f"color: {P.WARNING};")
        row = QHBoxLayout()
        row.addWidget(label("Nombre de parties :", "Muted"))
        self.farm_games = QSpinBox()
        self.farm_games.setRange(1, 50)
        self.farm_games.setValue(5)
        row.addWidget(self.farm_games)
        row.addWidget(label("Retour au salon toutes les", "Muted"))
        self.farm_lobby = QSpinBox()
        self.farm_lobby.setRange(1, 50)
        self.farm_lobby.setValue(5)
        row.addWidget(self.farm_lobby)
        row.addWidget(label("parties", "Muted"))
        row.addStretch(1)
        card.body.addLayout(row)
        row2 = QHBoxLayout()
        self.b_farm_test = QPushButton(icon("search", P.TEXT), " Tester (sans cliquer)")
        self.b_farm = QPushButton(icon("play", P.TEXT), " Lancer le farm")
        self.b_farm.setObjectName("Primary")
        self.b_farm_stop = QPushButton(icon("stop", P.TEXT), " Arrêter")
        self.b_farm_test.clicked.connect(lambda: self.run_real(dry=True, kind="crown_farm"))
        self.b_farm.clicked.connect(lambda: self.run_real(dry=False, kind="crown_farm"))
        self.b_farm_stop.clicked.connect(self.stop_real)
        for b in (self.b_farm_test, self.b_farm, self.b_farm_stop):
            row2.addWidget(b)
        row2.addStretch(1)
        card.body.addLayout(row2)
        card.add(label("Le journal et le résultat s'affichent dans la carte ci-dessus "
                       "(« offre gratuite »). Cochez d'abord « Autoriser les actions dans le jeu réel ».",
                       "Dim", wrap=True))
        self.body.addWidget(card)

    def _refresh_real(self) -> None:
        running = self._runner is not None
        allowed = self.ctx.config.actions.real_enabled
        self.b_test.setEnabled(not running)
        self.b_real.setEnabled(not running and allowed)
        self.b_stop.setEnabled(running)
        if hasattr(self, "b_farm"):
            self.b_farm_test.setEnabled(not running)
            self.b_farm.setEnabled(not running and allowed)
            self.b_farm_stop.setEnabled(running)
        if not running and not self.act_status.text().startswith("Résultat"):
            self.act_status.setText("Démarrez la capture du jeu (Accueil), puis « Tester ». Le test "
                                    "montre ce qu'AXIOM reconnaît sans rien cliquer.")

    def _toggle_real(self, on: bool) -> None:
        if on:
            ans = QMessageBox.warning(
                self, "Actions dans le jeu réel",
                "AXIOM va pouvoir cliquer dans Clash Royale à votre place (offre gratuite de la "
                "boutique, farm de couronnes par défaites volontaires).\n\nCe type d'automatisation est contraire aux conditions "
                "d'utilisation de Supercell : votre compte peut être suspendu ou banni.\n\n"
                "AXIOM ne dépense jamais de gemmes ni d'argent.\n\nActiver quand même ?",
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
        self._refresh_real()

    def _scroll_changed(self) -> None:
        self.ctx.config.actions.scroll_method = self.scroll_combo.currentData()
        self.ctx.save_config()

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

    def run_real(self, dry: bool, kind: str = "free_offer") -> None:
        from ...actions.input import ActionError, DryRunInput, WinInput
        from ...games.clash_royale.farm import CrownFarmRunner
        from ...games.clash_royale.shop import FreeOfferRunner
        if self._runner is not None:
            return
        frame, window = self._frames()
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
        common = dict(on_event=self._act_signals.event.emit,
                      scroll_method=self.ctx.config.actions.scroll_method)
        if kind == "crown_farm":
            self._runner = CrownFarmRunner(self._frames, backend, self._rects,
                                           games=self.farm_games.value(),
                                           lobby_every=self.farm_lobby.value(),
                                           classifier=getattr(self.ctx, "classifier", None), **common)
        else:
            self._runner = FreeOfferRunner(self._frames, backend, self._rects, **common)
        self._runner_kind = kind
        self.act_status.setText("Mode test : aucun clic envoyé…" if dry else
                                "En cours… (Échap ou bouger la souris pour arrêter)")
        self._refresh_real()
        runner = self._runner
        threading.Thread(target=lambda: self._act_signals.finished.emit(runner.run()),
                         name="axiom-real-actions", daemon=True).start()

    def stop_real(self) -> None:
        if self._runner is not None:
            self._runner.cancel.set()

    def _act_event(self, text: str) -> None:
        self._act_rows.insert(0, [time.strftime("%H:%M:%S"), text])
        fill_table(self.act_log, self._act_rows[:40])

    def _act_finished(self, rep) -> None:
        self._runner = None
        mode = "test" if rep.dry_run else "jeu réel"
        self.act_status.setText(f"Résultat ({mode}) : {rep.outcome}"
                                + (f" — {rep.error}" if rep.error else "")
                                + f" · {len(rep.clicks)} clic(s){' simulé(s)' if rep.dry_run else ''} "
                                  f"en {rep.duration_s:.1f} s")
        if self.ctx.db is not None:
            try:
                self.ctx.db.add_task_event(getattr(self, "_runner_kind", "free_offer"), "test" if rep.dry_run else "real", rep.outcome,
                                           " | ".join(rep.steps)[:2000])
            except Exception:  # noqa: BLE001
                log.exception("Historique non enregistré")
        self._refresh_history()
        self._refresh_real()

    def run_simulation(self) -> None:
        from ...tasks.simgame import SimCard, SimGameState, SimulatedGame
        rng = random.Random(time.time_ns())
        state = SimGameState(
            gold=rng.randrange(2000, 40000, 100), gems=rng.randrange(0, 500),
            daily_gift_available=rng.random() < 0.8, free_chests_ready=rng.randrange(0, 4),
            missions_claimable=rng.randrange(0, 3), event_reward_available=rng.random() < 0.5,
            pass_reward_available=rng.random() < 0.5)
        kb = default_knowledge()
        for cid in set(self.ctx.config.strategy.deck) | set(rng.sample([c.id for c in kb.all()], 6)):
            lvl = rng.randrange(6, 13)
            need = 2 ** (lvl - 5)
            state.cards[cid] = SimCard(cid, lvl, rng.randrange(0, need * 2), need, 100 * 2 ** (lvl - 6))
        game = SimulatedGame(seed=rng.randrange(10 ** 6), state=state, flaky=0.1)
        gold0, gems0 = state.gold, state.gems
        m = self._manager(self._confirm)
        results = m.run_all(game)
        rows = []
        for t in sorted(m.tasks, key=lambda t: t.priority):
            detail = next((d for tid, _, d in reversed(m.history) if tid == t.id), "")
            rows.append([t.name, "oui" if m.enabled.get(t.category, True) else "non", t.state_label,
                         t.attempts, detail])
        fill_table(self.sim_table, rows)
        self.sim_info.setText(
            f"Or simulé : {gold0} → {state.gold} (dépensé : {game.spent['gold']}, budget : "
            f"{m.gold_budget}). Gemmes simulées : {gems0} → {state.gems} (dépensées : "
            f"{game.spent['gems']}). Actions envoyées au jeu simulé : {len(game.log)}.")
        log.log(TASK, "Tâches exécutées dans le jeu simulé : %s",
                ", ".join(f"{k}={v}" for k, v in results.items()))
        self._refresh_history()

    def _refresh_history(self) -> None:
        if self.ctx.db is None:
            return
        rows = [[time.strftime("%d/%m %H:%M:%S", time.localtime(e["ts"])), e["task_id"], e["state"],
                 e["detail"] or ""] for e in self.ctx.db.task_events(50)]
        fill_table(self.hist_table, rows)

    def on_shown(self) -> None:
        self._refresh_history()
        self._refresh_real()
