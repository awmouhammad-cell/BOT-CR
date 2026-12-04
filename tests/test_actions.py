"""Real-game free-offer routine, driven against a fake game made of the built-in templates."""
import cv2
import numpy as np
import pytest

from axiom.actions.input import ActionError, DryRunInput, frame_to_screen
from axiom.capture.win32 import Rect
from axiom.games.clash_royale import shop
from axiom.games.clash_royale.shop import FreeOfferRunner, analyse, green_button, templates

W, H = 541, 1020


def _bg(seed=0):
    rng = np.random.default_rng(seed)
    f = np.full((H, W, 3), (120, 110, 100), np.uint8)
    return np.clip(f.astype(int) + rng.integers(-15, 15, f.shape), 0, 255).astype(np.uint8)


def _paste(f, key, x, y):
    t = templates()[key].image
    f[y:y + t.shape[0], x:x + t.shape[1]] = t


def frame(state):
    f = _bg()
    _paste(f, "shop_tab", 12, 940)
    if state in ("deals_free", "deals_claimed", "deals_paid", "popup"):
        _paste(f, "deals_header", 128, 100)
        if state == "deals_claimed":
            _paste(f, "claimed", 25, 428)
        elif state == "deals_paid":
            _paste(f, "gold_coin", 130, 465)
        else:
            cv2.rectangle(f, (40, 460), (150, 495), (230, 230, 230), -1)   # "Gratuit" label, no price
    if state == "popup":
        f[300:700, 60:480] = (90, 60, 40)
        cv2.rectangle(f, (170, 600), (370, 660), (60, 200, 70), -1)       # green claim button
    return f


class Win:
    hwnd = 1
    client_rect = Rect(0, 0, W, H)
    rect = Rect(-8, -30, W + 8, H + 8)


class FakeGame:
    """Changes screen when AXIOM taps or scrolls, like the real game would."""

    def __init__(self, start="menu", free=True):
        self.state = start
        self.free = free
        self.log = []

    def frames(self):
        return frame(self.state), Win()

    # input backend interface
    def focus(self, hwnd): pass
    def check(self): pass
    def release(self): pass

    def click(self, x, y):
        self.log.append(("click", self.state, x, y))
        if self.state == "menu" and y > 900:
            self.state = "shop_top"
        elif self.state == "deals_free" and 190 < y < 520 and x < 180:
            self.state = "popup"
        elif self.state == "popup" and 600 <= y <= 660:
            self.state = "deals_claimed"

    def scroll(self, x, y, n, method="drag", distance=300):
        self.log.append(("scroll", self.state))
        if self.state == "shop_top":
            self.state = "deals_free" if self.free else "deals_paid"


def run(game):
    return FreeOfferRunner(game.frames, game, settle_s=0.01).run()


def test_analyse_built_in_templates():
    v = analyse(frame("deals_claimed"))
    assert v.deals and v.slot_visible and v.claimed and not v.priced
    v = analyse(frame("deals_free"))
    assert v.deals and v.slot_visible and not v.claimed and not v.priced
    assert analyse(frame("deals_paid")).priced == "or"
    v = analyse(frame("menu"))
    assert v.shop_tab and v.deals is None
    assert green_button(frame("popup")) is not None
    assert green_button(frame("menu")) is None


def test_full_claim_from_main_menu():
    g = FakeGame()
    rep = run(g)
    assert rep.outcome == "récupéré", rep.steps
    assert [c[0] for c in rep.clicks][0] == "bouton Magasin"
    assert g.state == "deals_claimed"
    assert any(e[0] == "scroll" for e in g.log)


def test_already_claimed_does_nothing():
    g = FakeGame(start="deals_claimed")
    rep = run(g)
    assert rep.outcome == "rien à faire" and rep.clicks == []


def test_never_taps_a_priced_offer():
    g = FakeGame(free=False)
    rep = run(g)
    assert rep.outcome == "rien à faire"
    assert all("offre" not in c[0] for c in rep.clicks)


def test_popup_with_price_is_refused(monkeypatch):
    g = FakeGame(start="popup")
    orig = frame

    def priced_popup(state):
        f = orig(state)
        if state == "popup":
            _paste(f, "gold_coin", 330, 612)
        return f

    monkeypatch.setitem(globals(), "frame", priced_popup)
    rep = run(g)
    assert rep.outcome == "échec" and "prix" in rep.error
    assert g.state == "popup"


def test_dry_run_sends_nothing():
    g = FakeGame(start="deals_free")
    inp = DryRunInput()
    rep = FreeOfferRunner(g.frames, inp, settle_s=0.01).run()
    assert rep.outcome == "terminé (test)"
    assert g.state == "deals_free" and g.log == []
    assert [a[0] for a in inp.actions] == ["focus", "click"]


def test_fails_cleanly_without_shop_button():
    class Battle(FakeGame):
        def frames(self):
            return _bg(3), Win()
    rep = run(Battle())
    assert rep.outcome == "échec" and "Magasin" in rep.error and rep.clicks == []


def test_cancel_stops_before_any_click():
    g = FakeGame()
    r = FreeOfferRunner(g.frames, g, settle_s=0.01)
    r.cancel.set()
    rep = r.run()
    assert rep.outcome == "arrêté" and rep.clicks == []


def test_frame_to_screen_picks_matching_rect():
    assert frame_to_screen(560, 1000, 10, 20, Rect(100, 140, 660, 1140), Rect(92, 100, 668, 1148)) == (110, 160)
    assert frame_to_screen(576, 1048, 0, 0, Rect(100, 140, 660, 1140), Rect(92, 100, 668, 1148)) == (92, 100)
    with pytest.raises(ActionError):
        frame_to_screen(560, 1000, 10, 20, None, None)


@pytest.mark.skipif(__import__("sys").platform != "win32", reason="Windows uniquement")
def test_windows_input_backend_loads_without_clicking():
    from axiom.actions.input import WinInput
    w = WinInput()
    w.check()
    w.release()
