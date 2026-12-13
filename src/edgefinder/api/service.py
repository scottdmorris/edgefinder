"""What the web app shows, computed by the functions in `tracking/`.

Nothing here prices, projects or grades anything new: it gathers the ledger, the legs, the ideas
and the price gaps that `tracking/` already produces and shapes them for the API. Offered
suggestions are frozen in a separate archive for prospective grading. Results are
cached for a short time so a page of taps doesn't re-read the files each time.
"""

import datetime as dt
import hashlib
import json
import logging
import math
import time
from collections.abc import Callable
from concurrent.futures import Future
from pathlib import Path
from threading import Lock, Thread

import numpy as np
import pandas as pd

from ..betting import correlated, odds_math
from ..data import (job_health, kalshi, nba_injuries, nba_lineups, nba_live, nba_moneylines, nba_players, nba_stats,
                   price_refresh, propline)
from ..data.nba_snapshot_plan import EASTERN, tip_date
from ..models import nba_stat_model
from ..tracking import (ev_log, ev_screen, nba_alt, nba_alt_stats, nba_paper, nba_parlay, nba_view,
                        price_gaps, signals, suggested_record)
from . import suggestion_service

log = logging.getLogger(__name__)
CACHE_SECONDS = 60
CACHE_MAX_ENTRIES = 256
IDEAS_SHOWN = 3
STEADY_GAMES = 20             # the same window the season backtest measured
STEADY_MIN_RATE = 0.85         # 17 of 20: as good as 18 last season, with more legs (docs/STEADY_STACK_BACKTEST.md)
STEADY_SHOWN = 8
RECENT_SECONDS = 3600
STEADY_STACK_MAX_PRICE = 0.95   # a leg priced over 95% adds under 5% to the payout
RECOMMEND_MIN_LINES = 100     # graded lines every model priced before one is recommended
BOOK_NAMES = {"fanduel": "FanDuel", "draftkings": "DraftKings", "kalshi": "Kalshi"}
_cache: dict[tuple, tuple[float, object]] = {}
_inflight: dict[tuple, Future] = {}
_cache_lock = Lock()
_stale: dict[tuple, tuple[float, object]] = {}   # last values kept past expiry


class NotFound(ValueError):
    """The day, price source or model asked for has no lines."""


def cached(key: tuple, compute: Callable, seconds: float = CACHE_SECONDS, stale_ok: bool = False):
    """`compute()`, reused for `seconds`. Entries past their time are dropped on each write and
    the cache never holds more than CACHE_MAX_ENTRIES, so odd requests can't grow it for good.
    With `stale_ok`, an expired value is still returned at once while a background thread
    works out the new one, so a page never waits on a rebuild it has already seen once."""
    with _cache_lock:
        hit = _cache.get(key)
        if hit and time.monotonic() < hit[0]:
            return hit[1]
        if stale_ok:
            hit = hit or _stale.get(key)
            if not hit or hit[1] is None:
                hit = None
            if key not in _stale and len(_stale) >= CACHE_MAX_ENTRIES:
                del _stale[next(iter(_stale))]
            _stale.setdefault(key, (0.0, None))
        pending = _inflight.get(key)
        owner = pending is None
        if pending is None:
            pending = _inflight[key] = Future()
    if stale_ok and hit:
        if owner:
            Thread(target=_refresh, args=(key, compute, seconds, pending), daemon=True).start()
        return hit[1]
    if not owner:
        return pending.result()
    return _fill(key, compute, seconds, pending)


def _refresh(key: tuple, compute: Callable, seconds: float, pending: Future) -> None:
    try:
        _fill(key, compute, seconds, pending)
    except Exception:                       # the stale value stays; the next request tries again
        log.exception("background refresh of %s failed", key[0])


def _fill(key: tuple, compute: Callable, seconds: float, pending: Future):
    try:
        value = compute()
    except BaseException as error:
        with _cache_lock:
            if _inflight.get(key) is pending:
                del _inflight[key]
        pending.set_exception(error)
        raise
    with _cache_lock:
        if _inflight.get(key) is pending:
            now = time.monotonic()
            for stale in [k for k, (expires, _) in _cache.items() if expires <= now]:
                del _cache[stale]
            while len(_cache) >= CACHE_MAX_ENTRIES:
                del _cache[min(_cache, key=lambda k: _cache[k][0])]
            _cache[key] = (now + seconds, value)
            if key in _stale:
                _stale[key] = (now + seconds, value)
            del _inflight[key]
    pending.set_result(value)
    return value


def clear_cache() -> None:
    """Forget every build. Builds still running finish for whoever waits on them but are not
    saved (`_fill` saves only its own in-flight entry), so prices fetched before a refresh
    can't land after it."""
    with _cache_lock:
        _cache.clear()
        _stale.clear()
        _inflight.clear()
        _file_cache.clear()


# ---- data, swappable in tests ------------------------------------------------------------------

_file_cache: dict[str, tuple[tuple, object]] = {}


def _stamp(*paths: Path) -> tuple:
    """When each file last changed and its size; None for a file that isn't there."""
    out = []
    for path in paths:
        try:
            info = path.stat()
            out.append((info.st_mtime_ns, info.st_size))
        except OSError:
            out.append(None)
    return tuple(out)


def by_file(name: str, paths: tuple[Path, ...], load: Callable):
    """`load()`, kept until one of `paths` changes on disk. The price job writes these files a
    few times an hour; reading the big ledgers every minute held up whichever request came first."""
    stamp = _stamp(*paths)
    with _cache_lock:
        hit = _file_cache.get(name)
    if hit is not None and hit[0] == stamp:
        return hit[1]
    value = load()
    with _cache_lock:
        _file_cache[name] = (stamp, value)
    return value


def load_ledger() -> pd.DataFrame:
    return by_file("ledger", (nba_paper.LEDGER_PATH,), nba_paper.load_ledger)


def board_ledger() -> pd.DataFrame:
    """The ledger plus the noon preview's rows for each game and book the early snapshot has
    not priced yet: what the Parlay board shows. The record, reviews and trials read only
    load_ledger(); preview rows are never graded."""
    def build() -> pd.DataFrame:
        ledger = load_ledger()
        preview = nba_paper.load_ledger(nba_paper.PREVIEW_PATH)
        if preview.empty:
            return ledger
        have = set(zip(ledger["event_id"].astype(str), ledger["book"].fillna(nba_paper.DEFAULT_BOOK)))
        keep = [(str(e), b) not in have for e, b in
                zip(preview["event_id"], preview["book"].fillna(nba_paper.DEFAULT_BOOK))]
        return pd.concat([ledger, preview.loc[keep]], ignore_index=True) if any(keep) else ledger
    return by_file("board_ledger", (nba_paper.LEDGER_PATH, nba_paper.PREVIEW_PATH), build)


def preview_events(book: str) -> set[str]:
    """Games whose `book` prices come only from the preview: slips using them are never
    archived to a trial."""
    def ids(frame: pd.DataFrame) -> set[str]:
        mine = frame["book"].fillna(nba_paper.DEFAULT_BOOK) == book
        return set(frame.loc[mine, "event_id"].astype(str))
    return ids(board_ledger()) - ids(load_ledger())


def load_alt() -> pd.DataFrame:
    return by_file("alt", (nba_alt.LEDGER_PATH,), nba_alt.load_ledger)


def load_alt_stats() -> pd.DataFrame:
    """FanDuel's rebounds, assists and threes X+ rungs (the paper trial's ledger)."""
    return by_file("alt_stats", (nba_alt_stats.LEDGER_PATH,), nba_alt_stats.load_ledger)


def _add_preview(real: pd.DataFrame, preview: pd.DataFrame) -> pd.DataFrame:
    """`real` plus the preview's rows for games `real` has none of (X+ rungs are FanDuel's)."""
    if preview.empty:
        return real
    keep = ~preview["event_id"].astype(str).isin(set(real["event_id"].astype(str)) if not real.empty else set())
    return pd.concat([real, preview.loc[keep]], ignore_index=True) if keep.any() else real


def board_alt() -> pd.DataFrame:
    """The points X+ ledger plus the noon preview's rungs, for the board only."""
    return by_file("board_alt", (nba_alt.LEDGER_PATH, nba_alt.PREVIEW_PATH),
                   lambda: _add_preview(load_alt(), nba_alt.load_ledger(nba_alt.PREVIEW_PATH)))


def board_alt_stats() -> pd.DataFrame:
    """The other stats' X+ ledger plus the noon preview's rungs, for the board only."""
    return by_file("board_alt_stats", (nba_alt_stats.LEDGER_PATH, nba_alt_stats.PREVIEW_PATH), lambda: _add_preview(
        load_alt_stats(), nba_alt_stats.load_ledger(nba_alt_stats.PREVIEW_PATH)))


def _all_x_plus() -> pd.DataFrame:
    """Every X+ rung the board shows, points and the other stats, for looking up tip-offs."""
    points, others = board_alt(), board_alt_stats()
    frames = [f for f in (points.assign(stat="points"), others) if not f.empty]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def load_moneylines() -> pd.DataFrame:
    return by_file("moneylines", (nba_moneylines.MONEYLINES_PATH,), nba_moneylines.load)


# In-play PropLine reads pause when the day's allowance (1,000) runs this low, so the scheduled
# snapshots, the noon preview and the price refreshes always have requests left.
LIVE_PROPLINE_RESERVE = 300
LIVE_PROPLINE_PAUSE = dt.timedelta(minutes=30)
_live_paused_until: dt.datetime | None = None


def market_slate() -> dict:
    """The in-play PropLine slate for Live, one request a minute at most, and none while the
    day's allowance is down to LIVE_PROPLINE_RESERVE (checked again after LIVE_PROPLINE_PAUSE)."""
    def read() -> dict:
        global _live_paused_until
        now_utc = dt.datetime.now(dt.timezone.utc)
        if _live_paused_until is not None and now_utc < _live_paused_until:
            return {"at": None, "games": []}
        try:
            games, remaining = propline.fetch_slate(in_play=True)
        except (propline.PropLineError, OSError):
            return {"at": None, "games": []}
        if remaining is not None and remaining < LIVE_PROPLINE_RESERVE:
            _live_paused_until = now_utc + LIVE_PROPLINE_PAUSE
            log.warning("PropLine has %s requests left today: pausing in-play reads", remaining)
        return {"at": now_utc, "games": games}
    return cached(("live", "market-slate"), read, 60)


def load_all_books() -> pd.DataFrame:
    """Every book's archived main lines (the +EV screen's input)."""
    return by_file("propline_all", (propline.LINES_PATH,), lambda: propline.load_snapshots(books=None))


def load_ev_log() -> pd.DataFrame:
    return by_file("ev_log", (ev_log.LOG_PATH,), ev_log.load)


def price_flags(date: str) -> pd.DataFrame:
    """The +EV screen on the latest prices of `date`'s games that have not started."""
    def build() -> pd.DataFrame:
        lines = ev_screen.latest(load_all_books(), now=now())
        if not lines.empty:
            lines = lines[[tip_date(row) == date for row in lines[["commence_time"]].to_dict("records")]]
        found = ev_screen.screen(lines)
        fetched = lines.groupby("event_id")["fetched_at"].max() if not lines.empty else pd.Series(dtype=object)
        return found.assign(fetched_at=found["event_id"].map(fetched)) if not found.empty else found
    return cached(("price_flags", date), build)


def load_games() -> pd.DataFrame:
    """Two seasons of game logs, so "last 10" still means ten games early in a season."""
    def read() -> pd.DataFrame:
        day = today()                  # Eastern, like the board's days, not this machine's clock
        try:
            return pd.concat([nba_stats.load_season(s, today=day)
                              for s in nba_stats.recent_seasons(day, 2)], ignore_index=True)
        except nba_stats.NbaDataError:
            return pd.DataFrame()
    return cached(("games",), read, 600)


def today() -> dt.date:
    return dt.datetime.now(EASTERN).date()


def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _started(tip: str | None) -> bool:
    """Whether a game has tipped off: its pregame prices are gone from the sportsbook."""
    if not tip:
        return False
    try:
        return pd.Timestamp(tip) <= pd.Timestamp(now())
    except (ValueError, TypeError):
        return False


# ---- helpers ---------------------------------------------------------------------------------

def _num(value, digits: int = 2):
    """A JSON-safe number: None for missing."""
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) else round(number, digits)


def _averages() -> dict:
    def build() -> dict:
        games = load_games()
        return nba_parlay.player_averages(games) if not games.empty else {}
    return cached(("averages",), build, 600)          # the game log itself is kept 10 minutes


def _minutes() -> dict[int, float]:
    return {pid: s["minutes"][1] for pid, s in _averages().items() if "minutes" in s}


def _teams() -> dict[int, str]:
    games = load_games()
    return nba_parlay.player_teams(games) if "team" in games.columns and not games.empty else {}


def _short(game: str) -> str:
    return nba_view.short_game(game)


# ---- the day's market --------------------------------------------------------------------------

def days() -> list[dict]:
    now = today()
    return [{"date": d, "label": nba_view.day_label(d, now)}
            for d in nba_view.game_dates(board_ledger())]


def _choose(date: str | None, book: str | None, model: str | None) -> tuple[str, str, str, dict]:
    ledger = board_ledger()
    dates = nba_view.game_dates(ledger)
    if not dates:
        raise NotFound("no lines recorded yet")
    date = date or dates[0]
    found = nba_parlay.sources(ledger, date)
    if not found:
        raise NotFound(f"no lines on {date}")
    books = nba_parlay.books_on(found)
    book = book if book in found else books[0]
    versions = nba_parlay.model_versions(found, book)
    model = model if model in versions else recommended_model(versions, book)
    return date, book, model, found


def model_standing(book: str) -> dict[str, dict]:
    """Each model's graded points record on a price source, and its accuracy on the lines every
    model priced (lower is better), so no model is flattered by an easier set of lines."""
    def build() -> dict[str, dict]:
        ledger = load_ledger()
        if ledger.empty:
            return {}
        head_to_head = nba_paper.compare_versions(ledger, stat="points", book=book)
        out = {}
        for version in nba_paper.scope(ledger, book=book)["model_version"].dropna().unique():
            picks = nba_paper.summary(ledger, model_version=version, stat="points", book=book)
            scored = version in head_to_head.index
            out[version] = {
                "record": picks["record"], "settled": picks["settled"],
                "lines": int(head_to_head.loc[version, "n"]) if scored else 0,
                "brier": float(head_to_head.loc[version, "brier_model"]) if scored else None}
        return out
    return cached(("standing", book), build, 300)


def recommended_model(versions: list[str], book: str) -> str:
    """The most accurate model so far on this source, once enough lines are graded; until
    then the newest."""
    standing = model_standing(book)
    scored = [v for v in versions if standing.get(v, {}).get("brier") is not None
              and standing[v]["lines"] >= RECOMMEND_MIN_LINES]
    return min(scored, key=lambda v: standing[v]["brier"]) if scored else versions[0]


def quote_id(date: str, book: str, model: str, row: pd.Series) -> int:
    """A leg's identity is the bet itself, never its price: a saved slip must survive the next
    snapshot moving the odds. 52 bits, so it stays exact in JavaScript."""
    values = ["quote-v3", date, book, model, str(row["event_id"]), int(row["player_id"]),
              row["stat_key"], row["Side"], float(row["line"])]
    return int(hashlib.sha256(json.dumps(values).encode()).hexdigest()[:13], 16)


def model_short(version: str) -> str:
    return {"ewma-v1": "Recent average", "minutes-v1": "Minutes",
            "context-v1": "Context", "context-v2": "Shot profile"}.get(version, version)


def model_name(version: str) -> str:
    original = nba_parlay.model_name(version)
    return model_short(version) + (": " + original.split(": ", 1)[1] if ": " in original else "")


def candidate_rows(date: str | None, book: str | None, model: str | None) -> tuple[pd.DataFrame, dict]:
    """The priced slate before attaching quote warnings and cross-book comparisons."""
    date, book, model, found = _choose(date, book, model)

    def build() -> pd.DataFrame:
        return nba_parlay.all_candidates(board_ledger(), board_alt(), date, model, book, found,
                                         _minutes(), stat_ladders=board_alt_stats())
    def identified() -> pd.DataFrame:
        table = build().copy()
        # Deterministic IDs, never positions: a snapshot adding or reordering rows
        # must not turn a saved selection into another bet.
        table.index = [quote_id(date, book, model, row) for _, row in table.iterrows()]
        if not table.index.is_unique:
            raise ValueError("duplicate quote identities; refresh the recorded data")
        return table
    table = cached(("candidates", date, book, model), identified, stale_ok=True)
    return table, {"date": date, "book": book, "model": model, "found": found}


INJURY_SECONDS = 600


def injury_report() -> dict | None:
    """Tonight's injury report by normalised player name; None when it can't be read (a leg
    then says so instead of claiming the player is fine)."""
    try:
        listed = cached(("injuries",), nba_injuries.fetch_injuries, INJURY_SECONDS)
    except nba_injuries.InjuryDataError:
        return None
    return nba_injuries.status_by_name(listed)


def candidates(date: str | None, book: str | None, model: str | None) -> tuple[pd.DataFrame, dict]:
    table, chosen = candidate_rows(date, book, model)

    def build() -> pd.DataFrame:
        events = set(table["event_id"].astype(str))

        def for_events(frame: pd.DataFrame) -> pd.DataFrame:
            return frame if frame.empty else frame[frame["event_id"].astype(str).isin(events)]

        enriched = suggestion_service.enrich(table, {k: chosen[k] for k in ("date", "book", "model")},
                                             for_events(board_ledger()), for_events(_all_x_plus()), load_games(),
                                             dt.datetime.now(dt.timezone.utc), injury_report())
        # Model / Price / Both: the price screen's flag for this very side at this book, if any
        return signals.tag(enriched, price_flags(chosen["date"]), chosen["book"])
    # served like the board: once built, every slip, track and pricing request gets the last
    # build at once instead of queueing behind a rebuild
    return cached(("enriched", chosen["date"], chosen["book"], chosen["model"]), build,
                  stale_ok=True), chosen


def recent_games(date: str) -> dict[int, pd.DataFrame]:
    """Each player's last STEADY_GAMES games before `date`, for the per-leg recent record."""
    def build() -> dict[int, pd.DataFrame]:
        games = load_games()
        if games.empty:
            return {}
        before = games[games["game_date"] < pd.Timestamp(date)].sort_values("game_date")
        return {int(pid): rows.tail(STEADY_GAMES) for pid, rows in before.groupby("player_id")}
    return cached(("recent", date), build, RECENT_SECONDS)   # the game log changes once a day


def recent_record(row: pd.Series, recent: dict[int, pd.DataFrame]) -> dict | None:
    """How often this exact bet would have won in the player's last games: {"hits", "games"}.
    An over or X+ wins above the line, an under below it."""
    last = recent.get(int(row["player_id"]))
    if last is None or last.empty:
        return None
    values = last[nba_stat_model.STATS[row["stat_key"]].column].dropna()
    if values.empty:
        return None
    line = float(row["line"])
    won = values < line if row["Side"] == "Under" else values > line
    return {"hits": int(won.sum()), "games": int(len(values))}


def _leg(index: int, row: pd.Series, averages: dict, teams: dict[int, str], date: str,
         recent: dict[int, pd.DataFrame] | None = None) -> dict:
    stat = row["stat_key"]
    pair = averages.get(int(row["player_id"]), {}).get(nba_stat_model.STATS[stat].column)
    return {
        "quality": row.get("quality"), "comparisons": row.get("comparisons", []),
        "id": int(index), "player": row["Player"], "player_id": int(row["player_id"]),
        "team": teams.get(int(row["player_id"])),
        "photo": nba_parlay.headshot_url(row["player_id"]), "game": row["Game"],
        "game_short": _short(row["Game"]), "game_date": date, "stat": stat, "stat_label": row["Stat"],
        "side": row["Side"], "line": _num(row["line"], 1),
        "bet": row["Leg"].split(" · ", 1)[-1], "odds": int(row["Odds"]),
        "model_pct": _num(row["Model %"], 1), "market_pct": _num(row["Market %"], 1),
        "chance_pct": _num(row["Blended %"], 1), "ev_pct": _num(row["Leg EV %"], 1),
        "projection": _num(row.get("projection"), 1),
        "projection_model": model_short(row.get("projection_model", "")),
        # the chosen model's tracked pick, starred only while the board's own estimate (the
        # learned blend, nba_paper.model_weight) still finds 2%+ value in it
        "pick": bool(row.get("model_pick", False)) and _worth_it(row["Leg EV %"]),
        # how the leg is suggested: "both" (model and price agree), "price", "model" or None
        "signal": row.get("signal") if isinstance(row.get("signal"), str) else None,
        "price_edge": _num(row.get("price_edge"), 1), "fair_pct": _num(row.get("fair_pct"), 1),
        "average": None if pair is None else {"season": _num(pair[0], 1),
                                              "last10": _num(pair[1], 1)},
        "recent": recent_record(row, recent) if recent else None,
    }


def _tips() -> dict[str, str]:
    """Each event's tip-off time, from whichever recorded prices carry it."""
    tips: dict[str, str] = {}
    for frame in (board_alt(), board_ledger()):
        if not frame.empty and {"event_id", "commence_time"} <= set(frame.columns):
            known = frame.dropna(subset=["commence_time"]).drop_duplicates("event_id")
            tips.update(zip(known["event_id"].astype(str), known["commence_time"].astype(str)))
    return tips


def nba_slate(date: str) -> dict[tuple[str, str], nba_live.LiveGame]:
    """Today's scoreboard, keyed by team pair. Historical boards use their ledger times."""
    if date != today().isoformat():
        return {}
    from . import live

    try:
        games = live._scoreboard()
    except nba_live.LiveDataError:
        return {}
    return {(game.away, game.home): game for game in games
            if game.tip and tip_date({"commence_time": game.tip}) == date}


def _matchup_codes(game: str) -> tuple[str, str]:
    away, _, home = game.partition(" @ ")
    return nba_players.team_abbreviation(away) or away, nba_players.team_abbreviation(home) or home


def _nba_started(game: nba_live.LiveGame | None) -> bool:
    return game is not None and game.status in (nba_live.LIVE, nba_live.FINAL)


def _closed_rows(table: pd.DataFrame, date: str, tips: dict[str, str]) -> pd.Series:
    live = nba_slate(date)
    closed_games = {game for game in table["Game"].unique() if _nba_started(live.get(_matchup_codes(game)))}
    blocked = table["Game"].isin(closed_games)
    if "event_id" in table:
        events = table["event_id"].astype(str)
        closed = {event for event in events.unique() if _started(tips.get(event))}
        blocked |= events.isin(closed)
    if "tip" in table:
        blocked |= table["tip"].isin({tip for tip in table["tip"].dropna().unique() if _started(tip)})
    return blocked


def _games(table: pd.DataFrame, book: str = "fanduel", date: str | None = None) -> list[dict]:
    """The day's games like a sportsbook lists them: tip-off order, each side's code and logo,
    how many players have props, and the latest moneyline with each side's no-vig win chance
    (the chosen book's when it has one; None before any is archived). Display only."""
    tips = _tips()
    live = nba_slate(date) if date else {}
    lines = nba_moneylines.latest(load_moneylines(), book)
    games = []
    for game, rows in table.groupby("Game"):
        codes = _matchup_codes(game)
        matchup = live.get(codes)
        close_at = min((tips[str(e)] for e in rows["event_id"].unique() if str(e) in tips), default=None)
        games.append({"game": game, "short": _short(game), "tip": matchup.tip if matchup else close_at,
                      "close_at": close_at, "started": _nba_started(matchup) or _started(close_at),
                      "away": codes[0], "home": codes[1],
                      "away_logo": nba_live.logo_url(codes[0]),
                      "home_logo": nba_live.logo_url(codes[1]),
                      "players": int(rows["player_id"].nunique()),
                      "moneyline": next((lines[str(e)] for e in rows["event_id"].unique()
                                         if str(e) in lines), None)})
    if book == "kalshi":
        _fill_kalshi_moneylines(games)
    return sorted(games, key=lambda g: (g["tip"] or "~", g["game"]))


def _fill_kalshi_moneylines(games: list[dict]) -> None:
    """Fill upcoming games before their first archived Kalshi snapshot, from Kalshi's own
    game-winner markets: free, so a board rebuilt every minute spends no PropLine request."""
    missing = [game for game in games if game["tip"] and not game["started"]
               and (game["moneyline"] or {}).get("book") != "kalshi"]
    if not missing:
        return
    from . import live_markets
    at, payload = live_markets._kalshi_winners()
    if not payload:
        return
    for game in missing:
        day = dt.date.fromisoformat(tip_date({"commence_time": game.get("close_at") or game["tip"]}))
        asks = kalshi.game_winner_asks(payload, day, game["away"], game["home"])
        if asks is None:
            continue
        try:
            away, home = (kalshi.dollars_to_american(ask) for ask in asks)
        except ValueError:                      # a price at $0 or $1 has no odds
            continue
        if nba_moneylines.valid_odds(away) and nba_moneylines.valid_odds(home):
            game["moneyline"] = nba_moneylines.quote("kalshi", away, home, at.isoformat())


def board(date: str | None = None, book: str | None = None, model: str | None = None, *,
          include_extras: bool = True) -> dict:
    """Everything the Parlay screen opens with: built once a minute at most, and served from the
    last build (refreshed behind the scenes) once one exists."""
    date, book, model, _ = _choose(date, book, model)
    return cached(("board", date, book, model, include_extras),
                  lambda: _board(date, book, model, include_extras=include_extras), stale_ok=True)


def board_slate(date: str | None = None, book: str | None = None, model: str | None = None) -> dict:
    """The opening cards and controls, before the board's price and evidence checks."""
    table, chosen = candidate_rows(date, book, model)
    return _slate(chosen, _games(table, chosen["book"], chosen["date"]))


def _slate(chosen: dict, games: list[dict]) -> dict:
    date, book, found = chosen["date"], chosen["book"], chosen["found"]
    return {
        "date": date, "day_label": nba_view.day_label(date, today()), "days": days(),
        "book": book, "books": [{"id": b, "name": BOOK_NAMES.get(b, b)} for b in nba_parlay.books_on(found)],
        "model": chosen["model"], "models": _model_options(nba_parlay.model_versions(found, book), book),
        "games": games, "styles": list(nba_parlay.STYLES), "default_style": nba_parlay.DEFAULT_STYLE,
    }


def _board(date: str, book: str, model: str, *, include_extras: bool = True) -> dict:
    table, chosen = candidates(date, book, model)
    legs = _board_legs(table, chosen["date"])
    games = _games(table, chosen["book"], chosen["date"])
    _attach_lineups(chosen["date"], games, legs)
    result = {
        **_slate(chosen, games),
        "summary": {"games": len(games),
                    "props": int(table[["player_id", "stat_key"]].drop_duplicates().shape[0])},
        "legs": legs,
        "x_plus_record": x_plus_record(chosen["model"], table),
    }
    if include_extras:
        gaps = gaps_for(date, book, table)
        result["summary"]["gaps"] = len(gaps)
        result.update(gaps=gaps, steady=steady_for(date, table), signal_record=signal_record(model, book))
    return result


def _board_legs(table: pd.DataFrame, date: str) -> list[dict]:
    if table.empty:
        return []
    averages, teams, recent = _averages(), _teams(), recent_games(date)
    history = {pid: recent[pid] for pid in table["player_id"].unique() if pid in recent}
    minutes = {pid: _num(logs["minutes"].tail(10).mean(), 1) for pid, logs in history.items() if "minutes" in logs}
    stars = starred_mask(table)
    return [_leg(i, row, averages, teams, date, recent)
            | {"minutes_last10": minutes.get(int(row["player_id"])), "starred": bool(stars.at[i])}
            for i, row in table.iterrows()]


def _attach_lineups(date: str, games: list[dict], legs: list[dict]) -> None:
    today_et = today()
    if date != today_et.isoformat():
        return
    upcoming = {game["game"]: game for game in games if not game["started"]}
    if not upcoming:
        return
    report = injury_report()
    if not report:
        return
    teams = {game[side] for game in upcoming.values() for side in ("away", "home")}
    notes, splits = nba_lineups.context(
        load_games(), date, nba_stats.current_season(today_et), teams, list(report.values()),
        {stat: spec.column for stat, spec in nba_stat_model.STATS.items()},
    )
    for game in upcoming.values():
        game["lineup_notes"] = [note | {"team": game[side]}
                                for side in ("away", "home") for note in notes.get(game[side], [])]
    for leg in legs:
        game = upcoming.get(leg["game"])
        if game and leg["team"] in (game["away"], game["home"]):
            split = splits.get((leg["team"], leg["player_id"], leg["stat"]))
            if split:
                leg["lineup_context"] = split


def signal_record_for(book: str) -> dict:
    """The signal record for the model the board recommends on `book` (FanDuel by default)."""
    if book not in BOOK_NAMES:
        raise NotFound(f"unknown book: {book[:20]}")
    _, book, model, _ = _choose(None, book, None)
    return signal_record(model, book)


def signal_record(model: str, book: str) -> dict:
    """Model, Price and Both picks graded over the same days at `book`."""
    def build() -> dict:
        out = signals.records(load_ledger(), load_ev_log(), model, book)
        return out | {"model_name": model_short(model)}
    return cached(("signal_record", model, book), build, 600)


def x_plus_record(model: str, table: pd.DataFrame) -> dict[str, dict]:
    """Each stat's settled X+ picks on the rungs FanDuel offers, by the model whose X+ legs the
    board shows for that stat: the record the X+ stars sit beside."""
    def build() -> dict[str, dict]:
        out = {}
        sources = {"points": load_alt()}
        stats_ledger = load_alt_stats()
        for stat in ("rebounds", "assists", "threes"):
            if not stats_ledger.empty and "stat" in stats_ledger.columns:
                sources[stat] = stats_ledger[stats_ledger["stat"] == stat]
        for stat, ledger in sources.items():
            if ledger.empty:
                continue
            versions = set(table.loc[(table["stat_key"] == stat) & table["Side"].str.endswith("+"),
                                     "projection_model"]) if not table.empty else set()
            version = model if model in versions or stat == "points" else next(iter(versions), None)
            if version is None:
                continue
            picks = ledger[(ledger["model_version"] == version) & (ledger["status"] == "settled")
                           & (ledger["is_pick"].astype(str) == "True")
                           & ledger["threshold"].map(lambda t, s=stat: nba_alt.bettable(t, s))]
            if picks.empty:
                continue
            wins = int((picks["result"] == "win").sum())
            units = float(picks["pnl_units"].sum())
            out[stat] = {"model": model_short(version), "wins": wins, "losses": int(len(picks) - wins),
                         "units": round(units, 2), "roi_pct": round(100 * units / len(picks), 1)}
        return out
    return cached(("x_plus_record", model), build, 600)


def _model_options(versions: list[str], book: str) -> list[dict]:
    """The models to choose from, the recommended one first, each with its graded record."""
    standing, best = model_standing(book), recommended_model(versions, book)
    proven = standing.get(best, {}).get("lines", 0) >= RECOMMEND_MIN_LINES
    options = [{"id": v, "short": model_short(v), "name": model_name(v),
                "record": standing.get(v, {}).get("record"),
                "settled": standing.get(v, {}).get("settled", 0),
                "recommended": proven and v == best} for v in versions]
    return sorted(options, key=lambda option: not option["recommended"])


def gaps_for(date: str, book: str, table: pd.DataFrame) -> list[dict]:
    found = cached(("gaps", date),
                   lambda: price_gaps.find_gaps(board_ledger(), board_alt(), date))
    out = []
    for _, row in found[found["Book"] == book].iterrows():
        index = price_gaps.candidate_index(table, row)
        out.append({"leg_id": index, "player": row["Player"], "player_id": int(row["player_id"]),
                    "photo": nba_parlay.headshot_url(row["player_id"]),
                    "game_short": _short(row["Game"]), "bet": row["Bet"],
                    "odds": int(row["Odds"]), "edge_pct": _num(row["Edge %"], 1),
                    "price_pct": _num(row["Price says %"], 1),
                    "reference": row["Reference"], "reference_pct": _num(row["Reference %"], 1),
                    "estimated": row["How"] == "estimated"})
    return out


def _threshold(side: str, line: float) -> int | None:
    """The number a "yes" leg needs: over 24.5 and "25+" both mean 25. None for an under."""
    if side == "Over":
        return math.floor(line) + 1
    return int(side[:-1]) if side.endswith("+") else None


def steady_for(date: str, table: pd.DataFrame) -> list[dict]:
    """Legs a player has reached in nearly all of his last 20 games, next to what they cost.

    A convenience for building slips, not an edge: over a full season these hit about as often as
    their price said (docs/KALSHI_BACKTEST.md). One leg per player and stat, the highest number
    that still qualifies.
    """
    ranked = sorted(_steady_items(date, table), key=lambda i: (-i["hits"], i["price_pct"], i["player"]))
    return ranked[:STEADY_SHOWN]


def steady_stack_order(date: str, table: pd.DataFrame) -> list[int]:
    """The Steady legs for a stack, steadiest first and then the safest price, leaving out legs
    priced so high they add almost nothing to the payout."""
    usable = [i for i in _steady_items(date, table) if i["price_pct"] <= STEADY_STACK_MAX_PRICE * 100]
    return [i["leg_id"] for i in sorted(usable, key=lambda i: (-i["hits"], -i["price_pct"], i["player"]))]


def _steady_items(date: str, table: pd.DataFrame) -> list[dict]:
    if table.empty:
        return []
    recent = recent_games(date)          # each player's last 20 games, built once per day
    values: dict[tuple[int, str], np.ndarray] = {}
    found = []
    for index, row in table.iterrows():
        threshold = _threshold(row["Side"], float(row["line"]))
        last = recent.get(int(row["player_id"]))
        if threshold is None or last is None or len(last) < STEADY_GAMES:
            continue
        key = (int(row["player_id"]), row["stat_key"])
        if key not in values:
            values[key] = last[nba_stat_model.STATS[row["stat_key"]].column].to_numpy()
        hits = int((values[key] >= threshold).sum())
        if hits / STEADY_GAMES < STEADY_MIN_RATE:
            continue
        found.append({"leg_id": int(index), "player": row["Player"],
                      "player_id": int(row["player_id"]),
                      "photo": nba_parlay.headshot_url(row["player_id"]),
                      "game": row["Game"], "game_short": _short(row["Game"]),
                      "stat": row["stat_key"], "bet": row["Leg"].split(" · ", 1)[-1],
                      "threshold": threshold, "odds": int(row["Odds"]),
                      "hits": hits, "games": STEADY_GAMES,
                      "hit_pct": _num(100 * hits / STEADY_GAMES, 1),
                      "price_pct": _num(100 * odds_math.implied_prob(row["Odds"]), 1)})
    best: dict[tuple, dict] = {}
    for item in sorted(found, key=lambda i: (-i["threshold"], -i["odds"])):
        best.setdefault((item["player_id"], item["stat"]), item)
    return list(best.values())


def ideas(date: str | None, book: str | None, model: str | None, style: str,
          game: str | None = None) -> list[dict]:
    """Read-only suggestions. Generating or fetching alternatives never counts as showing them."""
    return [_public_idea(idea) for idea in _ideas(date, book, model, style, game)]


def _ideas(date: str | None, book: str | None, model: str | None, style: str,
           game: str | None) -> list[dict]:
    table, chosen = candidates(date, book, model)
    return _find_ideas(table, chosen, style, game)[0]


def _public_idea(idea: dict) -> dict:
    return {key: value for key, value in idea.items() if not key.startswith("_")}


def _find_ideas(table: pd.DataFrame, chosen: dict, style: str, game: str | None,
                *, trials: bool = False) -> tuple[list[dict], list[tuple[list[int], float, float]]]:
    if style not in nba_parlay.STYLES:
        raise NotFound(f"unknown style {style}")
    if game and not (table["Game"] == game).any():
        raise NotFound(f"no game {game[:80]!r} on this board")
    tips = _tips() if "event_id" in table else {}
    open_rows = table.loc[~_closed_rows(table, chosen["date"], tips)]
    pool = slip_pool(open_rows, game, style, tips)
    if pool.empty:
        return [], []

    def search(legs: pd.DataFrame) -> pd.DataFrame:
        if style == nba_parlay.STEADY_STACK:   # many legs across games; not built for one game
            order = [] if game else [i for i in steady_stack_order(chosen["date"], legs) if i in legs.index]
            return nba_parlay.steady_stack_slips(legs.loc[order], sizes=suggested_record.STEADY_STACK_TRACKED)
        if style == nba_parlay.LONG_SHOT:      # many legs across games; not built for one game
            return nba_parlay.long_shot_slip(legs.iloc[:0] if game else legs,
                                             bench=nba_parlay.bench_players(_averages()))
        return nba_parlay.suggest_parlays(
            legs, top=IDEAS_SHOWN, min_chance=nba_parlay.STYLES[style],
            min_profit=nba_parlay.MIN_PROFIT[style], real_leg_decimal=1.10 if style == suggestion_service.STYLE else nba_parlay.REAL_LEG_DECIMAL,
            max_legs=2 if style == suggestion_service.STYLE else 4,
            one_per_game=not game, bench=nba_parlay.bench_players(_averages()))

    def find(legs: pd.DataFrame, likely: bool = False) -> pd.DataFrame:
        key = tuple((int(i), float(r["Odds"]), float(r["prob"]), r.get("quality", {}).get("eligible"))
                    for i, r in legs.iterrows())
        return cached(("ideas", chosen["date"], chosen["book"], chosen["model"], style, game, likely, key),
                      lambda: likeliest(legs) if likely else search(legs), 300)

    def likeliest(legs: pd.DataFrame) -> pd.DataFrame:
        one_game = bool(game)
        return nba_parlay.likely_parlays(
            legs, min_chance=nba_parlay.STYLES[style], min_profit=nba_parlay.MIN_PROFIT[style],
            max_legs=2 if style == suggestion_service.STYLE else 4, top=IDEAS_SHOWN,
            per_game=4 if one_game else nba_parlay.LIKELY_PER_GAME, bench=nba_parlay.bench_players(_averages()))
    # slips built from the starred legs first (model and price agreeing; X+ model picks), and
    # from every leg only when the stars can't make one
    many_legs = style in (nba_parlay.LONG_SHOT, nba_parlay.STEADY_STACK)
    slips, from_stars = _value_slips(pool, many_legs, find)
    likely = slips.empty and not many_legs
    if likely:
        eligible = pool["quality"].map(lambda q: q["eligible"] and not q.get("injury")).astype(bool)
        slips = find(pool.loc[eligible], likely=True)
    result = []
    preview = preview_events(chosen["book"])
    preview_legs = (set(pool.index[pool["event_id"].astype(str).isin(preview)])
                    if preview and "event_id" in pool.columns else set())
    trial_slips = slips if trials and not likely else slips.iloc[:0]
    if trials and not likely and any(preview_legs.intersection(ids) for ids in slips.get("bets", [])):
        priced = pool.drop(index=list(preview_legs))
        trial_slips = _value_slips(priced, many_legs, find)[0] if not priced.empty else slips.iloc[:0]
    trial_rows = [([int(i) for i in row["bets"]], float(row["Chance %"]) / 100, float(row["Pays"]) + 1)
                  for _, row in trial_slips.iterrows()]
    for _, row in slips.iterrows():
        ids = [int(i) for i in row["bets"]]
        probability, payout = float(row["Chance %"]) / 100, float(row["Pays"]) + 1
        from_preview = bool(preview_legs.intersection(ids))
        offer_key = None
        if not from_preview and not likely:
            quotes = [[i, float(table.at[i, "Odds"]), float(table.at[i, "prob"])] for i in ids]
            identity = [chosen["date"], chosen["book"], chosen["model"], style, game, quotes, probability, payout]
            offer_key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
        result.append({"legs": ids, "chance_pct": _num(probability * 100, 1), "pays": _num(payout, 2),
                       "ev_pct": _num(row["EV %"], 1), "tracked_id": None, "offer_key": offer_key,
                       "break_even_pct": _num(100 / payout, 1), "from_stars": from_stars,
                       "basis": "likeliest" if likely else "value",
                       "no_modeled_edge": likely or float(row["EV %"]) <= 0,
                       "_probability": probability, "_payout": payout,
                       "price_basis": "Simulated payout from recorded leg prices"})
    return result, trial_rows


def opening_ideas(date: str | None, book: str | None, model: str | None, style: str,
                  game: str | None) -> dict:
    """Return suggestions and evidence for just their legs, independent of board serialization."""
    table, chosen = candidates(date, book, model)
    ideas, _ = _find_ideas(table, chosen, style, game)
    ids = list(dict.fromkeys(leg for idea in ideas for leg in idea["legs"]))
    legs = _board_legs(table.loc[ids], chosen["date"]) if ids else []
    history = recent_games(chosen["date"]) if legs else {}
    for leg in legs:
        logs = history.get(leg["player_id"])
        column = nba_stat_model.STATS[leg["stat"]].column
        if logs is not None and column in logs:
            values = pd.to_numeric(logs[column], errors="coerce").dropna()
            leg["trend"] = [float(value) for value in values[np.isfinite(values)].tail(10)]
    matchups = []
    for matchup in dict.fromkeys(leg["game"] for leg in legs):
        away, home = _matchup_codes(matchup)
        matchups.append({"game": matchup, "away": away, "home": home, "started": False})
    _attach_lineups(chosen["date"], matchups, legs)
    return {"market": {key: chosen[key] for key in ("date", "book", "model")},
            "ideas": [_public_idea(idea) for idea in ideas], "legs": legs}


def capture_ideas(date: str, book: str, model: str, style: str) -> None:
    table, chosen = candidates(date, book, model)
    _, trials = _find_ideas(table, chosen, style, None, trials=True)
    for ids, probability, payout in trials:
        tracked = suggestion_service.archive_idea(chosen, style, None, table, ids, probability, payout, now(),
                                                 trial_only=True)
        if tracked and style != nba_parlay.STEADY_STACK:
            break


def record_offer(date: str, book: str, model: str, style: str, game: str | None, offer_key: str) -> str | None:
    table, chosen = candidates(date, book, model)
    ideas, _ = _find_ideas(table, chosen, style, game)
    offer = next((idea for idea in ideas if idea["offer_key"] == offer_key), None)
    if offer is None:
        raise NotFound("This suggestion is no longer available.")
    if not game and preview_events(chosen["book"]):
        capture_ideas(chosen["date"], chosen["book"], chosen["model"], style)
    if _closed_rows(table.loc[offer["legs"]], chosen["date"], _tips()).any():
        raise NotFound("This suggestion is no longer available.")
    return suggestion_service.archive_idea(chosen, style, game, table, offer["legs"],
                                           offer["_probability"], offer["_payout"], now())


def _value_slips(pool: pd.DataFrame, many_legs: bool,
                 search: Callable[[pd.DataFrame], pd.DataFrame]) -> tuple[pd.DataFrame, bool]:
    if not many_legs:
        starred = pool[starred_mask(pool)]
        if len(starred) >= 2:
            slips = search(starred)
            if not slips.empty:
                return slips, True
    return search(pool), False


def slip_pool(table: pd.DataFrame, game: str | None, style: str, tips: dict[str, str]) -> pd.DataFrame:
    """The legs a style may build from: the chosen game's (or every game's), none from a game
    that has tipped off, only eligible legs for the trial styles, and nobody on the injury
    report for the many-leg stacks. Part of the trials' locked rules (suggested_record)."""
    pool = table if not game else table[table["Game"] == game]
    # a game that has tipped off has no pregame prices left to bet: never suggest its legs
    if "event_id" in pool.columns:
        started = {e for e in pool["event_id"].astype(str).unique() if _started(tips.get(e))}
        pool = pool[~pool["event_id"].astype(str).isin(started)]
    if pool.empty:
        return pool
    if style in (suggestion_service.STYLE, nba_parlay.LONG_SHOT, nba_parlay.STEADY_STACK):
        pool = pool.loc[pool["quality"].map(lambda q: q["eligible"]).astype(bool)]
    if style in (nba_parlay.LONG_SHOT, nba_parlay.STEADY_STACK):
        # one player who sits sinks the whole stack: anyone on the injury report is left out
        pool = pool.loc[pool["quality"].map(lambda q: not q.get("injury")).astype(bool)]
    return pool


def starred_mask(table: pd.DataFrame) -> pd.Series:
    """The legs the board stars: Over / Under where the model and the price agree, X+ rungs the
    model picks (they have no price check yet)."""
    if table.empty or "Side" not in table.columns:
        return pd.Series(False, index=table.index)
    rung = table["Side"].astype(str).str.endswith("+")
    signal = table["signal"] if "signal" in table.columns else pd.Series(None, index=table.index)
    pick = (table["model_pick"].fillna(False).astype(bool) if "model_pick" in table.columns
            else pd.Series(False, index=table.index))
    worth = (table["Leg EV %"].map(_worth_it) if "Leg EV %" in table.columns
             else pd.Series(True, index=table.index))
    return ((~rung & (signal == "both")) | (rung & pick)) & worth


def _worth_it(ev_pct) -> bool:
    """2%+ value by the board's learned blend: the bar a star has to clear."""
    return pd.notna(ev_pct) and float(ev_pct) >= nba_paper.MIN_EV_TO_RECORD * 100


def price_slip(date: str | None, book: str | None, model: str | None, leg_ids: list[int],
               stake: float) -> dict:
    """The slip's chance, payout and what it is worth, the same maths as the Parlay screen."""
    table, market = candidates(date, book, model)
    missing = [i for i in leg_ids if i not in table.index]
    if missing:
        raise NotFound("These selections are no longer on the board. Refresh the board and select them again.")
    if not leg_ids:
        return {"legs": 0}
    chosen = table.loc[leg_ids]
    if _closed_rows(chosen, market["date"], _tips()).any():
        raise ValueError("A game on this slip has started. Its pregame estimate is historical.")
    summary = correlated.summarise(nba_parlay.to_legs(chosen, _teams()))
    outcomes = nba_parlay.stake_outcomes(stake, summary["decimal_odds"], summary["ev_per_unit"])
    p = summary["joint_probability"]
    return {
        "legs": len(leg_ids), "chance_pct": _num(p * 100, 1), "one_in": nba_parlay.one_in(p),
        "independent_pct": _num(summary["independent_probability"] * 100, 1),
        "decimal": _num(summary["decimal_odds"], 3), "fair_american": summary["fair_american"],
        "ev_pct": _num(summary["ev_per_unit"] * 100, 1),
        "verdict": nba_parlay.verdict(summary["ev_per_unit"]).replace("\\$", "$"),
        "stake": _num(stake, 2), "to_win": _num(outcomes["profit_if_wins"], 2),
        "total_return": _num(outcomes["total_return"], 2),
        "expected": _num(outcomes["expected_profit"], 2),
    }


REFRESH_EVERY = dt.timedelta(minutes=5)   # at most 288 PropLine requests a day, of 1,000
_last_refresh: dict[str, dt.datetime] = {}
_refreshing: set[str] = set()
_price_refresh_lock = Lock()


class TooSoon(Exception):
    """A refresh was asked for within REFRESH_EVERY of the last one."""


def refresh_prices(date: str | None = None, book: str | None = None) -> dict:
    """Refresh every pregame game's prices, then drop the cached boards so the next one reads
    them: Kalshi's from Kalshi (free), any other book's from PropLine (one request)."""
    now = dt.datetime.now(dt.timezone.utc)
    source = "kalshi" if book == "kalshi" else "propline"
    with _price_refresh_lock:
        if source in _refreshing:
            raise TooSoon("A price refresh is already running. Try again shortly.")
        last = _last_refresh.get(source)
        if last is not None and now - last < REFRESH_EVERY:
            wait = math.ceil((REFRESH_EVERY - (now - last)).total_seconds() / 60)
            raise TooSoon(f"Prices were refreshed under {REFRESH_EVERY.seconds // 60} minutes ago; "
                          f"try again in {wait} minute{'s' if wait != 1 else ''}.")
        _refreshing.add(source)
    try:
        day = date or today().isoformat()
        games = nba_slate(day)
        events = [event for event in price_refresh.pregame_events(board_ledger(), day, now)
                  if not _nba_started(games.get(_matchup_codes(
                      f"{event.get('away', '')} @ {event.get('home', '')}")))]
        if not events:
            raise NotFound(f"no games still to start on {day}")
        result = (price_refresh.refresh_kalshi(events, now) if source == "kalshi"
                  else price_refresh.refresh(events, now))
        with _price_refresh_lock:
            _last_refresh[source] = dt.datetime.now(dt.timezone.utc)
        clear_cache()
        return result
    finally:
        with _price_refresh_lock:
            _refreshing.remove(source)


def health() -> dict:
    beats, now = job_health.load(), dt.datetime.now(dt.timezone.utc)
    snapshot = job_health.snapshot_health(beats, now)
    settle = job_health.settle_health(beats, now)
    return {"snapshot": {"level": snapshot.level, "text": snapshot.text},
            "settle": {"level": settle.level, "text": settle.text}}
