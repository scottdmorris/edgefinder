"""Paper-trade ledger for NBA player-point props. No money is staked.

Every priced line gets a row at its early snapshot, with the model's
probability and the market's own devigged probability, so calibration is
scored on ALL lines, not just the picks. A line becomes a pick when the
blended probability (model blended toward the market, as on the MLB
board) clears MIN_EV_TO_RECORD at FanDuel's price.

Settlement fills in the actual points, grades picks at a flat 1 unit, and
attaches closing-line information from the late snapshot. Props void when
the player doesn't play.

CLV is the change in implied probability of the pick's own price when the
line didn't move; when it did, it is reported as points of line movement
in the pick's favour.
"""


import csv
import datetime as dt
import json
import shutil
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import pandas as pd

from ..betting import negbin
from ..data import safe_write
from . import settlement
from ..betting.ev import ev_per_unit
from ..betting.odds_math import american_to_decimal, devig_two_way, implied_prob
from ..models import nba_stat_model
from . import closing, ledger_commit, pick_chain
from ..models.nba_points import MODEL_DISPERSION, MODEL_VERSION

LEDGER_PATH = Path(__file__).resolve().parents[3] / "data" / "nba_paper_log.csv"
# Noon-to-early-snapshot prices, for the board only: never graded, never in the record
# (scripts/nba_props_snapshot.py record_preview).
PREVIEW_PATH = Path(__file__).resolve().parents[3] / "data" / "nba_preview_log.csv"
MODEL_WEIGHT = 0.30       # the fallback: same market anchoring as the MLB board
# Learned from the live record by scripts/fit_blend_weights.py: how much of each book's and
# stat's chance should come from the model, for what the board shows. Missing pairs use
# MODEL_WEIGHT. The ledgers keep MODEL_WEIGHT, so the published record tests one fixed rule.
BLEND_WEIGHTS_PATH = Path(__file__).resolve().parents[1] / "models" / "blend_weights.json"
_blend_cache: dict[Path, tuple[float, dict]] = {}


def blend_weights() -> dict[str, float]:
    """{"book|stat": weight} from the fitted file, re-read when it changes; {} without one."""
    path = BLEND_WEIGHTS_PATH
    if not path.exists():
        return {}
    stamp = path.stat().st_mtime
    cached = _blend_cache.get(path)
    if cached is None or cached[0] != stamp:
        cached = (stamp, {k: float(v) for k, v in json.loads(path.read_text(encoding="utf-8"))["weights"].items()})
        _blend_cache[path] = cached
    return cached[1]


def model_weight(book: str, stat: str) -> float:
    """The model's share of the blended chance for this book and stat."""
    return blend_weights().get(f"{book}|{stat}", MODEL_WEIGHT)
MIN_EV_TO_RECORD = 0.02

COLUMNS = [
    "recorded_at", "game_date", "event_id", "commence_time", "home", "away",
    "player", "player_id", "line", "over_odds", "under_odds",
    "model_version", "model_mean", "model_p_over", "fair_p_over",
    "pick_side", "pick_odds", "pick_ev",
    "status", "actual", "went_over", "result", "pnl_units",
    "closing_line", "closing_over_odds", "closing_under_odds",
    "clv_pct", "line_move",
    "stat", "book",
    "clv_novig_pct",
]
_TEXT_COLUMNS = ["status", "result", "pick_side", "went_over", "stat", "book"]
DEFAULT_STAT = "points"
DEFAULT_BOOK = "fanduel"
# sportsbooks whose picks are graded against the sportsbooks' averaged fair close
SPORTSBOOKS = frozenset({DEFAULT_BOOK, "draftkings"})
# rows written before these columns existed were all FanDuel points lines
_LEGACY_DEFAULTS = {"stat": DEFAULT_STAT, "book": DEFAULT_BOOK}


def tipped_off(recorded_at: str, commence_time: str) -> bool:
    """True when a price was taken at or after the game's start."""
    def moment(text: str) -> dt.datetime:
        return dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    return moment(recorded_at) >= moment(commence_time)


# The model's spread was fitted around the middle of the distribution, where
# the over/under lines sit. Out in the tail (35+ for a 22-point scorer at
# +1700) it is too wide, which turns a small disagreement into a huge fake
# edge. A price needs at least this model chance to count as a pick, which
# keeps picks to rungs near the range the model was checked on.
MIN_MODEL_P = 0.35
# A model far from the market is usually missing something (a new role, an
# injury), not finding free money, so a gap this big is excluded as a data
# problem, the same rule the MLB board uses.
MAX_DISAGREEMENT = 0.15
# These apply to ladder books (Kalshi), where every rung is priced and the long shots far out
# on it are where the model's tail is weakest. FanDuel's main lines sit near 50% already.
GUARDED_BOOKS = frozenset({"kalshi"})
# From 2026-12-03, a Kalshi pick also has to cost at least 35 cents. On the first 27 nights,
# Kalshi points picks under 35 cents lost 19% (interval -31% to -6%) while the model rated them
# about 9 points above what happened; from 35 cents up they were about even
# (docs/KALSHI_PICK_REVIEW.md). Rows recorded before then are left as they were.
KALSHI_MIN_PRICE = 0.35


def kalshi_price_ok(odds: float) -> bool:
    """The side costs at least KALSHI_MIN_PRICE (Kalshi prices are kept as American odds)."""
    return implied_prob(odds) >= KALSHI_MIN_PRICE - 1e-9


def passes_guardrails(model_p: float, market_p: float) -> bool:
    """The side's model chance is high enough, and not far from the market's."""
    return model_p >= MIN_MODEL_P and abs(model_p - market_p) <= MAX_DISAGREEMENT


def build_ledger_rows(
    event: dict,
    lines: list[dict],
    predictions: dict[str, dict],
    recorded_at: str,
    game_date: str,
    *,
    model_version: str = MODEL_VERSION,
    dispersion: float | Callable = MODEL_DISPERSION,
    stat: str = DEFAULT_STAT,
    book: str = DEFAULT_BOOK,
) -> list[dict]:
    """One row per line we can price. Skipped: players with no projection,
    lines missing a side, and whole-number lines (a push would need its
    own handling, and FanDuel almost always posts half points).

    Several models can price the same line: each writes its own rows,
    tagged with its `model_version` and using its own `dispersion`.

    Nothing is recorded once the game has tipped off: a price taken then is not a pick."""
    if tipped_off(recorded_at, event["commence_time"]):
        return []
    rows = []
    for item in lines:
        prediction = predictions.get(item["player"])
        over_odds, under_odds, point = item["over_odds"], item["under_odds"], item["line"]
        if prediction is None or over_odds is None or under_odds is None:
            continue
        if float(point).is_integer():
            continue
        fair_over, _ = devig_two_way(implied_prob(over_odds), implied_prob(under_odds))
        model_over = float(negbin.over_prob(point, prediction["mean"], dispersion))
        # the ledger keeps its pre-registered 30%: the record tests that rule unchanged
        blend_over = MODEL_WEIGHT * model_over + (1 - MODEL_WEIGHT) * fair_over
        ev_over = ev_per_unit(blend_over, american_to_decimal(over_odds))
        ev_under = ev_per_unit(1 - blend_over, american_to_decimal(under_odds))
        side, odds, ev = (("over", over_odds, ev_over) if ev_over >= ev_under
                          else ("under", under_odds, ev_under))
        is_pick = ev >= MIN_EV_TO_RECORD
        if is_pick and book in GUARDED_BOOKS:
            side_model = model_over if side == "over" else 1 - model_over
            side_market = fair_over if side == "over" else 1 - fair_over
            is_pick = passes_guardrails(side_model, side_market) and kalshi_price_ok(odds)
        rows.append({column: None for column in COLUMNS} | {
            "recorded_at": recorded_at, "game_date": game_date,
            "event_id": event["event_id"], "commence_time": event["commence_time"],
            "home": event["home"], "away": event["away"],
            "player": item["player"], "player_id": prediction["player_id"],
            "line": point, "over_odds": over_odds, "under_odds": under_odds,
            "model_version": model_version, "model_mean": prediction["mean"],
            "model_p_over": model_over, "fair_p_over": fair_over,
            "pick_side": side if is_pick else None,
            "pick_odds": odds if is_pick else None,
            "pick_ev": ev if is_pick else None,
            "status": "pending", "stat": stat, "book": book,
        })
    return rows


def load_ledger(path: Path | None = None) -> pd.DataFrame:
    path = path or LEDGER_PATH
    if not path.exists():
        return pd.DataFrame(columns=COLUMNS).astype({c: object for c in _TEXT_COLUMNS})
    ledger = pd.read_csv(path)
    for column, default in _LEGACY_DEFAULTS.items():
        if column not in ledger.columns:
            ledger[column] = default
        ledger[column] = ledger[column].fillna(default)
    return ledger.astype({c: object for c in _TEXT_COLUMNS})


def save_ledger(ledger: pd.DataFrame, path: Path | None = None) -> None:
    path = path or LEDGER_PATH
    safe_write.write_csv(ledger, path)


@contextmanager
def writer(path: Path | None = None) -> Iterator[bool]:
    """Hold the shared lock and finish a prepared write before taking new work."""
    path = path or LEDGER_PATH
    with safe_write.locked(path):
        yield ledger_commit.recover(path, pick_chain.chain_path_for(path))


def append_rows(rows: list[dict], path: Path | None = None) -> int:
    """Add rows not already recorded for the same game, player, line, model,
    stat and book. Returns how many were new."""
    path = path or LEDGER_PATH
    with writer(path):
        return _append_rows_unlocked(rows, path)


def _append_rows_unlocked(rows: list[dict], path: Path) -> int:
    existing = load_ledger(path)
    seen = set(map(_row_key, existing.to_dict("records")))
    fresh = []
    for row in rows:
        key = _row_key(row)
        if key not in seen:
            seen.add(key)
            fresh.append(row)
    if not fresh:
        return 0
    chain = pick_chain.chain_path_for(path)

    def prepare(staged_ledger: Path, staged_chain: Path) -> None:
        if path.exists():
            with path.open(encoding="utf-8") as handle:
                header = handle.readline().strip().split(",")
            if header == COLUMNS:
                shutil.copyfile(path, staged_ledger)
            else:
                existing.reindex(columns=COLUMNS).to_csv(staged_ledger, index=False)
        needs_header = not staged_ledger.exists()
        with staged_ledger.open("a", newline="", encoding="utf-8") as handle:
            output = csv.DictWriter(handle, fieldnames=COLUMNS)
            if needs_header:
                output.writeheader()
            output.writerows(fresh)
        _prepare_chain(chain, staged_chain, existing)
        pick_chain.record_picks(staged_chain, fresh)

    ledger_commit.commit(path, chain, prepare)
    return len(fresh)


def _prepare_chain(chain: Path, staged: Path, existing: pd.DataFrame) -> None:
    if chain.exists():
        shutil.copyfile(chain, staged)
    else:
        pick_chain.ensure_started(staged, existing)


def commit_settlement(before: pd.DataFrame, after: pd.DataFrame, path: Path | None = None) -> int:
    """Save grading and its audit entries together while the caller holds writer()."""
    path = path or LEDGER_PATH
    chain = pick_chain.chain_path_for(path)
    results = pick_chain.settlements(before, after)

    def prepare(staged_ledger: Path, staged_chain: Path) -> None:
        after.to_csv(staged_ledger, index=False)
        _prepare_chain(chain, staged_chain, before)
        pick_chain.record_results(staged_chain, results)

    ledger_commit.commit(path, chain, prepare)
    return len(results)


def _row_key(row: dict) -> tuple:
    # as text: pandas reads an all-digit id back as a number, which would never match
    return (str(row["event_id"]), row["player"], float(row["line"]), row["model_version"],
            row.get("stat") or DEFAULT_STAT, row.get("book") or DEFAULT_BOOK)


def latest_logged(games: pd.DataFrame) -> str:
    """The last day the game logs have a box score for, as YYYY-MM-DD; "" when they have none."""
    if games.empty:
        return ""
    return pd.to_datetime(games["game_date"]).max().strftime("%Y-%m-%d")


def settle(
    ledger: pd.DataFrame,
    games: pd.DataFrame,
    snapshots: pd.DataFrame,
    today: dt.date,
    kalshi_snapshots: pd.DataFrame | None = None,
    book_snapshots: pd.DataFrame | None = None,
    propline_snapshots: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Return a copy of the ledger with finished games settled and closing
    information attached. `games` needs player_id, game_date and pts.
    `kalshi_snapshots` are the saved late Kalshi prices that close Kalshi rows;
    `book_snapshots` the other sportsbooks' late lines, averaged with FanDuel's into the
    fair close that `clv_novig_pct` is measured against; `propline_snapshots` PropLine's
    lines, which close FanDuel's other stats, and points for games The Odds API never priced
    late (past its nightly budget)."""
    out = ledger.astype({c: object for c in _TEXT_COLUMNS}).copy()
    values = _stat_values(out, games)
    complete = settlement.completed_games(games)

    for index in out.index[out["status"] == "pending"]:
        row = out.loc[index]
        stat_values = values.get(row["stat"])
        if stat_values is None:
            continue                         # the game logs don't cover this stat
        key = (int(row["player_id"]), str(row["game_date"]))
        if key in stat_values:
            _settle_row(out, index, row, stat_values[key])
        elif settlement.can_void(row, today, complete):
            out.loc[index, "status"] = "void"  # the player never got on the floor
            out.loc[index, "pnl_units"] = 0.0

    _attach_closing(out, snapshots)
    _attach_propline_points_closing(out, propline_snapshots, snapshots)
    _attach_kalshi_closing(out, kalshi_snapshots)
    other_stats = _other_stats_by_book(propline_snapshots)
    _attach_other_stat_closing(out, other_stats.get(DEFAULT_BOOK))
    _attach_fair_close(out, closing.fair_closes(snapshots, book_snapshots, *other_stats.values(),
                                                events=out),
                       closing.fair_closes(kalshi_snapshots, events=out))
    return out


def _other_stats_by_book(snapshots: pd.DataFrame | None) -> dict[str, pd.DataFrame]:
    """PropLine's non-points lines, one table per book (each book closes on its own number)."""
    if snapshots is None or snapshots.empty:
        return {}
    other = snapshots[snapshots["stat"] != DEFAULT_STAT]
    return {book: group for book, group in other.groupby("book")}


def _attach_other_stat_closing(out: pd.DataFrame, snapshots: pd.DataFrame | None) -> None:
    """Close FanDuel's rebounds, assists and threes rows from PropLine's last late line,
    the same way points rows are closed from The Odds API's."""
    if snapshots is None or snapshots.empty:
        return
    late = closing.before_tip(snapshots, out)
    late = late[late["phase"] == "late"].sort_values("fetched_at")
    if late.empty:
        return
    keys = ["event_id", "player", "stat"]
    closes = late.groupby(keys).tail(1).set_index(keys)
    closable = (out["status"] != "pending") & (out["stat"] != DEFAULT_STAT) \
        & (out["book"] == DEFAULT_BOOK)
    for index in out.index[closable]:
        row = out.loc[index]
        key = (row["event_id"], row["player"], row["stat"])
        if key in closes.index:
            snap = closes.loc[key]
            _apply_closing(out, index, row, snap["line"], snap["over_odds"], snap["under_odds"])


def _attach_fair_close(out: pd.DataFrame, sportsbooks: dict, kalshi: dict) -> None:
    """Each settled pick's closing-line value against the fair close: FanDuel picks against
    the sportsbooks that closed on the same number, Kalshi picks against Kalshi's own close."""
    out["clv_novig_pct"] = None  # recompute; never retain a rejected post-tip close
    picks = out.index[(out["status"] != "pending") & out["pick_side"].notna()]
    for index in picks:
        row = out.loc[index]
        book = row["book"]
        source = kalshi if book == "kalshi" else sportsbooks if book in SPORTSBOOKS else {}
        key = (str(row["event_id"]), str(row["player"]), str(row["stat"]), float(row["line"]))
        if key in source:
            out.loc[index, "clv_novig_pct"] = closing.novig_clv_pct(
                row["pick_side"] == "over", row["pick_odds"], source[key])


def _stat_values(ledger: pd.DataFrame, games: pd.DataFrame) -> dict[str, dict]:
    """For each stat in the ledger that the game logs cover: what every
    player did on every date."""
    values = {}
    for stat in ledger["stat"].dropna().unique():
        column = nba_stat_model.STATS[stat].column
        if column in games.columns:
            values[stat] = {
                (int(row.player_id), row.game_date.strftime("%Y-%m-%d")): float(getattr(row, column))
                for row in games.itertuples()
            }
    return values


def _settle_row(out: pd.DataFrame, index, row: pd.Series, actual: float) -> None:
    went_over = actual > float(row["line"])
    out.loc[index, "status"] = "settled"
    out.loc[index, "actual"] = actual
    out.loc[index, "went_over"] = went_over
    if pd.isna(row["pick_side"]):
        return
    won = (row["pick_side"] == "over") == went_over
    out.loc[index, "result"] = "win" if won else "loss"
    out.loc[index, "pnl_units"] = (
        american_to_decimal(float(row["pick_odds"])) - 1.0 if won else -1.0)


def _attach_closing(out: pd.DataFrame, snapshots: pd.DataFrame) -> None:
    snapshots = closing.before_tip(snapshots, out)
    late = snapshots[snapshots["phase"] == "late"].sort_values("fetched_at")
    if late.empty:
        return
    closes = late.groupby(["event_id", "player"]).tail(1).set_index(["event_id", "player"])
    # the late snapshots are FanDuel points lines, so they only close those rows
    closable = (out["status"] != "pending") & (out["stat"] == DEFAULT_STAT) \
        & (out["book"] == DEFAULT_BOOK)
    for index in out.index[closable]:
        row = out.loc[index]
        key = (row["event_id"], row["player"])
        if key in closes.index:
            snap = closes.loc[key]
            _apply_closing(out, index, row, snap["line"], snap["over_odds"], snap["under_odds"])


def _attach_propline_points_closing(out: pd.DataFrame, propline: pd.DataFrame | None,
                                    odds_api: pd.DataFrame) -> None:
    """Close FanDuel points rows of games The Odds API never priced late (those past its
    nightly budget, priced from PropLine) from PropLine's last late FanDuel points line."""
    if propline is None or propline.empty:
        return
    covered = set(odds_api.loc[odds_api["phase"] == "late", "event_id"].astype(str)) if not odds_api.empty else set()
    lines = propline[(propline["book"] == DEFAULT_BOOK) & (propline["stat"] == DEFAULT_STAT)
                     & ~propline["event_id"].astype(str).isin(covered)]
    if lines.empty:
        return
    late = closing.before_tip(lines, out)
    late = late[late["phase"] == "late"].sort_values("fetched_at")
    if late.empty:
        return
    closes = late.groupby(["event_id", "player"]).tail(1).set_index(["event_id", "player"])
    closable = (out["status"] != "pending") & (out["stat"] == DEFAULT_STAT) & (out["book"] == DEFAULT_BOOK) \
        & ~out["event_id"].astype(str).isin(covered)
    for index in out.index[closable]:
        row = out.loc[index]
        key = (row["event_id"], row["player"])
        if key in closes.index:
            snap = closes.loc[key]
            _apply_closing(out, index, row, snap["line"], snap["over_odds"], snap["under_odds"])


def _attach_kalshi_closing(out: pd.DataFrame, snapshots: pd.DataFrame | None) -> None:
    """Close Kalshi rows from the saved late prices. Kalshi lists a ladder of lines, so a
    row is only closed by the same line, and there is no line movement to report."""
    if snapshots is None or snapshots.empty:
        return
    snapshots = closing.before_tip(snapshots, out)
    keys = ["event_id", "player", "stat", "line"]
    closes = snapshots.sort_values("fetched_at").groupby(keys).tail(1).set_index(keys)
    closable = (out["status"] != "pending") & (out["book"] == "kalshi")
    for index in out.index[closable]:
        row = out.loc[index]
        key = (row["event_id"], row["player"], row["stat"], float(row["line"]))
        if key in closes.index:
            snap = closes.loc[key]
            _apply_closing(out, index, row, row["line"], snap["over_odds"], snap["under_odds"],
                           with_move=False)


def _apply_closing(out: pd.DataFrame, index, row: pd.Series, close_line: float,
                   close_over: float, close_under: float, with_move: bool = True) -> None:
    """Store a row's closing line and, for a pick, how the price moved after we took it:
    CLV is the closing implied chance against ours, as a share of ours (positive means the
    market later agreed with us)."""
    out.loc[index, "closing_line"] = close_line
    out.loc[index, "closing_over_odds"] = close_over
    out.loc[index, "closing_under_odds"] = close_under
    if pd.isna(row["pick_side"]):
        return
    is_over = row["pick_side"] == "over"
    if with_move:
        out.loc[index, "line_move"] = (
            close_line - row["line"] if is_over else row["line"] - close_line)
    closing_odds = close_over if is_over else close_under
    if close_line == row["line"] and pd.notna(closing_odds):
        placed = implied_prob(float(row["pick_odds"]))
        out.loc[index, "clv_pct"] = (implied_prob(float(closing_odds)) - placed) / placed * 100.0


def scope(ledger: pd.DataFrame, model_version: str | None = None, stat: str | None = None,
          book: str | None = None) -> pd.DataFrame:
    """Only the rows for one model, stat and/or book; None leaves that
    dimension unfiltered."""
    for column, wanted in (("model_version", model_version), ("stat", stat), ("book", book)):
        if wanted is not None:
            ledger = ledger[ledger[column] == wanted]
    return ledger


def load_fanduel_ledger(path: Path | None = None) -> pd.DataFrame:
    """The ledger's FanDuel rows only. The record views read this so prices from other
    books (Kalshi) never count towards the per-model FanDuel record or accuracy."""
    return scope(load_ledger(path), book=DEFAULT_BOOK)


def summary(ledger: pd.DataFrame, model_version: str | None = None, stat: str | None = None,
            book: str | None = None) -> dict:
    picks = scope(ledger, model_version, stat, book)
    picks = picks[picks["pick_side"].notna()]
    settled = picks[picks["status"] == "settled"]
    units = float(pd.to_numeric(settled["pnl_units"], errors="coerce").sum())
    clv = pd.to_numeric(picks["clv_pct"], errors="coerce").dropna()
    fair = (pd.to_numeric(picks["clv_novig_pct"], errors="coerce").dropna()
            if "clv_novig_pct" in picks.columns else pd.Series(dtype=float))
    return {
        "picks": len(picks),
        "settled": len(settled),
        "record": f"{(settled['result'] == 'win').sum()}-{(settled['result'] == 'loss').sum()}",
        "units": units,
        "roi_pct": units / len(settled) * 100.0 if len(settled) else 0.0,
        "avg_clv_pct": float(clv.mean()) if len(clv) else None,
        "avg_line_move": _mean_or_none(picks["line_move"]),
        "clv_novig_n": len(fair),
        "avg_clv_novig_pct": float(fair.mean()) if len(fair) else None,
        "beat_fair_close_pct": float((fair > 0).mean() * 100.0) if len(fair) else None,
    }


def _mean_or_none(series: pd.Series) -> float | None:
    values = pd.to_numeric(series, errors="coerce").dropna()
    return float(values.mean()) if len(values) else None


def calibration_summary(ledger: pd.DataFrame, model_version: str | None = None,
                        stat: str | None = None, book: str | None = None) -> dict:
    """Brier score of the model's P(over) vs the market's devigged P(over)
    on every settled line. Lower is better; the model only has something
    to offer if its score beats the market's."""
    ledger = scope(ledger, model_version, stat, book)
    settled = ledger[ledger["status"] == "settled"].dropna(subset=["went_over"])
    if settled.empty:
        return {"n": 0, "brier_model": None, "brier_market": None}
    outcome = settled["went_over"].astype(float)
    return {
        "n": len(settled),
        "brier_model": float(((settled["model_p_over"].astype(float) - outcome) ** 2).mean()),
        "brier_market": float(((settled["fair_p_over"].astype(float) - outcome) ** 2).mean()),
    }


def compare_versions(ledger: pd.DataFrame, stat: str | None = None,
                     book: str | None = None) -> pd.DataFrame:
    """Head-to-head Brier scores, one row per model version, on only the
    settled lines that EVERY version priced, so no model is flattered by
    an easier set of lines. The market's score on the same lines is
    included. Empty when fewer than two versions have settled lines."""
    columns = ["n", "brier_model", "brier_market"]
    settled = scope(ledger, stat=stat, book=book)
    settled = settled[settled["status"] == "settled"].dropna(subset=["went_over"])
    versions = settled["model_version"].nunique()
    if versions < 2:
        return pd.DataFrame(columns=columns)
    # older ledgers have no stat or book column; they were all one line type
    key = [c for c in ("event_id", "player", "line", "stat", "book") if c in settled.columns]
    priced_by_all = settled.groupby(key)["model_version"].nunique()
    shared = priced_by_all[priced_by_all == versions].index.to_frame(index=False)
    common = settled.merge(shared, on=key)
    if common.empty:
        return pd.DataFrame(columns=columns)
    rows = {}
    for version, group in common.groupby("model_version"):
        outcome = group["went_over"].astype(float)
        rows[version] = {
            "n": len(group),
            "brier_model": float(((group["model_p_over"].astype(float) - outcome) ** 2).mean()),
            "brier_market": float(((group["fair_p_over"].astype(float) - outcome) ** 2).mean()),
        }
    return pd.DataFrame(rows).T[columns]
