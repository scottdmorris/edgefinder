"""Display-only in-play prices. Keep these out of the pregame boards and records."""

import datetime as dt
import json
import math
from pathlib import Path
from threading import Lock

from ..data import kalshi, nba_moneylines, nba_players, propline, safe_write
from ..data.nba_live import LIVE, SCHEDULED, LiveGame
from ..data.nba_snapshot_plan import EASTERN
from . import service

POLL_SECONDS = 60
HISTORY_PATH = propline.DATA / "nba_live_moneylines.json"
HISTORY_AGE = dt.timedelta(hours=36)
_history: dict[str, dict[str, list[dict]]] = {}
_lock = Lock()


def _time(value) -> dt.datetime | None:
    try:
        moment = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else None


def _team(value: str) -> str:
    return nba_players.team_abbreviation(value) or value


def _price(value) -> int | None:
    return int(value) if nba_moneylines.valid_odds(value) else None


def _match(away: str, home: str, time, game: LiveGame, day: dt.date) -> bool:
    tip = _time(time)
    if tip is None or (_team(away), _team(home)) != (game.away, game.home):
        return False
    target = _time(game.tip)
    if target is None:
        return tip.astimezone(EASTERN).date() == day
    return abs(tip - target) <= dt.timedelta(hours=propline.SAME_GAME_HOURS)


def _pair(away, home, at: dt.datetime, live: bool) -> dict | None:
    away, home = _price(away), _price(home)
    if away is None or home is None:
        return None
    away_pct, home_pct = nba_moneylines.win_pcts(away, home)
    return {"at": at.isoformat(), "live": live, "away_odds": away, "home_odds": home,
            "away_pct": away_pct, "home_pct": home_pct}


def _pregame(game: LiveGame, day: dt.date) -> dict[str, list[dict]]:
    result: dict[str, list[dict]] = {}
    rows = service.load_moneylines()
    if rows.empty:
        return result
    rows = rows.sort_values("fetched_at")
    for row in rows.itertuples(index=False):
        if not _match(row.away, row.home, row.commence_time, game, day):
            continue
        at = _time(row.fetched_at)
        point = _pair(row.away_odds, row.home_odds, at, False) if at else None
        if point and row.book in propline.MONEYLINE_BOOKS:
            result.setdefault(row.book, []).append(point)
    return result


def _book(listing: dict, at: dt.datetime) -> dict:
    markets = [market for market in listing.get("markets") or []
               if not market.get("period") and not market.get("suspended_at")]
    cleaned = {**listing, "markets": markets}
    prices = nba_moneylines.parse({"bookmakers": [cleaned]})
    moneyline = _pair(prices[0]["away_odds"], prices[0]["home_odds"], at, True) if prices else None
    props = []
    for row in propline.parse_lines({"bookmakers": [cleaned]}):
        over, under = _price(row["over_odds"]), _price(row["under_odds"])
        line = row["line"]
        if not isinstance(line, (int, float)) or not math.isfinite(line) or (over is None and under is None):
            continue
        props.append({"player": row["player"], "player_id": row["player_id"],
                      "stat": row["stat"], "line": line,
                      "over_odds": over, "under_odds": under})
    return {"moneyline": moneyline, "props": props}


def _day(game: LiveGame) -> dt.date:
    tip = _time(game.tip)
    return tip.astimezone(EASTERN).date() if tip else service.today()


def _active_books(feed: dict, game: LiveGame) -> dict:
    day = _day(game)
    listing = next((g for g in feed["games"] if g.get("live")
                    and _match(g.get("away_team") or "", g.get("home_team") or "",
                               g.get("commence_time"), game, day)), None)
    if listing is None:
        return {}
    return {book["key"]: _book(book, feed["at"]) for book in listing.get("bookmakers") or []
            if book.get("key") in propline.MONEYLINE_BOOKS and not book.get("pregame_only")}


def _kalshi_winners() -> tuple[dt.datetime, dict]:
    def read() -> tuple[dt.datetime, dict]:
        try:
            payload = kalshi.fetch_game_winners()
        except kalshi.KalshiDataError:
            payload = {}
        return dt.datetime.now(dt.timezone.utc), payload

    return service.cached(("live", "kalshi-winners"), read, POLL_SECONDS)


def _add_kalshi(active: dict, missing: list[LiveGame], checked: dict) -> None:
    if missing:
        at, payload = _kalshi_winners()
        for candidate in missing:
            asks = kalshi.game_winner_asks(payload, _day(candidate), candidate.away, candidate.home)
            if asks is None:
                continue
            away, home = (kalshi.dollars_to_american(ask) for ask in asks)
            quotes = active.setdefault(candidate.game_id, {}).setdefault(kalshi.BOOK, {"props": []})
            quotes["moneyline"] = _pair(away, home, at, candidate.status == LIVE)
            if quotes["moneyline"] and candidate.status == LIVE:
                checked[candidate.game_id] = max(checked.get(candidate.game_id) or at, at)


def _remember(active: dict) -> None:
    now = dt.datetime.now(dt.timezone.utc)
    cutoff = (now - HISTORY_AGE).isoformat()
    with _lock:
        alive = {game_id for game_id, books in _history.items()
                 if any(points[-1]["at"] >= cutoff for points in books.values())}
        for game_id in _history.keys() - alive:
            del _history[game_id]
        for game_id, quotes_by_book in active.items():
            for book, quotes in quotes_by_book.items():
                point = quotes["moneyline"]
                if point:
                    trail = _history.setdefault(game_id, {}).setdefault(book, [])
                    if not trail or trail[-1]["at"] < point["at"]:
                        trail.append(point)
                        del trail[:-360]


def restore_history(path: Path) -> None:
    """Recover recent quotes without making them eligible as current prices."""
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return
    except (OSError, ValueError):
        service.log.warning("Live moneyline history could not be read")
        return
    if not isinstance(saved, dict):
        return
    cutoff = dt.datetime.now(dt.timezone.utc) - HISTORY_AGE
    recovered: dict[str, dict[str, list[dict]]] = {}
    for game, books in saved.items():
        if not isinstance(books, dict):
            continue
        for book in propline.MONEYLINE_BOOKS:
            rows = books.get(book)
            if not isinstance(rows, list):
                continue
            points = {}
            for row in rows[-360:]:
                at = _time(row.get("at")) if isinstance(row, dict) else None
                if at and at >= cutoff and isinstance(row.get("live"), bool):
                    point = _pair(row.get("away_odds"), row.get("home_odds"), at, row["live"])
                    if point:
                        points[point["at"]] = point
            if points:
                recovered.setdefault(game, {})[book] = [points[at] for at in sorted(points)]
    with _lock:
        for game, books in recovered.items():
            _history.setdefault(game, {}).update(books)


def save_history(path: Path, previous: str | None) -> str:
    with _lock:
        body = json.dumps(_history, separators=(",", ":"))
    if body != previous:
        safe_write.write_text(path, body)
    return body


def capture_in_play(slate: list[LiveGame]) -> tuple[dict, dict]:
    """Sample all games in play, even with no viewers. Share upstream calls with Live."""
    games = [game for game in slate if game.status == LIVE]
    if not games:
        return {}, {}
    feed = service.market_slate()
    checked = {game.game_id: feed["at"] for game in games}
    active = {game.game_id: _active_books(feed, game) for game in games} if feed["at"] else {}
    _add_kalshi(active, [game for game in games if game.tip and
                        not active.get(game.game_id, {}).get(kalshi.BOOK, {}).get("moneyline")], checked)
    _remember(active)
    return active, checked


def markets(game: LiveGame, slate: list[LiveGame]) -> dict:
    day = _day(game)
    pregame = service.cached(("live", "pregame", game.game_id, day),
                             lambda: _pregame(game, day), POLL_SECONDS)
    active, checked = capture_in_play(slate) if game.status == LIVE else ({}, {})
    if game.status == SCHEDULED and game.tip and not pregame.get(kalshi.BOOK):
        _add_kalshi(active, [game], checked)
        _remember(active)
    checked_at = checked.get(game.game_id)
    with _lock:
        history = {book: points[:] for book, points in _history.get(game.game_id, {}).items()}

    books = []
    for book in propline.MONEYLINE_BOOKS:
        latest = active.get(game.game_id, {}).get(book, {})
        points = sorted(pregame.get(book, []) + history.get(book, []), key=lambda p: p["at"])
        if points or latest.get("props"):
            books.append({"book": book, "points": points,
                          "moneyline_open": game.status == LIVE and bool(latest.get("moneyline")),
                          "props": latest.get("props", [])})
    return {"books": books, "checked_at": checked_at.isoformat() if checked_at else None}
