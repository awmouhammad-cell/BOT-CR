import logging

from axiom.core.events import EventBus
from axiom.core.logging import SUCCESS, VISION, setup_logging
from axiom.updater.checker import is_newer, parse_version


def test_event_bus_wildcards_and_errors():
    bus = EventBus()
    got = []
    bus.subscribe("capture.*", lambda e: got.append(("w", e.topic)))
    bus.subscribe("capture.state", lambda e: got.append(("x", e.data["s"])))
    bus.subscribe("capture.state", lambda e: 1 / 0)  # must not break others
    unsub = bus.subscribe("*", lambda e: got.append(("all", e.topic)))
    bus.publish("capture.state", s=1)
    unsub()
    bus.publish("capture.state", s=2)
    assert ("x", 1) in got and ("w", "capture.state") in got
    assert sum(1 for g in got if g[0] == "all") == 1


def test_log_buffer_levels(tmp_path):
    buf = setup_logging(tmp_path / "l.log", "INFO")
    log = logging.getLogger("axiom.test")
    start = buf.last_seq
    log.log(VISION, "vu")
    log.log(SUCCESS, "ok")
    log.debug("caché")
    new = buf.since(start)
    assert [e.level for e in new] == ["VISION", "SUCCESS"]
    assert buf.last_of_level(["SUCCESS"]).message == "ok"


def test_versions():
    assert parse_version("v0.10.2") == (0, 10, 2)
    assert parse_version("1") == (1, 0, 0)
    assert is_newer("v0.2.0", "0.1.0") and not is_newer("0.1.0", "0.1.0")


def test_update_picks_highest_release_including_prereleases():
    from axiom.updater.checker import pick_latest
    rels = [{"tag_name": "v0.6.0", "prerelease": True}, {"tag_name": "v0.10.0", "draft": True},
            {"tag_name": "v0.7.0", "prerelease": True}, {"tag_name": "nightly"}]
    assert pick_latest(rels)["tag_name"] == "v0.7.0"
    assert pick_latest([]) is None
