import threading
import time

import pandas as pd

from edgefinder.api import service
from edgefinder.tracking import quote_evidence as qe


def test_a_stale_value_is_served_at_once_while_a_new_one_is_built(monkeypatch):
    service.clear_cache()
    clock = [1000.0]
    monkeypatch.setattr(service.time, "monotonic", lambda: clock[0])
    assert service.cached(("k",), lambda: "first", 60, stale_ok=True) == "first"
    clock[0] += 61                                          # expired
    started, release = threading.Event(), threading.Event()

    def slow():
        started.set()
        release.wait(5)
        return "second"
    assert service.cached(("k",), slow, 60, stale_ok=True) == "first"   # no wait on the rebuild
    assert started.wait(5)
    assert service.cached(("k",), slow, 60, stale_ok=True) == "first"   # one rebuild at a time
    release.set()
    for _ in range(100):
        if service.cached(("k",), lambda: "third", 60, stale_ok=True) == "second":
            break
        time.sleep(0.01)
    assert service.cached(("k",), lambda: "third", 60, stale_ok=True) == "second"
    service.clear_cache()


def test_a_failed_background_rebuild_keeps_the_last_value(monkeypatch):
    service.clear_cache()
    clock = [1000.0]
    monkeypatch.setattr(service.time, "monotonic", lambda: clock[0])
    service.cached(("k",), lambda: "kept", 60, stale_ok=True)
    clock[0] += 61

    def broken():
        raise OSError("file locked")
    assert service.cached(("k",), broken, 60, stale_ok=True) == "kept"
    time.sleep(0.05)
    assert service.cached(("k",), lambda: "later", 60, stale_ok=True) in {"kept", "later"}
    service.clear_cache()


def test_a_players_history_is_shared_by_his_legs_and_gives_the_same_checks():
    games = pd.DataFrame({"player_id": [1] * 12, "game_date": pd.date_range("2026-11-01", periods=12),
                          "minutes": [30.0] * 12, "pts": list(range(12))})
    now = pd.Timestamp("2026-11-15T20:00:00Z")
    history = qe.History(games, 1, "2026-11-15")
    for line, side in [(5.5, "Over"), (8.5, "Under")]:
        row = {"date": "2026-11-15", "player_id": 1, "stat_key": "points", "Side": side, "line": line}
        assert qe.assess(row, games, now, now, history) == qe.assess(row, games, now, now)
