"""AXIOM logo geometry - single source of truth for the app, the launch
animation and the exported SVG/PNG/ICO files.

Design: a geometric letter "A" whose two legs meet at a sharp apex and whose
crossbar is replaced by a hexagonal "core" - a ring with a bright nucleus -
linked to the legs by two short bridges. Coordinates use a 512×512 canvas.
"""

from __future__ import annotations

import math

CANVAS = 512

LEFT_LEG = [(256, 36), (256, 116), (150, 468), (82, 468)]
RIGHT_LEG = [(256, 36), (430, 468), (362, 468), (256, 116)]

CORE_CENTER = (256, 352)
CORE_RADIUS = 58
CORE_RING_WIDTH = 14
NUCLEUS_RADIUS = 22

# Bridges joining the inner edge of each leg to the core ring.
LEFT_BRIDGE = [(187, 344), (205, 344), (205, 360), (182, 360)]
RIGHT_BRIDGE = [(307, 344), (325, 344), (330, 360), (307, 360)]

COLORS = {
    "leg_top": "#C4B5FD",
    "leg_mid": "#8B5CF6",
    "leg_bottom": "#5B21B6",
    "ring": "#A78BFA",
    "nucleus": "#F5F3FF",
    "glow": "#8B5CF6",
}


def hexagon(cx: float, cy: float, r: float, rotation_deg: float = 0.0) -> list[tuple[float, float]]:
    """Pointy-sided hexagon (vertices at left/right)."""
    pts = []
    for i in range(6):
        a = math.radians(60 * i + rotation_deg)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _poly(points) -> str:
    return " ".join(f"{x:.2f},{y:.2f}" for x, y in points)


def svg(size: int = 512, with_background: bool = False) -> str:
    """Return the logo as a standalone SVG document."""
    cx, cy = CORE_CENTER
    outer = hexagon(cx, cy, CORE_RADIUS)
    inner = hexagon(cx, cy, CORE_RADIUS - CORE_RING_WIDTH)
    nucleus = hexagon(cx, cy, NUCLEUS_RADIUS, 30)
    bg = (f'<rect width="{CANVAS}" height="{CANVAS}" rx="112" fill="#0B0B12"/>'
          if with_background else "")
    c = COLORS
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {CANVAS} {CANVAS}">
  <title>AXIOM</title>
  <defs>
    <linearGradient id="leg" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="{c['leg_top']}"/>
      <stop offset="0.45" stop-color="{c['leg_mid']}"/>
      <stop offset="1" stop-color="{c['leg_bottom']}"/>
    </linearGradient>
    <radialGradient id="glow" cx="0.5" cy="0.5" r="0.5">
      <stop offset="0" stop-color="{c['glow']}" stop-opacity="0.55"/>
      <stop offset="1" stop-color="{c['glow']}" stop-opacity="0"/>
    </radialGradient>
  </defs>
  {bg}
  <circle cx="{cx}" cy="{cy}" r="{CORE_RADIUS * 1.9:.1f}" fill="url(#glow)"/>
  <polygon points="{_poly(LEFT_LEG)}" fill="url(#leg)"/>
  <polygon points="{_poly(RIGHT_LEG)}" fill="url(#leg)"/>
  <polygon points="{_poly(LEFT_BRIDGE)}" fill="{c['ring']}"/>
  <polygon points="{_poly(RIGHT_BRIDGE)}" fill="{c['ring']}"/>
  <path fill-rule="evenodd" fill="{c['ring']}" d="M{_poly(outer)}Z M{_poly(inner)}Z"/>
  <polygon points="{_poly(nucleus)}" fill="{c['nucleus']}"/>
</svg>
"""


# ---------------------------------------------------------------------------
# Qt rendering (imported lazily so the geometry stays usable without Qt)
def paint_logo(painter, rect, progress: dict | None = None) -> None:
    """Paint the logo into ``rect`` (QRectF) with QPainter.

    ``progress`` animates the parts: keys ``left``, ``right``, ``bridges``,
    ``ring``, ``nucleus``, ``glow`` each in 0..1 (1 = assembled). Omitted keys
    default to 1.
    """
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainterPath, QPolygonF, QRadialGradient

    p = {"left": 1.0, "right": 1.0, "bridges": 1.0, "ring": 1.0, "nucleus": 1.0, "glow": 1.0}
    if progress:
        p.update(progress)

    def ease(t: float) -> float:
        t = max(0.0, min(1.0, t))
        return 1 - (1 - t) ** 3

    painter.save()
    s = min(rect.width(), rect.height()) / CANVAS
    painter.translate(rect.center().x() - CANVAS * s / 2, rect.center().y() - CANVAS * s / 2)
    painter.scale(s, s)
    painter.setRenderHint(painter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)

    def poly(points, dx=0.0, dy=0.0):
        return QPolygonF([QPointF(x + dx, y + dy) for x, y in points])

    cx, cy = CORE_CENTER

    # glow
    g = ease(p["glow"])
    if g > 0:
        rg = QRadialGradient(QPointF(cx, cy), CORE_RADIUS * 2.2)
        col = QColor(COLORS["glow"])
        col.setAlphaF(0.55 * g)
        rg.setColorAt(0, col)
        col2 = QColor(COLORS["glow"])
        col2.setAlphaF(0.0)
        rg.setColorAt(1, col2)
        painter.setBrush(QBrush(rg))
        painter.drawEllipse(QPointF(cx, cy), CORE_RADIUS * 2.2, CORE_RADIUS * 2.2)

    grad = QLinearGradient(0, 36, 0, 468)
    grad.setColorAt(0, QColor(COLORS["leg_top"]))
    grad.setColorAt(0.45, QColor(COLORS["leg_mid"]))
    grad.setColorAt(1, QColor(COLORS["leg_bottom"]))

    for key, pts, direction in (("left", LEFT_LEG, -1), ("right", RIGHT_LEG, 1)):
        t = ease(p[key])
        if t <= 0:
            continue
        painter.setOpacity(t)
        dx = direction * 120 * (1 - t)
        dy = 160 * (1 - t)
        painter.setBrush(QBrush(grad))
        painter.drawPolygon(poly(pts, dx, dy))

    t = ease(p["bridges"])
    if t > 0:
        painter.setOpacity(t)
        painter.setBrush(QColor(COLORS["ring"]))
        painter.drawPolygon(poly(LEFT_BRIDGE, -30 * (1 - t), 0))
        painter.drawPolygon(poly(RIGHT_BRIDGE, 30 * (1 - t), 0))

    t = ease(p["ring"])
    if t > 0:
        painter.setOpacity(t)
        rot = -120 * (1 - t)
        scale = 0.4 + 0.6 * t
        path = QPainterPath()
        path.setFillRule(Qt.FillRule.OddEvenFill)
        path.addPolygon(poly(hexagon(cx, cy, CORE_RADIUS * scale, rot)))
        path.closeSubpath()
        path.addPolygon(poly(hexagon(cx, cy, (CORE_RADIUS - CORE_RING_WIDTH) * scale, rot)))
        path.closeSubpath()
        painter.setBrush(QColor(COLORS["ring"]))
        painter.drawPath(path)

    t = ease(p["nucleus"])
    if t > 0:
        painter.setOpacity(t)
        painter.setBrush(QColor(COLORS["nucleus"]))
        painter.drawPolygon(poly(hexagon(cx, cy, NUCLEUS_RADIUS * (0.2 + 0.8 * t), 30 + 90 * (1 - t))))

    painter.restore()


def render_pixmap(size: int):
    """QPixmap of the logo with a transparent background."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QPainter, QPixmap

    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    paint_logo(painter, QRectF(0, 0, size, size))
    painter.end()
    return pm


def app_icon():
    """QIcon for windows and the taskbar (prefers the shipped ICO/PNG)."""
    from PySide6.QtGui import QIcon

    from ..core.paths import resource_path

    ico = resource_path("assets", "logos", "axiom.ico")
    if ico.exists():
        return QIcon(str(ico))
    icon = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(render_pixmap(s))
    return icon
