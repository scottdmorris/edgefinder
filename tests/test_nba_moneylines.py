"""Game moneylines from PropLine's bulk request: parsed, archived per due game, and turned
into each side's no-vig win chance. Nothing here touches the real API."""

import datetime as dt

import pandas as pd
import pytest

from edgefinder.data import nba_moneylines, propline

EVENT = {"event_id": "oa1", "commence_time": "2026-11-24T00:00:00Z",
         "home": "Charlotte Hornets", "away": "Memphis Grizzlies"}


def h2h(away, home, line_type="main", period=None, changed="2026-11-23T03:00:00Z"):
    return {"key": "h2h", "line_type": line_type, "period": period, "outcomes": [
        {"name": "Charlotte", "side": "home", "price": home, "last_change_at": changed},
        {"name": "Memphis", "side": "away", "price": away, "last_change_at": changed}]}


GAME = {"id": 731168, "commence_time": "2026-11-24T00:00:00Z", "live": False,
        "home_team": "Charlotte Hornets", "away_team": "Memphis Grizzlies",
        "bookmakers": [
            {"key": "fanduel", "markets": [h2h(-150, 128), h2h(-120, 100, period="1h"),
                                           {"key": "player_points", "line_type": "main", "outcomes": []}]},
            {"key": "draftkings", "markets": [h2h(-145, 122, changed="2026-11-23T04:00:00Z")]},
            {"key": "bovada", "markets": [h2h(-140, 120)]}]}


def test_each_books_full_game_moneyline_is_read_by_side():
    rows = {r["book"]: r for r in nba_moneylines.parse(GAME)}
    assert set(rows) == {"fanduel", "draftkings"}                 # no bovada, no first half
    assert (rows["fanduel"]["away_odds"], rows["fanduel"]["home_odds"]) == (-150, 128)
    assert rows["draftkings"]["changed_at"] == "2026-11-23T04:00:00Z"


def test_a_moneyline_missing_a_side_is_skipped():
    one_sided = GAME | {"bookmakers": [{"key": "fanduel", "markets": [
        {"key": "h2h", "line_type": "main", "outcomes": [{"side": "home", "price": 120}]}]}]}
    assert nba_moneylines.parse(one_sided) == []
    assert nba_moneylines.parse({"bookmakers": None}) == []


def test_kalshi_game_winners_are_archived_and_selected_without_mixing_sources(tmp_path):
    path = tmp_path / "ml.csv"
    books = [*GAME["bookmakers"], {"key": "kalshi", "markets": [
        h2h(-149, 131) | {"suspended_at": "2026-11-23T03:00:00Z"}, h2h(-125, 115)]}]
    nba_moneylines.archive([GAME | {"bookmakers": books}], [(EVENT, "early")], "2026-11-23T15:00:00Z", path)
    frame = nba_moneylines.load(path)
    result = nba_moneylines.latest(frame, "kalshi")["oa1"]
    assert (result["book"], result["away_odds"], result["home_odds"]) == ("kalshi", -125, 115)
    assert result["away_pct"] + result["home_pct"] == pytest.approx(100)
    assert nba_moneylines.latest(frame, "draftkings")["oa1"]["away_odds"] == -145


def test_win_chances_have_the_vig_removed_and_sum_to_100():
    away, home = nba_moneylines.win_pcts(-150, 128)
    assert away == pytest.approx(57.8, abs=0.05) and home == pytest.approx(42.2, abs=0.05)
    assert away + home == pytest.approx(100.0)
    assert nba_moneylines.win_pcts(-110, -110) == (50.0, 50.0)


def test_only_due_games_that_have_not_tipped_are_archived(tmp_path):
    path = tmp_path / "ml.csv"
    other = EVENT | {"event_id": "oa2", "home": "Boston Celtics"}
    assert nba_moneylines.archive([GAME], [(EVENT, "early"), (other, "early")], "t1", path) == 2
    assert nba_moneylines.archive([GAME | {"live": True}], [(EVENT, "late")], "t2", path) == 0
    saved = pd.read_csv(path)
    assert list(saved.columns) == nba_moneylines.COLUMNS and len(saved) == 2
    assert set(saved["event_id"]) == {"oa1"} and set(saved["phase"]) == {"early"}
    assert nba_moneylines.archive([], [(EVENT, "early")], "t3", tmp_path / "none.csv") == 0
    assert not (tmp_path / "none.csv").exists()


def test_the_latest_price_of_the_chosen_book_wins_and_other_books_fill_in(tmp_path):
    path = tmp_path / "ml.csv"
    nba_moneylines.archive([GAME], [(EVENT, "early")], "2026-11-23T15:00:00+00:00", path)
    later = GAME | {"bookmakers": [{"key": "fanduel", "markets": [h2h(-170, 142)]}]}
    nba_moneylines.archive([later], [(EVENT, "late")], "2026-11-23T23:00:00+00:00", path)
    frame = nba_moneylines.load(path)
    fanduel = nba_moneylines.latest(frame, "fanduel")["oa1"]
    assert (fanduel["book"], fanduel["away_odds"], fanduel["home_odds"]) == ("fanduel", -170, 142)
    assert fanduel["away_pct"] + fanduel["home_pct"] == pytest.approx(100.0)
    assert fanduel["as_of"] == "2026-11-23T23:00:00+00:00"
    assert nba_moneylines.latest(frame, "draftkings")["oa1"]["away_odds"] == -145
    assert nba_moneylines.latest(frame, "kalshi")["oa1"]["book"] == "fanduel"   # no archived Kalshi quote
    assert nba_moneylines.latest(nba_moneylines.load(tmp_path / "missing.csv"), "fanduel") == {}


def test_the_bulk_request_asks_for_moneylines_without_a_second_call(monkeypatch):
    monkeypatch.setenv("PROPLINE_API_KEY", "secret-key")
    calls = []

    class Response:
        ok, status_code, headers = True, 200, {}

        def json(self):
            return [GAME]
    propline.fetch_slate(get=lambda url, **kw: calls.append(kw) or Response())
    assert len(calls) == 1
    assert {"h2h", "spreads", "totals"} <= set(calls[0]["params"]["markets"].split(","))
    propline.fetch_slate(get=lambda url, **kw: calls.append(kw) or Response(), in_play=True)
    assert set(calls[-1]["params"]["bookmakers"].split(",")) == {"fanduel", "draftkings", "kalshi"}


def _script():
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parents[1] / "scripts" / "nba_props_snapshot.py"
    spec = importlib.util.spec_from_file_location("snapshot_under_test_moneylines", path)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    return script


def test_the_snapshot_job_archives_moneylines_and_survives_their_failure(monkeypatch):
    script = _script()
    task = type("Task", (), {"event": EVENT, "phase": "late"})()
    monkeypatch.setenv("PROPLINE_API_KEY", "k")
    monkeypatch.setattr(propline, "fetch_slate", lambda: ([GAME], 900))
    script.archive_propline([task], None)
    assert len(pd.read_csv(nba_moneylines.MONEYLINES_PATH)) == 2
    props = []
    monkeypatch.setattr(propline, "archive", lambda *args: props.append(args) or 0)

    def broken(*args, **kwargs):
        raise OSError("disk full")
    monkeypatch.setattr(nba_moneylines, "archive", broken)
    script.archive_propline([task], None)                       # logged, not raised
    assert len(props) == 1                                      # the props archive still ran
    assert len(pd.read_csv(nba_moneylines.MONEYLINES_PATH)) == 2


def test_snapshot_locks_a_spread_using_only_projections_available_at_quote_time(monkeypatch):
    script = _script()
    trial = script.spread_trial
    now = dt.datetime.now(dt.timezone.utc)
    event = EVENT | {"commence_time": (now + dt.timedelta(hours=1)).isoformat()}
    game = GAME | {"commence_time": event["commence_time"], "bookmakers": [
        {"key": "draftkings", "markets": [{"key": "spreads", "line_type": "main", "outcomes": [
            {"side": "home", "point": -1.5, "price": -120}, {"side": "away", "point": 1.5, "price": 100},
        ]}]}]}
    day = script.nba_snapshot_plan.tip_date(event)
    locked_projection = script.nba_paper.build_ledger_rows(
        event, [{"player": "LaMelo Ball", "line": 23.5, "over_odds": -110, "under_odds": -110}],
        {"LaMelo Ball": {"player_id": 1, "mean": 28}}, (now - dt.timedelta(minutes=1)).isoformat(),
        day, model_version=trial.MODEL)
    future_projection = locked_projection[0] | {
        "recorded_at": (now + dt.timedelta(minutes=30)).isoformat(), "model_mean": 99,
    }
    monkeypatch.setattr(script.propline, "get_api_key", lambda: "test-only")
    monkeypatch.setattr(script.propline, "fetch_slate", lambda: ([game], 999))
    monkeypatch.setattr(script.nba_paper, "load_ledger", lambda: pd.DataFrame(locked_projection + [future_projection]))
    monkeypatch.setattr(script.nba_alt, "load_ledger", lambda: pd.DataFrame(columns=script.nba_alt.COLUMNS))

    def scores(roster, date, away, home, history):
        assert set(roster["projection"]) == {28}
        assert (away, home, date) == ("MEM", "CHA", day)
        return {away: {"projected": 105}, home: {"projected": 115}}

    monkeypatch.setattr(script.showcase, "game_scores", scores)
    models = type("Models", (), {"games": lambda self: pd.DataFrame({
        "season": [script.nba_stats.current_season(now.date())],
    })})()
    tasks = [script.nba_snapshot_plan.SnapshotTask(event, "late")]
    script.archive_propline(tasks, models)
    script.archive_propline(tasks, models)
    saved = trial.load()
    assert len(saved) == 1
    pick = saved.iloc[0]
    assert (pick.model_margin, pick.home_spread, pick.line, pick.odds, pick.gap) == (10, -1.5, -1.5, -120, 8.5)
    assert pd.Timestamp(pick.quoted_at) <= pd.Timestamp(pick.locked_at) < pd.Timestamp(pick.commence_time)
