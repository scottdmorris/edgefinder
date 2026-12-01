import datetime as dt

import pandas as pd
import pytest

from edgefinder.tracking import spread_trial as trial

TIP = dt.datetime(2026, 12, 1, 0, tzinfo=dt.timezone.utc)
QUOTED = TIP - dt.timedelta(minutes=40)
EVENT = {"event_id": "007", "away": "Boston Celtics", "home": "New York Knicks"}
SPREAD = {"book": "draftkings", "home_spread": -4.5, "home_odds": -125, "away_odds": 105}


def offer(home_points=111.5, away_points=101, event=EVENT, spread=SPREAD):
    return trial.candidate(event, spread, TIP, QUOTED, away_points, home_points)


def write(rows, path, when=QUOTED):
    return trial.lock(rows, path=path, now=lambda: when)


def test_exact_six_qualifies_in_both_directions_and_locks_the_offered_side(tmp_path):
    home = offer()
    assert home["gap"] == 6 and home["side"] == "home"
    assert (home["line"], home["odds"]) == (-4.5, -125)
    away = offer(99.5, event=EVENT | {"event_id": "008"})
    assert away["gap"] == -6 and away["side"] == "away"
    assert (away["line"], away["odds"]) == (4.5, 105)
    assert offer(111.49) is None
    assert offer(spread=SPREAD | {"home_odds": None}) is None
    assert offer(spread=SPREAD | {"book": "fanduel"}) is None
    assert write([home, away], tmp_path / "trial.csv") == 1  # same matchup, different provider id


def test_retry_keeps_original_values_and_refuses_to_lock_at_tip(tmp_path):
    path = tmp_path / "trial.csv"
    assert write([offer()], path, TIP) == 0 and not path.exists()
    assert write([offer()], path, QUOTED - dt.timedelta(seconds=1)) == 0
    assert write([offer()], path) == 1
    original = path.read_bytes()
    assert write([offer(120, spread=SPREAD | {"home_odds": -110})], path) == 0
    assert path.read_bytes() == original
    row = trial.load(path).iloc[0]
    assert row.event_id == "007" and row.odds == -125 and row.locked_at == QUOTED.isoformat()


def box(margin, *, date="2026-11-30", complete=True):
    teams = [("BOS", "NYK", False, 100), ("NYK", "BOS", True, 100 + margin)]
    return pd.DataFrame([
        {"game_date": pd.Timestamp(date), "game_id": "g1", "player_id": n + 10 * t,
         "team": team, "opponent": opp, "is_home": home, "minutes": 48 if complete else 24,
         "pts": score // 5 + (n < score % 5), "wl": "W" if (margin > 0) == home else "L"}
        for t, (team, opp, home, score) in enumerate(teams) for n in range(5)
    ])


@pytest.mark.parametrize(("side", "margin", "line", "result", "units"), [
    ("home", 8, -4.5, "win", 0.8), ("home", 2, -4.5, "loss", -1),
    ("away", 4, 4, "push", 0), ("away", 1, 4.5, "win", 1.05),
])
def test_grades_only_complete_box_scores_and_uses_locked_price(tmp_path, side, margin, line, result, units):
    path = tmp_path / "trial.csv"
    spread = SPREAD | {"home_spread": -abs(line)}
    make = offer(120 if side == "home" else 98, spread=spread)
    assert write([make], path) == 1
    assert trial.grade(box(margin, complete=False), path) == 0
    assert trial.grade(box(margin), path) == 1
    assert trial.grade(box(margin + 11), path) == 0
    trial_row = trial.load(path).iloc[0]
    assert trial_row.result == result
    assert trial_row.pnl_units == pytest.approx(units)
    assert trial_row.line == line and trial_row.actual_margin == margin
    scorecard = trial.summary(path)
    assert scorecard["hit_pct"] == (None if result == "push" else 100 if result == "win" else 0)
    assert scorecard["roi_pct"] == pytest.approx(100 * units)
