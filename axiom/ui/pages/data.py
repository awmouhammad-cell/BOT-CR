"""Statistiques and Mémoire pages (real data from SQLite only)."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QHeaderView,
                               QMessageBox, QPushButton, QTableWidget, QTableWidgetItem)

from ...core.logging import MEMORY
from ..components.widgets import Banner, Card, Page, Sparkline, StatTile, fmt_duration, label
from ..icons import icon
from ..themes import palette as P

log = logging.getLogger("axiom.memory.ui")


def _ts(v) -> str:
    return time.strftime("%d/%m/%Y %H:%M:%S", time.localtime(v)) if v else "—"


class StatsPage(Page):
    title = "Statistiques"
    subtitle = "Mesures réelles enregistrées par AXIOM. Rien n'est estimé ni inventé."
    icon_name = "stats"
    key = "stats"

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        grid = QGridLayout()
        grid.setSpacing(12)
        self.tiles = {
            "app_sessions": StatTile("Sessions AXIOM"),
            "total_runtime_s": StatTile("Temps d'utilisation"),
            "capture_sessions": StatTile("Sessions de capture"),
            "frames_captured": StatTile("Images capturées"),
            "avg_capture_fps": StatTile("FPS moyen de capture"),
            "dataset_captures": StatTile("Images du dataset"),
            "errors": StatTile("Erreurs enregistrées"),
            "warnings": StatTile("Avertissements"),
        }
        for i, t in enumerate(self.tiles.values()):
            grid.addWidget(t, i // 4, i % 4)
        self.body.addLayout(grid)

        live = Card("Session en cours", "Graphiques en direct (survolez une courbe pour lire une valeur).")
        row = QHBoxLayout()
        self.chart_fps = Sparkline("FPS de capture", "FPS", color=P.PRIMARY)
        self.chart_cpu = Sparkline("CPU (AXIOM)", "%", color=P.SECONDARY)
        self.chart_ram = Sparkline("RAM (AXIOM)", "Mo", color="#2DD4BF")
        for c in (self.chart_fps, self.chart_cpu, self.chart_ram):
            row.addWidget(c)
        live.body.addLayout(row)
        self.body.addWidget(live)

        self.body.addWidget(label("Simulation (arène simplifiée d'AXIOM — pas le jeu réel)", "SectionTitle"))
        sgrid = QGridLayout()
        sgrid.setSpacing(12)
        self.sim_tiles = {
            "matches": StatTile("Parties simulées"),
            "win_rate": StatTile("Taux de victoire simulé"),
            "score": StatTile("V / D / N"),
            "avg_duration_s": StatTile("Durée moyenne simulée"),
            "avg_decision_ms": StatTile("Temps moyen de décision"),
            "model": StatTile("Précision du modèle d'écrans"),
        }
        for i, t in enumerate(self.sim_tiles.values()):
            sgrid.addWidget(t, i // 3, i % 3)
        self.body.addLayout(sgrid)
        from .game import make_table
        cards = Card("Performance par carte (simulation)",
                     "Taux de victoire des parties simulées où AXIOM a joué la carte au moins une fois.")
        self.card_table = make_table(["Carte", "Parties", "Victoires", "Taux"])
        cards.add(self.card_table)
        runs = Card("Évaluations récentes")
        self.runs_table = make_table(["Date", "Style", "Adversaire", "Parties", "V / D / N", "Taux",
                                      "Décision moy."])
        runs.add(self.runs_table)
        row2 = QHBoxLayout()
        row2.addWidget(cards, 1)
        row2.addWidget(runs, 2)
        self.body.addLayout(row2)

        pending = Card("Statistiques non disponibles")
        for text in ("Parties réelles analysées et leur durée : nécessite la reconnaissance des combats.",
                     "Performances par deck dans le jeu réel : nécessite la lecture des parties réelles."):
            pending.add(label(f"•  {text}", "Muted", wrap=True))
        self.body.addWidget(pending)
        self.body.addStretch(1)
        self._next_db = 0.0

    def on_shown(self) -> None:
        self._next_db = 0.0
        self.on_tick()

    def on_tick(self) -> None:
        if time.monotonic() < self._next_db:
            return
        self._next_db = time.monotonic() + 2.0
        db = self.ctx.db
        if db is None:
            for t in self.tiles.values():
                t.set("—", "base de données indisponible")
            return
        s = db.stats()
        self.tiles["app_sessions"].set(str(s["app_sessions"]))
        self.tiles["total_runtime_s"].set(fmt_duration(s["total_runtime_s"]))
        self.tiles["capture_sessions"].set(str(s["capture_sessions"]))
        self.tiles["frames_captured"].set(f"{s['frames_captured']:,}".replace(",", " "),
                                          "sessions terminées")
        fps = s["avg_capture_fps"]
        self.tiles["avg_capture_fps"].set(f"{fps:.1f}" if fps else "—", "sessions terminées")
        self.tiles["dataset_captures"].set(str(s["dataset_captures"]),
                                           f"+ {s['manual_captures']} capture(s) manuelle(s)")
        self.tiles["errors"].set(str(s["errors"]), color=P.ERROR if s["errors"] else None)
        self.tiles["warnings"].set(str(s["warnings"]), color=P.WARNING if s["warnings"] else None)
        self._refresh_sim(db)

    def _refresh_sim(self, db) -> None:
        from ...games.clash_royale.knowledge import default_knowledge
        from .game import STYLE_LABELS, fill_table
        from ...simulation.evaluate import OPPONENT_LABELS
        kb = default_knowledge()
        s = db.sim_summary()
        t = self.sim_tiles
        t["matches"].set(str(s["matches"]), f"{s['runs']} évaluation(s)")
        wr = s["win_rate"]
        t["win_rate"].set(f"{wr:.0%}" if wr is not None else "—", "simulation uniquement")
        t["score"].set(f"{s['wins']} / {s['losses']} / {s['draws']}")
        t["avg_duration_s"].set(f"{s['avg_duration_s']:.0f} s" if s["avg_duration_s"] else "—")
        t["avg_decision_ms"].set(f"{s['avg_decision_ms']:.2f} ms" if s["avg_decision_ms"] is not None else "—",
                                 f"max {s['max_decision_ms']:.1f} ms" if s["max_decision_ms"] is not None else "")
        clf = self.ctx.classifier
        if clf is not None and clf.ready:
            t["model"].set(f"{clf.loo_accuracy:.0%}", f"validation croisée, {len(clf.y)} captures")
        else:
            t["model"].set("—", "aucun modèle entraîné")
        fill_table(self.card_table, [
            [kb.get(r["card"]).label if r["card"] in kb else r["card"], r["matches"], r["wins"],
             f"{r['win_rate']:.0%}"] for r in db.sim_card_stats()])
        fill_table(self.runs_table, [
            [_ts(r["ts"]), STYLE_LABELS.get(r["style"], (r["style"],))[0],
             OPPONENT_LABELS.get(r["opponent"], r["opponent"]), r["matches"],
             f"{r['wins']} / {r['losses']} / {r['draws']}", f"{r['wins'] / r['matches']:.0%}",
             f"{r['avg_decision_ms']:.2f} ms" if r["avg_decision_ms"] is not None else "—"]
            for r in db.sim_runs(20)])

    def record_sample(self) -> None:
        """Called every second by the main window (even when hidden) to feed the charts."""
        cap = self.ctx.capture
        if cap and cap.running:
            self.chart_fps.add(cap.status().capture_fps)
        sample = getattr(self.ctx, "last_sample", None)
        if sample is not None:
            self.chart_cpu.add(sample.cpu_process)
            self.chart_ram.add(sample.process_ram_mb)


class MemoryPage(Page):
    title = "Mémoire"
    subtitle = "Historique persistant (SQLite), données d'entraînement et modèles."
    icon_name = "memory"
    key = "memory"

    TABLE_LABELS = {
        "app_sessions": "Sessions AXIOM",
        "capture_sessions": "Sessions de capture",
        "error_events": "Avertissements et erreurs",
        "dataset_captures": "Captures enregistrées (et fichiers images)",
        "sim_runs": "Résultats de simulation",
        "task_events": "Historique des tâches (simulation)",
    }

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self.body.addWidget(Banner(
            "Mémoire : historique, captures, résultats. Règles : moteur stratégique et analyse de deck "
            "(écrits à la main, ils n'apprennent pas). Apprentissage réel : uniquement le modèle "
            "d'écrans, entraîné sur VOS captures étiquetées (page Vision), avec sa précision mesurée. "
            "Aucun modèle pré-entraîné n'est fourni.", "info",
            "Mémoire ≠ apprentissage"))

        top = QHBoxLayout()
        models = Card("Modèle utilisé")
        self.model_label = label("", wrap=True)
        models.add(self.model_label)
        top.addWidget(models, 1)
        db_card = Card("Base de données")
        self.db_label = label("", "Muted", wrap=True)
        db_card.add(self.db_label)
        r = QHBoxLayout()
        b_export = QPushButton(icon("export", P.TEXT), " Exporter (JSON)")
        b_open = QPushButton(icon("folder", P.TEXT), " Ouvrir le dossier")
        b_export.clicked.connect(self._export)
        b_open.clicked.connect(lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(self.ctx.paths.data_dir))))
        r.addWidget(b_export)
        r.addWidget(b_open)
        r.addStretch(1)
        db_card.body.addLayout(r)
        top.addWidget(db_card, 1)
        self.body.addLayout(top)

        self.tables: dict[str, QTableWidget] = {}
        specs = {
            "capture_sessions": ("Historique des sessions de capture",
                                 ["Début", "Fin", "Méthode", "Fenêtre", "Résolution", "Images",
                                  "FPS moyen", "Fin de session"]),
            "dataset_captures": ("Données d'entraînement disponibles",
                                 ["Date", "Type", "Jeu", "Résolution", "Méthode", "Annotation", "Fichier"]),
            "app_sessions": ("Sessions AXIOM", ["Début", "Fin", "Version", "Statut"]),
        }
        for key, (title, headers) in specs.items():
            c = Card(title, shadow=False)
            t = QTableWidget(0, len(headers))
            t.setHorizontalHeaderLabels(headers)
            t.verticalHeader().setVisible(False)
            t.setAlternatingRowColors(True)
            t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
            t.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
            t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
            t.horizontalHeader().setStretchLastSection(True)
            t.setMinimumHeight(180)
            c.add(t)
            self.tables[key] = t
            self.body.addWidget(c)

        other = Card("Historique des parties réelles et decks adverses rencontrés",
                     "Non disponible : nécessite la reconnaissance des combats à l'écran (cartes, "
                     "unités, élixir), qui n'est pas implémentée.")
        self.body.addWidget(other)

        delete = Card("Suppression sélective", "Supprime définitivement une catégorie de données. "
                      "Une confirmation est demandée.")
        dr = QHBoxLayout()
        self.del_combo = QComboBox()
        for k, v in self.TABLE_LABELS.items():
            self.del_combo.addItem(v, k)
        b_del = QPushButton(icon("trash", P.ERROR), " Supprimer")
        b_del.setObjectName("Danger")
        b_del.clicked.connect(self._delete)
        dr.addWidget(self.del_combo, 1)
        dr.addWidget(b_del)
        delete.body.addLayout(dr)
        self.body.addWidget(delete)
        self.body.addStretch(1)

    def on_shown(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        clf = self.ctx.classifier
        if clf is not None and clf.ready:
            from collections import Counter
            from ...vision.classifier import LABELS_FR
            counts = Counter(clf.y)
            self.model_label.setText(
                f"Modèle d'écrans (k plus proches voisins) entraîné le {_ts(clf.trained_at)} sur "
                f"{len(clf.y)} captures étiquetées : "
                + ", ".join(f"{LABELS_FR.get(k, k)} {n}" for k, n in counts.items())
                + f".\nPrécision mesurée (validation croisée) : {clf.loo_accuracy:.0%}.")
            self.model_label.setStyleSheet("")
        else:
            self.model_label.setText("Aucun modèle entraîné. Étiquetez des captures et lancez "
                                     "l'entraînement depuis la page Vision.")
            self.model_label.setStyleSheet(f"color: {P.TEXT_MUTED};")
        db = self.ctx.db
        if db is None:
            self.db_label.setText("Base de données indisponible (voir le Journal).")
            return
        size = db.path.stat().st_size / 1024 if db.path and db.path.exists() else 0
        self.db_label.setText(f"{db.path}\nSchéma v{db.version} · {size:.0f} Ko")

        rows = db.query("SELECT * FROM capture_sessions ORDER BY id DESC LIMIT 100")
        self._fill("capture_sessions", [
            (_ts(r["started_at"]), _ts(r["ended_at"]), r["backend"] or "", r["window_title"] or "",
             f"{r['width']}×{r['height']}" if r["width"] else "—", str(r["frames"] or 0),
             f"{r['avg_fps']:.1f}" if r["avg_fps"] else "—", r["end_reason"] or "en cours")
            for r in rows])
        rows = db.query("SELECT * FROM dataset_captures ORDER BY id DESC LIMIT 200")
        self._fill("dataset_captures", [
            (_ts(r["ts"]), "dataset" if r["kind"] == "dataset" else "manuelle", r["game_id"] or "",
             f"{r['width']}×{r['height']}", r["backend"] or "", r["label"] or "non annotée",
             r["file_path"]) for r in rows])
        rows = db.query("SELECT * FROM app_sessions ORDER BY id DESC LIMIT 100")
        self._fill("app_sessions", [
            (_ts(r["started_at"]), _ts(r["ended_at"]), r["app_version"],
             r["exit_status"] or ("en cours" if r["id"] == db.session_id else "—")) for r in rows])

    def _fill(self, key: str, rows: list[tuple]) -> None:
        t = self.tables[key]
        t.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for j, v in enumerate(row):
                t.setItem(i, j, QTableWidgetItem(str(v)))

    def _export(self) -> None:
        if self.ctx.db is None:
            return
        default = str(Path.home() / f"axiom-export-{time.strftime('%Y%m%d-%H%M%S')}.json")
        path, _ = QFileDialog.getSaveFileName(self, "Exporter les données", default, "JSON (*.json)")
        if not path:
            return
        try:
            self.ctx.db.export_json(Path(path))
            log.log(MEMORY, "Données exportées : %s", path)
        except Exception as exc:
            log.error("Export impossible : %s", exc)

    def _delete(self) -> None:
        db = self.ctx.db
        if db is None:
            return
        key = self.del_combo.currentData()
        name = self.TABLE_LABELS[key]
        answer = QMessageBox.question(self, "Confirmer la suppression",
                                      f"Supprimer définitivement : {name} ?\nCette action est irréversible.")
        if answer != QMessageBox.StandardButton.Yes:
            return
        removed_files = 0
        if key == "dataset_captures":
            for r in db.query("SELECT file_path FROM dataset_captures"):
                try:
                    p = Path(r["file_path"])
                    if p.is_file() and self.ctx.paths.data_dir in p.parents:
                        p.unlink()
                        removed_files += 1
                except OSError:
                    pass
        n = db.clear_table(key)
        log.log(MEMORY, "%s supprimé(e)s : %d entrée(s), %d fichier(s).", name, n, removed_files)
        self.refresh()
