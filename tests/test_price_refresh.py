"""On-demand price refresh from PropLine: one request archives every pregame game's main lines
and FanDuel's X+ rungs, and the board's price check then counts those prices as fresh."""

import datetime as dt

import pandas as pd

from edgefinder.api import suggestion_service as ss
from edgefinder.data import price_refresh, propline
from test_suggestion_service import CHOSEN, NOW, history, table

TIP = "2026-11-05T00:00:00Z"


def game(over=-150, rung=-400, live=False) -> dict:
    return {"id": 1, "home_team": "Boston Celtics", "away_team": "Milwaukee Bucks",
            "commence_time": TIP, "live": live, "bookmakers": [{"key": "fanduel", "markets": [
                {"key": "player_points", "line_type": "main", "outcomes": [
                    {"description": "Jaylen Brown", "point": 24.5, "name": "Over", "price": over},
                    {"description": "Jaylen Brown", "point": 24.5, "name": "Under", "price": 120}]},
                {"key": "player_rebounds", "line_type": "milestone", "outcomes": [
                    {"description": "Jaylen Brown", "name": "6+ Rebounds", "price": rung}]}]}]}


EVENT = {"event_id": "e1", "commence_time": TIP, "home": "Boston Celtics", "away": "Milwaukee Bucks"}


def test_pregame_events_are_the_days_games_not_yet_started():
    ledger = pd.DataFrame([{"game_date": "2026-11-04", "event_id": "e1", "commence_time": TIP,
                            "home": "H", "away": "A"},
                           {"game_date": "2026-11-04", "event_id": "e0", "commence_time": "2026-11-04T19:00:00Z",
                            "home": "H", "away": "A"},
                           {"game_date": "2026-11-05", "event_id": "e9", "commence_time": TIP,
                            "home": "H", "away": "A"}])
    assert [e["event_id"] for e in price_refresh.pregame_events(ledger, "2026-11-04", NOW)] == ["e1"]


def test_one_request_archives_main_lines_and_x_plus_rungs():
    calls = []

    def fetch():
        calls.append(1)
        return [game()], 990
    result = price_refresh.refresh([EVENT], NOW, fetch=fetch)
    assert calls == [1] and result["requests_left"] == 990
    assert result["lines"] == 1 and result["rungs"] == 1
    lines = propline.load_snapshots()
    assert lines.iloc[0]["phase"] == "refresh" and lines.iloc[0]["over_odds"] == -150
    rung = price_refresh.load_milestones().iloc[0]
    assert (rung.stat, rung.player, rung.line, rung.over_odds) == ("rebounds", "Jaylen Brown", 5.5, -400)


def test_a_game_already_live_is_not_refreshed():
    result = price_refresh.refresh([EVENT], NOW, fetch=lambda: ([game(live=True)], 5))
    assert result["lines"] == 0 and result["rungs"] == 0


def test_refreshed_prices_count_as_fresh_and_replace_the_old_odds(monkeypatch):
    monkeypatch.setattr(ss.nba_props, "load_snapshots", pd.DataFrame)
    monkeypatch.setattr(ss.nba_props, "load_book_snapshots", pd.DataFrame)
    pool, ledger = table()
    stale = ss.enrich(pool, CHOSEN, ledger, pd.DataFrame(), history(), NOW)
    brown = stale[(stale.player_id == 1) & (stale.Side == "Over")].index[0]
    assert "Price not checked in the last 90 minutes" in stale.loc[brown, "quality"]["warnings"]

    price_refresh.refresh([EVENT], NOW - dt.timedelta(minutes=5), fetch=lambda: ([game(over=-150)], 9))
    fresh = ss.enrich(pool, CHOSEN, ledger, pd.DataFrame(), history(), NOW)
    assert fresh.loc[brown, "Odds"] == -150
    assert "Price not checked in the last 90 minutes" not in fresh.loc[brown, "quality"]["warnings"]


def test_a_refreshed_x_plus_rung_gets_its_new_price(monkeypatch):
    monkeypatch.setattr(ss.nba_props, "load_snapshots", pd.DataFrame)
    monkeypatch.setattr(ss.nba_props, "load_book_snapshots", pd.DataFrame)
    pool, ledger = table()
    rung = pool[(pool.player_id == 1) & (pool.Side == "Over")].iloc[0].copy()
    rung[["stat_key", "Stat", "Side", "line", "Odds"]] = ["rebounds", "Rebounds", "6+", 5.5, -200]
    first = ledger[ledger.player_id == 1].iloc[0]
    ladder = pd.DataFrame([{"event_id": "e1", "player_id": 1, "threshold": 6, "stat": "rebounds",
                            "model_version": "ewma-v1", "commence_time": TIP,
                            "recorded_at": first.recorded_at}])
    price_refresh.refresh([EVENT], NOW - dt.timedelta(minutes=5), fetch=lambda: ([game(rung=-400)], 9))
    out = ss.enrich(pd.concat([pool, pd.DataFrame([rung], index=[902])]), CHOSEN, ledger, ladder,
                    history().assign(reb=8, ast=4, fg3m=2), NOW)
    assert out.loc[902, "Odds"] == -400
    assert abs(out.loc[902, "Market %"] - 80.0) < 0.01
    assert "Price not checked in the last 90 minutes" not in out.loc[902, "quality"]["warnings"]


def kalshi_row(threshold: int, yes: float, no: float) -> dict:
    return {"is_liquid": True, "away": "MIL", "home": "BOS", "game_date": "2026-11-04",
            "player": "Jaylen Brown", "stat": "points", "threshold": threshold,
            "yes_ask": yes, "no_ask": no}


def test_a_kalshi_refresh_is_free_and_counts_as_fresh_for_its_own_number(monkeypatch):
    pool, ledger = table()
    ledger = ledger.assign(book="kalshi")
    chosen = CHOSEN | {"book": "kalshi"}
    stale = ss.enrich(pool, chosen, ledger, pd.DataFrame(), history(), NOW)
    brown = stale[(stale.player_id == 1) & (stale.Side == "Over")].index[0]
    assert "Price not checked in the last 90 minutes" in stale.loc[brown, "quality"]["warnings"]

    result = price_refresh.refresh_kalshi([EVENT], NOW - dt.timedelta(minutes=5),
                                          fetch=lambda: [kalshi_row(25, 0.60, 0.42)])
    assert result["lines"] == 1 and result["requests_left"] is None
    # a newer price for another number on the same player must not replace this one
    price_refresh.refresh_kalshi([EVENT], NOW - dt.timedelta(minutes=1),
                                 fetch=lambda: [kalshi_row(30, 0.20, 0.82)])
    fresh = ss.enrich(pool, chosen, ledger, pd.DataFrame(), history(), NOW)
    assert fresh.loc[brown, "Odds"] == -150
    assert "Price not checked in the last 90 minutes" not in fresh.loc[brown, "quality"]["warnings"]
    assert "This number changed in the latest sportsbook snapshot" not in fresh.loc[brown, "quality"]["warnings"]


def test_the_scheduled_job_refreshes_kalshi_for_games_tipping_within_four_hours():
    def at(hours: float) -> dict:
        return {"event_id": str(hours), "commence_time": (NOW + dt.timedelta(hours=hours)).isoformat()}
    chosen = price_refresh.kalshi_auto_events([at(-0.5), at(1), at(3.9), at(5)], NOW)
    assert [e["event_id"] for e in chosen] == ["1", "3.9"]


# ---- the scheduled job's own PropLine refresh, between the early and late snapshots

AUTO_NOW = dt.datetime(2026, 12, 6, 23, 0, tzinfo=dt.timezone.utc)


def _auto_event(event_id: str, minutes_to_tip: int) -> dict:
    tip = AUTO_NOW + dt.timedelta(minutes=minutes_to_tip)
    return {"event_id": event_id, "commence_time": tip.isoformat().replace("+00:00", "Z")}


def _archive(*saved: tuple[str, int]) -> pd.DataFrame:
    return pd.DataFrame([{"event_id": event_id,
                          "fetched_at": (AUTO_NOW - dt.timedelta(minutes=age)).isoformat()}
                         for event_id, age in saved])


def test_the_job_refreshes_games_whose_prices_went_past_an_hour_before_tip():
    events = [_auto_event("old", 120), _auto_event("fresh", 120), _auto_event("far", 300),
              _auto_event("started", -10), _auto_event("never", 120)]
    archive = _archive(("old", 100), ("old", 75), ("fresh", 100), ("fresh", 30),
                       ("far", 120), ("started", 120))
    due = price_refresh.propline_auto_events(events, archive, AUTO_NOW)
    assert [e["event_id"] for e in due] == ["old"]


def test_the_job_skips_games_it_snapshots_this_run_and_an_empty_archive():
    events = [_auto_event("old", 80)]
    archive = _archive(("old", 200))
    assert price_refresh.propline_auto_events(events, archive, AUTO_NOW, skip={"old"}) == []
    assert price_refresh.propline_auto_events(events, _archive(), AUTO_NOW) == []
