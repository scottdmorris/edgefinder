"""Recorded prices and player-history checks; no requests or fitted confidence claims."""
import math

import numpy as np
import pandas as pd

from ..betting.odds_math import american_to_decimal
from ..models import nba_stat_model

MAX_PRICE_AGE_MINUTES = 90
MIN_HISTORY = 10
MAX_MINUTES_CV = .25


class History:
    """A player's games before one game day, and the checks that depend only on them, worked out
    once per player instead of once per leg (a busy board has 20 or more legs per player)."""

    def __init__(self, games: pd.DataFrame, player_id: int, date):
        self.date = pd.Timestamp(date)
        before = games
        if not games.empty:
            before = games[(games.player_id == int(player_id))
                           & (games.game_date < self.date)].sort_values("game_date").tail(20)
        self.before = before
        self.count = len(before)
        self.warnings, self.cv = self._checks()
        self._stats: dict[str, tuple] = {}

    def _checks(self) -> tuple[list[str], float | None]:
        before, count, warnings, cv = self.before, self.count, [], None
        if count < MIN_HISTORY:
            warnings.append("Fewer than 10 prior games")
        if count and "minutes" in before:
            minutes = pd.to_numeric(before.minutes.tail(10), errors="coerce").dropna()
            if len(minutes) < MIN_HISTORY:
                warnings.append("Fewer than 10 valid minutes observations")
            mean = float(minutes.mean())
            cv = float(minutes.std(ddof=0) / mean) if mean > 0 else None
            if cv is None or not math.isfinite(cv) or cv > MAX_MINUTES_CV:
                warnings.append("Minutes have been unstable")
            if mean > 0 and abs(float(minutes.tail(3).mean()) / mean - 1) > .25:
                warnings.append("Recent playing time has changed")
        elif count:
            warnings.append("Minutes history unavailable")
        if count and (self.date - before.game_date.max()).days > 7:
            warnings.append("Returning after more than a week without a game")
        if count and "team" in before and before.team.tail(10).nunique() > 1:
            warnings.append("Recent team change; role may differ")
        return warnings, cv

    def stat(self, column: str) -> tuple[np.ndarray, float | None, float | None]:
        """The stat's values in these games, and their 10th and 90th percentiles."""
        if column not in self._stats:
            values = (pd.to_numeric(self.before[column], errors="coerce").dropna().to_numpy(dtype=float)
                      if self.count and column in self.before else np.array([]))
            low, high = ([round(float(v), 1) for v in np.quantile(values, [.1, .9])]
                         if len(values) else (None, None))
            self._stats[column] = (values, low, high)
        return self._stats[column]


def assess(row: pd.Series | dict, games: pd.DataFrame, recorded_at, now,
           history: History | None = None) -> dict:
    """History always ends before the game day; displayed ranges are historical, not forecasts.
    Pass `history` (this player's, for this row's date) to reuse it across a player's legs."""
    now = pd.Timestamp(now)
    stamp = pd.to_datetime(recorded_at, utc=True, errors="coerce")
    age = (now - stamp).total_seconds() / 60 if pd.notna(stamp) else None
    warnings = []
    if age is None or age < 0 or age > MAX_PRICE_AGE_MINUTES:
        warnings.append("Price not checked in the last 90 minutes")
    history = history or History(games, int(row["player_id"]), row["date"])
    warnings += history.warnings
    hit_rate, low, high = None, None, None
    values, low, high = history.stat(nba_stat_model.STATS[row["stat_key"]].column)
    if len(values):
        line = float(row["line"])
        hits = values > line if row["Side"] != "Under" else values < line
        hit_rate = round(float(hits.mean()) * 100, 1)
    else:
        low = high = None
    if hit_rate is None:
        warnings.append("Stat history unavailable")
    cv = history.cv
    return {"eligible": not warnings, "warnings": warnings, "history_games": history.count,
            "recent_hit_pct": hit_rate, "historical_low": low, "historical_high": high,
            "minutes_cv": round(cv, 3) if cv is not None and math.isfinite(cv) else None,
            "price_at": stamp.isoformat() if pd.notna(stamp) else None,
            "price_age_minutes": round(age, 1) if age is not None else None,
            "injuries": "Injury status is not verified by these history checks"}


def comparisons(row: pd.Series, snapshots: pd.DataFrame, now, tip,
                book: str = "DraftKings") -> list[dict]:
    """Both prices, including different lines; only equal lines get a better-price label.
    `snapshots` are the other sportsbook's, and `book` its name."""
    if snapshots.empty or row["stat_key"] != "points":
        return []
    mine = snapshots[(snapshots.event_id.astype(str) == str(row["event_id"]))
                     & (snapshots.player == row["Player"])].copy()
    fetched = pd.to_datetime(mine.fetched_at, utc=True, errors="coerce")
    cutoff = min(pd.Timestamp(now), pd.Timestamp(tip))
    mine = mine[(fetched <= cutoff) & (fetched < pd.Timestamp(tip))]
    if mine.empty:
        return []
    latest = mine.sort_values("fetched_at").iloc[-1]
    side = "under_odds" if row["Side"] == "Under" else "over_odds"
    if pd.isna(latest[side]):
        return []
    same = float(latest.line) == float(row["line"])
    age = (pd.Timestamp(now) - pd.Timestamp(latest.fetched_at)).total_seconds() / 60
    return [{"book": book, "line": float(latest.line), "odds": int(latest[side]),
             "fetched_at": latest.fetched_at, "stale": age > MAX_PRICE_AGE_MINUTES,
             "same_line": same,
             "better_payout": bool(same and age <= MAX_PRICE_AGE_MINUTES
                                  and american_to_decimal(latest[side]) > american_to_decimal(row["Odds"]))}]
