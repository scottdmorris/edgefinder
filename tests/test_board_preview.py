"""The noon preview: tonight's games on the board before their early snapshot, from PropLine
and Kalshi, in a file of their own that the paper record and the trials never read."""

import datetime as dt

import pandas as pd

from edgefinder.api import service
from edgefinder.data import propline
from edgefinder.tracking import nba_kalshi_ledger, nba_paper, nba_recording
from test_propline import FUTURE, FUTURE_GAME, GAME, FakeModels, load_snapshot_script

TIP = dt.datetime(2099, 11, 24, tzinfo=dt.timezone.utc)
NOON = TIP - dt.timedelta(hours=7)


class PointsModels(FakeModels):
    """FakeModels plus one points model, so the preview's points lines get priced."""

    def get(self):
        return [nba_recording.RegisteredModel(
            "context-v2", 1.0, lambda event, names: {n: {"player_id": 7, "mean": 25.0} for n in names})]


def test_propline_gives_fanduels_points_lines_with_both_sides():
    assert propline.fanduel_points_lines(GAME) == [
        {"player": "Miller", "line": 21.5, "over_odds": -112, "under_odds": -118}]


def test_a_game_is_previewed_from_ten_hours_out_until_the_early_snapshot_prices_it():
    script = load_snapshot_script()
    far, soon, started = (FUTURE | {"event_id": e, "commence_time": (NOON + dt.timedelta(hours=h)).isoformat()}
                          for e, h in (("far", 11), ("soon", 7), ("started", -1)))
    assert [e["event_id"] for e in script.preview_due([far, soon, started], NOON, set())] == ["soon"]
    assert script.preview_due([soon], NOON, {"soon"}) == []


def test_the_preview_prices_fanduel_into_its_own_file_once(monkeypatch, tmp_path):
    script, path = load_snapshot_script(), tmp_path / "preview.csv"
    monkeypatch.setenv("PROPLINE_API_KEY", "k")
    requests = []
    monkeypatch.setattr(propline, "fetch_slate", lambda: requests.append(1) or ([FUTURE_GAME], 900))
    monkeypatch.setattr(nba_kalshi_ledger, "fetch_kalshi_rows", list)        # Kalshi not listed yet
    monkeypatch.setattr(nba_paper, "load_ledger",
                        lambda p=None: pd.read_csv(p) if p and p.exists() else pd.DataFrame(columns=["event_id", "book"]))
    alt, alt_stats = tmp_path / "alt.csv", tmp_path / "alt_stats.csv"
    script.record_preview([FUTURE], NOON, PointsModels(), path=path, alt_path=alt, alt_stats_path=alt_stats)
    assert pd.read_csv(alt_stats)["stat"].tolist() == ["rebounds"]       # Miller 6+ rebounds
    rows = pd.read_csv(path)
    assert sorted(rows["stat"]) == ["points", "rebounds"] and set(rows["book"]) == {"fanduel"}
    script.record_preview([FUTURE], NOON, PointsModels(), path=path)           # already previewed
    assert requests == [1] and len(pd.read_csv(path)) == 2


def test_the_preview_skips_games_this_run_snapshots_and_never_fails_the_run(monkeypatch, tmp_path):
    script = load_snapshot_script()
    monkeypatch.setenv("PROPLINE_API_KEY", "k")
    calls = []
    monkeypatch.setattr(propline, "fetch_slate", lambda: calls.append(1) or ([FUTURE_GAME], 900))
    monkeypatch.setattr(nba_kalshi_ledger, "fetch_kalshi_rows", list)
    script.record_preview([FUTURE], NOON, PointsModels(), skip={FUTURE["event_id"]}, path=tmp_path / "p.csv")
    assert calls == []

    def broken():
        raise RuntimeError("PropLine down")
    monkeypatch.setattr(propline, "fetch_slate", broken)
    script.record_preview([FUTURE], NOON, PointsModels(), path=tmp_path / "p.csv")    # logged, not raised


def _rows(event: str, book: str) -> pd.DataFrame:
    return pd.DataFrame([{"event_id": event, "book": book, "game_date": "2099-11-23"}]).reindex(
        columns=nba_paper.COLUMNS)


def test_the_board_shows_preview_rows_only_where_the_ledger_has_none(monkeypatch, tmp_path):
    monkeypatch.setattr(service, "load_ledger", lambda: _rows("a", "fanduel"))
    pd.concat([_rows("a", "fanduel"), _rows("a", "kalshi"), _rows("b", "fanduel")]).to_csv(
        nba_paper.PREVIEW_PATH, index=False)
    service.clear_cache()
    board = service.board_ledger()
    assert sorted(zip(board["event_id"], board["book"])) == [("a", "fanduel"), ("a", "kalshi"), ("b", "fanduel")]
    assert len(board) == 3                                     # the ledger's own row, not the preview's
    assert service.preview_events("fanduel") == {"b"} and service.preview_events("kalshi") == {"a"}
    service.clear_cache()


def test_a_slip_with_a_preview_leg_is_never_archived_to_a_trial(monkeypatch):
    from test_long_shot import board
    table = board().assign(quality=[{"eligible": True}] * 18, Game="G", tip="2099-11-24T00:00:00Z")
    monkeypatch.setattr(service, "candidates", lambda *a: (table, {"date": "2099-11-23", "book": "kalshi",
                                                                   "model": "context-v2"}))
    monkeypatch.setattr(service, "_choose", lambda *a: ("2099-11-23", "kalshi", "context-v2", {}))
    monkeypatch.setattr(service, "_averages", dict)
    monkeypatch.setattr(service, "_tips", dict)
    archived = []
    monkeypatch.setattr(service.suggestion_service, "archive_idea", lambda *a, **kw: archived.append(a) or "id")
    monkeypatch.setattr(service, "preview_events", lambda book: {"e0"})
    service.clear_cache()
    [idea] = service.ideas(None, "kalshi", None, "Long shot")
    assert idea["offer_key"] is None
    assert archived == []
    monkeypatch.setattr(service, "preview_events", lambda book: set())
    archived.clear()
    service.clear_cache()
    [idea] = service.ideas(None, "kalshi", None, "Long shot")
    assert idea["offer_key"] and archived == []
    service.record_offer("2099-11-23", "kalshi", "context-v2", "Long shot", None, idea["offer_key"])
    assert len(archived) == 1
    service.clear_cache()


def test_the_trial_records_a_slip_from_fully_priced_games_when_the_shown_one_uses_the_preview(monkeypatch):
    from test_long_shot import board
    table = board().assign(quality=[{"eligible": True}] * 18, Game="G", tip="2099-11-24T00:00:00Z")
    monkeypatch.setattr(service, "candidates", lambda *a: (table, {"date": "2099-11-23", "book": "kalshi",
                                                                   "model": "context-v2"}))
    monkeypatch.setattr(service, "_choose", lambda *a: ("2099-11-23", "kalshi", "context-v2", {}))
    monkeypatch.setattr(service, "_averages", dict)
    monkeypatch.setattr(service, "_tips", dict)
    archived = []
    monkeypatch.setattr(service.suggestion_service, "archive_idea", lambda *a, **kw: archived.append(a[4]) or "id")
    monkeypatch.setattr(service, "preview_events", lambda book: {"e0"})
    service.clear_cache()
    [shown] = service.ideas(None, "kalshi", None, "Long shot")
    assert shown["tracked_id"] is None                         # the shown slip uses game e0's preview
    service.capture_ideas("2099-11-23", "kalshi", "context-v2", "Long shot")
    assert len(archived) == 1 and "e0" not in set(table.loc[archived[0], "event_id"])
    service.clear_cache()


def test_the_preview_fallback_uses_starred_legs_and_only_counts_a_trial_entry(monkeypatch):
    from edgefinder.tracking import suggested_record
    from test_long_shot import leg

    day, book, model = "2099-11-23", "fanduel", "context-v2"
    prices = [-130, -135, -140, -300, -300, -190]
    table = pd.DataFrame([leg(i, i, .85, odds=price, ev=(.85 * (1 - 100 / price) - 1) * 100)
                          for i, price in enumerate(prices)]).assign(
        quality=[{"eligible": True}] * 6, tip="2099-11-24T00:00:00Z", signal=["both"] * 5 + ["model"])
    chosen = {"date": day, "book": book, "model": model}
    monkeypatch.setattr(service, "candidates", lambda *a: (table, chosen))
    monkeypatch.setattr(service, "_averages", dict)
    monkeypatch.setattr(service, "_tips", dict)
    monkeypatch.setattr(service, "preview_events", lambda book: {"e0", "e1", "e2"})
    service.clear_cache()

    shown = service.ideas(day, book, model, "Higher hit rate")
    assert shown and all(idea["tracked_id"] is None for idea in shown)
    service.capture_ideas(day, book, model, "Higher hit rate")
    [recorded] = suggested_record.trial_offers(day)
    assert {leg["quote_id"] for leg in recorded["payload"]["legs"]} == {3, 4}
    assert suggested_record.summary()["offered"]["offered"] == 0
    assert suggested_record.summary()["experiment"]["offered"] == 1
    service.clear_cache()


def test_nightly_capture_and_repeated_reads_leave_offers_empty_until_one_is_shown(monkeypatch):
    from contextlib import closing

    from fastapi.testclient import TestClient

    from edgefinder.api.app import app
    from edgefinder.tracking import suggested_record
    from test_long_shot import leg

    day, book, model, style = "2099-11-23", "fanduel", "context-v2", "Higher hit rate"
    table = pd.DataFrame([leg(i, i, .85, odds=-150, ev=40) for i in range(6)]).assign(
        quality=[{"eligible": True}] * 6, tip="2099-11-24T00:00:00Z", signal="both")
    monkeypatch.setattr(service, "candidates", lambda *args: (table, {"date": day, "book": book, "model": model}))
    monkeypatch.setattr(service, "_averages", dict)
    monkeypatch.setattr(service, "_tips", dict)
    monkeypatch.setattr(service, "preview_events", lambda book: set())
    service.clear_cache()
    service.capture_ideas(day, book, model, style)
    ideas = service.ideas(day, book, model, style)
    assert len(ideas) > 1 and ideas == service.ideas(day, book, model, style)
    assert suggested_record.summary()["offered"]["offered"] == 0
    assert suggested_record.summary()["experiment"]["offered"] == 1
    request = {"date": day, "book": book, "model": model, "style": style, "offer_key": ideas[0]["offer_key"]}
    with closing(TestClient(app)) as client:
        first = client.post("/api/ideas/offer", json=request)
        repeat = client.post("/api/ideas/offer", json=request)
        assert first.status_code == repeat.status_code == 200
        assert first.json()["tracked_id"] and first.json() == repeat.json()
    assert suggested_record.summary()["offered"]["offered"] == 1
    service.clear_cache()
