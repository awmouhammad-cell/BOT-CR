"""Deck, Stratégie and Tâches quotidiennes pages.

Their engines are not implemented in V0.1. The pages show the real structure,
the settings that already persist (strategy style, task categories, budget,
safety rules) and say explicitly that no data is produced yet.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QSpinBox, QVBoxLayout)

from ...core.config import TASK_CATEGORIES
from ...core.logging import STRATEGY, TASK
from ..components.widgets import Card, Page, StatTile, label, planned_banner
from ..themes import palette as P

log = logging.getLogger("axiom.ui.planned")


class DeckPage(Page):
    title = "Deck"
    subtitle = "Reconnaissance automatique du deck actif et analyse de sa composition."
    icon_name = "deck"
    key = "deck"

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self.body.addWidget(planned_banner(
            "V0.2", "Reconnaissance des 8 cartes (images, noms, coûts en élixir, niveaux, évolutions, "
                    "cartes améliorables), base de connaissances locale des cartes et analyse du deck."))
        slots = Card("Deck actif", "Aucun deck reconnu. Vous n'aurez pas à le saisir : il sera "
                     "identifié automatiquement à partir des captures.")
        grid = QGridLayout()
        grid.setSpacing(12)
        for i in range(8):
            f = QFrame()
            f.setFixedSize(112, 140)
            f.setStyleSheet(f"QFrame {{ border: 1px dashed {P.BORDER_STRONG}; border-radius: 12px; "
                            f"background: rgba(255,255,255,0.02); }}")
            lay = QVBoxLayout(f)
            q = QLabel("?")
            q.setAlignment(Qt.AlignmentFlag.AlignCenter)
            q.setStyleSheet(f"border: none; color: {P.TEXT_DIM}; font-size: 26pt; font-weight: 700;")
            t = QLabel(f"Carte {i + 1}\nnon reconnue")
            t.setAlignment(Qt.AlignmentFlag.AlignCenter)
            t.setStyleSheet(f"border: none; color: {P.TEXT_DIM}; font-size: 8pt;")
            lay.addWidget(q, 1)
            lay.addWidget(t)
            grid.addWidget(f, i // 4, i % 4)
        slots.body.addLayout(grid)
        self.body.addWidget(slots)

        row = QHBoxLayout()
        for title, sub in (("Coût moyen", "—"), ("Type de deck", "—"),
                           ("Cartes améliorables", "—"), ("Synergies", "—")):
            row.addWidget(StatTile(title, "—", "aucune donnée"))
        self.body.addLayout(row)
        analysis = Card("Forces et faiblesses")
        analysis.add(label("Aucune analyse : nécessite la reconnaissance du deck (V0.2) et le moteur "
                           "stratégique (V0.4).", "Muted", wrap=True))
        self.body.addWidget(analysis)
        self.body.addStretch(1)


STYLE_LABELS = {
    "balanced": ("Équilibré", "Compromis entre défense et attaque."),
    "defensive": ("Défensif", "Priorité à la protection des tours et aux échanges positifs."),
    "aggressive": ("Agressif", "Pression constante sur les tours adverses."),
    "counter": ("Contre-attaque", "Défendre efficacement puis contre-attaquer avec les survivants."),
    "economy": ("Économie d'élixir", "Avantage d'élixir avant tout."),
    "adaptive": ("Adaptatif", "Ajuste le style selon le deck adverse estimé."),
}


class StrategyPage(Page):
    title = "Stratégie"
    subtitle = "Analyse de la situation, recommandations et explication des décisions."
    icon_name = "strategy"
    key = "strategy"

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self.body.addWidget(planned_banner(
            "V0.4", "Moteur de décision à base de règles, de scores et de priorités, avec une "
                    "explication pour chaque décision et un niveau de confiance. Les décisions "
                    "autonomes seront exécutées uniquement dans le simulateur (V0.6)."))
        style = Card("Style stratégique", "Préférence enregistrée dès maintenant ; elle sera "
                     "utilisée par le moteur stratégique.")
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

        row = QHBoxLayout()
        for title, text in (("Situation actuelle", "Aucune analyse en cours."),
                            ("Priorités défensives", "—"), ("Opportunités offensives", "—"),
                            ("Gestion de l'élixir", "—")):
            c = Card(title)
            c.add(label(text, "Muted", wrap=True))
            row.addWidget(c)
        self.body.addLayout(row)
        hist = Card("Historique des décisions", "Chaque décision sera listée ici avec son "
                    "explication et son niveau de confiance.")
        hist.add(label("Aucune décision enregistrée.", "Dim"))
        self.body.addWidget(hist)
        self.body.addStretch(1)

    def _style_changed(self, button) -> None:
        key = button.property("style_key")
        self.ctx.config.strategy.style = key
        self.ctx.save_config()
        log.log(STRATEGY, "Style stratégique sélectionné : %s", STYLE_LABELS[key][0])


TASK_LABELS = {
    "daily_gift": "Cadeau gratuit quotidien", "rewards": "Récompenses disponibles",
    "chests": "Coffres disponibles", "missions": "Missions", "events": "Événements",
    "pass": "Récompenses du pass", "upgrades": "Améliorations de cartes",
}


class TasksPage(Page):
    title = "Tâches quotidiennes"
    subtitle = "Détection des tâches et récompenses, avec guidage dans le jeu réel."
    icon_name = "tasks"
    key = "tasks"

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self.body.addWidget(planned_banner(
            "V0.5", "Reconnaissance de la boutique, du cadeau quotidien, des coffres, missions, "
                    "événements, pass et améliorations. Dans le jeu réel, AXIOM affichera les tâches "
                    "et vous guidera ; le workflow autonome sera testé uniquement en simulation."))

        safety = Card("Règles de sécurité (permanentes)")
        for text in ("Aucun achat avec de l'argent réel — jamais.",
                     "Aucune dépense de gemmes sans votre autorisation explicite.",
                     "Confirmation obligatoire pour toute dépense de ressources du jeu."):
            safety.add(label(f"✓  {text}", wrap=True))
        brow = QHBoxLayout()
        brow.addWidget(label("Budget d'or maximal par jour pour les améliorations :", "Muted"))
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

        tasks = Card("Catégories", "Activez ou désactivez la surveillance de chaque catégorie. "
                     "L'état restera « État inconnu » tant que la reconnaissance n'existe pas.")
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(8)
        for col, h in enumerate(("Catégorie", "Surveillance", "État", "Dernière vérification")):
            grid.addWidget(label(h, "StatTitle"), 0, col)
        self.checks: dict[str, QCheckBox] = {}
        for row, key in enumerate(TASK_CATEGORIES, start=1):
            grid.addWidget(label(TASK_LABELS[key]), row, 0)
            cb = QCheckBox("Activée")
            cb.setChecked(ctx.config.tasks.enabled_categories.get(key, True))
            cb.toggled.connect(lambda on, k=key: self._toggle(k, on))
            self.checks[key] = cb
            grid.addWidget(cb, row, 1)
            grid.addWidget(label("État inconnu", "Dim"), row, 2)
            grid.addWidget(label("jamais", "Dim"), row, 3)
        grid.setColumnStretch(0, 1)
        tasks.body.addLayout(grid)
        self.body.addWidget(tasks)
        hist = Card("Historique des tâches")
        hist.add(label("Aucune tâche exécutée ou vérifiée.", "Dim"))
        self.body.addWidget(hist)
        self.body.addStretch(1)

    def _toggle(self, key: str, on: bool) -> None:
        self.ctx.config.tasks.enabled_categories[key] = on
        self.ctx.save_config()
        log.log(TASK, "Catégorie « %s » %s.", TASK_LABELS[key], "activée" if on else "désactivée")

    def _budget_changed(self, value: int) -> None:
        self.ctx.config.tasks.gold_budget = value
        self.ctx.save_config()
