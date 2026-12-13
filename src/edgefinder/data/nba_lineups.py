"""Pregame lineup notes and historical teammate splits for the displayed props."""

import pandas as pd

from . import nba_players

MIN_SPLIT_GAMES = 3
ROTATION_MINUTES = 15


def context(games: pd.DataFrame, day: str, season: str, teams: set[str], injuries: list,
            columns: dict[str, str]) -> tuple[dict, dict]:
    """Only confirmed absences get a split. Each side counts games the prop player played."""
    notes: dict[str, list] = {}
    for injury in injuries:
        if injury.team in teams and injury.status:
            notes.setdefault(injury.team, []).append({
                "name": injury.name, "status": injury.status, "detail": injury.detail,
            })
    required = {"game_date", "season", "game_id", "player_id", "player_name", "team", "minutes"}
    if not notes or games.empty or not required.issubset(games.columns):
        return notes, {}
    split_columns = [col for col in columns.values() if col in games.columns]
    history = games.loc[(games["season"] == season) & (games["game_date"] < pd.Timestamp(day))]
    if "wl" in history.columns:
        history = history[history["wl"].isin(["W", "L"])]
    splits = {}
    for team, listed in notes.items():
        absent = [item["name"] for item in listed if item["status"].casefold() == "out"]
        if not absent or not split_columns or history.empty:
            continue
        matched = nba_players.match_players(absent, history, {team})
        mine = history[history["team"] == team]
        minutes = mine.groupby("player_id")["minutes"].mean()
        regulars = sorted(matched.items(), key=lambda item: (-minutes.get(item[1], 0), item[0]))
        for name, pid in regulars:
            if minutes.get(pid, 0) < ROTATION_MINUTES:
                continue
            played = mine[mine["player_id"] == pid]
            teammates = mine.loc[(mine["game_date"] >= played["game_date"].min()) & (mine["player_id"] != pid)]
            with_player = teammates["game_id"].isin(played["game_id"])
            on = teammates[with_player].groupby("player_id")[split_columns].agg(["mean", "count"])
            off = teammates[~with_player].groupby("player_id")[split_columns].agg(["mean", "count"])
            for teammate in on.index.intersection(off.index):
                for stat, col in columns.items():
                    key = (team, int(teammate), stat)
                    if col not in split_columns or key in splits:
                        continue
                    with_games = int(on.loc[teammate, (col, "count")])
                    without_games = int(off.loc[teammate, (col, "count")])
                    if min(with_games, without_games) < MIN_SPLIT_GAMES:
                        continue
                    with_avg = round(float(on.loc[teammate, (col, "mean")]), 1)
                    without_avg = round(float(off.loc[teammate, (col, "mean")]), 1)
                    if abs(without_avg - with_avg) < 0.5:
                        continue
                    splits[key] = {"teammate": name, "with_avg": with_avg, "without_avg": without_avg,
                                   "with_games": with_games, "without_games": without_games}
    return notes, splits
