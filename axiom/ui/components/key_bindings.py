"""Editor for the Monster Hunter key bindings (Paramètres → Touches).

« Modifier » opens a small window: press the key, click the mouse button or turn
the wheel you use in the game. The physical key (scan code) is stored, so the
keyboard layout (AZERTY, QWERTY…) does not matter.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from ...games.mhw.control.bindings import ACTIONS, MOUSE_BUTTONS, Binding, Bindings
from .widgets import label

log = logging.getLogger("axiom.ui.keys")

QT_MOUSE = {Qt.MouseButton.LeftButton: "LMB", Qt.MouseButton.RightButton: "RMB",
            Qt.MouseButton.MiddleButton: "MMB", Qt.MouseButton.BackButton: "MB4",
            Qt.MouseButton.ForwardButton: "MB5"}
KEY_NAMES = {Qt.Key.Key_Shift: "Maj", Qt.Key.Key_Control: "Ctrl", Qt.Key.Key_Alt: "Alt",
             Qt.Key.Key_Space: "Espace", Qt.Key.Key_Escape: "Échap", Qt.Key.Key_Tab: "Tab",
             Qt.Key.Key_Return: "Entrée", Qt.Key.Key_Backspace: "Retour arrière"}


def binding_from_key_event(e) -> Binding | None:
    code = int(e.nativeScanCode())
    if code <= 0:
        return None
    name = KEY_NAMES.get(Qt.Key(e.key())) or (e.text().strip().upper() or
                                               QKeySequence(e.key()).toString() or f"#{code}")
    return Binding("key", code, name)


class KeyCaptureDialog(QDialog):
    def __init__(self, action_label: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Nouvelle touche")
        self.result_binding: Binding | None = None
        v = QVBoxLayout(self)
        v.addWidget(label(f"« {action_label} »", "CardTitle"))
        v.addWidget(label("Appuyez sur la touche, cliquez avec le bouton de souris ou tournez la "
                          "molette que vous utilisez dans le jeu.\nLa touche Fin est réservée à "
                          "l'arrêt immédiat de l'IA.", wrap=True))
        cancel = QPushButton("Annuler")
        cancel.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        cancel.clicked.connect(self.reject)
        v.addWidget(cancel, 0, Qt.AlignmentFlag.AlignRight)
        self.setMinimumWidth(380)

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key.Key_End:
            return
        b = binding_from_key_event(e)
        if b is not None:
            self.result_binding = b
            self.accept()

    def mousePressEvent(self, e) -> None:
        name = QT_MOUSE.get(e.button())
        if name and not (name == "LMB" and self.childAt(e.position().toPoint()) is not None):
            self.result_binding = Binding("mouse", name, MOUSE_BUTTONS[name])
            self.accept()

    def wheelEvent(self, e) -> None:
        name = "WHEEL_UP" if e.angleDelta().y() > 0 else "WHEEL_DOWN"
        self.result_binding = Binding("mouse", name, MOUSE_BUTTONS[name])
        self.accept()


class BindingsEditor(QWidget):
    def __init__(self, bindings: Bindings, parent=None):
        super().__init__(parent)
        self.bindings = bindings
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(len(ACTIONS), 4)
        self.table.setHorizontalHeaderLabels(["Groupe", "Action", "Touche", ""])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        h = self.table.horizontalHeader()
        for i in range(4):
            h.setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
        h.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.buttons: dict[str, QPushButton] = {}
        for r, a in enumerate(ACTIONS):
            self.table.setItem(r, 0, QTableWidgetItem(a.group))
            self.table.setItem(r, 1, QTableWidgetItem(a.label))
            b = QPushButton("Modifier")
            b.clicked.connect(lambda _=False, aid=a.id: self.edit(aid))
            self.table.setCellWidget(r, 3, b)
            self.buttons[a.id] = b
        self.table.setMinimumHeight(420)
        v.addWidget(self.table)
        row = QHBoxLayout()
        reset = QPushButton("Rétablir les touches par défaut (AZERTY)")
        reset.clicked.connect(self.reset)
        row.addWidget(reset)
        row.addStretch(1)
        v.addLayout(row)
        self.info = QLabel("")
        self.info.setWordWrap(True)
        v.addWidget(self.info)
        self.refresh()

    def refresh(self) -> None:
        for r, a in enumerate(ACTIONS):
            b = self.bindings[a.id]
            self.table.setItem(r, 2, QTableWidgetItem(b.label + ("" if b != a.default else "  (défaut)")))
        conf = self.bindings.conflicts()
        msg = [self.bindings.error] if self.bindings.error else []
        if conf:
            names = {a.id: a.label for a in ACTIONS}
            msg.append("Même touche pour : " + " ; ".join(f"{names[x]} / {names[y]}" for x, y in conf))
        self.info.setText("\n".join(msg))

    def set_binding(self, action_id: str, binding: Binding) -> None:
        self.bindings.set(action_id, binding)
        try:
            self.bindings.save()
        except OSError as exc:
            log.error("Touches non enregistrées : %s", exc)
        log.info("Touche de « %s » : %s", action_id, binding.label)
        self.refresh()

    def edit(self, action_id: str) -> None:
        a = next(x for x in ACTIONS if x.id == action_id)
        d = KeyCaptureDialog(a.label, self)
        if d.exec() and d.result_binding is not None:
            self.set_binding(action_id, d.result_binding)

    def reset(self) -> None:
        self.bindings.reset()
        try:
            self.bindings.save()
        except OSError as exc:
            log.error("Touches non enregistrées : %s", exc)
        self.refresh()


def shared_bindings(ctx) -> Bindings:
    """One Bindings object per run, shared by the Paramètres and Chasse pages."""
    b = getattr(ctx, "_mhw_bindings", None)
    if b is None:
        b = Bindings(ctx.paths.data_dir / "mhw" / "bindings.json")
        ctx._mhw_bindings = b
    return b
