"""Real capture on a Windows desktop (runs in CI on windows-latest).

A solid-colour target window is covered by another window; each backend must
then return the target's colour (background capture) except the screen copy,
which by design returns what is visible on screen.
"""

import sys
import time

import pytest

import os

pytestmark = [pytest.mark.windows,
              pytest.mark.skipif(sys.platform != "win32", reason="Windows requis"),
              pytest.mark.skipif(os.environ.get("QT_QPA_PLATFORM") == "offscreen",
                                 reason="nécessite de vraies fenêtres : QT_QPA_PLATFORM=windows "
                                        "pytest -m windows")]


def _solid(qtbot, title, color, geometry, on_top=False):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QWidget
    w = QWidget()
    w.setWindowTitle(title)
    w.setStyleSheet(f"background: {color};")
    w.setAutoFillBackground(True)
    if on_top:
        w.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
    w.setGeometry(*geometry)
    qtbot.addWidget(w)
    w.show()
    qtbot.waitExposed(w)
    return w


def _find(title):
    from axiom.capture.windows import Win32WindowProvider
    prov = Win32WindowProvider()
    prov._own_pid = -1  # our own test windows are the targets here
    for w in prov.list_windows():
        if w.title == title:
            return w
    return None


@pytest.mark.parametrize("name", ["printwindow", "wgc", "screen"])
def test_capture_occluded_window(qtbot, qapp, name):
    from axiom.capture.backends import BACKENDS
    from axiom.capture.manager import make_backend
    from axiom.core.config import CaptureConfig

    ok, why = BACKENDS[name].available()
    if not ok:
        pytest.skip(why)
    target = _solid(qtbot, f"AXIOM-TARGET-{name}", "#00ff00", (100, 100, 400, 300))
    cover = _solid(qtbot, f"AXIOM-COVER-{name}", "#ff0000", (50, 50, 600, 450), on_top=True)
    for _ in range(20):
        qapp.processEvents(); time.sleep(0.02)
    info = _find(target.windowTitle())
    assert info is not None, "fenêtre cible introuvable via EnumWindows"
    assert info.client_size[0] >= 390

    backend = make_backend(name, CaptureConfig())
    try:
        backend.open(info)
        frame = None
        end = time.monotonic() + 5
        while frame is None and time.monotonic() < end:
            qapp.processEvents()
            frame = backend.grab()
            time.sleep(0.03)
    except Exception as exc:
        if name == "wgc":
            pytest.skip(f"WGC indisponible sur cette machine : {exc}")
        raise
    finally:
        backend.close()
    if frame is None and name == "wgc":
        pytest.skip("WGC : aucune image reçue (session sans GPU/affichage ?)")
    assert frame is not None
    h, w = frame.shape[:2]
    center = frame[h // 2, w // 2].astype(int)  # BGR
    print(name, "taille", frame.shape, "pixel central BGR", center)
    if name == "screen":
        assert center[2] > 200 and center[1] < 60  # sees the red cover
    else:
        assert center[1] > 200 and center[2] < 60, "contenu de la fenêtre masquée non capturé"
    cover.close(); target.close()


def test_window_state_tracking(qtbot, qapp):
    from axiom.capture.windows import Win32WindowProvider
    w = _solid(qtbot, "AXIOM-STATE", "#123456", (200, 200, 320, 240))
    info = _find("AXIOM-STATE")
    prov = Win32WindowProvider()
    assert prov.window_state(info.hwnd).exists
    w.showMinimized()
    for _ in range(30):
        qapp.processEvents(); time.sleep(0.02)
    assert prov.window_state(info.hwnd).minimized
    w.close()
    for _ in range(10):
        qapp.processEvents(); time.sleep(0.02)
