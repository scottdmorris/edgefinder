import pandas as pd

from edgefinder.tracking import signals


def board(**extra):
    rows = [
        {"event_id": "e1", "player_id": 7, "stat_key": "points", "Side": "Over", "line": 24.5, "model_pick": True},
        {"event_id": "e1", "player_id": 7, "stat_key": "points", "Side": "Under", "line": 24.5, "model_pick": False},
        {"event_id": "e1", "player_id": 8, "stat_key": "rebounds", "Side": "Over", "line": 6.5, "model_pick": False},
        {"event_id": "e1", "player_id": 9, "stat_key": "points", "Side": "Over", "line": 12.5, "model_pick": True},
        {"event_id": "e1", "player_id": 7, "stat_key": "points", "Side": "25+", "line": 24.5, "model_pick": True},
    ]
    return pd.DataFrame(rows).assign(**extra)


def flag(player_id="nba:7", stat="points", line=24.5, side="Over", book="fanduel", edge=4.2, **extra):
    return {"event_id": "e1", "player_id": player_id, "stat": stat, "line": line, "side": side,
            "book": book, "edge_pct": edge, "fair_p": 0.55, **extra}


def test_a_side_is_both_when_the_model_picks_it_and_the_book_pays_over_fair():
    flags = pd.DataFrame([flag(), flag(player_id="nba:8", stat="rebounds", line=6.5),
                          flag(player_id="nba:9", line=12.5, book="draftkings")])
    tagged = signals.tag(board(), flags, "fanduel")
    assert list(tagged["signal"]) == ["both", None, "price", "model", "model"]
    assert tagged.loc[0, "price_edge"] == 4.2 and tagged.loc[0, "fair_pct"] == 55.0
    assert tagged.loc[3, "price_edge"] is None             # DraftKings' flag isn't FanDuel's price


def test_no_flags_leaves_only_the_models_picks():
    tagged = signals.tag(board(), pd.DataFrame(), "fanduel")
    assert list(tagged["signal"]) == ["model", None, None, "model", "model"]


def ledger_row(player_id, side, result, pnl, date="2026-12-01", model="context-v2", line=24.5, stat="points"):
    return {"event_id": "e1", "player_id": player_id, "stat": stat, "line": line, "pick_side": side,
            "book": "fanduel", "model_version": model, "game_date": date, "status": "settled",
            "result": result, "pnl_units": pnl}


def logged(player_id, side, result, pnl, line=24.5, book="fanduel", date="2026-12-01", status="settled"):
    return flag(player_id=player_id, side=side, line=line, book=book) | {
        "game_date": date, "status": status, "result": result, "pnl_units": pnl}


def test_records_grade_each_signal_over_the_days_the_price_screen_has_run():
    ledger = pd.DataFrame([
        ledger_row(7, "over", "win", 0.9),
        ledger_row(9, "under", "loss", -1.0, line=12.5),
        ledger_row(5, "over", "win", 1.0, date="2026-11-20"),          # before the price log began
        ledger_row(7, "over", "win", 0.9, model="ewma-v1"),             # another model
    ])
    flags = pd.DataFrame([
        logged(7, "Over", "win", 0.95),                                  # the model's pick too: Both
        logged(8, "Under", "loss", -1.0, line=6.5),
        logged(6, "Over", None, None, status="pending"),
        logged(7, "Over", "win", 0.8, book="draftkings", date="2026-11-01"),
    ])
    out = signals.records(ledger, flags, "context-v2", "fanduel")
    assert out["since"] == "2026-12-01"
    assert out["model"] == {"wins": 1, "losses": 1, "units": -0.1, "roi_pct": -5.0, "pending": 0}
    assert out["price"] == {"wins": 1, "losses": 1, "units": -0.05, "roi_pct": -2.5, "pending": 1}
    assert out["both"] == {"wins": 1, "losses": 0, "units": 0.95, "roi_pct": 95.0, "pending": 0}


def test_records_are_empty_until_the_price_screen_logs_at_the_book():
    out = signals.records(pd.DataFrame(), pd.DataFrame(), "context-v2", "fanduel")
    assert out == {"since": None, "both": None, "price": None, "model": None}
