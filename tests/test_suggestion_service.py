import datetime as dt

import pandas as pd

from edgefinder.api import suggestion_service as ss
from edgefinder.tracking import nba_alt, nba_parlay, suggested_record
from test_api import DAY, _ledger

NOW = dt.datetime(2026,11,4,20,tzinfo=dt.timezone.utc)
CHOSEN = {"date": DAY, "book": "fanduel", "model": "minutes-v1"}


def table():
    ledger = _ledger()
    return nba_parlay.all_candidates(ledger, pd.DataFrame(columns=nba_alt.COLUMNS), DAY,
                                    "minutes-v1", "fanduel", nba_parlay.sources(ledger, DAY)), ledger


def history():
    return pd.DataFrame([{"player_id": p, "game_date": day, "pts": 30, "minutes": 30}
                         for p in [1,2] for day in pd.date_range('2026-10-24',periods=10)])


def snapshots(line=24.5):
    return pd.DataFrame([{"event_id": "e1", "player": "Jaylen Brown", "line": line,
                          "over_odds": 110, "under_odds": -130, "fetched_at": '2026-11-04T19:55:00Z'}])


def test_latest_archived_price_refreshes_quote_and_moved_number_blocks_suggestion(monkeypatch):
    pool, ledger = table()
    monkeypatch.setattr(ss.nba_props, 'load_snapshots', snapshots)
    monkeypatch.setattr(ss.nba_props, 'load_book_snapshots', lambda: snapshots(25.5))
    out = ss.enrich(pool, CHOSEN, ledger, pd.DataFrame(), history(), NOW)
    row = out[(out.player_id==1)&(out.Side=='Over')].iloc[0]
    assert row['Odds']==110 and row.quality['eligible']
    from edgefinder.betting.odds_math import devig_two_way, implied_prob
    import pytest
    fair = devig_two_way(implied_prob(110), implied_prob(-130))[0]
    assert row['prob'] == pytest.approx(.3 * row['Model %']/100 + .7 * fair)
    assert row['Leg EV %'] == pytest.approx((row['prob'] * 2.1 - 1) * 100)
    assert row.comparisons[0]['same_line'] is False
    assert row.quality['price_at']=='2026-11-04T19:55:00+00:00'
    monkeypatch.setattr(ss.nba_props, 'load_snapshots', lambda: snapshots(25.5))
    moved = ss.enrich(pool, CHOSEN, ledger, pd.DataFrame(), history(), NOW)
    assert not moved[moved.player_id==1].iloc[0].quality['eligible']


def test_archiving_an_offer_keeps_the_original_odds_and_probability(monkeypatch):
    pool, ledger = table()
    monkeypatch.setattr(ss.nba_props, 'load_snapshots', snapshots)
    monkeypatch.setattr(ss.nba_props, 'load_book_snapshots', pd.DataFrame)
    out = ss.enrich(pool, CHOSEN, ledger, pd.DataFrame(), history(), NOW)
    ids = out[out.Side=='Over'].index.tolist()
    assert ss.archive_idea(CHOSEN,'Balanced',None,out,ids,.65,2.3,NOW)
    assert suggested_record.summary()['offered']['offered']==1
    with suggested_record.connect() as db:
        import json
        frozen=json.loads(db.execute('SELECT payload FROM offers').fetchone()[0])
    assert frozen['probability']==.65 and next(leg for leg in frozen['legs'] if leg['player_id']==1)['odds']==110


def test_nightly_trial_does_not_request_another_book_or_model(monkeypatch):
    from edgefinder.api import service
    calls=[]
    monkeypatch.setattr(service,'capture_ideas',lambda *args: calls.append(args))
    ss.capture_nightly()
    assert calls[0][1:]==('fanduel','context-v2','Higher hit rate')


def test_one_sided_refresh_cannot_qualify_using_an_old_market_probability(monkeypatch):
    pool, ledger = table()
    monkeypatch.setattr(ss.nba_props, 'load_snapshots', lambda: snapshots().assign(under_odds=None))
    monkeypatch.setattr(ss.nba_props, 'load_book_snapshots', pd.DataFrame)
    out = ss.enrich(pool, CHOSEN, ledger, pd.DataFrame(), history(), NOW)
    row = out[(out.player_id==1)&(out.Side=='Over')].iloc[0]
    assert not row.quality['eligible']
    assert 'Two-sided market price unavailable' in row.quality['warnings']


def test_indexed_quotes_preserve_first_ledger_row_and_snapshot_cutoffs(monkeypatch):
    pool, ledger = table()
    duplicate = ledger.iloc[[0]].assign(commence_time="2026-11-04T19:00:00Z")
    ledger = pd.concat([ledger, duplicate], ignore_index=True)
    fresh = snapshots()
    mixed = pd.concat([fresh.assign(fetched_at="2026-11-04T20:01:00Z", over_odds=250),
                       fresh.assign(fetched_at="2026-11-05T00:00:00Z", over_odds=500),
                       fresh, fresh.assign(event_id="e2", over_odds=999)], ignore_index=True)
    monkeypatch.setattr(ss.nba_props, "load_snapshots", lambda: mixed)
    monkeypatch.setattr(ss.nba_props, "load_book_snapshots", lambda: mixed)
    enriched = ss.enrich(pool, CHOSEN, ledger, pd.DataFrame(), history(), NOW)
    row = enriched[(enriched.player_id == 1) & (enriched.Side == "Over")].iloc[0]
    assert row.Odds == 110
    assert row.quality["eligible"] is True
    assert row.comparisons[0]["odds"] == 110

    tip = pd.Timestamp(row.tip).to_pydatetime()
    at_tip = ss.enrich(pool, CHOSEN, ledger, pd.DataFrame(), history(), tip)
    row = at_tip[(at_tip.player_id == 1) & (at_tip.Side == "Over")].iloc[0]
    assert row.Odds == 250
    assert row.quality["eligible"] is False
    assert row.comparisons[0]["odds"] == 250


def test_rebounds_and_x_plus_rungs_get_their_tip_off_from_whichever_ledger_recorded_them():
    """Rebounds, assists and threes are priced only by the rolling average, and their X+ rungs
    live in their own ledger: the chosen model's tip-off lookup must still find them."""
    pool, ledger = table()
    base = pool[(pool.player_id == 1) & (pool.Side == "Over")].iloc[0]
    over = base.copy()
    over[["stat_key", "Stat", "line"]] = ["rebounds", "Rebounds", 5.5]
    rung = base.copy()
    rung[["stat_key", "Stat", "Side", "line"]] = ["rebounds", "Rebounds", "6+", 5.5]
    extra = pd.DataFrame([over, rung], index=[901, 902])
    first = ledger[ledger.player_id == 1].iloc[0]
    rebounds = ledger.iloc[:1].assign(stat="rebounds", line=5.5, model_version="ewma-v1")
    ladder = pd.DataFrame([{"event_id": first.event_id, "player_id": 1, "threshold": 6,
                            "stat": "rebounds", "model_version": "ewma-v1",
                            "commence_time": first.commence_time, "recorded_at": first.recorded_at}])
    games = history().assign(reb=8, ast=4, fg3m=2)
    out = ss.enrich(pd.concat([pool, extra]), CHOSEN, pd.concat([ledger, rebounds]), ladder, games, NOW)
    assert out.loc[901, "tip"] == first.commence_time
    assert out.loc[902, "tip"] == first.commence_time
    for leg in (901, 902):
        assert "Game has started or its start time is unavailable" not in out.loc[leg, "quality"]["warnings"]


def test_injury_report_blocks_out_players_and_flags_day_to_day(monkeypatch):
    from edgefinder.data import nba_injuries
    monkeypatch.setattr(ss.nba_props, 'load_snapshots', snapshots)
    monkeypatch.setattr(ss.nba_props, 'load_book_snapshots', pd.DataFrame)
    pool, ledger = table()
    unknown = ss.enrich(pool, CHOSEN, ledger, pd.DataFrame(), history(), NOW)
    brown = unknown[(unknown.player_id == 1) & (unknown.Side == 'Over')].index[0]
    assert unknown.loc[brown, 'quality']['injuries'] == 'Injury report unavailable right now'

    clear = ss.enrich(pool, CHOSEN, ledger, pd.DataFrame(), history(), NOW, injuries={})
    assert clear.loc[brown, 'quality']['injury'] is None and clear.loc[brown, 'quality']['eligible']

    out = nba_injuries.Injury('Jaylen Brown', 'BOS', 'Out', 'knee')
    hurt = ss.enrich(pool, CHOSEN, ledger, pd.DataFrame(), history(), NOW,
                     injuries=nba_injuries.status_by_name([out]))
    quality = hurt.loc[brown, 'quality']
    assert quality['injury'] == 'OUT' and not quality['eligible'] and 'knee' in quality['injuries']

    maybe = nba_injuries.Injury('Jaylen Brown', 'BOS', 'Day-To-Day', '')
    flagged = ss.enrich(pool, CHOSEN, ledger, pd.DataFrame(), history(), NOW,
                        injuries=nba_injuries.status_by_name([maybe]))
    quality = flagged.loc[brown, 'quality']
    assert quality['injury'] == 'DAY-TO-DAY' and quality['eligible']
    assert 'Listed DAY-TO-DAY on the injury report' in quality['warnings']
