"""When no leg beats its price, the chance styles still show the likeliest slips that reach their
bar: legs from several games, up to two a game, labelled as no edge and never recorded."""

import pandas as pd

from edgefinder.api import service
from edgefinder.tracking import nba_parlay
from test_long_shot import board


def no_value_board(games: int = 4, per_game: int = 3) -> pd.DataFrame:
    return board(games, per_game).assign(**{"Leg EV %": 0.0})


def test_the_likeliest_slips_reach_the_bar_from_several_games_two_a_game_at_most():
    table = no_value_board()
    slips = nba_parlay.likely_parlays(table, min_chance=.60, min_profit=.30, max_legs=2)
    assert not slips.empty
    for bets, chance, pays in zip(slips["bets"], slips["Chance %"], slips["Pays"]):
        chosen = table.loc[bets]
        assert chance >= 60 and pays >= .30
        assert chosen["player_id"].is_unique
        assert chosen["event_id"].value_counts().max() <= nba_parlay.LIKELY_PER_GAME


def test_legs_too_sure_for_the_style_are_left_out_and_an_unreachable_bar_gives_nothing():
    table = no_value_board()
    slips = nba_parlay.likely_parlays(table, min_chance=.60, min_profit=.30, max_legs=2)
    used = table.loc[[i for bets in slips["bets"] for i in bets], "prob"]
    assert used.max() <= .60 ** .5 + nba_parlay.LIKELY_WINDOW[1]
    assert nba_parlay.likely_parlays(table, min_chance=.60, min_profit=5.0, max_legs=2).empty


def test_one_game_can_give_up_to_its_limit(monkeypatch):
    table = no_value_board(games=1, per_game=4).assign(prob=[.82, .80, .78, .76])   # inside Safer's window
    slips = nba_parlay.likely_parlays(table, min_chance=.35, min_profit=1.0, max_legs=4, per_game=4)
    assert (slips["Legs"] >= 3).any()


def test_the_board_falls_back_to_the_likeliest_slips_and_never_records_them(monkeypatch):
    table = no_value_board().assign(quality=[{"eligible": True}] * 12, tip="2099-11-16T00:00:00Z")
    monkeypatch.setattr(service, "candidates", lambda *a: (table, {"date": "2099-11-15", "book": "fanduel",
                                                                   "model": "context-v2"}))
    monkeypatch.setattr(service, "_choose", lambda *a: ("2099-11-15", "fanduel", "context-v2", {}))
    monkeypatch.setattr(service, "_averages", dict)
    monkeypatch.setattr(service, "_tips", dict)
    archived = []
    monkeypatch.setattr(service.suggestion_service, "archive_idea", lambda *a: archived.append(a) or "id")
    service.clear_cache()
    ideas = service.ideas(None, "fanduel", None, "Higher hit rate")
    assert ideas and {i["basis"] for i in ideas} == {"likeliest"}
    assert {i["tracked_id"] for i in ideas} == {None} and archived == []
    service.clear_cache()


def test_an_injured_player_is_left_out_of_the_likeliest_slips(monkeypatch):
    table = no_value_board().assign(quality=[{"eligible": True}] * 12, tip="2099-11-16T00:00:00Z")
    hurt = int(table["player_id"].iloc[3])
    table["quality"] = [{"eligible": True, "injury": "QUESTIONABLE"} if i == 3 else q
                        for i, q in enumerate(table["quality"])]
    monkeypatch.setattr(service, "candidates", lambda *a: (table, {"date": "2099-11-15", "book": "fanduel",
                                                                   "model": "context-v2"}))
    monkeypatch.setattr(service, "_choose", lambda *a: ("2099-11-15", "fanduel", "context-v2", {}))
    monkeypatch.setattr(service, "_averages", dict)
    monkeypatch.setattr(service, "_tips", dict)
    service.clear_cache()
    ideas = service.ideas(None, "fanduel", None, "Higher hit rate")
    assert ideas and all(hurt not in table.loc[i["legs"], "player_id"].tolist() for i in ideas)
    service.clear_cache()
