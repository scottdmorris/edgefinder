import pandas as pd

from edgefinder.data import nba_lineups
from edgefinder.data.nba_injuries import Injury


def test_context_uses_the_props_stat_and_prior_same_team_games():
    day = "2026-12-11"
    season = "2026-27"
    rows = []
    for index in range(1, 12):
        game = {"game_id": index, "game_date": pd.Timestamp(f"2026-12-{index:02}"),
                "season": season, "team": "NYK", "wl": "W", "minutes": 24}
        if index <= 3:
            rows.append(game | {"player_id": 1, "player_name": "Out Guard", "ast": 10})
        if index <= 6 or index == 11:
            rows.append(game | {"player_id": 2, "player_name": "Rotation Guard",
                                "ast": 2 if index <= 3 else 5 if index <= 6 else 99})
        rows.append(game | {"player_id": 3, "player_name": "Doubtful Guard", "ast": 2})
    injuries = [Injury("Out Guard", "NYK", "Out", "Ankle"),
                Injury("Doubtful Guard", "NYK", "Doubtful", ""),
                Injury("Different Team", "LAL", "Out", "")]
    notes, splits = nba_lineups.context(pd.DataFrame(rows), day, season, {"NYK"}, injuries, {"assists": "ast"})
    assert [note["status"] for note in notes["NYK"]] == ["Out", "Doubtful"]
    assert splits == {("NYK", 2, "assists"): {"teammate": "Out Guard", "with_avg": 2.0,
                                              "without_avg": 5.0, "with_games": 3, "without_games": 3}}
