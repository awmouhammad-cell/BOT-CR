"""AXIOM launch animation.

Frameless, translucent window painted with QPainter. The logo assembles
itself while the real initialisation steps run in parallel; the progress bar
follows the steps actually completed (it is only smoothed visually, never
ahead of reality). Nothing waits artificially: the window closes as soon as
initialisation is done *and* the ~1.8 s logo assembly has played.
"""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QApplication, QHBoxLayout, QPushButton, QWidget

from ... import __slogan__, __version__
from ..logo import paint_logo
from ..themes import palette as P

INTRO_DURATION = 1.8  # seconds for the logo/title choreography


def _phase(t: float, start: float, length: float) -> float:
    return max(0.0, min(1.0, (t - start) / length))


def _ease(x: float) -> float:
    return 1 - (1 - x) ** 3


class SplashScreen(QWidget):
    retry_requested = Signal()
    quit_requested = Signal()
    logs_requested = Signal()

    W, H = 720, 440

    def __init__(self) -> None:
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.SplashScreen
                         | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(self.W, self.H)
        self.setWindowTitle("AXIOM")
        self._t0 = time.monotonic()
        self._target = 0.0
        self._shown_progress = 0.0
        self._status = "Démarrage…"
        self._detail = ""
        self._detail_color = P.TEXT_DIM
        self._error: tuple[str, str, str] | None = None
        self._ready = False
        self._finishing = False
        self._on_finished = None

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(16)

        self._buttons = QWidget(self)
        lay = QHBoxLayout(self._buttons)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        for text, sig, primary in (("Réessayer", self.retry_requested, True),
                                   ("Ouvrir les journaux", self.logs_requested, False),
                                   ("Quitter", self.quit_requested, False)):
            b = QPushButton(text)
            if primary:
                b.setObjectName("Primary")
            b.clicked.connect(sig.emit)
            lay.addWidget(b)
        self._buttons.adjustSize()
        self._buttons.move(self.W - self._buttons.width() - 36, self.H - self._buttons.height() - 28)
        self._buttons.hide()
        self._center()

    def _center(self) -> None:
        screen = QApplication.primaryScreen()
        if screen:
            g = screen.availableGeometry()
            self.move(g.center().x() - self.W // 2, g.center().y() - self.H // 2)

    # -- API -----------------------------------------------------------------
    @property
    def elapsed(self) -> float:
        return time.monotonic() - self._t0

    def set_progress(self, fraction: float, status: str) -> None:
        self._target = max(self._target, min(1.0, fraction))
        self._status = status

    def set_detail(self, text: str, warning: bool = False) -> None:
        self._detail = text
        self._detail_color = P.WARNING if warning else P.TEXT_DIM

    def show_error(self, title: str, message: str, solution: str) -> None:
        self._error = (title, message, solution)
        self._buttons.show()
        self._buttons.raise_()
        self.update()

    def clear_error(self) -> None:
        self._error = None
        self._buttons.hide()

    def finish(self, callback) -> None:
        """Close once the intro has played; ``callback`` runs as the fade starts."""
        self._ready = True
        self._target = 1.0
        self._status = "AXIOM est prêt."
        self._on_finished = callback

    # -- animation -------------------------------------------------------------
    def _tick(self) -> None:
        # Smooth the bar toward the real progress (never beyond it).
        self._shown_progress += (self._target - self._shown_progress) * 0.18
        if abs(self._target - self._shown_progress) < 0.002:
            self._shown_progress = self._target
        if (self._ready and not self._finishing and self.elapsed >= INTRO_DURATION
                and self._shown_progress >= 0.995):
            self._finishing = True
            QTimer.singleShot(220, self._fade_out)
        self.update()

    def _fade_out(self) -> None:
        if self._on_finished:
            self._on_finished()
        anim = QPropertyAnimation(self, b"windowOpacity", self)
        anim.setDuration(320)
        anim.setStartValue(1.0)
        anim.setEndValue(0.0)
        anim.setEasingCurve(QEasingCurve.Type.InCubic)
        anim.finished.connect(self._close_done)
        anim.start()
        self._fade = anim

    def _close_done(self) -> None:
        self._timer.stop()
        self.close()
        self.deleteLater()

    # -- painting ----------------------------------------------------------------
    def paintEvent(self, _e) -> None:
        t = self.elapsed
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        outer = QRectF(self.rect()).adjusted(8, 8, -8, -8)
        appear = _ease(_phase(t, 0.0, 0.35))
        p.setOpacity(appear)

        # background
        bg = QPainterPath()
        bg.addRoundedRect(outer, 22, 22)
        p.fillPath(bg, QColor(P.BACKGROUND))
        p.setClipPath(bg)

        # drifting violet glows
        for i, (bx, by, r, a) in enumerate(((0.22, 0.30, 300, 0.30), (0.82, 0.78, 260, 0.22),
                                            (0.55, 0.05, 220, 0.14))):
            dx = math.sin(t * 0.6 + i * 2.1) * 18
            dy = math.cos(t * 0.5 + i * 1.3) * 14
            c = QPointF(outer.left() + outer.width() * bx + dx, outer.top() + outer.height() * by + dy)
            g = QRadialGradient(c, r)
            col = QColor(P.PRIMARY)
            col.setAlphaF(a)
            g.setColorAt(0, col)
            col2 = QColor(P.PRIMARY)
            col2.setAlphaF(0)
            g.setColorAt(1, col2)
            p.fillRect(outer, g)

        # subtle geometric grid
        p.setPen(QPen(QColor(139, 92, 246, 18), 1))
        step = 40
        offset = (t * 8) % step
        x = outer.left() + offset
        while x < outer.right():
            p.drawLine(QPointF(x, outer.top()), QPointF(x, outer.bottom()))
            x += step
        y = outer.top() + offset
        while y < outer.bottom():
            p.drawLine(QPointF(outer.left(), y), QPointF(outer.right(), y))
            y += step

        # logo assembly
        logo_rect = QRectF(outer.center().x() - 80, outer.top() + 34, 160, 160)
        progress = {
            "glow": _phase(t, 0.85, 0.6),
            "left": _phase(t, 0.15, 0.55),
            "right": _phase(t, 0.30, 0.55),
            "bridges": _phase(t, 0.65, 0.35),
            "ring": _phase(t, 0.70, 0.55),
            "nucleus": _phase(t, 1.00, 0.45),
        }
        # nucleus pulse once assembled
        if t > 1.45:
            pulse = 0.5 + 0.5 * math.sin((t - 1.45) * 3.2)
            progress["glow"] = 0.75 + 0.25 * pulse
        paint_logo(p, logo_rect, progress)

        # title
        a = _ease(_phase(t, 1.0, 0.5))
        p.setOpacity(appear * a)
        title_font = QFont(self.font())
        title_font.setPointSizeF(30)
        title_font.setWeight(QFont.Weight.Bold)
        title_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 14)
        p.setFont(title_font)
        grad = QLinearGradient(outer.center().x() - 120, 0, outer.center().x() + 120, 0)
        grad.setColorAt(0, QColor(P.TEXT))
        grad.setColorAt(1, QColor(P.SECONDARY))
        p.setPen(QPen(grad, 1))
        p.drawText(QRectF(outer.left(), logo_rect.bottom() + 10 + (1 - a) * 12, outer.width(), 52),
                   Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, "AXIOM")

        # slogan
        a2 = _ease(_phase(t, 1.25, 0.5))
        p.setOpacity(appear * a2)
        f2 = QFont(self.font())
        f2.setPointSizeF(10.5)
        f2.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 3)
        p.setFont(f2)
        p.setPen(QColor(P.TEXT_MUTED))
        p.drawText(QRectF(outer.left(), logo_rect.bottom() + 62, outer.width(), 24),
                   Qt.AlignmentFlag.AlignHCenter, __slogan__)

        # progress + status
        p.setOpacity(appear * _ease(_phase(t, 0.4, 0.4)))
        bar = QRectF(outer.left() + 70, outer.bottom() - 92, outer.width() - 140, 6)
        track = QPainterPath()
        track.addRoundedRect(bar, 3, 3)
        p.fillPath(track, QColor(255, 255, 255, 18))
        if self._shown_progress > 0:
            fill = QRectF(bar.left(), bar.top(), bar.width() * self._shown_progress, bar.height())
            fp = QPainterPath()
            fp.addRoundedRect(fill, 3, 3)
            g = QLinearGradient(bar.left(), 0, bar.right(), 0)
            g.setColorAt(0, QColor(P.PRIMARY_PRESSED))
            g.setColorAt(1, QColor(P.SECONDARY))
            p.fillPath(fp, g)
            # moving highlight
            hx = fill.left() + (t * 260) % max(1.0, fill.width() + 60) - 30
            hl = QLinearGradient(hx - 30, 0, hx + 30, 0)
            hl.setColorAt(0, QColor(255, 255, 255, 0))
            hl.setColorAt(0.5, QColor(255, 255, 255, 90))
            hl.setColorAt(1, QColor(255, 255, 255, 0))
            p.save()
            p.setClipPath(fp)
            p.fillRect(fill, hl)
            p.restore()

        f3 = QFont(self.font())
        f3.setPointSizeF(9.5)
        p.setFont(f3)
        p.setPen(QColor(P.TEXT))
        p.drawText(QRectF(bar.left(), bar.bottom() + 10, bar.width() - 60, 20),
                   Qt.AlignmentFlag.AlignLeft, self._status)
        p.setPen(QColor(P.TEXT_MUTED))
        p.drawText(QRectF(bar.left(), bar.bottom() + 10, bar.width(), 20),
                   Qt.AlignmentFlag.AlignRight, f"{int(round(self._shown_progress * 100))} %")
        if self._detail:
            f4 = QFont(self.font())
            f4.setPointSizeF(8.5)
            p.setFont(f4)
            p.setPen(QColor(self._detail_color))
            metrics = p.fontMetrics()
            text = metrics.elidedText(self._detail, Qt.TextElideMode.ElideRight, int(bar.width()))
            p.drawText(QRectF(bar.left(), bar.bottom() + 32, bar.width(), 18),
                       Qt.AlignmentFlag.AlignLeft, text)

        p.setOpacity(appear)
        p.setPen(QColor(P.TEXT_DIM))
        f5 = QFont(self.font())
        f5.setPointSizeF(8)
        p.setFont(f5)
        p.drawText(QRectF(outer.left() + 20, outer.top() + 14, 200, 18), Qt.AlignmentFlag.AlignLeft,
                   f"v{__version__}")

        if self._error:
            self._paint_error(p, outer)

        p.setClipping(False)
        p.setOpacity(1.0)
        p.setPen(QPen(QColor(139, 92, 246, 70), 1.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(outer, 22, 22)
        p.end()

    def _paint_error(self, p: QPainter, outer: QRectF) -> None:
        title, message, solution = self._error
        p.setOpacity(1.0)
        box = QRectF(outer.left() + 24, outer.top() + 24, outer.width() - 48, outer.height() - 96)
        path = QPainterPath()
        path.addRoundedRect(box, 16, 16)
        p.fillPath(path, QColor(18, 14, 24, 245))
        p.setPen(QPen(QColor(P.ERROR), 1.2))
        p.drawPath(path)
        f = QFont(self.font())
        f.setPointSizeF(13)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(P.ERROR))
        p.drawText(box.adjusted(24, 20, -24, 0), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft,
                   title)
        f.setPointSizeF(10)
        f.setBold(False)
        p.setFont(f)
        p.setPen(QColor(P.TEXT))
        flags = Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap
        p.drawText(box.adjusted(24, 58, -24, 0), flags, message)
        p.setPen(QColor(P.SECONDARY))
        p.drawText(box.adjusted(24, 150, -24, -10), flags, f"Solution proposée : {solution}")
