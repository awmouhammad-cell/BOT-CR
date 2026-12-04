"""Reusable AXIOM widgets."""

from __future__ import annotations

import time
from collections import deque

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel,
                               QScrollArea, QSizePolicy, QToolTip, QVBoxLayout, QWidget)

from ..themes import palette as P


def label(text: str = "", name: str | None = None, wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    lb.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return lb


class Card(QFrame):
    def __init__(self, title: str = "", hint: str = "", parent=None, shadow: bool = True):
        super().__init__(parent)
        self.setObjectName("Card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(18, 16, 18, 16)
        self.body.setSpacing(10)
        if title:
            head = QHBoxLayout()
            t = QLabel(title)
            t.setObjectName("CardTitle")
            head.addWidget(t)
            head.addStretch(1)
            self.head = head
            self.body.addLayout(head)
            if hint:
                self.body.addWidget(label(hint, "CardHint", wrap=True))
        if shadow:  # disabled for cards hosting live video (effects re-render the whole card)
            effect = QGraphicsDropShadowEffect(self)
            effect.setBlurRadius(28)
            effect.setOffset(0, 6)
            effect.setColor(QColor(0, 0, 0, 110))
            self.setGraphicsEffect(effect)

    def add(self, w: QWidget, stretch: int = 0) -> QWidget:
        self.body.addWidget(w, stretch)
        return w


class StatTile(QFrame):
    """Compact metric: title / value / subtitle."""

    def __init__(self, title: str, value: str = "—", sub: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(2)
        self._title = label(title.upper(), "StatTitle")
        self._value = label(value, "StatValue")
        self._sub = label(sub, "StatSub", wrap=True)
        lay.addWidget(self._title)
        lay.addWidget(self._value)
        lay.addWidget(self._sub)
        self.setMinimumWidth(130)

    def set(self, value: str, sub: str | None = None, color: str | None = None) -> None:
        self._value.setText(value)
        self._value.setStyleSheet(f"color: {color};" if color else "")
        if sub is not None:
            self._sub.setText(sub)


class StatusPill(QWidget):
    """Coloured dot + text."""

    def __init__(self, text: str = "", color: str = P.TEXT_DIM, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 4, 12, 4)
        lay.setSpacing(8)
        self._dot = QLabel()
        self._dot.setFixedSize(9, 9)
        self._text = QLabel(text)
        lay.addWidget(self._dot)
        lay.addWidget(self._text)
        self.set(text, color)

    def set(self, text: str, color: str) -> None:
        self._text.setText(text)
        self._dot.setStyleSheet(f"background: {color}; border-radius: 4px;")
        self.setStyleSheet(f"StatusPill {{ background: rgba(255,255,255,0.03); "
                           f"border: 1px solid {P.BORDER}; border-radius: 13px; }}")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)


class Banner(QFrame):
    """Information / warning / error banner."""

    KINDS = {"info": ("Banner", P.SECONDARY), "warning": ("BannerWarning", P.WARNING),
             "error": ("BannerError", P.ERROR)}

    def __init__(self, text: str, kind: str = "info", title: str = "", parent=None):
        super().__init__(parent)
        name, color = self.KINDS[kind]
        self.setObjectName(name)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(4)
        self.title = label(title, wrap=True)
        self.title.setStyleSheet(f"color: {color}; font-weight: 600;")
        self.title.setVisible(bool(title))
        self.text = label(text, "Muted", wrap=True)
        lay.addWidget(self.title)
        lay.addWidget(self.text)

    def set_text(self, text: str, title: str | None = None) -> None:
        self.text.setText(text)
        if title is not None:
            self.title.setText(title)
            self.title.setVisible(bool(title))


def planned_banner(version: str, what: str) -> Banner:
    return Banner(f"{what}\nAucune donnée n'est affichée tant que ce module n'est pas réellement "
                  f"implémenté et testé.", "info", f"Prévu pour {version} — non implémenté")


class VideoView(QWidget):
    """Paints the latest BGR frame, keeping the aspect ratio.

    Overlays (rectangles with labels) are drawn in frame coordinates.
    """

    clicked = Signal()
    rect_selected = Signal(int, int, int, int)  # x, y, w, h in frame pixels

    def __init__(self, placeholder: str = "Aucune image", parent=None):
        super().__init__(parent)
        self.select_mode = False
        self._drag: tuple[QPointF, QPointF] | None = None
        self._image: QImage | None = None
        self._frame_size = (0, 0)
        self.placeholder = placeholder
        self.badge = ""
        self.badge_color = P.WARNING
        self.overlays: list[tuple[tuple[int, int, int, int], str, str]] = []
        self.setMinimumSize(240, 200)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

    def set_frame(self, frame: np.ndarray | None) -> None:
        if frame is None:
            self._image = None
            self._frame_size = (0, 0)
        else:
            h, w = frame.shape[:2]
            if not frame.flags["C_CONTIGUOUS"]:
                frame = np.ascontiguousarray(frame)
            # QImage references the buffer: keep a reference via copy() to own the data.
            self._image = QImage(frame.data, w, h, frame.strides[0],
                                 QImage.Format.Format_BGR888).copy()
            self._frame_size = (w, h)
        self.update()

    def clear(self, placeholder: str | None = None) -> None:
        if placeholder is not None:
            self.placeholder = placeholder
        self.set_frame(None)

    def has_frame(self) -> bool:
        return self._image is not None

    def _target_rect(self) -> QRectF:
        w, h = self._frame_size
        if not w or not h:
            return QRectF(self.rect())
        scale = min(self.width() / w, self.height() / h)
        tw, th = w * scale, h * scale
        return QRectF((self.width() - tw) / 2, (self.height() - th) / 2, tw, th)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        bg = QPainterPath()
        bg.addRoundedRect(QRectF(self.rect()), 12, 12)
        p.fillPath(bg, QColor("#08080E"))
        p.setClipPath(bg)
        if self._image is None:
            p.setPen(QColor(P.TEXT_DIM))
            f = QFont(self.font())
            f.setPointSizeF(10.5)
            p.setFont(f)
            p.drawText(self.rect().adjusted(20, 20, -20, -20),
                       Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.placeholder)
        else:
            target = self._target_rect()
            p.drawImage(target, self._image)
            if self.overlays:
                sx = target.width() / self._frame_size[0]
                sy = target.height() / self._frame_size[1]
                for (x, y, w, h), text, color in self.overlays:
                    r = QRectF(target.x() + x * sx, target.y() + y * sy, w * sx, h * sy)
                    p.setPen(QPen(QColor(color), 2))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRect(r)
                    if text:
                        p.fillRect(QRectF(r.x(), r.y() - 18, max(60, len(text) * 7), 18), QColor(color))
                        p.setPen(QColor("#0B0B12"))
                        p.drawText(QRectF(r.x() + 4, r.y() - 18, 400, 18),
                                   Qt.AlignmentFlag.AlignVCenter, text)
        if self._drag is not None:
            a, b = self._drag
            p.setPen(QPen(QColor(P.SECONDARY), 2, Qt.PenStyle.DashLine))
            p.setBrush(QColor(167, 139, 250, 40))
            p.drawRect(QRectF(a, b).normalized())
        if self.badge:
            f = QFont(self.font())
            f.setBold(True)
            f.setPointSizeF(9)
            p.setFont(f)
            tw = p.fontMetrics().horizontalAdvance(self.badge) + 20
            r = QRectF(12, 12, tw, 24)
            path = QPainterPath()
            path.addRoundedRect(r, 12, 12)
            c = QColor(self.badge_color)
            c.setAlpha(220)
            p.fillPath(path, c)
            p.setPen(QColor("#0B0B12"))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.badge)
        p.end()

    def _to_frame(self, pt: QPointF) -> tuple[int, int]:
        t = self._target_rect()
        w, h = self._frame_size
        x = (pt.x() - t.x()) * w / max(1.0, t.width())
        y = (pt.y() - t.y()) * h / max(1.0, t.height())
        return int(max(0, min(w, x))), int(max(0, min(h, y)))

    def mousePressEvent(self, e) -> None:
        if self.select_mode and self._image is not None:
            p = e.position()
            self._drag = (p, p)
            self.update()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e) -> None:
        if self._drag is not None:
            self._drag = (self._drag[0], e.position())
            self.update()
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e) -> None:
        if self._drag is not None:
            (x1, y1), (x2, y2) = self._to_frame(self._drag[0]), self._to_frame(e.position())
            self._drag = None
            x, y, w, h = min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1)
            self.overlays = [((x, y, w, h), "sélection", P.SECONDARY)]
            self.update()
            if w >= 4 and h >= 4:
                self.rect_selected.emit(x, y, w, h)
        self.clicked.emit()
        super().mouseReleaseEvent(e)


class Sparkline(QWidget):
    """Small live line chart; hovering shows the value under the cursor."""

    def __init__(self, title: str, unit: str = "", capacity: int = 120,
                 color: str = P.PRIMARY, parent=None):
        super().__init__(parent)
        self.title = title
        self.unit = unit
        self.color = color
        self.values: deque[tuple[float, float]] = deque(maxlen=capacity)
        self.setMinimumHeight(120)
        self.setMouseTracking(True)
        self._hover: int | None = None

    def add(self, value: float | None) -> None:
        if value is None:
            return
        self.values.append((time.time(), float(value)))
        self.update()

    def _points(self) -> list[QPointF]:
        vals = [v for _, v in self.values]
        if not vals:
            return []
        lo, hi = 0.0, max(1.0, max(vals) * 1.15)
        r = self.rect().adjusted(10, 28, -10, -10)
        n = self.values.maxlen or len(vals)
        step = r.width() / max(1, n - 1)
        x0 = r.right() - step * (len(vals) - 1)
        return [QPointF(x0 + i * step, r.bottom() - (v - lo) / (hi - lo) * r.height())
                for i, v in enumerate(vals)]

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QColor(P.TEXT_MUTED))
        last = f"{self.values[-1][1]:.1f} {self.unit}" if self.values else "aucune donnée"
        p.drawText(QRectF(10, 4, self.width() - 20, 20), Qt.AlignmentFlag.AlignLeft, self.title)
        p.setPen(QColor(P.TEXT))
        p.drawText(QRectF(10, 4, self.width() - 20, 20), Qt.AlignmentFlag.AlignRight, last)
        pts = self._points()
        if len(pts) >= 2:
            r = self.rect().adjusted(10, 28, -10, -10)
            area = QPainterPath(QPointF(pts[0].x(), r.bottom()))
            for pt in pts:
                area.lineTo(pt)
            area.lineTo(QPointF(pts[-1].x(), r.bottom()))
            fill = QColor(self.color)
            fill.setAlpha(45)
            p.fillPath(area, fill)
            line = QPainterPath(pts[0])
            for pt in pts[1:]:
                line.lineTo(pt)
            p.setPen(QPen(QColor(self.color), 2))
            p.drawPath(line)
            if self._hover is not None and 0 <= self._hover < len(pts):
                pt = pts[self._hover]
                p.setBrush(QColor(self.color))
                p.drawEllipse(pt, 4, 4)
        p.end()

    def mouseMoveEvent(self, e) -> None:
        pts = self._points()
        if not pts:
            return
        x = e.position().x()
        idx = min(range(len(pts)), key=lambda i: abs(pts[i].x() - x))
        self._hover = idx
        ts, v = list(self.values)[idx]
        QToolTip.showText(e.globalPosition().toPoint(),
                          f"{time.strftime('%H:%M:%S', time.localtime(ts))} — {v:.1f} {self.unit}",
                          self)
        self.update()

    def leaveEvent(self, _e) -> None:
        self._hover = None
        self.update()


class Page(QWidget):
    """Base page: title, subtitle and a scrollable body."""

    title = "Page"
    subtitle = ""
    icon_name = "home"
    key = "page"

    def __init__(self, ctx, parent=None, scroll: bool = True):
        super().__init__(parent)
        self.ctx = ctx
        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 22, 28, 22)
        outer.setSpacing(16)
        head = QVBoxLayout()
        head.setSpacing(2)
        head.addWidget(label(self.title, "PageTitle"))
        if self.subtitle:
            head.addWidget(label(self.subtitle, "PageSubtitle", wrap=True))
        outer.addLayout(head)
        self.body_widget = QWidget()
        self.body_widget.setObjectName("PageBody")
        self.body = QVBoxLayout(self.body_widget)
        self.body.setContentsMargins(0, 0, 6, 0)
        self.body.setSpacing(16)
        if scroll:
            sa = QScrollArea()
            sa.setWidgetResizable(True)
            sa.setFrameShape(QFrame.Shape.NoFrame)
            sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            sa.setWidget(self.body_widget)
            outer.addWidget(sa, 1)
        else:
            outer.addWidget(self.body_widget, 1)

    def on_shown(self) -> None:
        """Called when the page becomes visible."""

    def on_tick(self) -> None:
        """Called periodically (~4 Hz) while visible."""

    def on_frame(self, seq: int, frame) -> None:
        """Called when a new capture frame is available while visible."""


def fmt_duration(seconds: float) -> str:
    seconds = int(max(0, seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
