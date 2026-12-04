import time

import pytest

from axiom.app import StartupController, build_context, parse_args
from axiom.ui import logo


@pytest.fixture
def ctx(tmp_path):
    c = build_context(parse_args(["--home", str(tmp_path), "--test-source"]))
    yield c
    from PySide6.QtWidgets import QApplication
    for w in QApplication.topLevelWidgets():  # destroy windows before the next test
        w.close()
        w.deleteLater()
    QApplication.processEvents()
    if c.capture:
        c.capture.stop()
    if c.db:
        c.db.close()


def run_startup(qtbot, qapp, ctx, splash):
    ctrl = StartupController(qapp, ctx, use_splash=splash)
    done = []
    ctrl.runner.finished.connect(done.append)
    ctrl.start()
    qtbot.waitUntil(lambda: bool(done), timeout=15000)
    return ctrl, done[0]


def test_startup_with_splash_and_navigation(qtbot, qapp, ctx):
    t0 = time.monotonic()
    ctrl, results = run_startup(qtbot, qapp, ctx, splash=True)
    assert all(r.ok or not r.step.critical for r in results)
    assert [r.step.key for r in results][-1] == "ui"
    qtbot.waitUntil(lambda: ctrl.window.isVisible(), timeout=8000)
    assert time.monotonic() - t0 < 6  # no artificial wait
    w = ctrl.window
    for key in w.pages:
        w.navigate(key, animate=False)
        assert w.current_page().key == key
        w._on_tick()
    ctx.capture.start()
    w.navigate("home", animate=False)
    qtbot.waitUntil(lambda: w.pages["home"].video.has_frame(), timeout=5000)
    w.emergency_stop()
    assert not ctx.capture.running
    # --test-source must not leak into the saved configuration
    assert ctx.config.capture.method == "auto"
    w.close()


def test_startup_without_splash(qtbot, qapp, ctx):
    ctrl, _ = run_startup(qtbot, qapp, ctx, splash=False)
    qtbot.waitUntil(lambda: ctrl.window.isVisible(), timeout=3000)
    ctrl.window.close()


def test_critical_failure_reported(qtbot, qapp, ctx, monkeypatch):
    from axiom.core import startup
    from axiom.core.errors import StartupError

    def boom(_ctx):
        raise StartupError("base cassée", "renommer le fichier")
    monkeypatch.setattr(startup, "open_database", boom)
    ctrl = StartupController(qapp, ctx, use_splash=True)
    failed = []
    ctrl.runner.failed.connect(failed.append)
    ctrl.start()
    qtbot.waitUntil(lambda: bool(failed), timeout=5000)
    assert failed[0].solution == "renommer le fichier"
    assert ctrl.splash._error is not None
    ctrl.splash.close()


def test_journal_filters(qtbot, qapp, ctx):
    ctrl, _ = run_startup(qtbot, qapp, ctx, splash=False)
    j = ctrl.window.pages["journal"]
    import logging
    logging.getLogger("axiom.test").error("erreur-unique-123")
    ctrl.window.navigate("journal", animate=False)
    j.on_tick()
    assert "erreur-unique-123" in j.view.toPlainText()
    j.levels["ERROR"].setChecked(False)
    assert "erreur-unique-123" not in j.view.toPlainText()
    j.levels["ERROR"].setChecked(True)
    j.search.setText("introuvable-xyz")
    assert "erreur-unique-123" not in j.view.toPlainText()
    j.search.setText("")
    j.clear_display()
    assert j.view.toPlainText() == ""
    ctrl.window.close()


def test_logo_svg_valid():
    import xml.etree.ElementTree as ET
    root = ET.fromstring(logo.svg())
    assert root.tag.endswith("svg")
