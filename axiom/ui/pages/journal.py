"""Journal: real-time log viewer with filters, search, clear and export."""

from __future__ import annotations

import html
import time
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QTextCursor
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QHBoxLayout, QLineEdit, QPlainTextEdit,
                               QPushButton)

from ...core.logging import ALL_LEVEL_NAMES, LogEntry
from ..components.widgets import Card, Page
from ..icons import icon
from ..themes import palette as P


class JournalPage(Page):
    title = "Journal"
    subtitle = "Événements en temps réel. Les journaux complets sont aussi écrits sur disque."
    icon_name = "journal"
    key = "journal"

    MAX_LINES = 5000

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent, scroll=False)
        self._shown_seq = 0
        self._min_seq = 0  # entries <= this were cleared from the display
        self.levels: dict[str, QCheckBox] = {}

        filters = Card()
        row = QHBoxLayout()
        row.setSpacing(12)
        for name in ALL_LEVEL_NAMES:
            cb = QCheckBox(name)
            cb.setChecked(name != "DEBUG" or ctx.config.logging.level == "DEBUG")
            cb.setStyleSheet(f"QCheckBox {{ color: {P.LEVEL_COLORS.get(name, P.TEXT)}; font-weight: 600; }}")
            cb.toggled.connect(self.rebuild)
            self.levels[name] = cb
            row.addWidget(cb)
        row.addStretch(1)
        filters.body.addLayout(row)
        row2 = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Rechercher dans les journaux…")
        self.search.addAction(icon("search", P.TEXT_MUTED), QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(self.rebuild)
        self.autoscroll = QCheckBox("Défilement automatique")
        self.autoscroll.setChecked(True)
        b_clear = QPushButton(icon("trash", P.TEXT), " Effacer l'affichage")
        b_clear.setToolTip("Vide l'affichage uniquement ; les fichiers journaux sont conservés.")
        b_export = QPushButton(icon("export", P.TEXT), " Exporter")
        b_folder = QPushButton(icon("folder", P.TEXT), " Dossier des journaux")
        b_clear.clicked.connect(self.clear_display)
        b_export.clicked.connect(self.export)
        b_folder.clicked.connect(lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(self.ctx.paths.logs_dir))))
        row2.addWidget(self.search, 1)
        row2.addWidget(self.autoscroll)
        row2.addWidget(b_clear)
        row2.addWidget(b_export)
        row2.addWidget(b_folder)
        filters.body.addLayout(row2)
        self.body.addWidget(filters)

        view = Card(shadow=False)
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setMaximumBlockCount(self.MAX_LINES)
        self.view.setStyleSheet("QPlainTextEdit { font-family: 'Cascadia Mono', 'Consolas', "
                                "'DejaVu Sans Mono', monospace; font-size: 9pt; }")
        view.add(self.view, 1)
        self.body.addWidget(view, 1)

    # -- filtering -----------------------------------------------------------------
    def _accept(self, e: LogEntry) -> bool:
        cb = self.levels.get(e.level)
        if cb is not None and not cb.isChecked():
            return False
        q = self.search.text().strip().lower()
        return not q or q in e.message.lower() or q in e.source.lower() or q in e.level.lower()

    @staticmethod
    def _html(e: LogEntry) -> str:
        color = P.LEVEL_COLORS.get(e.level, P.TEXT)
        t = time.strftime("%H:%M:%S", time.localtime(e.ts))
        return (f'<span style="color:{P.TEXT_DIM}">{t}</span> '
                f'<span style="color:{color};font-weight:600">{e.level:<8}</span> '
                f'<span style="color:{P.TEXT_DIM}">{html.escape(e.source)}</span> '
                f'<span style="color:{P.TEXT if e.level not in ("ERROR", "WARNING") else color}">'
                f'{html.escape(e.message)}</span>')

    def rebuild(self) -> None:
        self.view.clear()
        entries = [e for e in self.ctx.log_buffer.all() if e.seq > self._min_seq and self._accept(e)]
        self.view.appendHtml("<br>".join(self._html(e) for e in entries[-self.MAX_LINES:]))
        self._shown_seq = self.ctx.log_buffer.last_seq
        self._scroll()

    def _scroll(self) -> None:
        if self.autoscroll.isChecked():
            self.view.moveCursor(QTextCursor.MoveOperation.End)
            self.view.ensureCursorVisible()

    def clear_display(self) -> None:
        self._min_seq = self.ctx.log_buffer.last_seq
        self.view.clear()

    def export(self) -> None:
        default = str(Path.home() / f"axiom-journal-{time.strftime('%Y%m%d-%H%M%S')}.log")
        path, _ = QFileDialog.getSaveFileName(self, "Exporter les journaux", default,
                                              "Journal (*.log *.txt)")
        if not path:
            return
        entries = [e for e in self.ctx.log_buffer.all() if self._accept(e)]
        Path(path).write_text("\n".join(e.format() for e in entries) + "\n", encoding="utf-8")

    # -- page hooks -----------------------------------------------------------------
    def on_shown(self) -> None:
        self.rebuild()

    def on_tick(self) -> None:
        new = [e for e in self.ctx.log_buffer.since(self._shown_seq) if self._accept(e)]
        self._shown_seq = self.ctx.log_buffer.last_seq
        if new:
            for e in new:
                self.view.appendHtml(self._html(e))
            self._scroll()
