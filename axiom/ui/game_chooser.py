"""Game chooser shown when AXIOM starts."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QDialog, QLabel, QPushButton, QVBoxLayout

from .. import __slogan__, __version__
from ..games import registry
from .logo import app_icon, render_pixmap
from .themes import palette as P

DESCRIPTIONS = {
    "clash_royale": "Farm de couronnes par défaites volontaires",
    "afk_arena": "Campagne automatique et récompenses gratuites du jour",
    "mhw": "Chasse (PC, Steam) — V0.1 : observation de la vie et de l'endurance",
}


class GameChooser(QDialog):
    def __init__(self, current: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("AXIOM — Choisir le jeu")
        self.setWindowIcon(app_icon())
        self.setMinimumWidth(420)
        self.choice: str | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 24)
        lay.setSpacing(12)
        logo = QLabel()
        logo.setPixmap(render_pixmap(72))
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(logo)
        title = QLabel(f"AXIOM {__version__}")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size: 16pt; font-weight: 700;")
        lay.addWidget(title)
        sub = QLabel(__slogan__)
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub.setStyleSheet(f"color: {P.SECONDARY};")
        lay.addWidget(sub)
        ask = QLabel("À quel jeu jouez-vous ?")
        ask.setStyleSheet("font-size: 11pt; margin-top: 8px;")
        lay.addWidget(ask)
        self.buttons: dict[str, QPushButton] = {}
        for prof in registry.all_profiles():
            b = QPushButton(f"{prof.display_name}\n{DESCRIPTIONS.get(prof.id, '')}")
            b.setMinimumHeight(64)
            b.setStyleSheet("text-align: left; padding: 10px 16px; font-size: 10.5pt;")
            if prof.id == current:
                b.setObjectName("Primary")
            b.clicked.connect(lambda _=False, g=prof.id: self._pick(g))
            lay.addWidget(b)
            self.buttons[prof.id] = b
        self.remember = QCheckBox("Ne plus demander (changer de jeu : Paramètres)")
        lay.addWidget(self.remember)

    def _pick(self, game_id: str) -> None:
        self.choice = game_id
        self.accept()


def choose_game(ctx) -> bool:
    """Ask which game to use, unless already decided. False if the user closed the window."""
    if ctx.options.get("game"):
        return True
    cfg = ctx.config
    if cfg.game and getattr(cfg.interface, "remember_game", False):
        return True
    dlg = GameChooser(cfg.game)
    if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.choice:
        return False
    cfg.game = dlg.choice
    cfg.interface.remember_game = dlg.remember.isChecked()
    ctx.save_config()
    return True
