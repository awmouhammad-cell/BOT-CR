"""Monster Hunter: World V0.1: knowledge base, HUD bar reading, observation page."""
import numpy as np
import pytest

from axiom.games.mhw import knowledge
from axiom.games.mhw.perception.hud import HudCalibration, HudTracker, read_bar
from axiom.games.mhw.perception.status import IMPLEMENTED, INFO_ITEMS

GREEN = (60, 200, 60)      # BGR
YELLOW = (40, 210, 230)    # BGR


def hud_frame(hp_px: int, st_px: int, w: int = 1920, h: int = 1080, noise: bool = True) -> np.ndarray:
    rng = np.random.default_rng(hp_px * 7 + st_px)
    f = (rng.integers(10, 50, (h, w, 3), dtype=np.uint8) if noise
         else np.zeros((h, w, 3), np.uint8))
    x0 = int(0.055 * w)
    if hp_px:
        f[int(0.040 * h):int(0.040 * h) + 12, x0:x0 + hp_px] = GREEN
    if st_px:
        f[int(0.060 * h):int(0.060 * h) + 8, x0:x0 + st_px] = YELLOW
    # A green tree far from the HUD must be ignored (outside the region).
    f[700:900, 900:1000] = GREEN
    return f


# -- knowledge -----------------------------------------------------------------
def test_knowledge_is_consistent():
    kb = knowledge.load()
    assert len(kb.weapons["weapons"]) == 14
    assert len({w["id"] for w in kb.weapons["weapons"]}) == 14
    mons = kb.monsters["monsters"]
    assert len(mons) == kb.monsters["count"] == 71
    assert len({m["id"] for m in mons}) == 71
    assert sum(m["expansion"] == "iceborne" for m in mons) == 35
    gj = kb.monster("great_jagras")["details"]
    assert gj["weakness_element"]["fire"] == 3 and gj["source"].startswith("https://")
    assert not kb.supported_weapons()          # no weapon claimed as playable yet
    sns = kb.movesets["sword_and_shield"]
    assert sns["source"].startswith("https://") and len(sns["moves"]) >= 10
    assert kb.unverified_points()              # unknowns are listed, not hidden


def test_info_items_honest():
    implemented = {i.key for i in INFO_ITEMS if i.status == IMPLEMENTED}
    assert implemented == {"health", "stamina", "ailment", "combat"}
    assert all(i.needs for i in INFO_ITEMS)


# -- HUD -----------------------------------------------------------------------
def test_read_bar_finds_lengths():
    cal = HudCalibration()
    f = hud_frame(500, 380)
    hp = read_bar(f, "health", cal)
    st = read_bar(f, "stamina", cal)
    assert hp.found and abs(hp.length_px - 500) <= 2
    assert st.found and abs(st.length_px - 380) <= 2


def test_missing_bar_is_not_invented():
    r = read_bar(hud_frame(0, 0), "health", HudCalibration())
    assert not r.found and r.length_px == 0


def test_tracker_learns_reference_and_reports_percent(tmp_path):
    store = tmp_path / "refs.json"
    t = HudTracker(store=store)
    for _ in range(4):
        out = t.update(hud_frame(600, 400))
    assert out["health"].reference_px == pytest.approx(600, abs=2)
    for _ in range(4):
        out = t.update(hud_frame(300, 100))
    assert out["health"].percent == pytest.approx(50, abs=1)
    assert out["stamina"].percent == pytest.approx(25, abs=1)
    # Not calibrated: confidence is capped and the note says so.
    assert out["health"].confidence <= 0.8 and "non confirmées" in out["health"].note
    # The reference is persisted.
    t2 = HudTracker(store=store)
    out = t2.update(hud_frame(150, 400))
    assert out["health"].percent == pytest.approx(25, abs=1)


def test_tracker_first_frame_has_no_percent():
    out = HudTracker().update(hud_frame(600, 400))
    assert out["health"].found and out["health"].percent is None and not out["health"].certain


def test_tracker_flags_moved_bar():
    t = HudTracker()
    for _ in range(4):
        t.update(hud_frame(600, 400))
    moved = np.roll(hud_frame(600, 400, noise=False), 200, axis=1)
    out = t.update(moved)
    assert out["health"].confidence < 0.5 and not out["health"].certain


def test_calibration_roundtrip(tmp_path):
    p = tmp_path / "cal.json"
    cal = HudCalibration()
    cal.verified = True
    cal.save(p)
    assert HudCalibration.load(p).verified
    p.write_text("{oops", encoding="utf-8")
    assert not HudCalibration.load(p).verified    # unreadable -> defaults, logged


def test_hud_read_is_fast():
    import time
    t = HudTracker()
    f = hud_frame(500, 300)
    t0 = time.perf_counter()
    for _ in range(10):
        t.update(f)
    assert (time.perf_counter() - t0) / 10 < 0.05


# -- page ----------------------------------------------------------------------
def test_mhw_hunt_page(qtbot, qapp, tmp_path):
    from axiom.app import build_context, parse_args
    from tests.test_ui import run_startup
    c = build_context(parse_args(["--home", str(tmp_path), "--test-source", "--game", "mhw"]))
    try:
        ctrl, _ = run_startup(qtbot, qapp, c, splash=False)
        w = ctrl.window
        assert c.profile.id == "mhw"
        assert "hunt" in w.pages and "automation" not in w.pages
        w.navigate("hunt", animate=False)
        page = w.pages["hunt"]
        page.on_frame(1, hud_frame(500, 300))
        assert page.world.health.found
        assert page.info_table.rowCount() == len(INFO_ITEMS)
        page.run_test(dry=True)
        assert "rien envoyé" in page.test_state.text()
        page.start_ai()                                   # not authorised: refused
        assert page.brain is None and "autorisation" in page.ai_state.text()
        page.chk_allow.setChecked(True)
        page.start_ai()                                   # test source: refused
        assert page.brain is None
        page.sp_heal.setValue(55)
        assert page.settings.heal_below == 55 and page.survival_path.exists()
        s = w.pages["settings"]
        assert s.keys_editor is not None
        from axiom.games.mhw.control.bindings import Binding
        s.keys_editor.set_binding("dodge", Binding("key", 0x2D, "X"))
        assert page.bindings["dodge"].label == "X"
        page._reset()
        assert not page.tracker.refs
        w.emergency_stop()
        w.close()
    finally:
        if c.capture:
            c.capture.stop()
        if c.db:
            c.db.close()


# -- V0.2: poison, minimap, sharpness ---------------------------------------------
PURPLE = (200, 60, 150)    # BGR, hue ≈ 145
RED = (40, 40, 220)


def test_poison_on_health_row_only(tmp_path):
    t = HudTracker()
    for _ in range(4):
        t.update(hud_frame(600, 400))
    f = hud_frame(0, 400)
    x0 = int(0.055 * 1920)
    f[43:55, x0:x0 + 500] = PURPLE                       # health bar turned purple
    out = t.update(f)
    assert out["health"].poisoned and abs(out["health"].length_px - 500) <= 2
    g = hud_frame(300, 400)
    g[150:156, x0:x0 + 700] = PURPLE                     # purple sharpness gauge, lower row
    assert not t.update(g)["health"].poisoned


def minimap_frame(ring=None):
    from axiom.games.mhw.perception.minimap import MinimapCalibration
    import cv2
    f = hud_frame(500, 300)
    cal = MinimapCalibration()
    c = (int(cal.center[0] * 1920), int(cal.center[1] * 1080))
    r = int(cal.radius * 1920)
    cv2.circle(f, c, r, (200, 200, 200), -1)             # bright map (must not count as white ring)
    if ring is not None:
        cv2.circle(f, c, r, ring, 8)                     # coloured border (red / yellow)
        if ring == (255, 255, 255):
            cv2.circle(f, c, int(r * 1.09), ring, 14)    # white glow outside the map
    return f


def test_minimap_ring_levels():
    from axiom.games.mhw.perception.minimap import MinimapReader
    m = MinimapReader()
    assert m.read(minimap_frame()).level == "none"
    assert m.read(minimap_frame(RED)).level == "red"
    assert m.read(minimap_frame((40, 210, 230))).level == "yellow"
    assert m.read(minimap_frame((255, 255, 255))).level == "white"


def test_sharpness_under_stamina():
    from axiom.games.mhw.perception.sharpness import read_sharpness
    f = hud_frame(500, 300)
    x0 = int(0.055 * 1920)
    st_rect = (x0, 118, 300, 8)                          # measured stamina row (≈ 11 % of 1080)
    f[st_rect[1] + 20:st_rect[1] + 26, x0 + 60:x0 + 200] = PURPLE
    r = read_sharpness(f, st_rect)
    assert r.level == "purple" and r.confidence <= 0.4      # never certain before calibration
    assert read_sharpness(f, None).level is None


# -- control -------------------------------------------------------------------------
def test_bindings_defaults_and_persistence(tmp_path):
    from axiom.games.mhw.control.bindings import ACTIONS, Binding, Bindings
    b = Bindings(tmp_path / "keys.json")
    assert b["move_forward"].label == "Z" and b["move_forward"].code == 0x11
    assert b["attack"] == Binding("mouse", "LMB", "Clic gauche")
    assert len({a.id for a in ACTIONS}) == len(ACTIONS)
    b.set("dodge", Binding("key", 0x2D, "X"))
    b.save()
    assert Bindings(tmp_path / "keys.json")["dodge"].label == "X"
    (tmp_path / "bad.json").write_text('{"dodge": {"kind": "key", "code": -4}}', encoding="utf-8")
    bad = Bindings(tmp_path / "bad.json")
    assert bad.error and bad["dodge"].label == "Espace"


def test_controller_releases_everything():
    from axiom.games.mhw.control.bindings import Bindings
    from axiom.games.mhw.control.input import Controller, DryRunBackend, NotInFront, Stopped
    be = DryRunBackend()
    front = [True]
    ctl = Controller(be, Bindings(), lambda: front[0], stop_key=lambda: False)
    ctl.hold("move_forward")
    ctl.hold("guard")
    ctl.release_all()
    assert be.events[-2:] in ([("up", "Z"), ("up", "Bouton souris 5")],
                              [("up", "Bouton souris 5"), ("up", "Z")])
    assert not ctl.held
    ctl.hold("dash")
    front[0] = False
    with pytest.raises(NotInFront):
        ctl.press("attack")
    assert not ctl.held and be.events[-1] == ("up", "Maj")       # released when focus is lost
    front[0] = True
    ctl.stop()
    with pytest.raises(Stopped):
        ctl.press("attack")


def test_stop_key_stops():
    from axiom.games.mhw.control.bindings import Bindings
    from axiom.games.mhw.control.input import Controller, DryRunBackend, Stopped
    ctl = Controller(DryRunBackend(), Bindings(), stop_key=lambda: True)
    with pytest.raises(Stopped):
        ctl.press("attack")


def test_sns_combos():
    from axiom.games.mhw.combat.sword_and_shield import run_combo
    from axiom.games.mhw.control.bindings import Bindings
    from axiom.games.mhw.control.input import Controller, DryRunBackend
    be = DryRunBackend()
    ctl = Controller(be, Bindings(), stop_key=lambda: False)
    assert run_combo(ctl, "basic", speed=4) == 4
    downs = [lab for k, lab in be.events if k == "down"]
    assert downs == ["Bouton souris 4", "Clic gauche", "Clic gauche", "Clic gauche"]
    be.events.clear()
    run_combo(ctl, "backstep")
    assert be.events[0] == ("down", "S") and ("down", "Clic droit") in be.events
    assert not ctl.held


# -- survival and the AI loop --------------------------------------------------------------
class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def world(hp, conf=0.8, poisoned=False):
    from axiom.games.mhw.perception.hud import BarState
    from axiom.games.mhw.world import WorldState
    h = BarState("health", hp is not None, hp, conf, 100, 100, (0, 0, 1, 1), "", poisoned)
    return WorldState(health=h)


def test_survival_heals_and_verifies():
    from axiom.games.mhw.survival import SurvivalPolicy, SurvivalSettings
    clk = Clock()
    p = SurvivalPolicy(SurvivalSettings(heal_below=40, verify_s=4, cooldown_s=5), clk)
    assert p.decide(world(80)) is None
    d = p.decide(world(30))
    assert d.kind == "heal" and d.action == "slot1"
    clk.t = 2
    assert p.decide(world(60)) is None and p.stats["heal_ok"] == 1
    assert p.decide(world(30, conf=0.3)) is None            # uncertain reading: nothing done


def test_survival_gives_up_when_no_effect():
    from axiom.games.mhw.survival import SurvivalPolicy, SurvivalSettings
    clk = Clock()
    p = SurvivalPolicy(SurvivalSettings(heal_below=40, verify_s=4, cooldown_s=5, max_failures=2), clk)
    for i in range(2):
        clk.t = i * 10
        assert p.decide(world(30)).kind == "heal"
        clk.t = i * 10 + 5
        p.decide(world(30))                                  # health did not come back
    clk.t = 30
    assert p.decide(world(30)) is None and "heal" in p.disabled


def test_survival_cures_poison():
    from axiom.games.mhw.survival import SurvivalPolicy
    clk = Clock()
    p = SurvivalPolicy(clock=clk)
    d = p.decide(world(80, poisoned=True))
    assert d.kind == "antidote" and d.action == "slot2"
    clk.t = 1
    p.decide(world(78))
    assert p.stats["antidote_ok"] == 1


def test_brain_step_heals_in_front_only():
    from axiom.games.mhw.brain import HuntBrain
    from axiom.games.mhw.control.bindings import Bindings
    from axiom.games.mhw.control.input import Controller, DryRunBackend
    from axiom.games.mhw.survival import SurvivalPolicy, SurvivalSettings
    from axiom.games.mhw.world import Perception
    be = DryRunBackend()
    front = [False]
    ctl = Controller(be, Bindings(), lambda: front[0], stop_key=lambda: False)
    frames = {"seq": 0, "f": hud_frame(600, 400)}
    brain = HuntBrain(lambda: (frames["seq"], frames["f"], 0.0), Perception(HudTracker()),
                      SurvivalPolicy(SurvivalSettings(heal_below=40)), ctl)
    for i in range(5):                                       # learn the full bar
        frames["seq"] += 1
        brain.step()
    frames["f"] = hud_frame(150, 400)
    for i in range(4):
        frames["seq"] += 1
        brain.step()
    assert not be.events and brain.status.waiting_for_game   # game not in front: nothing sent
    front[0] = True
    for i in range(3):
        frames["seq"] += 1
        brain.step()
    assert ("down", "1") in be.events and brain.status.inputs == 1
    assert not ctl.held


def test_brain_thread_stops_and_releases():
    import time
    from axiom.games.mhw.brain import HuntBrain
    from axiom.games.mhw.control.bindings import Bindings
    from axiom.games.mhw.control.input import Controller, DryRunBackend
    from axiom.games.mhw.survival import SurvivalPolicy
    from axiom.games.mhw.world import Perception
    ctl = Controller(DryRunBackend(), Bindings(), stop_key=lambda: False)
    n = [0]

    def frames():
        n[0] += 1
        return n[0], hud_frame(600, 400), 0.0
    brain = HuntBrain(frames, Perception(HudTracker()), SurvivalPolicy(), ctl)
    brain.start()
    time.sleep(0.4)
    assert brain.running and brain.status.ticks > 0
    brain.stop("test")
    assert not brain.running and not ctl.held
