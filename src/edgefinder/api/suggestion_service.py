"""Evidence attached to quotes, exact offered-slip recording, and a frozen nightly trial."""
import datetime as dt
import logging
import sqlite3
from collections.abc import Callable, Hashable
from functools import cache

import numpy as np
import pandas as pd

from ..betting.odds_math import american_to_decimal, devig_two_way, implied_prob
from ..data import kalshi, nba_injuries, nba_players, nba_props, price_refresh, propline
from ..tracking import nba_kalshi_ledger, nba_paper, quote_evidence, suggested_record

log = logging.getLogger(__name__)
STYLE = "Higher hit rate"


def price_sources(book: str, fanduel: pd.DataFrame,
                  others: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, str]:
    """For a sportsbook source: its own refreshed prices, the other sportsbook's to compare
    with, and that book's name. Kalshi gets neither."""
    draftkings = others[others["book"] == "draftkings"] if "book" in others.columns else others
    if book == "fanduel":
        return fanduel, draftkings, "DraftKings"
    if book == "draftkings":
        return draftkings, fanduel, "FanDuel"
    return pd.DataFrame(), pd.DataFrame(), ""


def _group_lookup(frame: pd.DataFrame, *keys: str) -> Callable[[Hashable], pd.DataFrame]:
    """Look up a small slice without scanning the full table for each leg."""
    positions = frame.groupby(list(keys), sort=False).indices if not frame.empty else {}
    empty = frame.iloc[:0]

    @cache
    def lookup(key: Hashable) -> pd.DataFrame:
        rows = positions.get(key)
        return empty if rows is None else frame.take(rows)

    return lookup


def _snapshots_by_player(frame: pd.DataFrame, *extra: str) -> Callable[[Hashable], pd.DataFrame]:
    if not frame.empty:
        frame = frame.assign(event_id=frame.event_id.astype(str))
    return _group_lookup(frame, "event_id", "player", *extra)


def _newest_lookup(frame: pd.DataFrame, keys: list[str], now: pd.Timestamp) -> Callable[..., pd.Series | None]:
    """`newest(key, tip)`: the latest saved price for `key` taken by `now` and before `tip`.
    Each key's prices are sorted by time once, so every leg's lookup is a binary search
    rather than a scan of that player's whole price history."""
    if frame.empty:
        return lambda key, tip: None
    frame = frame.assign(event_id=frame.event_id.astype(str),
                         _fetched=pd.to_datetime(frame.fetched_at, utc=True, errors="coerce", format="ISO8601"))
    if "line" in keys:
        frame = frame.assign(line=frame.line.astype(float))
    frame = frame[frame["_fetched"] <= now].sort_values("_fetched", kind="stable")
    positions = frame.groupby(keys, sort=False).indices
    times = frame["_fetched"].dt.tz_convert(None).to_numpy()

    def newest(key: tuple, tip: str) -> pd.Series | None:
        rows = positions.get(key)
        if rows is None:
            return None
        cutoff = pd.Timestamp(tip)
        cutoff = cutoff.tz_convert(None) if cutoff.tzinfo else cutoff
        before = int(np.searchsorted(times[rows], cutoff.to_datetime64(), side="left"))
        return None if before == 0 else frame.iloc[rows[before - 1]]
    return newest


def _with_propline(own: pd.DataFrame, book: str) -> pd.DataFrame:
    """A sportsbook's refreshed main lines for every stat: The Odds API's (points only) and
    PropLine's (all four stats, from the scheduled snapshot or an on-demand refresh)."""
    if book not in nba_paper.SPORTSBOOKS:
        return own
    lines = propline.load_snapshots(books=(book,))
    fields = ["event_id", "player", "stat", "line", "over_odds", "under_odds", "fetched_at"]
    frames = [f[fields] for f in (own.assign(stat="points") if not own.empty else own, lines)
              if not f.empty]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=fields)


def _own_prices(own: pd.DataFrame, book: str) -> pd.DataFrame:
    """The prices a board can refresh its legs from. Kalshi's are its saved quotes (the late
    snapshot and Update prices), one per number, so they are matched on the number too."""
    if book == kalshi.BOOK:
        return nba_kalshi_ledger.load_snapshots()
    return _with_propline(own, book)


def _recorded_quotes(frame: pd.DataFrame, chosen: dict, *, alternate: bool = False) -> dict:
    """Each recorded bet's tip-off and the time its price was recorded, keyed by event, player,
    stat and number. The chosen model's own record comes first; rebounds, assists and threes are
    priced only by the rolling average, so their record stands in for any model."""
    if frame.empty:
        return {}
    rows = frame
    if not alternate:
        rows = rows[rows.book == chosen["book"]]
    rows = rows.assign(
        stat=rows["stat"].fillna("points") if "stat" in rows.columns else "points",
        _other_model=rows["model_version"] != chosen["model"],
    ).sort_values("_other_model", kind="stable")
    number = "threshold" if alternate else "line"
    fields = ["event_id", "player_id", "stat", number, "commence_time", "recorded_at"]
    quotes = {}
    for event, player, stat, value, tip, stamp in rows[fields].itertuples(index=False, name=None):
        # The original lookup used the first ledger row for duplicate keys.
        quotes.setdefault((str(event), player, stat, float(value)), (tip, stamp))
    return quotes


def injury_note(quality: dict, player: str,
                injuries: dict[str, nba_injuries.Injury] | None) -> None:
    """Tonight's injury report on a leg. Out or doubtful blocks it; any other listing
    (day-to-day, questionable) is a warning and keeps the leg out of many-leg stacks.
    `injuries` is None when the report could not be read."""
    if injuries is None:
        quality["injury"], quality["injuries"] = None, "Injury report unavailable right now"
        return
    listed = injuries.get(nba_players.normalize_name(player))
    if listed is None:
        quality["injury"], quality["injuries"] = None, "Not on tonight's injury report"
        return
    label = nba_injuries.label(listed)
    quality["injury"] = label
    quality["injuries"] = f"Injury report: {label}" + (f" ({listed.detail})" if listed.detail else "")
    quality["warnings"].append(f"Listed {label} on the injury report")
    if listed.is_out:
        quality["eligible"] = False


def enrich(table: pd.DataFrame, chosen: dict, ledger: pd.DataFrame, alt: pd.DataFrame,
           games: pd.DataFrame, now: dt.datetime,
           injuries: dict[str, nba_injuries.Injury] | None = None) -> pd.DataFrame:
    out = table.copy()
    sportsbook = chosen["book"] in nba_paper.SPORTSBOOKS
    own, other, other_name = price_sources(
        chosen["book"], nba_props.load_snapshots() if sportsbook else pd.DataFrame(),
        nba_props.load_book_snapshots() if sportsbook else pd.DataFrame())
    now_stamp = pd.Timestamp(now)
    per_number = chosen["book"] == kalshi.BOOK   # Kalshi lists many numbers for one player
    newest_own = _newest_lookup(_own_prices(own, chosen["book"]),
                                ["event_id", "player", "stat", *(["line"] if per_number else [])], now_stamp)
    newest_rung = _newest_lookup(
        price_refresh.load_milestones() if chosen["book"] == propline.FANDUEL else pd.DataFrame(),
        ["event_id", "player", "stat", "line"], now_stamp)
    other_by_player = _snapshots_by_player(other)
    history = _group_lookup(games, "player_id")

    @cache
    def prior(player_id: int) -> quote_evidence.History:
        return quote_evidence.History(history(player_id), player_id, chosen["date"])
    main_quotes = _recorded_quotes(ledger, chosen)
    alt_quotes = _recorded_quotes(alt, chosen, alternate=True)

    def latest_own(key: tuple[str, str, str], tip: str, line: float) -> pd.Series | None:
        return newest_own((*key, line) if per_number else key, tip)

    def latest_rung(key: tuple[str, str, str], line: float, tip: str) -> pd.Series | None:
        return newest_rung((*key, line), tip)

    qualities, comparisons, tips = [], [], []
    updates: dict[Hashable, dict[str, float]] = {}   # written into `out` in one pass at the end
    for index, row in out.iterrows():
        changes: dict[str, float] = {}
        alternate = str(row["Side"]).endswith("+")
        event, player_id = str(row["event_id"]), int(row["player_id"])
        player_key = event, row["Player"]
        if alternate:
            quote = alt_quotes.get((event, player_id, row["stat_key"], float(row["line"]) + .5))
        else:
            quote = main_quotes.get((event, player_id, row["stat_key"], float(row["line"])))
        tip, stamp = quote if quote is not None else (None, None)
        weight = nba_paper.model_weight(chosen["book"], row["stat_key"])
        # Main sportsbook prices may have been refreshed since the model's early snapshot.
        changed_number = False
        incomplete_price = False
        if tip and alternate:
            rung = latest_rung((event, row["Player"], row["stat_key"]), float(row["line"]), tip)
            if rung is not None and pd.notna(rung.over_odds):
                market = implied_prob(float(rung.over_odds))
                probability = (weight * float(row["Model %"]) / 100 + (1 - weight) * market)
                changes.update({"Odds": float(rung.over_odds), "Market %": market * 100,
                                "prob": probability, "Blended %": probability * 100,
                                "Leg EV %": (probability * american_to_decimal(rung.over_odds) - 1) * 100})
                stamp = rung.fetched_at
        if tip and not alternate:
            latest = latest_own((event, row["Player"], row["stat_key"]), tip, float(row["line"]))
            if latest is not None:
                changed_number = float(latest.line) != float(row["line"])
                field = "under_odds" if row["Side"] == "Under" else "over_odds"
                if not changed_number and pd.notna(latest[field]):
                    if pd.notna(latest.over_odds) and pd.notna(latest.under_odds):
                        fair_over = devig_two_way(implied_prob(latest.over_odds), implied_prob(latest.under_odds))[0]
                        market = 1 - fair_over if row["Side"] == "Under" else fair_over
                        probability = (weight * float(row["Model %"]) / 100 + (1 - weight) * market)
                        changes.update({"Market %": market * 100, "prob": probability,
                                        "Blended %": probability * 100})
                    else:
                        probability = float(row["prob"])
                        incomplete_price = True
                    changes.update({"Odds": float(latest[field]),
                                    "Leg EV %": (probability * american_to_decimal(latest[field]) - 1) * 100})
                    stamp = latest.fetched_at
        quality = quote_evidence.assess(row.to_dict() | {"date": chosen["date"]}, history(player_id), stamp, now,
                                        prior(player_id))
        injury_note(quality, row["Player"], injuries)
        if incomplete_price:
            quality["warnings"].append("Two-sided market price unavailable")
            quality["eligible"] = False
        if changed_number:
            quality["warnings"].append("This number changed in the latest sportsbook snapshot")
            quality["eligible"] = False
        if not tip or pd.Timestamp(tip) <= pd.Timestamp(now):
            quality["warnings"].append("Game has started or its start time is unavailable")
            quality["eligible"] = False
        qualities.append(quality)
        if changes:
            updates[index] = changes
            row = row.copy()
            for column, value in changes.items():
                row[column] = value
        comparisons.append(quote_evidence.comparisons(row, other_by_player(player_key), now, tip, other_name)
                           if tip and not alternate else [])
        tips.append(tip)
    for column in {c for changes in updates.values() for c in changes}:
        values = out[column].astype(float) if column == "Odds" else out[column].copy()
        for index, changes in updates.items():
            if column in changes:
                values.at[index] = changes[column]
        if pd.api.types.is_integer_dtype(out[column]) and (values % 1 == 0).all():
            values = values.astype(out[column].dtype)     # whole-number odds stay integers
        out[column] = values
    out["quality"], out["comparisons"], out["tip"] = qualities, comparisons, tips
    return out


def archive_idea(chosen: dict, style: str, game: str | None, table: pd.DataFrame,
                 ids: list[int], probability: float, payout: float, now: dt.datetime,
                 *, trial_only: bool = False) -> str | None:
    selected = table.loc[ids]
    if "tip" not in selected or selected.tip.isna().any():
        return None
    legs = [{"quote_id": int(i), "player": r["Player"], "player_id": int(r["player_id"]),
             "game": r["Game"], "event_id": str(r["event_id"]), "tip": r["tip"],
             "stat": r["stat_key"], "side": r["Side"], "line": float(r["line"]),
             "odds": int(r["Odds"]),
             "evidence": {k: v for k, v in r.get("quality", {}).items() if k != "price_age_minutes"}} for i, r in selected.iterrows()]
    payload = {"day": chosen["date"], "book": chosen["book"], "model": chosen["model"],
               "style": style, "game": game, "legs": legs, "probability": probability,
               "payout": payout, "market_probability": 1 / payout,
               "payout_basis": "product of quoted single-leg prices; sportsbook SGP payout may differ"}
    trial: bool | str = (style == STYLE and not game and chosen["book"] == "fanduel"
                         and chosen["model"] == "context-v2" and len(legs) == 2)
    long_shot = suggested_record.LONG_SHOT_EXPERIMENT
    if (style == long_shot["style"] and not game and chosen["book"] == long_shot["book"]
            and chosen["model"] == long_shot["model"]):
        trial = long_shot["id"]
    steady = suggested_record.STEADY_STACK_TRIALS.get((chosen["book"], len(legs)))
    if (steady and style == steady["style"] and not game and chosen["model"] == steady["model"]):
        trial = steady["id"]
    try:
        return suggested_record.archive(payload, now, experiment=trial, trial_only=trial_only)
    except (OSError, ValueError, sqlite3.Error):
        log.exception("Could not record offered slip")
        return None


def capture_nightly() -> None:
    """Run after snapshots; do not backfill or select a winner after seeing results."""
    from . import service
    service.clear_cache()
    long_shot = suggested_record.LONG_SHOT_EXPERIMENT
    for name, book, model, style in (("higher-hit", "fanduel", "context-v2", STYLE),
                                     ("long-shot", long_shot["book"], long_shot["model"], long_shot["style"]),
                                     ("steady-kalshi", "kalshi", "context-v2", "Steady stack"),
                                     ("steady-fanduel", "fanduel", "context-v2", "Steady stack")):
        try:                                   # one trial failing never stops the other
            service.capture_ideas(service.today().isoformat(), book, model, style)
        except (service.NotFound, ValueError):
            log.info("No qualifying %s trial slip available at this snapshot", name)
        except Exception:
            log.exception("Could not record the %s trial", name)
