"""Prospective Shot profile spread trial. One flat-unit DraftKings play per game."""

import datetime as dt
import math
from collections.abc import Callable
from pathlib import Path

import pandas as pd

from ..betting.odds_math import american_to_decimal
from ..data import nba_players, safe_write
from ..data.nba_snapshot_plan import EASTERN
from . import settlement

LOG_PATH = Path(__file__).resolve().parents[3] / "data" / "nba_spread_trial.csv"
MODEL = "context-v2"
PROJECTION_BOOK = "fanduel"
BOOK = "draftkings"
MIN_GAP = 6.0
COLUMNS = [
    "event_id", "game_date", "away", "home", "commence_time", "quoted_at", "locked_at",
    "model", "projection_book", "book", "model_away", "model_home", "model_margin",
    "home_spread", "gap", "side", "line", "odds", "result", "actual_margin", "pnl_units",
]


def candidate(event: dict, quote: dict, tip: dt.datetime, quoted_at: dt.datetime,
              away_points: float, home_points: float) -> dict | None:
    if quote["book"] != BOOK or quoted_at >= tip:
        return None
    margin = round(home_points - away_points, 2)
    home_spread = quote["home_spread"]
    gap = round(margin + home_spread, 2)
    if not math.isfinite(gap) or abs(gap) < MIN_GAP:
        return None
    side = "home" if gap > 0 else "away"
    odds = quote.get(f"{side}_odds")
    if not isinstance(odds, (int, float)) or not math.isfinite(odds) or abs(odds) < 100:
        return None
    away, home = (nba_players.team_abbreviation(event[k]) for k in ("away", "home"))
    if not away or not home:
        return None
    return {"event_id": str(event["event_id"]), "game_date": tip.astimezone(EASTERN).date().isoformat(),
            "away": away, "home": home, "commence_time": tip.isoformat(), "quoted_at": quoted_at.isoformat(),
            "model": MODEL, "projection_book": PROJECTION_BOOK, "book": BOOK,
            "model_away": away_points, "model_home": home_points, "model_margin": margin,
            "home_spread": home_spread, "gap": gap, "side": side,
            "line": home_spread if side == "home" else -home_spread, "odds": odds, "result": "pending"}


def load(path: Path | None = None) -> pd.DataFrame:
    path = path or LOG_PATH
    return pd.read_csv(path, dtype={"event_id": str}) if path.exists() else pd.DataFrame(columns=COLUMNS)


def lock(rows: list[dict], path: Path | None = None,
         now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.timezone.utc)) -> int:
    """Preserve the first eligible quote, even if later snapshots reverse the pick."""
    if not rows:
        return 0
    path = path or LOG_PATH
    with safe_write.locked(path):
        old = load(path)
        ids = set(old["event_id"])
        fixtures = set(zip(old["game_date"], old["away"], old["home"]))
        fresh = []
        locked_at = now()
        for row in rows:
            key = (row["game_date"], row["away"], row["home"])
            quoted, tip = (dt.datetime.fromisoformat(row[k]) for k in ("quoted_at", "commence_time"))
            if row["event_id"] in ids or key in fixtures or not quoted <= locked_at < tip:
                continue
            fresh.append(row | {"locked_at": locked_at.isoformat()})
            ids.add(row["event_id"])
            fixtures.add(key)
        if fresh:
            new = pd.DataFrame(fresh, columns=COLUMNS)
            safe_write.write_csv(pd.concat([old, new], ignore_index=True) if not old.empty else new, path)
        return len(fresh)


def _margins(games: pd.DataFrame, pending: pd.DataFrame) -> dict[tuple[str, str, str], int]:
    if games.empty or not {"game_id", "game_date", "team", "is_home", "pts"} <= set(games.columns):
        return {}
    dates = pd.to_datetime(games["game_date"]).dt.strftime("%Y-%m-%d")
    logs = games[dates.isin(pending["game_date"])].assign(day=dates)
    margins = {}
    for (_, day), box in logs.groupby(["game_id", "day"]):
        if box["pts"].isna().any() or not settlement.completed_games(box):
            continue
        away = box[box["is_home"].eq(False)]
        home = box[box["is_home"].eq(True)]
        if away["team"].nunique() != 1 or home["team"].nunique() != 1 or len(away) + len(home) != len(box):
            continue
        margin = int(home["pts"].sum() - away["pts"].sum())
        if margin:
            margins[(day, away["team"].iloc[0], home["team"].iloc[0])] = margin
    return margins


def grade(games: pd.DataFrame, path: Path | None = None) -> int:
    path = path or LOG_PATH
    with safe_write.locked(path):
        log = load(path)
        pending = log[log["result"] == "pending"]
        if pending.empty:
            return 0
        margins = _margins(games, pending)
        count = 0
        for row in pending.itertuples():
            margin = margins.get((row.game_date, row.away, row.home))
            if margin is None:
                continue
            covered = (margin if row.side == "home" else -margin) + row.line
            result = "win" if covered > 0 else "loss" if covered < 0 else "push"
            units = american_to_decimal(row.odds) - 1.0 if result == "win" else -1.0 if result == "loss" else 0.0
            log.loc[row.Index, ["result", "actual_margin", "pnl_units"]] = [result, margin, units]
            count += 1
        if count:
            safe_write.write_csv(log, path)
        return count


def summary(path: Path | None = None) -> dict:
    log = load(path)
    recent = log.sort_values("locked_at", ascending=False).head(20)
    counts = log["result"].value_counts()
    wins, losses, pushes, pending = (int(counts.get(k, 0)) for k in ("win", "loss", "push", "pending"))
    units = float(log["pnl_units"].sum())
    graded = wins + losses + pushes
    return {"wins": wins, "losses": losses, "pushes": pushes, "pending": pending, "graded": graded,
            "hit_pct": round(100 * wins / (wins + losses), 1) if wins + losses else None,
            "units": round(units, 2), "roi_pct": round(100 * units / graded, 1) if graded else None,
            "recent": recent.astype(object).where(pd.notna(recent), None).to_dict("records")}
