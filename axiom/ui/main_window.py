"""AXIOM main window: sidebar navigation, pages and the UI refresh loop."""

from __future__ import annotations

import logging
import sys
import threading
import time
import traceback

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel,
                               QMainWindow, QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from .. import __slogan__, __version__
from ..capture.manager import CaptureState
from ..vision.states import GameState, StateObservation
from .components.widgets import StatusPill
from .icons import icon
from .logo import app_icon, render_pixmap
from .pages.data import MemoryPage, StatsPage
from .pages.home import STATE_COLORS, HomePage
from .pages.hunt import HuntPage
from .pages.journal import JournalPage
from .pages.automation import AutomationPage
from .pages.settings import SettingsPage
from .pages.vision import VisionPage
from .themes import palette as P

log = logging.getLogger("axiom.ui.main")

NAV = [("home", "Accueil"), ("vision", "Vision"), ("automation", "Automatisation"),
       ("stats", "Statistiques"), ("memory", "Mémoire"),
       ("journal", "Journal"), ("settings", "Paramètres")]


def nav_for(profile) -> list[tuple[str, str]]:
    """Monster Hunter gets the « Chasse » page instead of the tap automations."""
    if profile is not None and profile.id == "mhw":
        return [("hunt", "Chasse") if k == "automation" else (k, t) for k, t in NAV]
    return list(NAV)


class UiWatchdog:
    """Detects UI freezes: a background thread checks a heartbeat set by a Qt timer."""

    def __init__(self, threshold_s: float = 2.0):
        self.threshold = threshold_s
        self._beat = time.monotonic()
        self._stop = threading.Event()
        self._main_ident = threading.get_ident()
        self._reported = False
        self._thread = threading.Thread(target=self._run, name="axiom-ui-watchdog", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def beat(self) -> None:
        now = time.monotonic()
        if self._reported:
            log.warning("Interface de nouveau réactive après %.1f s de blocage.", now - self._beat)
            self._reported = False
        self._beat = now

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(0.5):
            lag = time.monotonic() - self._beat
            if lag > self.threshold and not self._reported:
                self._reported = True
                frame = sys._current_frames().get(self._main_ident)
                where = "".join(traceback.format_stack(frame, limit=6)) if frame else "?"
                log.warning("Interface bloquée depuis %.1f s. Pile du thread principal :\n%s",
                            lag, where)


class MainWindow(QMainWindow):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.nav = nav_for(ctx.profile)
        self.setWindowTitle(f"AXIOM — {__slogan__}")
        self.setWindowIcon(app_icon())
        self.resize(1440, 900)
        self.setMinimumSize(1100, 700)

        root = QWidget()
        root.setObjectName("Root")
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self._build_sidebar())

        content = QWidget()
        content.setObjectName("Content")
        v = QVBoxLayout(content)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self._build_topbar())
        self.stack = QStackedWidget()
        v.addWidget(self.stack, 1)
        h.addWidget(content, 1)
        self.setCentralWidget(root)

        self.pages = {}
        action_page = HuntPage if "hunt" in dict(self.nav) else AutomationPage
        for cls in (HomePage, VisionPage, action_page, StatsPage,
                    MemoryPage, JournalPage, SettingsPage):
            page = cls(ctx)
            self.pages[page.key] = page
            self.stack.addWidget(page)

        self._last_seq = -1
        self._fade_anim = None
        self.frame_timer = QTimer(self)
        self.frame_timer.timeout.connect(self._on_frame_timer)
        self.frame_timer.start(16)
        self.tick_timer = QTimer(self)
        self.tick_timer.timeout.connect(self._on_tick)
        self.tick_timer.start(250)
        self.sys_timer = QTimer(self)
        self.sys_timer.timeout.connect(self._on_sys)
        self.sys_timer.start(1000)

        self.watchdog = UiWatchdog()
        self.watchdog.start()

        QShortcut(QKeySequence("Ctrl+Shift+X"), self, activated=self.emergency_stop)
        QShortcut(QKeySequence("Ctrl+Return"), self,
                  activated=lambda: ctx.capture and ctx.capture.start())
        for i, (key, _) in enumerate(self.nav[:9], start=1):
            QShortcut(QKeySequence(f"Ctrl+{i}"), self, activated=lambda k=key: self.navigate(k))

        start = ctx.config.interface.last_page if ctx.config.interface.last_page in self.pages else "home"
        self.navigate(start, animate=False)

    # -- layout -----------------------------------------------------------------
    def _build_sidebar(self) -> QFrame:
        side = QFrame()
        side.setObjectName("Sidebar")
        side.setFixedWidth(236)
        v = QVBoxLayout(side)
        v.setContentsMargins(16, 20, 16, 16)
        v.setSpacing(4)
        brand = QHBoxLayout()
        logo = QLabel()
        pm = render_pixmap(88)
        pm.setDevicePixelRatio(2)
        logo.setPixmap(pm)
        brand.addWidget(logo)
        names = QVBoxLayout()
        names.setSpacing(0)
        n = QLabel("AXIOM")
        n.setObjectName("BrandName")
        s = QLabel(__slogan__)
        s.setObjectName("BrandSlogan")
        names.addWidget(n)
        names.addWidget(s)
        brand.addLayout(names, 1)
        v.addLayout(brand)
        v.addSpacing(22)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_buttons: dict[str, QPushButton] = {}
        for i, (key, text) in enumerate(self.nav, start=1):
            b = QPushButton(f"  {text}")
            b.setObjectName("NavButton")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setIcon(icon(key, P.TEXT_MUTED))
            b.setToolTip(f"{text} (Ctrl+{i})")
            b.clicked.connect(lambda _=False, k=key: self.navigate(k))
            self.nav_group.addButton(b)
            self.nav_buttons[key] = b
            v.addWidget(b)
        v.addStretch(1)
        game = QLabel(f"Jeu : {self.ctx.profile.display_name if self.ctx.profile else '—'}")
        game.setObjectName("SidebarFooter")
        ver = QLabel(f"Version {__version__}")
        ver.setObjectName("SidebarFooter")
        v.addWidget(game)
        v.addWidget(ver)
        return side

    def _build_topbar(self) -> QWidget:
        bar = QWidget()
        bar.setFixedHeight(54)
        bar.setStyleSheet(f"border-bottom: 1px solid {P.BORDER};")
        h = QHBoxLayout(bar)
        h.setContentsMargins(28, 8, 28, 8)
        h.setSpacing(10)
        h.addStretch(1)
        self.host_name = self.ctx.profile.host.display_name if self.ctx.profile else "Plateforme"
        self.pill_host = StatusPill(f"{self.host_name} : —")
        self.pill_capture = StatusPill("Capture : arrêtée")
        self.pill_errors = StatusPill("Aucune erreur", P.SUCCESS)
        for p in (self.pill_host, self.pill_capture, self.pill_errors):
            p.setStyleSheet(p.styleSheet() + " QLabel { border: none; }")
            h.addWidget(p)
        return bar

    # -- navigation ------------------------------------------------------------------
    def navigate(self, key: str, animate: bool = True) -> None:
        page = self.pages[key]
        for k, b in self.nav_buttons.items():
            b.setChecked(k == key)
            b.setIcon(icon(k, P.TEXT if k == key else P.TEXT_MUTED))
        if self.stack.currentWidget() is page:
            return
        self.stack.setCurrentWidget(page)
        self._last_seq = -1  # push the current frame to the new page
        page.on_shown()
        page.on_tick()
        if animate:
            eff = QGraphicsOpacityEffect(page)
            page.setGraphicsEffect(eff)
            anim = QPropertyAnimation(eff, b"opacity", self)
            anim.setDuration(180)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.finished.connect(lambda: page.setGraphicsEffect(None))
            anim.start()
            self._fade_anim = anim
        if self.ctx.config.interface.last_page != key:
            self.ctx.config.interface.last_page = key
            try:
                self.ctx.config_store.save()
            except OSError:
                pass

    def current_page(self):
        return self.stack.currentWidget()

    # -- loops -----------------------------------------------------------------------
    def _on_frame_timer(self) -> None:
        cap = self.ctx.capture
        if cap is None or not cap.running:
            return
        seq, frame, _ts = cap.latest()
        if frame is None or seq == self._last_seq:
            return
        self._last_seq = seq
        self._classify(frame)
        page = self.current_page()
        if page.key in ("home", "vision", "hunt"):
            page.on_frame(seq, frame)

    def _classify(self, frame) -> None:
        """Screen recognition with the user-trained model, throttled to analysis_fps."""
        clf = self.ctx.classifier
        cap = self.ctx.capture
        if clf is None or not clf.ready or cap is None or cap.status().test_source:
            self.ctx.last_prediction = None
            return
        now = time.monotonic()
        if now < getattr(self, "_next_classify", 0.0):
            return
        self._next_classify = now + 1.0 / max(1, self.ctx.config.analysis.analysis_fps)
        try:
            pred = clf.predict(frame)
        except Exception as exc:  # noqa: BLE001 - recognition errors are logged, not hidden
            log.error("Reconnaissance d'écran impossible : %s", exc)
            self.ctx.classifier = None
            return
        self.ctx.last_prediction = pred
        if self.ctx.state_machine is not None:
            self.ctx.state_machine.observe(StateObservation(pred.state, pred.confidence, "modèle d'écrans"))

    def _on_tick(self) -> None:
        self.watchdog.beat()
        ctx = self.ctx
        cap = ctx.capture
        s = cap.status() if cap else None
        self._feed_state_machine(s)
        det = (s.detection if s and s.detection else None) or ctx.last_detection
        if det is None or not det.platform_supported:
            self.pill_host.set(f"{self.host_name} : non vérifié", P.TEXT_DIM)
        elif det.host_running:
            self.pill_host.set(f"{self.host_name} : détecté", P.SUCCESS)
        else:
            self.pill_host.set(f"{self.host_name} : non détecté", P.WARNING)
        if s is None or not cap.running:
            self.pill_capture.set("Capture : arrêtée", P.TEXT_DIM)
        else:
            extra = f" · {s.capture_fps:.0f} FPS" if s.state == CaptureState.CAPTURING else ""
            label = "SOURCE DE TEST" if s.test_source else s.state_label
            self.pill_capture.set(f"Capture : {label}{extra}", STATE_COLORS.get(s.state, P.TEXT_MUTED))
        err = ctx.log_buffer.last_of_level(("ERROR",))
        if err and time.time() - err.ts < 300:
            self.pill_errors.set(f"Erreur récente ({time.strftime('%H:%M', time.localtime(err.ts))})",
                                 P.ERROR)
        else:
            self.pill_errors.set("Aucune erreur récente", P.SUCCESS)
        self.current_page().on_tick()

    def _feed_state_machine(self, s) -> None:
        sm = self.ctx.state_machine
        if sm is None or s is None:
            return
        if s.state == CaptureState.WINDOW_CLOSED:
            sm.observe(StateObservation(GameState.WINDOW_CLOSED, 1.0, "capture"))
        elif s.state == CaptureState.CAPTURING and s.frozen:
            sm.observe(StateObservation(GameState.FROZEN, 1.0, "capture"))
        elif s.state == CaptureState.CAPTURING:
            sm.clear_capture_fact("capture rétablie")
        sm.tick()

    def _on_sys(self) -> None:
        if self.ctx.sysmon is not None:
            self.ctx.last_sample = self.ctx.sysmon.sample()
        self.pages["stats"].record_sample()

    # -- lifecycle -------------------------------------------------------------------
    def emergency_stop(self) -> None:
        log.warning("ARRÊT D'URGENCE demandé (Ctrl+Maj+X) : actions et capture arrêtées.")
        tasks = self.pages.get("automation") or self.pages.get("hunt")
        if tasks is not None and hasattr(tasks, "stop_real"):
            tasks.stop_real()
        if self.ctx.capture:
            self.ctx.capture.stop()

    def fade_in(self) -> None:
        self.setWindowOpacity(0.0)
        self.show()
        try:
            from ..capture.win32 import set_dark_title_bar
            set_dark_title_bar(int(self.winId()), (0x12, 0x12, 0x1C))
        except Exception:
            pass
        anim = QPropertyAnimation(self, b"windowOpacity", self)
        anim.setDuration(380)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.start()
        self._show_anim = anim

    def closeEvent(self, event) -> None:
        hunt = self.pages.get("hunt")
        if hunt is not None:
            hunt.stop_real("fermeture d'AXIOM")
        for t in (self.frame_timer, self.tick_timer, self.sys_timer):
            t.stop()
        self.watchdog.stop()
        if self.ctx.capture:
            self.ctx.capture.stop()
        super().closeEvent(event)
