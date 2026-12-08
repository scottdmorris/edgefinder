"""Tonight's suggested slips on Live: the trials' recorded slips, each tracked leg by leg."""

import datetime as dt

from fastapi.testclient import TestClient

from edgefinder.api import app as api_app
from edgefinder.api import live, service
from edgefinder.tracking import suggested_record as sr
from test_long_shot import NOW, payload

TODAY = dt.date(2026, 11, 15)


def test_trial_offers_are_the_days_recorded_slips_one_per_trial():
    first = sr.archive(payload(), NOW, experiment=sr.LONG_SHOT_EXPERIMENT["id"])
    sr.archive(payload(n=10), NOW, experiment=sr.LONG_SHOT_EXPERIMENT["id"])     # not the day's first
    sr.archive(payload(n=9), NOW)                                                 # offered, no trial
    offers = sr.trial_offers("2026-11-15")
    assert [(o["trial"], o["id"]) for o in offers] == [(sr.LONG_SHOT_EXPERIMENT["id"], first)]
    assert len(offers[0]["payload"]["legs"]) == 8
    assert sr.trial_offers("2026-11-16") == []


def _with_quote_ids(p: dict) -> dict:
    return p | {"legs": [leg | {"quote_id": 100 + i} for i, leg in enumerate(p["legs"])]}


def test_each_trial_slip_is_tracked_with_its_pregame_price(monkeypatch):
    sr.archive(_with_quote_ids(payload()), NOW, experiment=sr.LONG_SHOT_EXPERIMENT["id"])
    monkeypatch.setattr(service, "today", lambda: TODAY)
    asked = []
    monkeypatch.setattr(live, "track", lambda day, book, model, ids: asked.append((day, book, model, ids))
                        or {"status": "Live", "legs": []})
    [slip] = live.suggested()
    assert asked == [("2026-11-15", "kalshi", "context-v2", list(range(100, 108)))]
    assert (slip["style"], slip["book_name"], slip["legs_count"], slip["tracked"]["status"], slip["error"]) == (
        "Long shot", "Kalshi", 8, "Live", None)
    assert slip["pays"] == round(1.33 ** 8, 2) and slip["chance_pct"] == 10.0


def test_a_slip_the_board_no_longer_lists_says_why_instead_of_failing(monkeypatch):
    sr.archive(_with_quote_ids(payload()), NOW, experiment=sr.LONG_SHOT_EXPERIMENT["id"])
    monkeypatch.setattr(service, "today", lambda: TODAY)

    def gone(*args):
        raise service.NotFound("Some saved selections are no longer on the board.")
    monkeypatch.setattr(live, "track", gone)
    [slip] = live.suggested()
    assert slip["tracked"] is None and "no longer on the board" in slip["error"]


def test_the_route_is_not_mistaken_for_a_game_id(monkeypatch):
    monkeypatch.setattr(live, "suggested", lambda: [{"id": "x"}])
    response = TestClient(api_app.app).get("/api/live/suggested")
    assert response.status_code == 200 and response.json() == [{"id": "x"}]
