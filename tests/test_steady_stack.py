"""Steady stack: many-leg slips built from the legs players nearly always reach, in the order
they are handed over, one bet a player and stat, at most three a player and eight a game, at a
few fixed sizes."""

import pandas as pd

from edgefinder.api import service
from edgefinder.tracking import nba_parlay


STATS = ("points", "rebounds", "assists", "threes")


def leg(i: int, game: int, odds: int = -900, stat: str = "points", player: int | None = None) -> dict:
    prob = 0.9
    pid = i if player is None else player
    return {"Leg": f"P{pid} · {5 + i}+ {stat}", "Stat": stat.title(), "stat_key": stat,
            "Game": f"G{game}", "Player": f"P{pid}", "Side": f"{5 + i}+", "Odds": odds,
            "Model %": prob * 100, "Market %": prob * 100, "prob": prob, "Leg EV %": -1.0,
            "player_id": pid, "event_id": f"e{game}", "is_over": True, "line": 4.5 + i}


def table(games: int = 2, per_game: int = 3) -> pd.DataFrame:
    return pd.DataFrame([leg(g * 10 + k, g) for g in range(games) for k in range(per_game)])


def test_one_slip_per_size_that_fits():
    legs = table(games=4)                                      # 12 legs available
    slips = nba_parlay.steady_stack_slips(legs)
    assert list(slips["Legs"]) == [3, 5, 8, 10]
    for _, slip in slips.iterrows():
        assert slip["Pays"] > 0 and 0 < slip["Chance %"] < 100


def test_at_most_eight_legs_a_game():
    legs = table(games=2, per_game=10)
    chosen = legs.loc[nba_parlay.steady_stack_slips(legs).iloc[-1]["bets"]]
    assert chosen.groupby("event_id").size().max() == 8


def test_one_player_can_give_three_stats_but_not_four_or_the_same_stat_twice():
    legs = pd.DataFrame([leg(k, 0, stat=s, player=1) for k, s in enumerate(STATS)]
                        + [leg(9, 0, stat="points", player=1)]
                        + [leg(20 + k, 1) for k in range(5)])
    chosen = legs.loc[nba_parlay.steady_stack_slips(legs).iloc[-1]["bets"]]
    mine = chosen[chosen["player_id"] == 1]
    assert len(mine) == 3 and mine["stat_key"].is_unique


def test_legs_come_in_the_order_given_and_value_is_not_required():
    legs = table().iloc[::-1]                                  # the caller's ranking wins
    first = nba_parlay.steady_stack_slips(legs).iloc[0]
    assert first["bets"] == list(legs.index[:3])


def test_bigger_stacks_are_less_likely_and_pay_more():
    slips = nba_parlay.steady_stack_slips(table())
    assert slips["Chance %"].is_monotonic_decreasing and slips["Pays"].is_monotonic_increasing


def test_too_few_legs_gives_nothing():
    assert nba_parlay.steady_stack_slips(table(games=1, per_game=2)).empty   # 2 legs < 3
    assert nba_parlay.steady_stack_slips(table().iloc[:0]).empty


def test_suggested_stacks_stop_at_ten_and_each_size_can_enter_its_trial(monkeypatch):
    service.clear_cache()
    day = "2099-12-12"
    legs = table(games=3, per_game=6).assign(Odds=-1100)
    legs["quality"] = [{"eligible": True} for _ in legs.index]
    monkeypatch.setattr(service, "candidates", lambda *args: (legs, {"date": day, "book": "kalshi", "model": "context-v2"}))
    monkeypatch.setattr(service, "_tips", dict)
    monkeypatch.setattr(service, "preview_events", lambda book: set())
    monkeypatch.setattr(service, "steady_stack_order", lambda date, table: list(table.index))
    sizes = []
    monkeypatch.setattr(service.suggestion_service, "archive_idea",
                        lambda chosen, style, game, table, ids, *args, **kw: sizes.append(len(ids)) or "trial")

    try:
        ideas = service.ideas(day, "kalshi", "context-v2", "Steady stack")
        assert [len(idea["legs"]) for idea in ideas] == [3, 5, 8, 10]
        assert {idea["no_modeled_edge"] for idea in ideas} == {True}
        service.capture_ideas(day, "kalshi", "context-v2", "Steady stack")
        assert sizes == [3, 5, 8, 10]
    finally:
        service.clear_cache()
