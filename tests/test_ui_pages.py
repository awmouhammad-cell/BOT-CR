"""Game choice and the Automatisation page (offscreen)."""
from axiom.app import build_context, parse_args
from axiom.ui.game_chooser import GameChooser, choose_game

from tests.test_ui import ctx, run_startup  # noqa: F401  (fixture reuse)


def test_clash_royale_pages(qtbot, qapp, ctx):  # noqa: F811
    ctx.config.game = "clash_royale"
    ctrl, _ = run_startup(qtbot, qapp, ctx, splash=False)
    w = ctrl.window
    assert ctx.profile.id == "clash_royale"
    assert set(w.pages) == {"home", "vision", "automation", "stats", "memory", "journal", "settings"}
    w.navigate("automation", animate=False)
    a = w.pages["automation"]
    assert set(a.buttons) == {"crown_farm"}
    assert not a.buttons["crown_farm"][1].isEnabled()        # real actions not allowed yet
    a.run_real(dry=True)                                      # test source: refused, no runner
    assert a._runner is None and "Aucune image" in a.act_status.text()
    ctx.db.add_task_event("crown_farm", "real", "terminé", "nombre=4 | Partie 4/4 terminée.")
    w.navigate("stats", animate=False)
    w.pages["stats"].on_shown()
    assert w.pages["stats"].auto_tiles["farm_games"].findChildren(object)
    w.navigate("memory", animate=False)
    w.close()


def test_afk_arena_automations(qtbot, qapp, tmp_path):
    c = build_context(parse_args(["--home", str(tmp_path), "--test-source", "--game", "afk_arena"]))
    try:
        assert choose_game(c)               # --game skips the chooser
        ctrl, _ = run_startup(qtbot, qapp, c, splash=False)
        assert c.profile.id == "afk_arena"
        a = ctrl.window.pages["automation"]
        assert set(a.buttons) == {"afk_campaign", "afk_daily"}
        a.spins["afk_stages"].setValue(7)
        assert c.config.actions.afk_stages == 7
        ctrl.window.close()
    finally:
        if c.capture:
            c.capture.stop()
        if c.db:
            c.db.close()


def test_game_chooser(qtbot, qapp):
    d = GameChooser("afk_arena")
    qtbot.addWidget(d)
    assert set(d.buttons) == {"clash_royale", "afk_arena", "mhw"}
    d.buttons["clash_royale"].click()
    assert d.choice == "clash_royale"
