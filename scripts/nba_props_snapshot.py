"""Run one NBA player-points snapshot cycle.

Safe to run repeatedly (e.g. every 30 minutes through the afternoon and
evening): the policy in nba_snapshot_plan decides what is due, so
re-running never spends a request twice on the same job. Each early
snapshot also writes every registered model's view of every line to the
paper ledger, so the models are judged head to head on the same lines.
The same games' liquid Kalshi prices (points, rebounds, assists, threes) are
recorded at the same moment, with book="kalshi". Kalshi spends no Odds API
requests and its failure never stops the FanDuel work.
The FanDuel request also returns DraftKings' lines at no extra cost. DraftKings snapshots
are archived separately, and early lines are priced into the ledger under their own book.
PropLine's FanDuel and DraftKings lines for all four stats are archived at the same moment
(one request a run, its own file), when a key is configured, and FanDuel's rebounds,
assists and threes are priced into the ledger by the rolling-average model.
The same PropLine request carries about 30 books; every book's main lines are archived, and
lines one book prices better than the others' devigged consensus are logged as paper bets
(tracking/ev_screen, tracking/ev_log). That screen is an experiment and is never published.
FanDuel's "X+ points" lines are no longer fetched: the request each one cost now pays for
two more games a night (nba_snapshot_plan.DEFAULT_MAX_GAMES). Kalshi still prices X+ rungs.

Usage:  python scripts/nba_props_snapshot.py [--dry-run] [--backfill-models] [--log-file PATH]
  --dry-run          show what would be fetched or recorded; spends and writes nothing
  --backfill-models  price already-archived early snapshots with any model that hasn't
                     yet, for games that haven't tipped off. Spends no API requests.
  --log-file         also append the log to PATH (scheduled runs have no console)
"""

import argparse
import datetime as dt
import logging
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from edgefinder.api import showcase  # noqa: E402
from edgefinder.api.suggestion_service import capture_nightly  # noqa: E402

from edgefinder.data import (  # noqa: E402
    job_health, nba_game_lines, nba_injuries, nba_moneylines, nba_players, nba_props,
    nba_snapshot_plan, nba_stats, price_refresh, propline)
from edgefinder.models import (  # noqa: E402
    nba_context_points, nba_context_v2, nba_minutes_points, nba_points, nba_stat_model)
from edgefinder.tracking import (  # noqa: E402
    book_gaps, ev_log, ev_screen, gap_log, nba_alt, nba_alt_stats, nba_kalshi_ledger, nba_paper,
    nba_parlay, nba_recording, price_gaps, spread_trial)

log = logging.getLogger("nba_props_snapshot")

# three seasons to train the minutes model, plus one more for its priors
HISTORY_SEASONS = 4


def configure_logging(log_file: Path | None) -> None:
    handlers: list[logging.Handler] = []
    if sys.stderr is not None:  # pythonw (scheduled runs) has no console
        handlers.append(logging.StreamHandler())
    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s",
                        datefmt="%Y-%m-%d %H:%M", handlers=handlers or None)


def load_history(today: dt.date) -> pd.DataFrame:
    return pd.concat(
        [nba_stats.load_season(s, today=today)
         for s in nba_stats.recent_seasons(today, HISTORY_SEASONS)],
        ignore_index=True)


def build_models(today: dt.date, games: pd.DataFrame) -> list[nba_recording.RegisteredModel]:
    """Every model that prices tonight's lines. The first is the original
    rolling-average model, built exactly as before (two seasons of history)."""
    season = nba_stats.current_season(today)
    recent = games[games["season"].isin(nba_stats.recent_seasons(today, 2))]

    def rolling_average(event: dict, names: list[str]) -> dict[str, dict]:
        return nba_points.project_event(
            event, names, recent, season=season, game_date=nba_snapshot_plan.tip_date(event))

    return [
        nba_recording.RegisteredModel(
            nba_points.MODEL_VERSION, nba_points.MODEL_DISPERSION, rolling_average),
        nba_recording.RegisteredModel(
            nba_minutes_points.MODEL_VERSION, nba_minutes_points.MODEL_DISPERSION,
            nba_minutes_points.LiveProjector(games, season)),
        nba_recording.RegisteredModel(
            nba_context_points.MODEL_VERSION, nba_context_points.MODEL_DISPERSION,
            nba_context_points.LiveProjector(games, season, injuries=nba_injuries.fetch_injuries)),
        nba_recording.RegisteredModel(
            nba_context_v2.MODEL_VERSION, nba_context_v2.MODEL_DISPERSION,
            nba_context_v2.LiveProjector(games, season, injuries=nba_injuries.fetch_injuries)),
    ]


class Models:
    """Loads history and builds the models only when first needed, so runs
    with nothing to record stay fast."""

    def __init__(self, today: dt.date):
        self._today = today
        self._games: pd.DataFrame | None = None
        self._models: list[nba_recording.RegisteredModel] | None = None

    def games(self) -> pd.DataFrame:
        if self._games is None:
            self._games = load_history(self._today)
        return self._games

    def get(self) -> list[nba_recording.RegisteredModel]:
        if self._models is None:
            self._models = build_models(self._today, self.games())
        return self._models

    def rolling_average(self) -> nba_kalshi_ledger.KalshiModel:
        """The rolling average, which prices every stat from history alone, so it works
        even when the points models fail to build."""
        season = nba_stats.current_season(self._today)
        recent = self.games()[self.games()["season"].isin(
            nba_stats.recent_seasons(self._today, 2))]

        def project(event: dict, stat: str, names: list[str]) -> dict[str, dict]:
            return nba_stat_model.project_event(
                nba_stat_model.STATS[stat], event, names, recent, season=season,
                game_date=nba_snapshot_plan.tip_date(event))

        return nba_kalshi_ledger.KalshiModel(
            nba_points.MODEL_VERSION,
            {key: stat.dispersion for key, stat in nba_stat_model.STATS.items()},
            project)

    def kalshi_models(self) -> list[nba_kalshi_ledger.KalshiModel]:
        """The rolling average prices all four Kalshi stats; the points-only
        challengers price Kalshi points alongside it."""
        def points_only(model: nba_recording.RegisteredModel):
            return lambda event, stat, names: model.project(event, names)

        models = [self.rolling_average()]
        models += [
            nba_kalshi_ledger.KalshiModel(m.version, {"points": m.dispersion}, points_only(m))
            for m in self.get() if m.version != nba_points.MODEL_VERSION]
        return models


def record_other_books(event: dict, books: dict[str, list[dict]], models: Models) -> None:
    """Price the other books' lines from the same request into the ledger, under their own
    book name, so the Parlay screen can offer them as a price source. Costs no request, and
    nothing it raises may fail the run."""
    for book in nba_props.OTHER_BOOKS:
        lines = books.get(book, [])
        if not lines:
            continue
        try:
            added = nba_recording.record_event(
                event, lines, models.get(),
                recorded_at=dt.datetime.now(dt.timezone.utc).isoformat(),
                game_date=nba_snapshot_plan.tip_date(event), book=book)
            log.info("%s ledger %s", book, describe(added))
        except Exception:
            log.exception("Pricing %s lines failed; the FanDuel snapshot is unaffected", book)


def draw_tonight_card() -> None:
    """Refresh the afternoon X card (scripts/tonight_post.py) now that new picks are locked.
    It redraws only when something changed, and nothing it raises may fail the run."""
    try:
        import tonight_post                 # same folder as this script
        log.info("%s", tonight_post.run())
    except Exception:
        log.exception("Could not draw tonight's card; the snapshot is unaffected")


def record_lines(event: dict, lines: list[dict], models: Models) -> dict[str, int]:
    return nba_recording.record_event(
        event, lines, models.get(),
        recorded_at=dt.datetime.now(dt.timezone.utc).isoformat(),
        game_date=nba_snapshot_plan.tip_date(event))


def describe(added: dict[str, int]) -> str:
    return ", ".join(f"{version} +{count}" for version, count in added.items())


def record_kalshi(events: list[dict], models: Models) -> None:
    """Record Kalshi prices for the games taking their early snapshot.

    Kalshi costs no Odds API requests, so it ignores the quota reserve. It
    runs after the FanDuel work, and nothing it raises may fail the run."""
    try:
        rows = nba_kalshi_ledger.fetch_kalshi_rows()   # one call per series
        if not rows:
            return
        added = nba_kalshi_ledger.record_kalshi(
            rows, events, models.kalshi_models(),
            recorded_at=dt.datetime.now(dt.timezone.utc).isoformat())
        log.info("Kalshi ledger %s", describe(added))
    except Exception:
        log.exception("Kalshi snapshot failed; the FanDuel snapshot is unaffected")


def archive_other_books(event: dict, phase: str, books: dict[str, list[dict]],
                        fetched_at: str, gap_path=None, ledger_path=None) -> None:
    """Save the other books' lines from the same request and log how they compare with
    FanDuel's. At the early snapshot the gaps worth a look are also logged as bets, to be
    graded like the Kalshi gaps. Nothing it raises may fail the run."""
    try:
        fanduel = books.get(nba_props.BOOKMAKER, [])
        for book in nba_props.OTHER_BOOKS:
            lines = books.get(book, [])
            if not lines:
                log.info("%s: no lines for %s @ %s", book, event["away"], event["home"])
                continue
            nba_props.append_book_snapshot(event, phase, book, lines, fetched_at)
            table = book_gaps.compare(fanduel, lines)
            log.info("%s: %d lines archived, %d players on both, %d worth a look",
                     book, len(lines), len(table), len(book_gaps.worth_a_look(table)))
            if phase == "early":
                log_book_gaps(event, fanduel, lines, gap_path, ledger_path)
    except Exception:
        log.exception("Archiving the other books failed; the FanDuel snapshot is unaffected")


def log_book_gaps(event: dict, fanduel: list[dict], other: list[dict], gap_path=None,
                  ledger_path=None) -> int:
    """Log this game's FanDuel-vs-DraftKings gaps as bets. Players are identified through the
    rows the models just wrote to the ledger, so this runs after them."""
    ledger = nba_paper.load_ledger(ledger_path)
    mine = ledger[ledger["event_id"].astype(str) == str(event["event_id"])]
    ids = dict(zip(mine["player"], mine["player_id"].astype(int), strict=True))
    rows = book_gaps.rows_to_log(event, fanduel, other, ids, dt.datetime.now(dt.timezone.utc),
                                 nba_snapshot_plan.tip_date(event))
    added = gap_log.append(rows, gap_path or book_gaps.LOG_PATH)
    log.info("DraftKings gaps logged: %d", added)
    return added


RETRY_ATTEMPTS = 3
RETRY_WAIT_SECONDS = 20.0


def with_retries(call, attempts: int = RETRY_ATTEMPTS, wait: float | None = None,
                 sleep=time.sleep):
    """Call `call()`, trying again after a pause when the odds service errors. A blip on their
    side (a 502) should not cost a whole 30-minute cycle, and the last error still surfaces."""
    wait = RETRY_WAIT_SECONDS if wait is None else wait
    for attempt in range(1, attempts + 1):
        try:
            return call()
        except nba_props.PropsApiError as exc:
            if attempt == attempts:
                raise
            log.info("Odds API error (%s); retry %d of %d in %.0fs", exc, attempt, attempts - 1,
                     wait)
            sleep(wait)


def log_price_gaps(events: list[dict], ledger_path=None, alt_path=None, log_path=None) -> int:
    """Log tonight's FanDuel-vs-Kalshi price gaps for games that haven't started, so the flag
    can be graded like the picks. Nothing it raises may fail the run. Returns how many it added."""
    try:
        ledger = nba_paper.load_ledger(ledger_path)
        alt = nba_alt.load_ledger(alt_path)
        now = dt.datetime.now(dt.timezone.utc)
        added = 0
        for game_date in sorted({nba_snapshot_plan.tip_date(e) for e in events}):
            gaps = price_gaps.find_gaps(ledger, alt, game_date)
            added += gap_log.append(gap_log.rows_to_log(gaps, ledger, game_date, now), log_path)
        log.info("Price gaps logged: %d", added)
        return added
    except Exception:
        log.exception("Logging price gaps failed; the snapshot is unaffected")
        return 0


def archive_kalshi_closing(events: list[dict]) -> None:
    """Save Kalshi's prices for games about to tip off, so Kalshi picks can be judged against
    a closing price. Free, and nothing it raises may fail the run."""
    try:
        saved = nba_kalshi_ledger.archive_closing(
            nba_kalshi_ledger.fetch_kalshi_rows(), events,
            dt.datetime.now(dt.timezone.utc).isoformat())
        log.info("Kalshi closing prices saved: %d", saved)
    except Exception:
        log.exception("Kalshi closing snapshot failed; the FanDuel snapshot is unaffected")


def refresh_kalshi_prices(events: list[dict], now: dt.datetime) -> None:
    """Kalshi's current prices for games tipping off within a few hours, every run, so the
    board's Kalshi legs stay fresh without anyone pressing Update prices. Free; nothing it
    raises may fail the run."""
    try:
        saved = price_refresh.refresh_kalshi(events, now)["lines"]
        log.info("Kalshi prices refreshed for %d game(s): %d lines", len(events), saved)
    except Exception:
        log.exception("Kalshi price refresh failed; the snapshot is unaffected")


def backfill_models(models: Models, now: dt.datetime, dry_run: bool) -> None:
    """Price archived early snapshots with models that haven't yet. Only
    games that haven't tipped off: projections use games through last
    night, so pricing a game that already started would be hindsight."""
    for event, lines in nba_props.early_snapshots_by_event(nba_props.load_snapshots()):
        matchup = f"{event['away']} @ {event['home']}"
        if nba_snapshot_plan.tip_time(event) <= now:
            log.info("skip %s: already tipped off", matchup)
        elif dry_run:
            log.info("would price %s (%d lines)", matchup, len(lines))
        else:
            log.info("%s: %s", matchup, describe(record_lines(event, lines, models)))


PREVIEW_LEAD = dt.timedelta(hours=10)


def preview_due(events: list[dict], now: dt.datetime, have: set[str],
                lead: dt.timedelta = PREVIEW_LEAD) -> list[dict]:
    """Tonight's games to price for the board before their early snapshot: tipping off within
    `lead` and not in `have` (already in the ledger or the preview for that book)."""
    return [e for e in events if dt.timedelta(0) < nba_snapshot_plan.tip_time(e) - now <= lead
            and str(e["event_id"]) not in have]


def _events_with(book: str, *ledgers: pd.DataFrame) -> set[str]:
    found: set[str] = set()
    for ledger in ledgers:
        if not ledger.empty:
            found |= {str(e) for e in ledger.loc[ledger["book"].fillna(nba_paper.DEFAULT_BOOK) == book,
                                                 "event_id"].unique()}
    return found


def record_preview(events: list[dict], now: dt.datetime, models: Models,
                   skip: set[str] = frozenset(), path: Path | None = None,
                   alt_path: Path | None = None, alt_stats_path: Path | None = None) -> None:
    """Put tonight's games on the board from noon instead of 2.5-4 hours before tip.

    The early snapshot stays where it is, timed so the injury report has mostly settled, and
    remains the only source of the paper record. This prices the games it hasn't reached yet
    into a separate file the board reads until the early rows arrive: Kalshi for free, and
    FanDuel from one PropLine request (points too, so no Odds API request is spent). Each book
    is tried again on later runs until it has prices (Kalshi may list a game late). Those rows
    are never graded and never enter a trial. Nothing it raises may fail the run."""
    path = path or nba_paper.PREVIEW_PATH
    try:
        ledger, preview = nba_paper.load_ledger(), nba_paper.load_ledger(path)
        events = [e for e in events if str(e["event_id"]) not in skip]
        recorded_at = now.isoformat()
        kalshi_due = preview_due(events, now, _events_with("kalshi", ledger, preview))
        if kalshi_due:
            rows = nba_kalshi_ledger.fetch_kalshi_rows()
            if rows:
                log.info("Preview Kalshi: %s", describe(nba_kalshi_ledger.record_kalshi(
                    rows, kalshi_due, models.kalshi_models(), recorded_at=recorded_at, path=path)))
        fanduel_due = preview_due(events, now, _events_with(propline.FANDUEL, ledger, preview))
        if not fanduel_due or not propline.get_api_key():
            return
        games, left = propline.fetch_slate()
        propline.archive(games, [(event, "preview") for event in fanduel_due], recorded_at)
        added = 0
        for event in fanduel_due:
            game = propline.match_game(event, games)
            points = propline.fanduel_points_lines(game) if game and not game.get("live") else []
            if points:
                added += sum(nba_recording.record_event(
                    event, points, models.get(), recorded_at=recorded_at,
                    game_date=nba_snapshot_plan.tip_date(event), path=path).values())
        added += record_propline(games, fanduel_due, models, path=path)
        rungs = record_propline_milestones(games, fanduel_due, models, path=alt_stats_path or
                                           nba_alt_stats.PREVIEW_PATH,
                                           points_path=alt_path or nba_alt.PREVIEW_PATH)
        log.info("Preview FanDuel: %d rows and %d X+ rungs for %d game(s) (%s PropLine requests "
                 "left today)", added, rungs, len(fanduel_due), left)
    except Exception:
        log.exception("The board preview failed; the snapshot is unaffected")


def plan_kalshi_only(events: list[dict], now: dt.datetime) -> list[nba_snapshot_plan.SnapshotTask]:
    """Games past the Odds API budget that are due for Kalshi's free prices. Planning them
    reads only local files, and a failure here must not stop the FanDuel snapshot."""
    try:
        ledger = nba_paper.load_ledger()
        priced = set(ledger.loc[ledger["book"] == "kalshi", "event_id"])
        closed = set(nba_kalshi_ledger.load_snapshots()["event_id"])
        return nba_snapshot_plan.plan_kalshi_only(
            events, nba_props.load_snapshots(), now, priced, closed)
    except Exception:
        log.exception("Could not plan the Kalshi-only games; the FanDuel snapshot is unaffected")
        return []


def record_spread_trial(games: list[dict], due: list[nba_snapshot_plan.SnapshotTask],
                        captured: dt.datetime, models: Models) -> int:
    quotes = []
    for task in due:
        fresh = nba_game_lines.pregame(games, task.event, captured)
        if fresh is None:
            continue
        tip, lines = fresh
        quotes.extend((task.event, tip, line) for line in lines if line["book"] == spread_trial.BOOK)
    if not quotes:
        return 0

    def available(frame: pd.DataFrame) -> pd.DataFrame:
        recorded = pd.to_datetime(frame["recorded_at"], utc=True, format="mixed", errors="coerce")
        return frame[recorded <= captured]

    ledger, alt = available(nba_paper.load_ledger()), available(nba_alt.load_ledger())
    matchups = []
    for event, tip, quote in quotes:
        event_id, date = str(event["event_id"]), nba_snapshot_plan.tip_date(event)
        rows = ledger[ledger["event_id"].astype(str) == event_id]
        if nba_paper.scope(rows, model_version=spread_trial.MODEL, book=spread_trial.PROJECTION_BOOK,
                           stat="points").empty:
            continue
        away, home = (nba_players.team_abbreviation(event[key]) for key in ("away", "home"))
        if away and home:
            matchups.append((event, tip, quote, date, rows, away, home))
    if not matchups:
        return 0
    history = models.games()
    history = history[history["season"].isin(nba_stats.recent_seasons(captured.date(), 2))]
    picks = []
    for event, tip, quote, date, rows, away, home in matchups:
        rungs = alt[alt["event_id"].astype(str) == str(event["event_id"])]
        roster = nba_parlay.all_candidates(rows, rungs, date, spread_trial.MODEL,
                                           spread_trial.PROJECTION_BOOK, nba_parlay.sources(rows, date))
        scores = showcase.game_scores(roster, date, away, home, history)
        if scores:
            pick = spread_trial.candidate(event, quote, tip, captured,
                                          scores[away]["projected"], scores[home]["projected"])
            if pick:
                picks.append(pick)
    return spread_trial.lock(picks)


def refresh_propline_prices(events: list[dict], due: list[nba_snapshot_plan.SnapshotTask],
                            now: dt.datetime) -> None:
    """One PropLine request for games whose saved prices are over an hour old in their last
    ten hours (the noon preview onward), unless this run snapshots them anyway. Skipped without a key; nothing it
    raises may fail the run."""
    if not propline.get_api_key():
        return
    try:
        stale = price_refresh.propline_auto_events(
            events, propline.load_snapshots(books=None), now,
            skip={str(task.event["event_id"]) for task in due})
        if not stale:
            return
        result = price_refresh.refresh(stale, now)
        log.info("PropLine prices refreshed for %d game(s): %d lines (%s requests left today)",
                 len(stale), result["lines"], result["requests_left"])
    except Exception:
        log.exception("PropLine price refresh failed; the snapshot is unaffected")


def record_propline_points(games: list[dict], events: list[dict], models: Models,
                           path: Path | None = None, source_path: Path | None = None) -> int:
    """FanDuel points for games past The Odds API's nightly budget, from PropLine's slate, priced
    by every points model at the same early snapshot as the others. Each game is logged to
    propline.POINTS_SOURCE_PATH so the points record can be split by source. Returns new rows."""
    recorded_at = dt.datetime.now(dt.timezone.utc).isoformat()
    source_path = source_path or propline.POINTS_SOURCE_PATH
    added = 0
    for event in events:
        game = propline.match_game(event, games)
        if game is None or game.get("live"):
            continue
        lines = propline.fanduel_points_lines(game)
        if not lines:
            continue
        new = sum(nba_recording.record_event(event, lines, models.get(), recorded_at=recorded_at,
                                             game_date=nba_snapshot_plan.tip_date(event), path=path).values())
        added += new
        is_new = not source_path.exists()
        source_path.parent.mkdir(parents=True, exist_ok=True)
        with source_path.open("a", encoding="utf-8", newline="") as handle:
            if is_new:
                handle.write("event_id,game_date,recorded_at,lines,rows\n")
            handle.write(f"{event['event_id']},{nba_snapshot_plan.tip_date(event)},{recorded_at},{len(lines)},{new}\n")
    return added


def archive_propline(due: list[nba_snapshot_plan.SnapshotTask], models: Models,
                     points_from_propline: frozenset[str] = frozenset()) -> None:
    """Save PropLine's FanDuel and DraftKings lines (all four stats) for the games due this
    run, and price FanDuel's rebounds, assists and threes for the early ones. One request;
    skipped without a key, and nothing it raises may fail the run."""
    if not propline.get_api_key():
        return
    try:
        games, left = propline.fetch_slate()
        captured = dt.datetime.now(dt.timezone.utc)
        fetched_at = captured.isoformat()
        saved = propline.archive(games, [(task.event, task.phase) for task in due], fetched_at)
        log.info("PropLine lines saved: %d (%s requests left today)", saved, left)
    except Exception:
        log.exception("PropLine snapshot failed; the FanDuel snapshot is unaffected")
        return
    log_ev_flags(games, due, fetched_at)
    try:
        log.info("Moneylines saved: %d", nba_moneylines.archive(
            games, [(task.event, task.phase) for task in due], fetched_at))
    except Exception:
        log.exception("Moneyline snapshot failed; the FanDuel snapshot is unaffected")
    try:
        log.info("Game lines saved: %d", nba_game_lines.archive(
            games, [(task.event, task.phase) for task in due], fetched_at))
    except Exception:
        log.exception("Game line snapshot failed; the FanDuel snapshot is unaffected")
    try:
        log.info("Spread gap trial: %d new picks", record_spread_trial(games, due, captured, models))
    except Exception:
        log.exception("Spread gap trial could not lock picks; prop tracking continues")
    early = [task.event for task in due if task.phase == "early"]
    if not early:
        return
    past_budget = [event for event in early if str(event["event_id"]) in points_from_propline]
    if past_budget:
        try:
            log.info("FanDuel points from PropLine (past the Odds API budget): %d new rows",
                     record_propline_points(games, past_budget, models))
        except Exception:
            log.exception("Pricing PropLine points failed; the FanDuel snapshot is unaffected")
    try:
        log.info("FanDuel rebounds/assists/threes ledger: %d new rows",
                 record_propline(games, early, models))
    except Exception:
        log.exception("Pricing PropLine lines failed; the FanDuel snapshot is unaffected")
    try:
        log.info("FanDuel X+ rungs (points ledger and other-stat trial): %d new rows",
                 record_propline_milestones(games, early, models))
    except Exception:
        log.exception("Pricing PropLine X+ lines failed; the FanDuel snapshot is unaffected")


def log_ev_flags(games: list[dict], due: list[nba_snapshot_plan.SnapshotTask], fetched_at: str,
                 path: Path | None = None) -> int:
    """Log the lines one book prices better than the other books' fair consensus, for games
    that have not started, as paper bets. Nothing it raises may fail the run."""
    try:
        rows = propline.snapshot_rows(games, [(task.event, task.phase) for task in due], fetched_at)
        flags = ev_screen.screen(pd.DataFrame(rows))
        added = ev_log.append(ev_log.rows_to_log(flags, dt.datetime.now(dt.timezone.utc),
                                                 nba_snapshot_plan.tip_date), path)
        log.info("+EV screen: %d flagged, %d new in the paper log", len(flags), added)
        return added
    except Exception:
        log.exception("The +EV screen failed; the snapshot is unaffected")
        return 0


def record_propline(games: list[dict], events: list[dict], models: Models,
                    path: Path | None = None) -> int:
    """Price FanDuel's rebounds, assists and threes lines from PropLine into the ledger.
    The rolling average (the one model that projects every stat) prices them; the
    points-only models do not. Returns the new rows."""
    recorded_at = dt.datetime.now(dt.timezone.utc).isoformat()
    added = 0
    for event in events:
        game = propline.match_game(event, games)
        if game is None or game.get("live"):
            continue
        for stat, lines in propline.new_fanduel_lines(game).items():
            model = models.rolling_average()        # built only once there are lines to price
            if stat not in model.dispersions:
                continue
            projections = model.project(event, stat, [line["player"] for line in lines])
            rows = nba_paper.build_ledger_rows(
                event, lines, projections, recorded_at, nba_snapshot_plan.tip_date(event),
                model_version=model.version, dispersion=model.dispersions[stat],
                stat=stat, book=propline.FANDUEL)
            added += nba_paper.append_rows(rows, path=path)
    return added


def record_propline_milestones(games: list[dict], events: list[dict], models: Models,
                               path: Path | None = None, points_path: Path | None = None) -> int:
    """Price FanDuel's X+ rungs from PropLine. Points go into the points X+ ledger, priced by
    every points model as The Odds API's copy was until it stopped being fetched to save
    requests; rebounds, assists and threes go into their own paper-trial ledger
    (tracking/nba_alt_stats.py), priced by the rolling average. Returns the new rows."""
    recorded_at = dt.datetime.now(dt.timezone.utc).isoformat()
    added = 0
    for event in events:
        game = propline.match_game(event, games)
        if game is None or game.get("live"):
            continue
        game_date = nba_snapshot_plan.tip_date(event)
        for stat, lines in propline.milestone_fanduel_lines(game).items():
            if stat == "points":
                try:   # the points models failing never stops the other stats' trial
                    added += sum(nba_alt.record_event(event, lines, models.get(), recorded_at,
                                                      game_date, path=points_path).values())
                except Exception:
                    log.exception("Pricing FanDuel points X+ rungs failed for %s @ %s",
                                  event.get("away"), event.get("home"))
                continue
            model = models.rolling_average()        # built only once there are lines to price
            names = sorted({line["player"] for line in lines})
            projections = model.project(event, stat, names)
            rows = nba_alt_stats.build_rows(event, lines, projections, recorded_at, game_date,
                                            model_version=model.version, stat=stat)
            added += nba_alt_stats.append_rows(rows, path=path)
    return added


def retry_publish() -> None:
    """Finish a morning record publish that was cut off; never stops the snapshot."""
    try:
        import publish_record
        line = publish_record.retry_unpublished()
        if line:
            log.info("%s", line)
    except Exception:
        log.exception("Could not retry the record publish; the snapshot is unaffected")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--backfill-models", action="store_true")
    parser.add_argument("--log-file", type=Path)
    args = parser.parse_args()
    configure_logging(args.log_file)

    now = dt.datetime.now(dt.timezone.utc)
    today = now.astimezone(nba_snapshot_plan.EASTERN).date()
    models = Models(today)

    if not args.dry_run:
        with nba_paper.writer() as recovered:
            if recovered:
                log.info("Completed an interrupted paper ledger write.")
    if args.backfill_models:
        backfill_models(models, now, args.dry_run)
        return
    if not args.dry_run:
        retry_publish()

    try:
        events = with_retries(nba_props.upcoming_events)
    except nba_props.PropsApiError as exc:
        log.error("Could not list NBA games: %s", exc)
        job_health.record("snapshot", job_health.FAILED, f"could not list games: {exc}")
        sys.exit(1)
    tasks = nba_snapshot_plan.plan_snapshots(events, nba_props.load_snapshots(), now)
    kalshi_only = plan_kalshi_only(events, now)
    soon = price_refresh.kalshi_auto_events(events, now)
    if soon and not args.dry_run:
        refresh_kalshi_prices(soon, now)
    if not args.dry_run:
        refresh_propline_prices(events, tasks + kalshi_only, now)
        record_preview(events, now, models,
                       skip={str(task.event["event_id"]) for task in tasks + kalshi_only})
    if not tasks and not kalshi_only:
        log.info("Nothing due right now.")
        job_health.record("snapshot", job_health.NOTHING_DUE)
        return
    for task in tasks:
        log.info("due: %-5s %s @ %s", task.phase, task.event["away"], task.event["home"])
    for task in kalshi_only:
        log.info("due: %-5s %s @ %s (Kalshi only: past the Odds API budget)",
                 task.phase, task.event["away"], task.event["home"])
    if args.dry_run:
        log.info("(dry run: no requests spent)")
        return

    archived, stopped, api_failed = 0, "", False
    for task in tasks:
        remaining = nba_props.requests_remaining()
        if remaining is not None and remaining <= nba_props.QUOTA_RESERVE:
            log.info("Stopping: %s requests left, keeping a reserve of %s.",
                     remaining, nba_props.QUOTA_RESERVE)
            stopped = "request reserve reached"
            break
        try:
            books = with_retries(lambda task=task: nba_props.fetch_event_books(task.event))
        except nba_props.PropsApiError as exc:
            log.info("Stopping: %s", exc)
            stopped, api_failed = str(exc)[:120], True
            break
        lines = books.get(nba_props.BOOKMAKER, [])
        fetched_at = dt.datetime.now(dt.timezone.utc).isoformat()
        nba_props.append_snapshot(task.event, task.phase, lines, fetched_at)
        recorded = describe(record_lines(task.event, lines, models)) if task.phase == "early" and lines else "-"
        if task.phase == "early":
            record_other_books(task.event, books, models)
        archive_other_books(task.event, task.phase, books, fetched_at)   # after: it needs the ids
        log.info("%-5s %s @ %s: %d lines archived, ledger %s",
                 task.phase, task.event["away"], task.event["home"], len(lines), recorded)
        archived += 1
    log.info("Odds API requests remaining: %s", nba_props.requests_remaining())
    archive_propline(tasks + kalshi_only, models, points_from_propline=frozenset(
        str(task.event["event_id"]) for task in kalshi_only if task.phase == "early"))
    early_events = [task.event for task in tasks if task.phase == "early"]
    kalshi_early = [task.event for task in kalshi_only if task.phase == "early"]
    if early_events or kalshi_early:
        record_kalshi(early_events + kalshi_early, models)
    if early_events:
        log_price_gaps(early_events)
    if early_events or kalshi_early:
        try:
            capture_nightly()
        except Exception:
            log.exception("Could not record the nightly slip trials")
        draw_tonight_card()
    late_events = [task.event for task in tasks + kalshi_only if task.phase == "late"]
    if late_events:
        archive_kalshi_closing(late_events)
    detail = f"{archived} of {len(tasks)} due snapshots recorded" + (
        f"; stopped: {stopped}" if stopped else "") + (
        f"; {len(kalshi_only)} Kalshi-only" if kalshi_only else "")
    failed = api_failed and archived == 0
    job_health.record("snapshot", job_health.FAILED if failed else job_health.OK, detail)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # an unattended run has nobody watching a console, so record the crash
        log.exception("Snapshot run crashed")
        job_health.record("snapshot", job_health.FAILED, f"{type(exc).__name__}: {exc}"[:200])
        sys.exit(1)
