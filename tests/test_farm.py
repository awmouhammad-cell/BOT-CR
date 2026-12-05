"""Crown farm routine driven against a fake game: menu -> battle -> end screen -> ..."""
from axiom.games.clash_royale.farm import CrownFarmRunner, read_screen, templates

from test_actions import Win, _bg


def _paste(f, key, x, y):
    t = templates()[key].image
    f[y:y + t.shape[0], x:x + t.shape[1]] = t


def frame(state):
    f = _bg(1)
    if state == "menu":
        _paste(f, "combat_button", 200, 760)
    elif state == "end":
        _paste(f, "rejouer", 110, 900)
        _paste(f, "ok_button", 300, 900)
    return f


class FarmGame:
    def __init__(self, battle_frames=3):
        self.state = "menu"
        self.battle_left = 0
        self.battle_frames = battle_frames
        self.clicks = []

    def frames(self):
        if self.state == "battle":
            self.battle_left -= 1
            if self.battle_left <= 0:
                self.state = "end"
            return frame("battle"), Win()
        return frame(self.state), Win()

    def focus(self, hwnd): pass
    def check(self): pass
    def release(self): pass
    def scroll(self, *a, **k): pass

    def click(self, x, y):
        t = templates()
        if self.state == "menu" and 760 <= y <= 760 + t["combat_button"].image.shape[0] + 5:
            self.clicks.append("combat")
            self.state, self.battle_left = "battle", self.battle_frames
        elif self.state == "end" and y > 880:
            if x < 290:
                self.clicks.append("rejouer")
                self.state, self.battle_left = "battle", self.battle_frames
            else:
                self.clicks.append("ok")
                self.state = "menu"


def test_read_screen():
    assert read_screen(frame("menu")).menu
    assert not read_screen(frame("menu")).end
    s = read_screen(frame("end"))
    assert s.end and not s.menu
    s = read_screen(frame("battle"))
    assert not s.end and not s.menu


def test_farm_cycles_and_returns_to_lobby():
    g = FarmGame()
    rep = CrownFarmRunner(g.frames, g, games=5, lobby_every=2, settle_s=0.001).run()
    assert rep.outcome == "terminé", rep.steps
    assert g.clicks == ["combat", "rejouer", "ok", "combat", "rejouer", "ok", "combat", "ok"]
    assert g.state == "menu"


def test_farm_dry_run_clicks_nothing():
    g = FarmGame()
    g.state = "end"
    from axiom.actions.input import DryRunInput
    rep = CrownFarmRunner(g.frames, DryRunInput(), settle_s=0.001).run()
    assert rep.outcome == "terminé (test)" and g.clicks == []
    assert "écran de fin" in rep.steps[-1]


def test_farm_stop():
    g = FarmGame(battle_frames=10 ** 9)
    r = CrownFarmRunner(g.frames, g, games=3, settle_s=0.001)
    r.cancel.set()
    rep = r.run()
    assert rep.outcome == "arrêté" and rep.clicks == []


def test_farm_report_counts_games():
    g = FarmGame()
    rep = CrownFarmRunner(g.frames, g, games=2, lobby_every=5, settle_s=0.001).run()
    assert rep.count == 2
