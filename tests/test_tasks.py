from axiom.tasks.manager import TaskManager
from axiom.tasks.simgame import SimCard, SimulatedGame
from axiom.tasks.upgrades import prioritize
from axiom.memory.database import Database


class RealGameStub:
    environment = "real"

    def __init__(self):
        self.actions = []

    def screen(self):
        return "menu"

    def act(self, action, arg=""):
        self.actions.append(action)

    def claimable(self):
        return {"daily_gift": 1}


def _game(**kw):
    g = SimulatedGame(seed=kw.pop("seed", 1), flaky=kw.pop("flaky", 0.0))
    g.state.cards = {"hog_rider": SimCard("hog_rider", 9, 60, 50, 1000),
                     "knight": SimCard("knight", 7, 200, 100, 400),
                     "cannon": SimCard("cannon", 8, 10, 50, 1000)}
    return g


def test_claims_all_rewards_in_simulation():
    g = _game()
    m = TaskManager()
    res = m.run_all(g)
    assert res["daily_gift"] == "done" and res["chests"] == "done"
    assert g.claimable() == {"daily_gift": 0, "chests": 0, "missions": 0, "events": 0, "pass": 0}
    assert res["upgrades"] == "nothing"  # budget 0 by default
    assert g.spent == {"gold": 0, "gems": 0}


def test_second_run_has_nothing_to_do():
    g = _game()
    m = TaskManager()
    m.run_all(g)
    res = TaskManager().run_all(g)
    assert res["daily_gift"] == "nothing"


def test_never_acts_in_the_real_game():
    env = RealGameStub()
    res = TaskManager(gold_budget=10**6, confirm=lambda t: True).run_all(env)
    assert set(res.values()) == {"blocked"}
    assert env.actions == []


def test_upgrades_need_confirmation_and_budget():
    g = _game()
    m = TaskManager(gold_budget=5000, confirm=lambda t: False, deck=["hog_rider"])
    assert m.run_task(g, m.task("upgrades")) == "nothing"
    assert g.spent["gold"] == 0
    asked = []
    m = TaskManager(gold_budget=1200, confirm=lambda t: asked.append(t) or True, deck=["hog_rider"])
    assert m.run_task(g, m.task("upgrades")) == "done"
    assert g.spent["gold"] <= 1200 and g.spent["gems"] == 0
    assert "gemme" in asked[0]
    assert g.state.cards["hog_rider"].level == 10  # deck card first


def test_retries_through_loading_screens_and_never_loops():
    g = _game(flaky=0.5, seed=4)
    m = TaskManager()
    res = m.run_all(g)
    assert all(v in ("done", "nothing", "failed") for v in res.values())
    assert len(g.log) < 6 * 3 * 40
    for t in m.tasks:
        assert t.attempts <= t.max_attempts


def test_disabled_category_is_skipped_and_logged():
    db = Database(":memory:")
    db.migrate()
    g = _game()
    m = TaskManager(enabled={"chests": False}, db=db)
    res = m.run_all(g)
    assert res["chests"] == "skipped"
    assert g.state.free_chests_ready == 2
    assert any(e["task_id"] == "chests" and e["state"] == "skipped" for e in db.task_events())


def test_manual_checklist_for_real_game():
    items = TaskManager(enabled={"pass": False}).manual_checklist()
    ids = [t.id for t, _ in items]
    assert "pass" not in ids and "daily_gift" in ids
    assert all(steps for _, steps in items)


def test_upgrade_priority_and_budget():
    cards = {"a": SimCard("a", 10, 9, 5, 500), "b": SimCard("b", 5, 9, 5, 300),
             "c": SimCard("c", 5, 1, 5, 100)}
    opts = prioritize(cards, ["a"], gold_available=10000, gold_budget=600)
    assert [o.card_id for o in opts] == ["a", "b"]
    assert opts[0].affordable and not opts[1].affordable
