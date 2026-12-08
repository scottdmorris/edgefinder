"""Refresh the board's sportsbook prices on demand from PropLine, in one request.

The scheduled snapshot refreshes only the games its Odds API budget plans for, so most legs
go past the 90-minute price check before tip-off. PropLine returns every game's main lines
and FanDuel's X+ rungs from every book in one request (1,000 a day on the free plan), so a
refresh costs one request for the whole slate. The main lines are appended to PropLine's
archive with the phase "refresh"; the X+ rungs, which that archive leaves out, go to their own
file. Kalshi is refreshed separately (refresh_kalshi): its prices come from Kalshi itself,
for free, into the same file the late snapshot saves them to.

The scheduled job also refreshes PropLine on its own (propline_auto_events) for games whose
prices are over an hour old in the last ten hours before tip (from the noon preview), so the board stays inside
the 90-minute check between the early and late snapshots without anyone pressing a button.
"""

import csv
import datetime as dt
from collections.abc import Callable
from pathlib import Path

import pandas as pd

from . import propline
from ..tracking import nba_kalshi_ledger

PHASE = "refresh"
MILESTONES_PATH = propline.DATA / "nba_propline_milestones.csv"
MILESTONE_COLUMNS = ["fetched_at", "event_id", "commence_time", "book", "stat", "player",
                     "line", "over_odds"]


def pregame_events(ledger: pd.DataFrame, game_date: str, now: dt.datetime) -> list[dict]:
    """The day's games from the ledger that have not tipped off, in the shape
    propline.match_game expects."""
    if ledger.empty:
        return []
    day = ledger[ledger["game_date"] == game_date].dropna(subset=["commence_time"])
    day = day.drop_duplicates("event_id")
    tips = pd.to_datetime(day["commence_time"], utc=True, errors="coerce")
    day = day[tips > pd.Timestamp(now)]
    return [{"event_id": str(r.event_id), "commence_time": str(r.commence_time),
             "home": r.home, "away": r.away} for r in day.itertuples()]


def milestone_rows(games: list[dict], events: list[dict], fetched_at: str) -> list[dict]:
    """FanDuel's X+ rungs for each event PropLine lists pregame. `line` is half a point under
    the rung (6+ is 5.5), as everywhere else."""
    rows = []
    for event in events:
        game = propline.match_game(event, games)
        if game is None or game.get("live"):
            continue
        for stat, rungs in propline.milestone_fanduel_lines(game).items():
            rows += [{"fetched_at": fetched_at, "event_id": event["event_id"],
                      "commence_time": event["commence_time"], "book": propline.FANDUEL,
                      "stat": stat} | rung for rung in rungs]
    return rows


def _append(rows: list[dict], path: Path, columns: list[str]) -> int:
    if not rows:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    is_new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        if is_new:
            writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def refresh(events: list[dict], now: dt.datetime,
            fetch: Callable[[], tuple[list[dict], int | None]] = propline.fetch_slate,
            lines_path: Path | None = None, milestones_path: Path | None = None) -> dict:
    """One PropLine request: archive every book's main lines and FanDuel's X+ rungs for
    `events`. Raises propline.PropLineError when there is no key or the request fails."""
    games, left = fetch()
    fetched_at = now.isoformat()
    lines = propline.archive(games, [(event, PHASE) for event in events], fetched_at,
                             path=lines_path)
    rungs = _append(milestone_rows(games, events, fetched_at),
                    milestones_path or MILESTONES_PATH, MILESTONE_COLUMNS)
    return {"fetched_at": fetched_at, "games": len(events), "lines": lines, "rungs": rungs,
            "requests_left": left}


def refresh_kalshi(events: list[dict], now: dt.datetime,
                   fetch: Callable[[], list[dict]] = nba_kalshi_ledger.fetch_kalshi_rows,
                   path: Path | None = None) -> dict:
    """Save Kalshi's current prices for `events` (free; no PropLine request). The board reads
    the newest saved price for each number. Picks in the ledger are not touched."""
    fetched_at = now.isoformat()
    lines = nba_kalshi_ledger.archive_closing(fetch(), events, fetched_at, path=path)
    return {"fetched_at": fetched_at, "games": len(events), "lines": lines, "rungs": 0,
            "requests_left": None}


KALSHI_AUTO_LEAD = dt.timedelta(hours=10)   # from noon: the board's preview starts then


def kalshi_auto_events(events: list[dict], now: dt.datetime,
                       lead: dt.timedelta = KALSHI_AUTO_LEAD) -> list[dict]:
    """Tonight's games the scheduled job refreshes Kalshi prices for on every run: those
    tipping off within `lead` and not yet started. Free, so no budget applies; a run every 30
    minutes keeps the board's Kalshi prices inside the 90-minute check."""
    def tip(event: dict) -> dt.datetime:
        return dt.datetime.fromisoformat(str(event["commence_time"]).replace("Z", "+00:00"))
    return [e for e in events if dt.timedelta(0) < tip(e) - now <= lead]


PROPLINE_AUTO_LEAD = dt.timedelta(hours=10)
PROPLINE_MAX_AGE = dt.timedelta(minutes=60)


def propline_auto_events(events: list[dict], archive: pd.DataFrame, now: dt.datetime,
                         skip: set[str] = frozenset(), lead: dt.timedelta = PROPLINE_AUTO_LEAD,
                         max_age: dt.timedelta = PROPLINE_MAX_AGE) -> list[dict]:
    """Games the scheduled job refreshes PropLine prices for: already priced once, tipping off
    within `lead`, not in `skip` (games this run snapshots anyway) and whose newest saved
    price is older than `max_age`. The early snapshot lands 2.5-4 hours before tip and the
    late one inside the last 90 minutes, so without this a game's prices pass the board's
    90-minute check in between. One request covers every game, so a run spends at most one."""
    if archive.empty:
        return []
    fetched = pd.to_datetime(archive["fetched_at"], utc=True, errors="coerce", format="ISO8601")
    newest = fetched.groupby(archive["event_id"].astype(str)).max()

    def tip(event: dict) -> dt.datetime:
        return dt.datetime.fromisoformat(str(event["commence_time"]).replace("Z", "+00:00"))
    due = []
    for event in events:
        event_id = str(event["event_id"])
        last = newest.get(event_id)
        if event_id in skip or last is None or pd.isna(last):
            continue
        if dt.timedelta(0) < tip(event) - now <= lead and now - last.to_pydatetime() > max_age:
            due.append(event)
    return due


def load_milestones(path: Path | None = None) -> pd.DataFrame:
    path = path or MILESTONES_PATH
    if not path.exists():
        return pd.DataFrame(columns=MILESTONE_COLUMNS)
    return pd.read_csv(path)
