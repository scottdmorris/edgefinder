"""Steady stack: many-leg slips built from the legs players nearly always reach, in the order
they are handed over, one bet a player and at most two a game, at a few fixed sizes."""

import pandas as pd

from edgefinder.tracking import nba_parlay


def leg(i: int, game: int, odds: int = -900) -> dict:
    prob = 0.9
    return {"Leg": f"P{i} · {5 + i}+ points", "Stat": "Points", "stat_key": "points",
            "Game": f"G{game}", "Player": f"P{i}", "Side": f"{5 + i}+", "Odds": odds,
            "Model %": prob * 100, "Market %": prob * 100, "prob": prob, "Leg EV %": -1.0,
            "player_id": i, "event_id": f"e{game}", "is_over": True, "line": 4.5 + i}


def table(games: int = 6, per_game: int = 3) -> pd.DataFrame:
    return pd.DataFrame([leg(g * 10 + k, g) for g in range(games) for k in range(per_game)])


def test_one_slip_per_size_that_fits_two_a_game_one_a_player():
    legs = table()
    slips = nba_parlay.steady_stack_slips(legs)
    assert list(slips["Legs"]) == [3, 5, 8, 10]               # 6 games x 2 = 12 legs available
    for _, slip in slips.iterrows():
        chosen = legs.loc[slip["bets"]]
        assert chosen.groupby("event_id").size().max() <= 2
        assert chosen["player_id"].is_unique
        assert slip["Pays"] > 0 and 0 < slip["Chance %"] < 100


def test_legs_come_in_the_order_given_and_value_is_not_required():
    legs = table().iloc[::-1]                                  # the caller's ranking wins
    first = nba_parlay.steady_stack_slips(legs).iloc[0]
    assert first["bets"] == list(legs.index[:1]) + [legs.index[1], legs.index[3]]


def test_bigger_stacks_are_less_likely_and_pay_more():
    slips = nba_parlay.steady_stack_slips(table())
    assert slips["Chance %"].is_monotonic_decreasing and slips["Pays"].is_monotonic_increasing


def test_too_few_legs_gives_nothing():
    assert nba_parlay.steady_stack_slips(table(games=1)).empty   # 2 legs < 3
    assert nba_parlay.steady_stack_slips(table().iloc[:0]).empty
