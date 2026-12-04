"""Global Qt stylesheet (AXIOM Dark)."""

from ...core.paths import resource_path
from . import palette as P

_CHECK = resource_path("assets", "icons", "check.svg").as_posix()

STYLESHEET = f"""
* {{
    color: {P.TEXT};
    font-size: 10pt;
    outline: none;
}}
QMainWindow, QWidget#Root {{ background: {P.BACKGROUND}; }}
QWidget#Content, QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget#PageBody {{
    background: transparent;
}}
QToolTip {{
    background: {P.CARD}; color: {P.TEXT}; border: 1px solid {P.BORDER_STRONG};
    padding: 6px 8px; border-radius: 6px;
}}

/* ---------- sidebar ---------- */
QFrame#Sidebar {{ background: {P.SIDEBAR}; border-right: 1px solid {P.BORDER}; }}
QLabel#BrandName {{ font-size: 15pt; font-weight: 700; letter-spacing: 4px; }}
QLabel#BrandSlogan {{ color: {P.TEXT_DIM}; font-size: 8pt; letter-spacing: 1px; }}
QLabel#SidebarFooter {{ color: {P.TEXT_DIM}; font-size: 8pt; }}
QPushButton#NavButton {{
    text-align: left; padding: 9px 14px; border: none; border-radius: 10px;
    background: transparent; color: {P.TEXT_MUTED}; font-size: 10pt;
}}
QPushButton#NavButton:hover {{ background: {P.CARD}; color: {P.TEXT}; }}
QPushButton#NavButton:checked {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(139,92,246,0.30),
                                stop:1 rgba(139,92,246,0.05));
    color: {P.TEXT}; font-weight: 600;
}}

/* ---------- header ---------- */
QLabel#PageTitle {{ font-size: 18pt; font-weight: 700; }}
QLabel#PageSubtitle {{ color: {P.TEXT_MUTED}; }}
QLabel#SectionTitle {{ font-size: 12pt; font-weight: 600; padding-top: 8px; }}

/* ---------- cards ---------- */
QFrame#Card {{
    background: {P.CARD}; border: 1px solid {P.BORDER}; border-radius: 14px;
}}
QFrame#Card:hover {{ border-color: {P.BORDER_STRONG}; }}
QLabel#CardTitle {{ font-size: 11pt; font-weight: 600; }}
QLabel#CardHint, QLabel#Muted {{ color: {P.TEXT_MUTED}; }}
QLabel#Dim {{ color: {P.TEXT_DIM}; }}
QLabel#StatValue {{ font-size: 16pt; font-weight: 700; }}
QLabel#StatTitle {{ color: {P.TEXT_MUTED}; font-size: 8.5pt; letter-spacing: 0.5px; }}
QLabel#StatSub {{ color: {P.TEXT_DIM}; font-size: 8pt; }}
QFrame#Banner {{
    background: rgba(139,92,246,0.10); border: 1px solid rgba(139,92,246,0.35);
    border-radius: 12px;
}}
QFrame#BannerWarning {{
    background: rgba(245,158,11,0.10); border: 1px solid rgba(245,158,11,0.40);
    border-radius: 12px;
}}
QFrame#BannerError {{
    background: rgba(239,68,68,0.10); border: 1px solid rgba(239,68,68,0.45);
    border-radius: 12px;
}}

/* ---------- buttons ---------- */
QPushButton {{
    background: {P.CARD_HOVER}; border: 1px solid {P.BORDER_STRONG}; border-radius: 10px;
    padding: 8px 16px; color: {P.TEXT};
}}
QPushButton:hover {{ background: #2A2640; border-color: {P.SECONDARY}; }}
QPushButton:pressed {{ background: #1F1B30; }}
QPushButton:disabled {{ color: {P.TEXT_DIM}; border-color: {P.BORDER}; background: {P.CARD}; }}
QPushButton#Primary {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {P.PRIMARY_HOVER}, stop:1 {P.PRIMARY_PRESSED});
    border: 1px solid {P.SECONDARY}; font-weight: 600;
}}
QPushButton#Primary:hover {{ background: {P.PRIMARY_HOVER}; }}
QPushButton#Primary:disabled {{ background: #3A2F63; color: {P.TEXT_MUTED}; border-color: #3A2F63; }}
QPushButton#Danger {{ border-color: rgba(239,68,68,0.6); }}
QPushButton#Danger:hover {{ background: rgba(239,68,68,0.18); border-color: {P.ERROR}; }}

/* ---------- inputs ---------- */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit {{
    background: #13121D; border: 1px solid {P.BORDER}; border-radius: 8px;
    padding: 6px 8px; selection-background-color: {P.PRIMARY};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border-color: {P.PRIMARY};
}}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {P.CARD}; border: 1px solid {P.BORDER_STRONG};
    selection-background-color: rgba(139,92,246,0.35);
}}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{
    width: 16px; height: 16px; border-radius: 5px; border: 1px solid {P.BORDER_STRONG};
    background: #13121D;
}}
QCheckBox::indicator:checked {{
    background: {P.PRIMARY}; border-color: {P.SECONDARY}; image: url("{_CHECK}");
}}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ width: 0; border: none; }}
QCheckBox:disabled {{ color: {P.TEXT_DIM}; }}

/* ---------- tables ---------- */
QTableWidget, QTableView, QListWidget {{
    background: #13121D; border: 1px solid {P.BORDER}; border-radius: 10px;
    gridline-color: {P.BORDER}; alternate-background-color: #171624;
}}
QHeaderView::section {{
    background: {P.CARD}; color: {P.TEXT_MUTED}; border: none;
    border-bottom: 1px solid {P.BORDER}; padding: 6px;
}}
QTableWidget::item:selected, QListWidget::item:selected {{ background: rgba(139,92,246,0.30); }}

/* ---------- scrollbars ---------- */
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {P.BORDER_STRONG}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {P.PRIMARY}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {P.BORDER_STRONG}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QProgressBar {{
    background: #13121D; border: 1px solid {P.BORDER}; border-radius: 6px; height: 10px;
    text-align: center; color: transparent;
}}
QProgressBar::chunk {{
    border-radius: 5px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {P.PRIMARY_PRESSED}, stop:1 {P.SECONDARY});
}}
QMessageBox, QDialog {{ background: {P.SIDEBAR}; }}
"""
