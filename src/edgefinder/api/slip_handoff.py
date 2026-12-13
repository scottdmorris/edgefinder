"""Resolve paper slip selections to unambiguous, open sportsbook markets."""

import math
import re
from collections import defaultdict
from urllib.parse import urlencode

from ..data import kalshi, nba_players, propline
from ..data.nba_snapshot_plan import tip_date
from . import service

SERIES = {stat: series for series, stat in kalshi.SERIES_STATS.items()}


def _markets(series: str) -> list[dict] | None:
    def load() -> list[dict] | None:
        try:
            return kalshi.parse_markets(kalshi.fetch_series(series))
        except kalshi.KalshiDataError:
            return None

    return service.cached(("kalshi-handoff", series), load, 60)


def _key(day, away, home, stat, player, threshold):
    return day, away, home, stat, nba_players.normalize_name(player), threshold


def resolve(date: str | None, book: str | None, model: str | None, ids: list[int], destination: str) -> dict:
    if not ids:
        return {"markets": {}, "partial": False}
    table, chosen = service.candidates(date, book, model)
    day = chosen["date"]
    if day != service.today().isoformat() or table.empty:
        return {"markets": {}, "partial": False}
    tips = service._tips()
    rows = [table.loc[leg_id] for leg_id in dict.fromkeys(ids) if leg_id in table.index]
    open_rows = [row for row in rows if not service._started(tips.get(str(row["event_id"])))]
    if destination == propline.FANDUEL:
        return _fanduel(day, open_rows, len(ids))

    wanted = {}
    for row in open_rows:
        line = float(row["line"])
        stat = row["stat_key"]
        if stat not in SERIES or not math.isfinite(line) or line < 0.5 or line % 1 != 0.5:
            continue   # An integer sportsbook line can push. There is no equivalent Yes/No contract.
        side = row["Side"]
        threshold = int(line + 0.5)
        if side not in ("Over", "Under", f"{threshold}+"):
            continue
        key = _key(day, row["away_abbr"], row["home_abbr"], stat, row["Player"], threshold)
        wanted[int(row.name)] = key, "No" if side == "Under" else "Yes"

    listings = defaultdict(set)
    partial = False
    for stat in {key[3] for key, _ in wanted.values()}:
        markets = _markets(SERIES[stat])
        if markets is None:
            partial = True
            continue
        for market in markets:
            if market["game_date"] == day:
                key = _key(day, market["away"], market["home"], stat, market["player"], market["threshold"])
                listings[key].add(market["ticker"])

    links = {}
    for leg_id, (key, outcome) in wanted.items():
        if len(listings[key]) != 1:
            continue
        ticker = next(iter(listings[key]))
        series, game, *_ = ticker.lower().split("-")
        query = urlencode({"marketTicker": ticker})
        links[leg_id] = {"ticker": ticker, "event_ticker": ticker.rsplit("-", 2)[0], "outcome": outcome,
                         "url": f"https://kalshi.com/markets/{series}/{series}-{game}?{query}"}
    return {"markets": links, "partial": partial}


def _fanduel_slate() -> list[dict] | None:
    def load() -> list[dict] | None:
        try:
            return propline.fetch_slate(fanduel_ids=True)[0]
        except propline.PropLineError:
            return None

    return service.cached(("fanduel-handoff",), load, 300)


def _fanduel_url(ids: list[tuple[str, str]]) -> str:
    params = {f"{name}[{index}]": value for index, pair in enumerate(ids)
              for name, value in zip(("marketId", "selectionId"), pair)}
    return f"https://sportsbook.fanduel.com/addToBetslip?{urlencode(params)}"


def _fanduel(day: str, rows: list, count: int) -> dict:
    slate = _fanduel_slate() if rows else []
    if slate is None:
        return {"markets": {}, "partial": True}
    away_home = {(row["away_abbr"], row["home_abbr"]) for row in rows}
    listings = defaultdict(set)
    for game in slate:
        teams = (nba_players.team_abbreviation(game.get("away_team") or ""),
                 nba_players.team_abbreviation(game.get("home_team") or ""))
        if teams not in away_home or game.get("live") or not game.get("commence_time"):
            continue
        try:
            if tip_date(game) != day:
                continue
        except (TypeError, ValueError):
            continue
        for book in game.get("bookmakers") or []:
            if book.get("key") != propline.FANDUEL or book.get("pregame_only"):
                continue
            for market in book.get("markets") or []:
                stat = propline.MARKETS.get(market.get("key"))
                if not stat or market.get("period") or market.get("suspended_at"):
                    continue
                for outcome in market.get("outcomes") or []:
                    player, side, line = outcome.get("description"), outcome.get("name"), outcome.get("point")
                    market_id = str(outcome.get("book_market_id", ""))
                    selection = str(outcome.get("book_outcome_id", "")).rsplit(":", 1)[-1]
                    if (not isinstance(player, str) or not re.fullmatch(r"42\.\d+", market_id)
                            or not re.fullmatch(r"\d+", selection)):
                        continue
                    if market.get("line_type") == "milestone":
                        match = propline.RUNG.match(str(side))
                        if not match:
                            continue
                        side, line = f"{match[1]}+", int(match[1]) - 0.5
                    elif side not in ("Over", "Under") or not isinstance(line, (int, float)):
                        continue
                    key = _key(day, *teams, stat, player, float(line)), side
                    listings[key].add((market_id, selection))

    links = {}
    matched = []
    for row in rows:
        key = _key(day, row["away_abbr"], row["home_abbr"], row["stat_key"], row["Player"], float(row["line"]))
        ids = listings[key, row["Side"]]
        if len(ids) == 1:
            pair = next(iter(ids))
            matched.append(pair)
            links[int(row.name)] = {"url": _fanduel_url([pair])}
    slip_url = _fanduel_url(matched) if count and len(set(matched)) == count else None
    return {"markets": links, "partial": False, "slip_url": slip_url}
