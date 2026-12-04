import time

from axiom.capture.detector import GameDetector
from axiom.capture.win32 import Rect
from axiom.capture.windows import ProcessInfo, StaticWindowProvider, WindowInfo
from axiom.games.clash_royale.profile import CLASH_ROYALE
from axiom.vision.states import GameState, GameStateMachine, StateObservation

GPG = r"C:\Program Files\Google\Play Games\current\emulator\crosvm.exe"


def win(hwnd, title, proc, exe="", w=540, h=960, **kw):
    return WindowInfo(hwnd, title, "C", 100 + hwnd, proc, exe, Rect(0, 0, w, h + 30),
                      Rect(0, 30, w, h + 30), **kw)


def test_game_window_found_and_browser_ignored():
    p = StaticWindowProvider(
        [win(1, "Clash Royale - YouTube - Google Chrome", "chrome.exe"),
         win(2, "Clash Royale", "crosvm.exe", GPG), win(3, "Notepad", "notepad.exe")],
        [ProcessInfo(100, "crosvm.exe", GPG)])
    det = GameDetector(p, CLASH_ROYALE).detect()
    assert det.host_running and det.game_window.hwnd == 2


def test_no_game():
    p = StaticWindowProvider([win(3, "Notepad", "notepad.exe")])
    det = GameDetector(p, CLASH_ROYALE).detect()
    assert not det.host_running and det.game_window is None


def test_pinned_title():
    p = StaticWindowProvider([win(3, "Mon émulateur", "x.exe")])
    assert GameDetector(p, CLASH_ROYALE).detect("Mon émulateur").game_window.hwnd == 3


def test_state_machine_hysteresis_and_staleness():
    sm = GameStateMachine(confirm_count=3, stale_after_s=5)
    t = time.time()
    sm.observe(StateObservation(GameState.MAIN_MENU, 0.9, "t", t))
    sm.observe(StateObservation(GameState.MAIN_MENU, 0.9, "t", t + .1))
    assert sm.current.state == GameState.UNKNOWN
    sm.observe(StateObservation(GameState.MAIN_MENU, 0.9, "t", t + .2))
    assert sm.current.state == GameState.MAIN_MENU
    sm.observe(StateObservation(GameState.SHOP, 0.3, "t", t + .3))  # low confidence ignored
    assert sm.current.state == GameState.MAIN_MENU
    assert sm.tick(t + 10).state == GameState.UNKNOWN  # never stuck


def test_state_machine_capture_facts():
    sm = GameStateMachine()
    sm.observe(StateObservation(GameState.WINDOW_CLOSED, 1.0, "capture"))
    assert sm.current.state == GameState.WINDOW_CLOSED
    assert sm.clear_capture_fact("ok").state == GameState.UNKNOWN
