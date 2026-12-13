"""The web app's API, run against a small made-up ledger (no files, no network)."""

import datetime as dt
from concurrent.futures import Future, ThreadPoolExecutor
from threading import Event

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from edgefinder.api import app as api_app
from edgefinder.api import record as record_api
from edgefinder.api import service
from edgefinder.data import job_health
from edgefinder.tracking import gap_log, nba_alt, nba_paper

DAY = "2026-11-04"
WHEN = "2026-11-04T17:00:00+00:00"
GAMES = [
    {"event_id": "e1", "commence_time": "2026-11-05T00:00:00Z",
     "home": "Boston Celtics", "away": "Milwaukee Bucks"},
    {"event_id": "e2", "commence_time": "2026-11-05T00:30:00Z",
     "home": "New York Knicks", "away": "Chicago Bulls"},
]
PLAYERS = [("Jaylen Brown", 1, 27.0, GAMES[0]), ("Jalen Brunson", 2, 34.0, GAMES[1])]


def test_same_key_concurrent_cache_misses_share_one_computation(monkeypatch):
    service.clear_cache()
    computing, waiting, release = Event(), Event(), Event()
    value = object()

    class ObservedFuture(Future):
        def result(self, timeout=None):
            waiting.set()
            return super().result(timeout)

    monkeypatch.setattr(service, "Future", ObservedFuture)

    def compute():
        computing.set()
        assert release.wait(5)
        return value

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(service.cached, ("shared-test",), compute)
        try:
            assert computing.wait(5)
            second = pool.submit(service.cached, ("shared-test",), object)
            assert waiting.wait(5)
        finally:
            release.set()
        assert first.result() is second.result() is value
    service.clear_cache()


def _ledger() -> pd.DataFrame:
    rows = []
    for name, pid, mean, event in PLAYERS:
        line = {"player": name, "line": 24.5, "over_odds": -110, "under_odds": -110}
        rows += nba_paper.build_ledger_rows(event, [line], {name: {"player_id": pid, "mean": mean}},
                                            WHEN, DAY, model_version="minutes-v1", dispersion=7.8)
    return pd.DataFrame(rows, columns=nba_paper.COLUMNS)


def _alt() -> pd.DataFrame:
    rows = []
    for name, pid, mean, event in PLAYERS:
        line = {"player": name, "line": 24.5, "over_odds": 130}
        rows += nba_alt.build_alt_rows(event, [line], {name: {"player_id": pid, "mean": mean}},
                                       WHEN, DAY, model_version="minutes-v1", dispersion=7.8)
    return pd.DataFrame(rows, columns=nba_alt.COLUMNS)


@pytest.fixture
def client(monkeypatch):
    service.clear_cache()
    monkeypatch.setattr(service, "today", lambda: dt.date.fromisoformat(DAY))
    # the morning of the game day: every game still to tip off
    monkeypatch.setattr(service, "now", lambda: dt.datetime.fromisoformat(f"{DAY}T15:00:00+00:00"))
    monkeypatch.setattr(service, "load_ledger", _ledger)
    monkeypatch.setattr(service, "load_alt", _alt)
    monkeypatch.setattr(service, "load_games", pd.DataFrame)
    monkeypatch.setattr(service, "nba_slate", lambda date: {})
    monkeypatch.setattr(job_health, "load", lambda: {})
    # the record's tamper log and gap log are real files: keep the tests away from them
    monkeypatch.setattr(record_api, "chain", lambda: {"started": False})
    monkeypatch.setattr(gap_log, "load", pd.DataFrame)
    yield TestClient(api_app.app)
    service.clear_cache()


def test_health_reports_both_jobs(client):
    body = client.get("/api/health").json()
    assert set(body) == {"snapshot", "settle"}
    assert {"level", "text"} <= set(body["snapshot"])


def test_public_preview_blocks_operator_actions_and_keeps_slip_calculations(client, monkeypatch):
    monkeypatch.setattr(api_app.app.state, "public_preview", True)
    def unexpected(*args):
        pytest.fail("Public visitor reached an operator action")

    monkeypatch.setattr(service, "refresh_prices", unexpected)
    monkeypatch.setattr(service, "record_offer", unexpected)
    for path in ("/api/ideas/offer", "/api/refresh"):
        assert client.post(path, json={}).status_code == 403
    for path in ("/api/openapi.json", "/api/docs"):
        assert client.get(path).status_code == 404
    result = client.get("/api/health")
    assert result.json()["public_preview"] is True
    assert "frame-ancestors 'none'" in result.headers["Content-Security-Policy"]
    assert result.headers["X-Content-Type-Options"] == "nosniff"
    assert client.get("/api/health", params={"query": "x" * 1024}).status_code == 414
    monkeypatch.setattr(service, "price_slip", lambda *args: {"legs": len(args[3])})
    assert client.post("/api/slip", json={"legs": [1, 2]}).json() == {"legs": 2}
    assert client.post("/api/slip", data={"legs": "1"}).status_code == 415
    too_large = client.post("/api/slip", json={"model": "x" * (16 * 1024)})
    assert too_large.status_code == 413


def test_public_preview_does_not_send_paper_offer_keys(client, monkeypatch):
    monkeypatch.setattr(api_app.app.state, "public_preview", True)
    ideas = [{"legs": [1, 2], "offer_key": "paper-trial-key"}]
    monkeypatch.setattr(service, "ideas", lambda *args: ideas)
    monkeypatch.setattr(service, "opening_ideas", lambda *args: {"ideas": ideas, "legs": []})
    params = {"style": "Higher hit rate"}
    assert client.get("/api/ideas", params=params).json()[0]["offer_key"] is None
    assert client.get("/api/ideas/opening", params=params).json()["ideas"][0]["offer_key"] is None
    assert ideas[0]["offer_key"] == "paper-trial-key"


def test_days_lists_each_game_day_with_a_label(client):
    days = client.get("/api/days").json()
    assert [d["date"] for d in days] == [DAY]
    assert days[0]["label"]


def test_slip_handoff_preserves_exact_side_and_skips_nonmatching_lines(client, monkeypatch):
    from edgefinder.api import slip_handoff

    rows = pd.DataFrame([
        {"Player": "Jaylen Brown", "Side": "Under", "line": 24.5},
        {"Player": "Jaylen Brown", "Side": "Under", "line": 25.0},
        {"Player": "Jaylen Brown", "Side": "25+", "line": 24.5},
    ], index=[1, 2, 3]).assign(stat_key="points", away_abbr="MIL", home_abbr="BOS", event_id="e1")
    monkeypatch.setattr(service, "candidates", lambda *args: (rows, {"date": DAY}))
    monkeypatch.setattr(service, "_tips", lambda: {"e1": GAMES[0]["commence_time"]})
    monkeypatch.setattr(slip_handoff, "_markets", lambda series: [
        {"player": "Jaylen Brown", "away": "MIL", "home": "BOS", "game_date": DAY, "threshold": 25,
         "ticker": "KXNBAPTS-26NOV04MILBOS-BOSJBROWN7-25"},
    ])
    payload = {"date": DAY, "legs": [1, 2, 3]}
    response = client.post("/api/slip/handoff/kalshi", json=payload)
    assert response.status_code == 200
    kalshi = response.json()["markets"]
    assert set(kalshi) == {"1", "3"}
    assert (kalshi["1"]["outcome"], kalshi["3"]["outcome"]) == ("No", "Yes")
    assert "marketTicker=KXNBAPTS-26NOV04MILBOS-BOSJBROWN7-25" in kalshi["1"]["url"]

    def market(line_type, name, point, market_id, selection):
        return {"key": "player_points", "line_type": line_type, "outcomes": [
            {"description": "Jaylen Brown", "name": name, "point": point,
             "book_market_id": market_id, "book_outcome_id": selection}]}

    listing = {"away_team": GAMES[0]["away"], "home_team": GAMES[0]["home"],
               "commence_time": GAMES[0]["commence_time"], "bookmakers": [{"key": "fanduel", "markets": [
                   market("main", "Under", 24.5, "42.123", "717.100:111"),
                   market("milestone", "25+ Points", None, "42.234", "717.200:222"),
               ]}]}
    monkeypatch.setattr(slip_handoff, "_fanduel_slate", lambda: [listing])
    fanduel = client.post("/api/slip/handoff/fanduel", json=payload).json()
    assert set(fanduel["markets"]) == {"1", "3"}
    assert fanduel["slip_url"] is None
    complete = client.post("/api/slip/handoff/fanduel", json=payload | {"legs": [3, 1]}).json()
    assert "marketId%5B0%5D=42.234&selectionId%5B0%5D=222" in complete["slip_url"]
    assert "marketId%5B1%5D=42.123&selectionId%5B1%5D=111" in complete["slip_url"]


def test_private_kalshi_combo_only_creates_and_verifies_all_selected_legs(client, monkeypatch, tmp_path):
    import base64

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from edgefinder.api import kalshi_combo

    key = Ed25519PrivateKey.generate()
    key_path = tmp_path / "test.pem"
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    monkeypatch.setenv("KALSHI_API_KEY_ID", "test-key")
    monkeypatch.setenv("KALSHI_PRIVATE_KEY_PATH", str(key_path))
    native = {
        11: {"ticker": "KXNBAPTS-26NOV04MILBOS-BOSJBROWN7-25", "event_ticker": "KXNBAPTS-26NOV04MILBOS", "outcome": "Yes"},
        12: {"ticker": "KXNBAREB-26NOV04CHINYK-NYKJBRUNSON11-4", "event_ticker": "KXNBAREB-26NOV04CHINYK", "outcome": "No"},
    }
    monkeypatch.setattr(api_app.slip_handoff, "resolve", lambda *args: {"markets": native.copy(), "partial": False})
    expected = [{"event_ticker": row["event_ticker"], "market_ticker": row["ticker"], "side": row["outcome"].lower()}
                for row in native.values()]
    event = "KXMVESPORTSMULTIGAMEEXTENDED-S2026ABCD"
    ticker = event + "-ABCDE"
    response_legs = list(reversed(expected))
    calls = []

    class Response:
        status_code = 200

        def json(self):
            return {"market_ticker": ticker, "event_ticker": event, "market": {
                "ticker": ticker, "event_ticker": event, "allowed_leg_misses": 0, "mve_selected_legs": response_legs}}

    def post(url, *, headers, json, timeout, allow_redirects):
        calls.append(url)
        assert url == kalshi_combo.HOST + kalshi_combo.PATH and allow_redirects is False
        assert json == {"selected_markets": expected, "with_market_payload": True}
        message = f'{headers["KALSHI-ACCESS-TIMESTAMP"]}POST{kalshi_combo.PATH}'.encode()
        key.public_key().verify(base64.b64decode(headers["KALSHI-ACCESS-SIGNATURE"]), message)
        return Response()

    monkeypatch.setattr(kalshi_combo.requests, "post", post)
    local = TestClient(api_app.app, base_url="http://localhost:8000", client=("127.0.0.1", 50000))
    route = "/api/slip/kalshi-combo"
    payload = {"date": DAY, "legs": [11, 12]}
    origin = {"Origin": "http://localhost:8000"}
    assert local.post(route, json=payload).status_code == 403
    assert local.post(route, json=payload, headers={"Origin": "https://elsewhere.test"}).status_code == 403
    assert local.post(route, json=payload, headers=origin | {"X-Forwarded-For": "127.0.0.1"}).status_code == 403
    monkeypatch.setattr(api_app.app.state, "public_preview", True)
    assert local.post(route, json=payload, headers=origin).status_code == 403
    monkeypatch.setattr(api_app.app.state, "public_preview", False)
    assert local.post(route, json=payload | {"legs": [11, 11]}, headers=origin).status_code == 422
    assert calls == []

    response = local.post(route, json=payload, headers=origin)
    assert response.status_code == 200
    assert response.json() == {"ticker": ticker, "legs": 2,
                               "url": f"https://kalshi.com/markets/kx/test/{event.lower()}?marketTicker={ticker}"}
    assert local.post(route, json=payload, headers=origin).json() == response.json()
    assert len(calls) == 1

    service.clear_cache()
    response_legs[0] = response_legs[0] | {"side": "yes"}
    mismatch = local.post(route, json=payload, headers=origin)
    assert mismatch.status_code == 502 and "url" not in mismatch.json()

    native.pop(12)
    assert local.post(route, json=payload, headers=origin).status_code == 422
    assert len(calls) == 2


def test_prop_history_uses_exact_line_and_only_games_before_slate(client, monkeypatch):
    games = pd.DataFrame([
        (1, "2026-11-05", "2026-27", 80, 30),
        (1, DAY, "2026-27", 75, 30),
        (1, "2026-11-03", "2026-27", 24, 30),
        (1, "2026-11-02", "2026-27", 30, 30),
        (1, "2026-11-01", "2026-27", 18, 30),
        (1, "2026-10-28", "2026-27", 0, 0),
        (1, "2026-04-10", "2025-26", 26, 30),
        (2, "2026-11-03", "2026-27", 70, 30),
    ], columns=["player_id", "game_date", "season", "pts", "minutes"])
    monkeypatch.setattr(service, "load_games", lambda: games)
    path = "/api/players/1/prop-history"
    params = {"date": DAY, "stat": "points", "line": 24}
    response = client.get(path, params=params)
    assert response.status_code == 200
    body = response.json()
    assert body == {
        "last5": {"over": 2, "under": 1, "pushes": 1},
        "last10": {"over": 2, "under": 1, "pushes": 1},
        "last20": {"over": 2, "under": 1, "pushes": 1},
        "season": {"over": 1, "under": 1, "pushes": 1},
    }
    half = client.get(path, params={**params, "line": 23.5}).json()
    assert half["season"] == {"over": 2, "under": 1, "pushes": 0}
    assert client.get(path, params={**params, "stat": "unknown"}).status_code == 422
    assert client.get(path, params={**params, "line": "NaN"}).status_code == 422


def test_board_defaults_to_the_latest_day_and_lists_every_leg(client):
    board = client.get("/api/board").json()
    assert board["date"] == DAY and board["book"] == "fanduel" and board["model"] == "minutes-v1"
    assert board["summary"]["games"] == 2
    assert {leg["player"] for leg in board["legs"]} == {"Jaylen Brown", "Jalen Brunson"}
    leg = board["legs"][0]
    assert leg["game_date"] == DAY
    assert {"id", "odds", "market_pct", "model_pct", "photo", "game_short", "bet"} <= set(leg)
    assert leg["projection"] in (27.0, 34.0)
    assert leg["projection_model"] == "Minutes"
    assert board["default_style"] in board["styles"]


def test_opening_slate_has_the_same_matchups_without_waiting_for_prop_evidence(client, monkeypatch):
    full = client.get("/api/board").json()
    fast = client.get("/api/board", params={"include_extras": False}).json()
    assert fast["legs"] == full["legs"]
    assert fast["x_plus_record"] == full["x_plus_record"]
    assert {"gaps", "steady", "signal_record"} <= full.keys()
    assert not ({"gaps", "steady", "signal_record"} & fast.keys())

    def no_enrichment(*args, **kwargs):
        pytest.fail("The opening slate should not wait for prop evidence")

    monkeypatch.setattr(service, "candidates", no_enrichment)
    early = client.get("/api/board/slate")
    assert early.status_code == 200
    assert "legs" not in early.json()
    for key in ("date", "days", "book", "books", "model", "models", "games"):
        assert early.json()[key] == full[key]


def test_board_minutes_rank_uses_last_ten_games_before_slate(client, monkeypatch):
    dates = list(pd.date_range(end="2026-11-03", periods=11)) + [pd.Timestamp(DAY), pd.Timestamp("2026-11-05")]
    games = pd.DataFrame({"player_id": 1, "game_date": dates, "season": "2026-27", "pts": 25,
                          "minutes": [10] + [32] * 10 + [45, 46]})
    monkeypatch.setattr(service, "load_games", lambda: games)
    board = client.get("/api/board").json()
    assert {leg["player_id"]: leg["minutes_last10"] for leg in board["legs"]} == {1: 32, 2: None}


def test_board_games_carry_tip_time_teams_and_logos_in_tip_order(client, monkeypatch):
    monkeypatch.setattr(service, "_teams", lambda: {1: "BOS", 2: "NYK"})
    board = client.get("/api/board").json()
    assert [(g["short"], g["tip"], g["away"], g["home"], g["players"]) for g in board["games"]] == [
        ("MIL @ BOS", "2026-11-05T00:00:00Z", "MIL", "BOS", 1),
        ("CHI @ NYK", "2026-11-05T00:30:00Z", "CHI", "NYK", 1)]
    assert all(g["away_logo"].startswith("http") and g["home_logo"] for g in board["games"])
    teams = {leg["player"]: leg["team"] for leg in board["legs"]}
    assert teams == {"Jaylen Brown": "BOS", "Jalen Brunson": "NYK"}


def test_board_games_carry_each_sides_moneyline_and_no_vig_win_chance(client, monkeypatch):
    from edgefinder.data import nba_moneylines
    rows = [{"fetched_at": WHEN, "phase": "early", "event_id": "e1", "propline_event_id": 1,
             "commence_time": GAMES[0]["commence_time"], "home": GAMES[0]["home"],
             "away": GAMES[0]["away"], "book": "fanduel", "away_odds": 128, "home_odds": -150,
             "changed_at": WHEN}]
    monkeypatch.setattr(service, "load_moneylines", lambda: pd.DataFrame(rows, columns=nba_moneylines.COLUMNS))
    games = {g["short"]: g for g in client.get("/api/board").json()["games"]}
    line = games["MIL @ BOS"]["moneyline"]
    assert (line["book"], line["away_odds"], line["home_odds"]) == ("fanduel", 128, -150)
    assert line["home_pct"] > line["away_pct"] and line["away_pct"] + line["home_pct"] == pytest.approx(100)
    assert games["CHI @ NYK"]["moneyline"] is None            # no price yet: nothing invented


def test_board_games_have_no_moneyline_when_none_are_archived(client):
    assert all(g["moneyline"] is None for g in client.get("/api/board").json()["games"])


def test_unarchived_kalshi_game_takes_kalshis_own_game_winner_price(monkeypatch):
    from edgefinder.api import live_markets
    event = GAMES[0]                                  # MIL @ BOS, tipping 2026-11-04 7 PM ET
    ticker = "KXNBAGAME-26NOV04MILBOS"
    payload = {"markets": [
        {"event_ticker": ticker, "ticker": f"{ticker}-MIL", "status": "active", "yes_ask_dollars": "0.4800"},
        {"event_ticker": ticker, "ticker": f"{ticker}-BOS", "status": "active", "yes_ask_dollars": "0.5600"}]}
    monkeypatch.setattr(live_markets, "_kalshi_winners", lambda: (dt.datetime.fromisoformat(WHEN), payload))
    monkeypatch.setattr(service.propline, "fetch_slate", lambda **kw: pytest.fail("no PropLine request"))
    fallback = {"book": "fanduel"}
    game = {"game": f"{event['away']} @ {event['home']}", "tip": event["commence_time"], "away": "MIL",
            "home": "BOS", "started": False, "moneyline": fallback}
    started = game | {"started": True}
    other = game | {"away": "NYK", "home": "PHI"}                 # no Kalshi market for it
    service._fill_kalshi_moneylines([game, started, other])
    assert game["moneyline"]["book"] == "kalshi"
    assert (game["moneyline"]["away_odds"], game["moneyline"]["home_odds"]) == (108, -127)
    assert started["moneyline"] == fallback and other["moneyline"] == fallback


def test_in_play_propline_reads_pause_when_the_days_allowance_runs_low(monkeypatch):
    calls = []
    monkeypatch.setattr(service.propline, "fetch_slate", lambda **kw: calls.append(1) or ([], 250))
    monkeypatch.setattr(service, "_live_paused_until", None)
    service.clear_cache()
    assert service.market_slate()["at"] is not None and calls == [1]       # read, then paused
    service.clear_cache()
    assert service.market_slate() == {"at": None, "games": []} and calls == [1]
    service.clear_cache()


def test_board_switches_to_draftkings_and_compares_the_matching_fanduel_price(client, monkeypatch):
    from edgefinder.data import nba_props

    fanduel = _ledger()
    draftkings = fanduel.assign(book="draftkings")
    monkeypatch.setattr(service, "load_ledger", lambda: pd.concat([fanduel, draftkings], ignore_index=True))
    event = GAMES[0]
    snapshots = pd.DataFrame([{"event_id": event["event_id"], "player": PLAYERS[0][0], "line": 24.5,
                               "over_odds": -105, "under_odds": -115, "fetched_at": WHEN}])
    monkeypatch.setattr(nba_props, "load_snapshots", lambda: snapshots)
    monkeypatch.setattr(nba_props, "load_book_snapshots",
                        lambda: snapshots.assign(book="draftkings", over_odds=115, under_odds=-135))

    response = client.get("/api/board", params={"book": "draftkings"})
    assert response.status_code == 200, response.text
    board = response.json()
    assert board["book"] == "draftkings"
    assert board["books"] == [{"id": "fanduel", "name": "FanDuel"}, {"id": "draftkings", "name": "DraftKings"}]
    leg = next(row for row in board["legs"] if row["player"] == PLAYERS[0][0] and row["side"] == "Over")
    assert leg["odds"] == 115
    assert [(other["book"], other["odds"], other["same_line"]) for other in leg["comparisons"]] == [
        ("FanDuel", -105, True)]


def _steady_logs() -> pd.DataFrame:
    """Brown scored 25+ in 19 of his last 20 games; Brunson has only played five."""
    rows = []
    for pid, count in ((1, 24), (2, 5)):
        for n in range(count):
            day = pd.Timestamp("2026-10-01") + pd.Timedelta(days=n)
            pts = 10 if n in (0, 1, 2, 3, 12) else 30        # four early misses fall out of the 20
            rows.append({"player_id": pid, "game_date": day, "pts": pts, "reb": 5, "ast": 4,
                         "fg3m": 2, "minutes": 34.0, "season": "2026-27"})
    rows.append({"player_id": 1, "game_date": pd.Timestamp(DAY), "pts": 0, "reb": 0, "ast": 0,
                 "fg3m": 0, "minutes": 30.0, "season": "2026-27"})       # tonight: must not count
    return pd.DataFrame(rows)


def test_steady_lists_legs_a_player_nearly_always_reaches_with_the_price(client, monkeypatch):
    monkeypatch.setattr(service, "load_games", _steady_logs)
    monkeypatch.setattr(service, "_averages", dict)
    board = client.get("/api/board").json()
    assert [s["player"] for s in board["steady"]] == ["Jaylen Brown"]      # one leg, not three
    steady = board["steady"][0]
    assert (steady["hits"], steady["games"], steady["hit_pct"]) == (19, 20, 95.0)
    assert steady["threshold"] == 25 and steady["odds"] == 130             # the better price
    assert steady["price_pct"] == pytest.approx(43.5, abs=0.1)
    leg = next(leg for leg in board["legs"] if leg["id"] == steady["leg_id"])
    assert leg["player"] == "Jaylen Brown" and leg["side"] != "Under"


def test_steady_stack_is_a_style_ranked_from_the_steady_legs(client, monkeypatch):
    monkeypatch.setattr(service, "load_games", _steady_logs)
    monkeypatch.setattr(service, "_averages", dict)
    board = client.get("/api/board").json()
    assert "Steady stack" in board["styles"]
    table, _ = service.candidates(None, None, None)
    order = service.steady_stack_order(DAY, table)
    assert [table.loc[i, "Player"] for i in order] == ["Jaylen Brown"]
    # two players on the fixture board: too few for even the smallest stack
    assert client.get("/api/ideas", params={"style": "Steady stack"}).json() == []
    game = board["games"][0]["game"]
    assert client.get("/api/ideas", params={"style": "Steady stack", "game": game}).json() == []


def test_steady_stack_leaves_out_legs_priced_near_certain(client, monkeypatch):
    monkeypatch.setattr(service, "load_games", _steady_logs)
    monkeypatch.setattr(service, "STEADY_STACK_MAX_PRICE", 0.40)       # Brown's leg is 43.5%
    table, _ = service.candidates(None, None, None)
    assert service.steady_stack_order(DAY, table) == []


def test_steady_is_empty_without_game_logs(client):
    assert client.get("/api/board").json()["steady"] == []


def test_an_unknown_model_falls_back_to_one_that_has_lines(client):
    assert client.get("/api/board", params={"model": "nope"}).json()["model"] == "minutes-v1"


def test_a_day_without_lines_is_a_404(client):
    response = client.get("/api/board", params={"date": "2020-01-01"})
    assert response.status_code == 404
    assert "2020-01-01" in response.json()["detail"]


def test_an_unknown_style_is_a_404(client):
    assert client.get("/api/ideas", params={"style": "Reckless"}).status_code == 404


def test_ideas_only_use_legs_from_the_board(client):
    board = client.get("/api/board").json()
    ids = {leg["id"] for leg in board["legs"]}
    for style in board["styles"]:
        for idea in client.get("/api/ideas", params={"style": style}).json():
            assert set(idea["legs"]) <= ids
            assert 0 < idea["chance_pct"] <= 100


def test_a_slip_is_priced_with_payout_and_chance(client):
    legs = client.get("/api/board").json()["legs"]
    over = [leg["id"] for leg in legs if leg["side"] == "Over"][:2]
    body = client.post("/api/slip", json={"legs": over, "stake": 10}).json()
    assert body["legs"] == 2
    assert 0 < body["chance_pct"] < 100
    assert body["to_win"] > 10  # two -110 legs pay more than even money
    assert body["total_return"] == pytest.approx(body["to_win"] + 10, abs=0.01)
    assert "\\$" not in body["verdict"]


def test_an_empty_slip_prices_to_nothing(client):
    assert client.post("/api/slip", json={"legs": [], "stake": 10}).json() == {"legs": 0}


def test_a_slip_with_an_unknown_leg_is_a_404(client):
    assert client.post("/api/slip", json={"legs": [99999], "stake": 10}).status_code == 404


@pytest.mark.parametrize("payload", [
    {"legs": [0], "stake": -1},
    {"legs": list(range(13)), "stake": 10},
    {"legs": [0], "stake": 1_000_000},
])
def test_a_bad_slip_request_is_rejected(client, payload):
    assert client.post("/api/slip", json=payload).status_code == 422


def test_built_files_are_served_but_nothing_outside_the_build(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "logo.svg").write_text("<svg/>")
    (tmp_path / "secret.txt").write_text("nope")
    assert api_app.web_file(dist, "logo.svg") == (dist / "logo.svg").resolve()
    assert api_app.web_file(dist, "../secret.txt") is None
    assert api_app.web_file(dist, str(tmp_path / "secret.txt")) is None
    assert api_app.web_file(dist, "assets") is None      # a folder, not a file
    assert api_app.web_file(dist, "") is None


# ---- live -----------------------------------------------------------------------------------------

from edgefinder.data import nba_live  # noqa: E402
from edgefinder.data.nba_live import GameDetail, LiveGame, Play, PlayerLine, Shot  # noqa: E402


def _game(status=nba_live.LIVE, game_id="g1", away="MIL", home="BOS"):
    return LiveGame(game_id=game_id, status=status, status_text="2nd Qtr", period=2,
                    clock="5:00", away=away, home=home, away_score=40, home_score=44,
                    away_timeouts=3, home_timeouts=2, home_bonus=True)


def _detail():
    players = {1: PlayerLine(player_id=1, name="Jaylen Brown", team="BOS", points=18,
                             rebounds=4, assists=2, minutes=20.0, played=True, on_court=True,
                             starter=True, fouls=4),
               2: PlayerLine(player_id=2, name="Bench Guy", team="MIL", points=2, rebounds=1,
                             assists=0, minutes=6.0, played=True, on_court=False)}
    plays = [Play(order=1, period="Q2", clock="5:30", team="BOS", text="Brown 3PT", score="",
                  away_score=40, home_score=46),
             Play(order=2, period="Q2", clock="5:10", team="MIL", text="Free throw", score="",
                  away_score=41, home_score=46)]
    shots = [Shot(team="BOS", player="Jaylen Brown", made=True, x=10.0, y=50.0, period=2,
                  distance=24.0, is_three=True, description="")]
    return GameDetail(players=players, team_stats={"BOS": {"foulsPersonal": 9}, "MIL": {}},
                      period_scores={"MIL": [20, 20], "BOS": [24, 20]}, shots=shots, plays=plays)


@pytest.fixture
def feed(client, monkeypatch):
    games = [_game(nba_live.FINAL, "g0"), _game(), _game(nba_live.SCHEDULED, "g2", "NYK", "CHI")]
    monkeypatch.setattr(nba_live, "fetch_games", lambda: games)
    monkeypatch.setattr(nba_live, "fetch_detail", lambda gid, a, h: _detail())
    monkeypatch.setattr(nba_live, "fetch_box", lambda gid: _detail().players)
    return client


def test_live_games_come_on_now_first_with_the_score_from_the_latest_play(feed):
    games = feed.get("/api/live").json()
    assert [g["state"] for g in games] == ["live", "upcoming", "final"]
    live = games[0]
    assert (live["away"]["score"], live["home"]["score"]) == (41, 46)   # the play, not the board
    assert live["home"]["fouls"] == 9 and live["home"]["bonus"] is True
    assert live["away"]["timeouts"] == 3


def test_a_live_game_opens_with_quarters_shots_leaders_plays_and_box(feed):
    detail = feed.get("/api/live/g1").json()["detail"]
    assert detail["quarters"]["columns"][-1] == "Total"
    assert detail["plays"][0]["order"] == 2                              # newest first
    assert detail["shots"][0]["x"] == 90.0                               # home shoots right
    assert detail["foul_trouble"] == [{"name": "Jaylen Brown", "fouls": 4, "team": "BOS"}]
    assert detail["box"]["BOS"]["starters"][0]["Player"] == "Jaylen Brown"
    assert detail["box"]["BOS"]["starters"][0]["on_court"] is True
    assert {l["stat"] for l in detail["leaders"]} == {"Points", "Rebounds", "Assists"}


def test_a_game_that_has_not_started_has_no_detail(feed):
    assert feed.get("/api/live/g2").json()["detail"] is None


def test_live_uses_kalshi_game_winners_when_the_primary_feed_has_none(feed, monkeypatch):
    from dataclasses import replace

    from edgefinder.api import live_markets
    from edgefinder.data import kalshi

    game = replace(_game(), tip="2026-12-13T00:00:00Z")
    event = "KXNBAGAME-26DEC12MILBOS"
    rows = [{"ticker": f"{event}-{team}", "event_ticker": event, "status": "active", "yes_ask_dollars": ask}
            for team, ask in (("MIL", ".42"), ("BOS", ".63"))]
    monkeypatch.setattr(nba_live, "fetch_games", lambda: [game])
    monkeypatch.setattr(service, "market_slate", lambda: {"at": None, "games": []})
    monkeypatch.setattr(service, "load_moneylines", pd.DataFrame)
    monkeypatch.setattr(live_markets, "_history", {})
    monkeypatch.setattr(kalshi, "fetch_game_winners", lambda: {"markets": rows})

    result = feed.get("/api/live/g1/markets").json()
    [book] = result["books"]
    [point] = book["points"]
    assert book["book"] == "kalshi" and book["moneyline_open"] and point["live"]
    assert result["checked_at"] == point["at"]
    assert (point["away_pct"], point["home_pct"]) == (40.0, 60.0)

    rows[1]["status"] = "closed"
    service.clear_cache()
    [after] = feed.get("/api/live/g1/markets").json()["books"]
    assert not after["moneyline_open"] and after["points"] == [point]


def test_live_markets_keep_each_books_history_and_drop_unavailable_quotes(feed, monkeypatch):
    from edgefinder.api import live_markets
    from edgefinder.data import propline

    monkeypatch.setattr(live_markets, "_history", {})
    tip = f"{service.today().isoformat()}T23:00:00Z"
    now = dt.datetime.now(dt.timezone.utc)
    opening = {"away": "Milwaukee Bucks", "home": "Boston Celtics", "commence_time": tip,
               "book": "fanduel", "away_odds": 125, "home_odds": -145,
               "fetched_at": (now - dt.timedelta(hours=3)).isoformat()}
    archived = pd.DataFrame([opening])
    monkeypatch.setattr(service, "load_moneylines", lambda: archived)
    active_line = {"key": "h2h", "line_type": "main", "outcomes": [
        {"side": "away", "price": 185}, {"side": "home", "price": -210}]}
    prop = {"key": "player_points", "line_type": "main", "outcomes": [
        {"description": "Jaylen Brown", "player_id": "nba:1", "point": 25.5, "name": "Over", "price": -110},
        {"description": "Jaylen Brown", "player_id": "nba:1", "point": 25.5, "name": "Under", "price": -115}]}
    books = [{"key": "fanduel", "markets": [active_line, prop, prop | {"period": "q4"}]},
             {"key": "draftkings", "pregame_only": True, "markets": [active_line]},
             {"key": "kalshi", "markets": [active_line]}]
    listing = {"away_team": opening["away"], "home_team": opening["home"], "commence_time": tip,
               "live": True, "bookmakers": books}
    calls = []

    def fetch(*, in_play):
        calls.append(in_play)
        return [listing], 20

    monkeypatch.setattr(propline, "fetch_slate", fetch)
    assert feed.get("/api/live/g2/markets").json() == {"books": [], "checked_at": None}
    assert not calls
    # The scheduled sample records a price before any viewer requests this game's markets.
    api_app.live.capture_moneylines()
    assert live_markets._history["g1"]["fanduel"][-1]["away_odds"] == 185
    response = feed.get("/api/live/g1/markets").json()
    assert response == feed.get("/api/live/g1/markets").json()
    assert calls == [True]
    [book, kalshi] = response["books"]
    assert book["book"] == "fanduel" and book["moneyline_open"]
    assert [(p["live"], p["away_odds"]) for p in book["points"]] == [(False, 125), (True, 185)]
    assert len(book["props"]) == 1 and book["props"][0]["under_odds"] == -115
    assert kalshi["book"] == "kalshi" and kalshi["moneyline_open"] and kalshi["points"][0]["live"]
    assert kalshi["props"] == []

    # A temporarily suspended market leaves its history behind without a current price.
    with service._cache_lock:
        service._cache.pop(("live", "market-slate"))
    listing["bookmakers"] = [{"key": "fanduel", "markets": [
        active_line | {"suspended_at": tip}, prop | {"suspended_at": tip}]}]
    closed, kalshi_closed = feed.get("/api/live/g1/markets").json()["books"]
    assert not closed["moneyline_open"] and not closed["props"]
    assert closed["points"] == book["points"]
    assert not kalshi_closed["moneyline_open"] and kalshi_closed["points"] == kalshi["points"]
    assert feed.get("/api/live/no-game/markets").status_code == 404


def test_live_receipt_times_are_cached_source_times_not_browser_request_times(feed):
    first = feed.get("/api/live").json()
    second = feed.get("/api/live").json()
    assert first[0]["received_at"] == second[0]["received_at"]
    assert first[0]["detail_received_at"] == second[0]["detail_received_at"]
    assert dt.datetime.fromisoformat(first[0]["received_at"]).tzinfo is not None
    assert first[0]["detail_available"] is True
    upcoming = next(game for game in first if game["state"] == "upcoming")
    assert upcoming["detail_received_at"] is None


def test_live_moneylines_restore_recorded_quotes_after_restart(feed, monkeypatch, tmp_path):
    from dataclasses import replace

    from edgefinder.api import live_markets

    game = replace(_game(), status=nba_live.FINAL)
    now = dt.datetime.now(dt.timezone.utc)
    stale = live_markets._pair(150, -160, now - dt.timedelta(days=3), True)
    opening = live_markets._pair(140, -150, now - dt.timedelta(hours=2), True)
    last = live_markets._pair(190, -210, now - dt.timedelta(minutes=1), True)
    history = {game.game_id: {"kalshi": [stale, opening, last]}}
    monkeypatch.setattr(live_markets, "_history", history)
    path = tmp_path / "history.json"
    live_markets.save_history(path, None)
    history.clear()
    live_markets.restore_history(path)
    monkeypatch.setattr(service, "load_moneylines", pd.DataFrame)
    result = live_markets.markets(game, [game])
    assert result["books"] == [{"book": "kalshi", "points": [opening, last], "moneyline_open": False, "props": []}]


def test_a_failed_game_detail_keeps_the_scoreboard_and_reports_unavailability(feed, monkeypatch):
    def down(*args):
        raise nba_live.LiveDataError("Game feed unavailable")
    monkeypatch.setattr(nba_live, "fetch_detail", down)
    response = feed.get("/api/live")
    assert response.status_code == 200
    game = response.json()[0]
    assert game["state"] == "live" and game["received_at"]
    assert game["detail_available"] is False and game["detail_received_at"] is None


def test_an_unknown_game_is_a_404(feed):
    assert feed.get("/api/live/zzz").status_code == 404


def test_the_live_feed_being_down_is_a_503_not_a_crash(client, monkeypatch):
    def down():
        raise nba_live.LiveDataError("NBA's live feed is down")
    monkeypatch.setattr(nba_live, "fetch_games", down)
    response = client.get("/api/live")
    assert response.status_code == 503 and "down" in response.json()["detail"]


def test_an_empty_slip_tracks_to_nothing(feed):
    assert feed.post("/api/live/track", json={"legs": []}).json()["legs"] == []


def test_a_slip_leg_with_no_game_tonight_is_not_started(feed):
    leg = feed.get("/api/board").json()["legs"][0]["id"]
    body = feed.post("/api/live/track", json={"legs": [leg]}).json()
    assert body["status"] == "Not started"
    assert body["legs"][0]["id"] == leg


# ---- record ---------------------------------------------------------------------------------------

def test_the_record_is_empty_before_any_picks(client, monkeypatch):
    monkeypatch.setattr(service, "load_ledger",
                        lambda: pd.DataFrame(columns=nba_paper.COLUMNS))
    assert client.get("/api/record").json() == {"empty": True}


def test_the_record_counts_locked_picks_and_splits_by_book(client):
    body = client.get("/api/record").json()
    assert body["empty"] is False
    assert body["integrity"]["after_tip"] == 0
    assert body["integrity"]["picks"] >= 1
    assert [m["id"] for m in body["models"]] == ["minutes-v1"]
    assert all({"day", "player", "bet", "locked", "result"} <= set(r) for r in body["log"])


# ---- players and picks ----------------------------------------------------------------------------

def _logs() -> pd.DataFrame:
    rows = []
    for day in range(1, 13):
        rows.append({"player_id": 77, "player_name": "Luka Dončić", "team_id": 10, "team": "LAL",
                     "game_id": f"g{day}", "game_date": pd.Timestamp(f"2026-10-{day + 10:02d}"),
                     "matchup": "LAL vs. GSW", "wl": "W", "minutes": 35.0, "pts": 20 + day,
                     "reb": 8, "ast": 9, "fg3m": 3, "stl": 1, "blk": 0, "tov": 3, "fga": 20,
                     "fta": 8, "is_home": day % 2 == 0, "opponent": "GSW", "season": "2026-27"})
    return pd.DataFrame(rows)


@pytest.fixture
def logs(client, monkeypatch):
    monkeypatch.setattr(service, "load_games", _logs)
    return client


def test_the_player_list_has_everyone_with_plain_letters_for_search(logs):
    (player,) = logs.get("/api/players").json()
    assert player == {"id": 77, "name": "Luka Dončić", "team": "LAL", "plain": "Luka Doncic"}


def test_a_player_profile_has_averages_and_games_newest_first(logs):
    body = logs.get("/api/players/77").json()
    assert body["season_games"] == 12 and body["averages"]["pts"] == 26.5
    assert body["games"][0]["date"] == "2026-10-22" and body["games"][0]["pts"] == 32
    assert body["tonight"] is None              # the made-up ledger has no line for 77


def test_a_player_on_the_slate_gets_every_stat_line_with_his_averages(logs, monkeypatch):
    event = GAMES[0]
    rows = []
    for stat, line, mean in (("rebounds", 7.5, 8.6), ("points", 25.5, 27.0)):
        rows += nba_paper.build_ledger_rows(
            event, [{"player": "Luka Dončić", "line": line, "over_odds": -110, "under_odds": -110}],
            {"Luka Dončić": {"player_id": 77, "mean": mean}}, WHEN, DAY,
            model_version="ewma-v1", dispersion=2.0, stat=stat)
    ledger = pd.concat([_ledger(), pd.DataFrame(rows, columns=nba_paper.COLUMNS)], ignore_index=True)
    monkeypatch.setattr(service, "load_ledger", lambda: ledger)

    tonight = logs.get("/api/players/77").json()["tonight"]
    assert tonight["game"] == f"{event['away']} @ {event['home']}"
    assert [line["stat"] for line in tonight["lines"]] == ["points", "rebounds"]   # points first
    points, rebounds = tonight["lines"]
    assert points["season_avg"] == 26.5 and points["last10_avg"] == 27.5
    assert (rebounds["label"], rebounds["line"], rebounds["season_avg"], rebounds["last10_avg"]) \
        == ("Rebounds", 7.5, 8.0, 8.0)
    assert rebounds["projections"] == [{"model": service.model_short("ewma-v1"), "mean": 8.6}]


def test_an_unknown_player_is_a_404(logs):
    assert logs.get("/api/players/999").status_code == 404


def test_the_player_list_is_empty_without_game_logs(client):
    assert client.get("/api/players").json() == []


def test_picks_for_a_day_without_lines_is_a_404(client):
    assert client.get("/api/picks", params={"date": "2020-01-01"}).status_code == 404


def test_saved_quote_ids_survive_new_players_and_row_reordering(client, monkeypatch):
    before = client.get("/api/board").json()["legs"]
    ledger = _ledger()
    added = ledger.iloc[[0]].copy()
    added["player"], added["player_id"] = "Aaron Example", 999
    monkeypatch.setattr(service, "load_ledger",
                        lambda: pd.concat([added, ledger.iloc[::-1]], ignore_index=True))
    service.clear_cache()
    after = {leg["id"]: leg for leg in client.get("/api/board").json()["legs"]}
    for leg in before:
        # Evidence age changes with wall time; quote identity and price fields must not.
        assert {k: v for k, v in after[leg["id"]].items() if k != "quality"} == {
            k: v for k, v in leg.items() if k != "quality"}
        assert 0 <= leg["id"] < 2**53


def test_saved_selection_survives_a_price_move_and_shows_the_new_price(client, monkeypatch):
    before = client.get("/api/board").json()["legs"]
    leg = next(l for l in before if l["side"] == "Over")
    changed = _ledger()
    changed.loc[changed.player_id == leg["player_id"], "over_odds"] = 125
    monkeypatch.setattr(service, "load_ledger", lambda: changed)
    service.clear_cache()
    after = {l["id"]: l for l in client.get("/api/board").json()["legs"]}
    assert after[leg["id"]]["odds"] == 125          # the same bet, at its new price
    assert client.post("/api/slip", json={"legs": [leg["id"]]}).status_code == 200


def test_a_bet_that_left_the_board_is_rejected_not_repriced(client, monkeypatch):
    leg = next(l for l in client.get("/api/board").json()["legs"] if l["side"] == "Under")
    gone = _ledger()
    monkeypatch.setattr(service, "load_ledger", lambda: gone[gone.player_id != leg["player_id"]])
    service.clear_cache()
    response = client.post("/api/slip", json={"legs": [leg["id"]]})
    assert response.status_code == 404
    assert "Refresh" in response.json()["detail"]


def test_old_slip_cannot_be_graded_against_todays_matchup(feed, monkeypatch):
    leg = feed.get("/api/board").json()["legs"][0]["id"]
    monkeypatch.setattr(service, "today", lambda: dt.date(2026, 11, 12))
    response = feed.post("/api/live/track", json={"date": DAY, "legs": [leg]})
    assert response.status_code == 422
    assert "cannot be inferred" in response.json()["detail"]


def test_kalshi_only_ledger_is_not_an_empty_record(client, monkeypatch):
    monkeypatch.setattr(service, "load_ledger", lambda: _ledger().assign(book="kalshi"))
    result = client.get("/api/record")
    assert result.status_code == 200
    assert result.json()["empty"] is False
    assert result.json()["models"] == []  # FanDuel models stay scoped to FanDuel


def test_old_positional_leg_ids_are_rejected(client):
    assert client.post("/api/slip", json={"legs": [0]}).status_code == 404


def test_a_live_game_takes_its_period_from_the_latest_play_not_the_lagging_scoreboard():
    from edgefinder.api import live
    game = nba_live.LiveGame("1", nba_live.LIVE, "Q1", 1, "0:00", "MIL", "BOS", 0, 0)
    assert live.freshest(game, _detail()).period == 2
    assert live._period_number("OT2") == 6


def test_ideas_for_a_game_not_on_the_board_are_refused_not_cached(client):
    response = client.get("/api/ideas", params={"style": "Higher hit rate", "game": "Nobody @ Nowhere"})
    assert response.status_code == 404
    assert not any(key[0] == "ideas" for key in service._cache)


def test_the_cache_drops_expired_entries_and_never_grows_past_its_limit(monkeypatch):
    service.clear_cache()
    monkeypatch.setattr(service, "CACHE_MAX_ENTRIES", 3)
    for n in range(10):
        service.cached(("k", n), lambda n=n: n)
    assert len(service._cache) == 3
    service.cached(("gone",), lambda: 1, seconds=-1)              # already expired
    service.cached(("new",), lambda: 2)
    assert ("gone",) not in service._cache and len(service._cache) <= 3
    assert service.cached(("new",), lambda: 99) == 2              # still served from the cache
    service.clear_cache()


def test_board_legs_carry_the_models_tracked_pick(client):
    board = client.get("/api/board").json()
    assert all(isinstance(leg["pick"], bool) for leg in board["legs"])
    table, _ = service.candidates(None, None, None)
    picked = {int(i) for i, row in table.iterrows() if row["model_pick"]}
    assert {leg["id"] for leg in board["legs"] if leg["pick"]} == picked


def test_a_game_that_has_tipped_off_is_marked_started_and_left_out_of_suggestions(client, monkeypatch):
    before = client.get("/api/board").json()
    assert not any(g["started"] for g in before["games"])
    tips = [g["tip"] for g in before["games"] if g["tip"]]
    assert tips
    service.clear_cache()
    late = pd.Timestamp(max(tips)).to_pydatetime() + dt.timedelta(minutes=5)
    monkeypatch.setattr(service, "now", lambda: late)
    after = client.get("/api/board").json()
    assert all(g["started"] for g in after["games"] if g["tip"])
    for style in after["styles"]:
        assert client.get("/api/ideas", params={"style": style}).json() == []
    assert client.post("/api/slip", json={"legs": [after["legs"][0]["id"]]}).status_code == 422


def test_nba_tip_closes_the_game_before_the_book_cutoff(client, monkeypatch):
    full = client.get("/api/board").json()
    matchup = full["games"][0]
    official_tip = (pd.Timestamp(matchup["tip"]) - pd.Timedelta(minutes=10)).isoformat()
    game = nba_live.LiveGame("1", nba_live.LIVE, "1st Qtr", 1, "10:00",
                             matchup["away"], matchup["home"], 2, 0, tip=official_tip)
    monkeypatch.setattr(service, "nba_slate", lambda date: {(game.away, game.home): game})
    slate = client.get("/api/board/slate").json()
    assert slate["games"][0]["started"] and slate["games"][0]["tip"] == official_tip
    assert slate["games"][0]["close_at"] == matchup["tip"]
    ids = [leg["id"] for leg in full["legs"] if leg["game"] == matchup["game"]]
    assert client.post("/api/slip", json={"legs": ids[:1]}).status_code == 422
    early = client.get("/api/ideas/opening", params={"style": "Higher hit rate", "game": matchup["game"]})
    assert early.json()["ideas"] == early.json()["legs"] == []


def test_the_simulation_route_answers_for_a_game_on_the_board(client):
    board = client.get("/api/board").json()
    game = board["games"][0]["game"]
    sim = client.get("/api/simulate", params={"game": game}).json()
    assert sim["runs"] == 5000 and set(sim["teams"]) == {sim["away"], sim["home"]}
    assert client.get("/api/simulate", params={"game": "Nobody @ Nowhere"}).status_code == 404
    assert client.get("/api/perfect").status_code != 200             # retired with Perfect Props



def test_the_board_carries_each_stats_settled_x_plus_record(client, monkeypatch):
    settled = _alt().assign(status="settled", is_pick=True, result="win", pnl_units=1.3)
    monkeypatch.setattr(service, "load_alt", lambda: settled)
    monkeypatch.setattr(service, "load_alt_stats", pd.DataFrame)
    service.clear_cache()
    record = client.get("/api/board").json()["x_plus_record"]
    bettable = settled[settled["threshold"].map(nba_alt.bettable)]
    if len(bettable):
        assert record["points"]["wins"] == len(bettable) and record["points"]["units"] > 0
    assert set(record) <= {"points"}


def test_the_signal_record_answers_for_the_recommended_model_and_rejects_unknown_books(client):
    body = client.get("/api/signals").json()
    assert set(body) == {"since", "model", "price", "both", "model_name"}
    assert body["since"] is None                       # no price flags logged in the test ledger
    assert client.get("/api/signals", params={"book": "nowhere"}).status_code == 404


def test_hashed_assets_are_cached_for_good_and_big_answers_are_compressed(client):
    from edgefinder.api import app as api_app
    if api_app.WEB_DIST.exists():
        asset = next((api_app.WEB_DIST / "assets").glob("*.js"))
        response = client.get(f"/assets/{asset.name}")
        assert "immutable" in response.headers["cache-control"]
    board = client.get("/api/board", headers={"Accept-Encoding": "gzip"})
    assert board.headers.get("content-encoding") == "gzip"


# ---- on-demand price refresh ------------------------------------------------------------------------

def test_refresh_spends_one_propline_request_then_waits(client, monkeypatch):
    from edgefinder.data import price_refresh
    calls = []

    def fake_refresh(events, now):
        calls.append([e["event_id"] for e in events])
        return {"fetched_at": now.isoformat(), "games": len(events), "lines": 4, "rungs": 2,
                "requests_left": 900}
    monkeypatch.setattr(price_refresh, "refresh", fake_refresh)
    monkeypatch.setattr(service, "_last_refresh", {})
    monkeypatch.setattr(service, "today", lambda: __import__("datetime").date(2026, 11, 4))
    monkeypatch.setattr(price_refresh, "pregame_events",
                        lambda ledger, day, now: [{"event_id": "e1"}] if day == DAY else [])
    first = client.post("/api/refresh", json={})
    assert first.status_code == 200 and first.json()["requests_left"] == 900
    again = client.post("/api/refresh", json={})
    assert again.status_code == 429 and "try again" in again.json()["detail"]
    assert calls == [["e1"]]
    # Kalshi is refreshed from Kalshi, free, with its own wait: the PropLine wait doesn't block it
    monkeypatch.setattr(price_refresh, "refresh_kalshi",
                        lambda events, now: {"fetched_at": now.isoformat(), "games": len(events),
                                             "lines": 7, "rungs": 0, "requests_left": None})
    kalshi = client.post("/api/refresh", json={"book": "kalshi"})
    assert kalshi.status_code == 200 and kalshi.json()["lines"] == 7
    assert calls == [["e1"]]


def test_refresh_without_games_or_key_says_why(client, monkeypatch):
    from edgefinder.data import price_refresh, propline
    monkeypatch.setattr(service, "_last_refresh", {})
    monkeypatch.setattr(price_refresh, "pregame_events", lambda ledger, day, now: [])
    assert client.post("/api/refresh", json={"date": DAY}).status_code == 404

    monkeypatch.setattr(price_refresh, "pregame_events", lambda ledger, day, now: [{"event_id": "e1"}])

    def no_key(events, now):
        raise propline.PropLineError("No PropLine key configured")
    monkeypatch.setattr(price_refresh, "refresh", no_key)
    response = client.post("/api/refresh", json={"date": DAY})
    assert response.status_code == 503 and "No PropLine key" in response.json()["detail"]


def test_overlapping_refreshes_only_call_the_provider_once(client, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from edgefinder.data import price_refresh

    entered, finish = Event(), Event()
    calls = []

    def refresh(events, now):
        calls.append(events)
        entered.set()
        assert finish.wait(5)
        return {"games": 1}

    monkeypatch.setattr(service, "_last_refresh", {})
    monkeypatch.setattr(price_refresh, "pregame_events", lambda *args: [{"event_id": "e1"}])
    monkeypatch.setattr(price_refresh, "refresh", refresh)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(client.post, "/api/refresh", json={"book": "fanduel"})
        try:
            assert entered.wait(5)
            assert client.post("/api/refresh", json={"book": "draftkings"}).status_code == 429
        finally:
            finish.set()
        assert pending.result().status_code == 200
    assert len(calls) == 1


def test_each_leg_carries_its_own_last_20_record():
    games = pd.DataFrame({"player_id": 7, "pts": [10, 20, 30, 12], "game_date": pd.date_range("2026-10-01", periods=4)})
    recent = {7: games}
    over = pd.Series({"player_id": 7, "stat_key": "points", "line": 11.5, "Side": "Over"})
    under = over.copy()
    under["Side"] = "Under"
    rung = over.copy()
    rung["Side"], rung["line"] = "20+", 19.5
    assert service.recent_record(over, recent) == {"hits": 3, "games": 4}
    assert service.recent_record(under, recent) == {"hits": 1, "games": 4}
    assert service.recent_record(rung, recent) == {"hits": 2, "games": 4}
    assert service.recent_record(over, {}) is None


def test_opening_suggestion_trends_use_only_the_last_ten_completed_games(client, monkeypatch):
    day = pd.Timestamp(DAY)
    logs = pd.DataFrame({"player_id": [7] * 13, "game_date": pd.date_range(day - pd.Timedelta(days=12), day),
                         "pts": list(range(12)) + [99]})
    monkeypatch.setattr(service, "load_games", lambda: logs)
    monkeypatch.setattr(service, "candidates", lambda *args: (
        pd.DataFrame(index=[1]), {"date": DAY, "book": "fanduel", "model": "minutes-v1"}))
    monkeypatch.setattr(service, "_find_ideas", lambda *args: ([{"legs": [1]}], []))
    monkeypatch.setattr(service, "_board_legs", lambda *args: [{"id": 1, "player_id": 7, "stat": "points", "game": "A @ B"}])
    monkeypatch.setattr(service, "_attach_lineups", lambda *args: None)
    data = client.get("/api/ideas/opening", params={"style": "Higher hit rate"}).json()
    assert data["legs"][0]["trend"] == list(range(2, 12))


def test_a_build_running_when_the_cache_is_cleared_is_not_saved():
    import threading
    started, release = threading.Event(), threading.Event()

    def slow():
        started.set()
        release.wait(5)
        return "old prices"
    service.clear_cache()
    worker = threading.Thread(target=lambda: service.cached(("clear-test",), slow))
    worker.start()
    started.wait(5)
    service.clear_cache()                       # Update prices lands while the old build runs
    release.set()
    worker.join(5)
    assert service.cached(("clear-test",), lambda: "new prices") == "new prices"
    service.clear_cache()


def test_a_data_file_is_read_again_only_after_it_changes(tmp_path):
    path = tmp_path / "ledger.csv"
    path.write_text("a\n1\n", encoding="utf-8")
    reads = []

    def load():
        reads.append(1)
        return path.read_text(encoding="utf-8")
    service.clear_cache()
    assert service.by_file("t", (path,), load) == service.by_file("t", (path,), load) == "a\n1\n"
    assert len(reads) == 1
    path.write_text("a\n1\n2\n", encoding="utf-8")            # the price job appends a row
    assert service.by_file("t", (path,), load) == "a\n1\n2\n" and len(reads) == 2
    service.clear_cache()
