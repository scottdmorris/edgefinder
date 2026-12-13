"""Immutable offered slips and a frozen prospective experiment, stored transactionally.

Offers mean suggestions returned by the API, not clicks or real wagers. Repeated requests
for identical prices are deduplicated. Results are graded separately from the original quote.
"""
import datetime as dt
from contextlib import contextmanager
import hashlib
import json
import sqlite3
from pathlib import Path

import pandas as pd

from ..betting.odds_math import american_to_decimal
from ..models import nba_stat_model
from . import settlement

DB_PATH = Path(__file__).resolve().parents[3] / "data" / "suggested_slips.sqlite3"
# v2 (2026-12-12): v1 never recorded a slip; restarted on the current rules (see below).
EXPERIMENT = {"id": "higher-hit-v2", "model": "context-v2", "book": "fanduel",
              "style": "Higher hit rate", "legs": 2, "min_joint_probability": .60,
              "min_return": 1.30, "min_ev": .02, "min_history": 10,
              "max_minutes_cv": .25, "max_price_age_minutes": 90,
              "one_per_game": True, "first_qualifying_slip_per_day": True,
              "review_after_slips": 200, "review_after_game_days": 30,
              "success": "positive flat-unit return and Brier score below quoted market baseline",
              "min_leg_decimal": 1.10, "market_baseline": "1 / simulated product payout (margin included)",
              "fees": "before fees; simulated product payout, not a verified sportsbook parlay quote"}
# Many legs, one a night: Kalshi is the only source with enough worthwhile legs most nights.
# Last season's markets say it loses at real prices; this records whether it does here.
LONG_SHOT_V1 = {"id": "long-shot-v1", "model": "context-v2", "book": "kalshi",
                        "style": "Long shot", "min_legs": 8, "max_legs": 10, "max_per_game": 2,
                        "min_leg_ev": .02, "first_qualifying_slip_per_day": True,
                        "review_after_game_days": 60,
                        "success": "positive flat-unit return over the review window",
                        "fees": "before Kalshi fees; product of the leg prices"}
LONG_SHOT_V2 = LONG_SHOT_V1 | {"id": "long-shot-v2"}
# v3: the same rules, restarted on 2026-12-01 after the app's slip code changed (starred legs
# first, cached evidence): any change to the recipe files closes a trial to new offers.
LONG_SHOT_V3 = LONG_SHOT_V1 | {"id": "long-shot-v3"}
# v4: the same rules, restarted on 2026-12-05 after injuries, Kalshi price refreshes and the
# learned blend changed the board's evidence.
LONG_SHOT_V4 = LONG_SHOT_V1 | {"id": "long-shot-v4"}
# v5 (2026-12-12): the same rules, restarted when the trials' recording moved to the snapshot
# capture and the starred-first search on fully priced games (v4 never recorded a slip).
LONG_SHOT_EXPERIMENT = LONG_SHOT_V1 | {"id": "long-shot-v5"}
LONG_SHOT_PREVIOUS = (LONG_SHOT_V4, LONG_SHOT_V3, LONG_SHOT_V2, LONG_SHOT_V1)   # newest first; the latest with offers is shown
# Steady stacks, one trial per book and size: the first stack of that size each day. Last
# season's Kalshi markets said about even up to 10 legs (docs/STEADY_STACK_BACKTEST.md); this
# records whether that holds live, on Kalshi and on FanDuel. v2 (2026-12-07): a leg needs 17
# of its last 20 games instead of 18; v1's slips stay in the database. v3 (2026-12-10): the
# same rules, restarted after speed-only changes to the board code (the lock is on the files);
# v2 recorded one night, 2026-12-08. v4 (2026-12-10): again the same rules, after more
# speed-only changes and the likeliest-slip fallback for the other styles; v3 recorded one slip.
# v5 (2026-12-12): v4's lock was rewritten in place on 2026-12-11 by a one-time "upgrade" (since
# removed) when recording moved to the snapshot capture and the starred-first search on fully
# priced games, so v4 mixes rules: 2026-12-10 under the old ones, 2026-12-11 on under the new.
# v5 runs the new rules from the start; v4's slips stay in the database.
STEADY_STACK_TRACKED = (3, 5, 8, 10)
STEADY_STACK_TRIALS = {
    (book, size): {"id": f"steady-{book}-{size}-v5", "model": "context-v2", "book": book,
                   "style": "Steady stack", "legs": size, "first_qualifying_slip_per_day": True,
                   "review_after_game_days": 60,
                   "success": "flat-unit return compared with the price's own estimate",
                   "fees": "before fees; product of the leg prices"}
    for book in ("kalshi", "fanduel") for size in STEADY_STACK_TRACKED}
EXPERIMENTS = {spec["id"]: spec for spec in
               (EXPERIMENT, LONG_SHOT_EXPERIMENT, *STEADY_STACK_TRIALS.values())}


@contextmanager
def connect(path: Path | None = None):
    path = path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.execute("CREATE TABLE IF NOT EXISTS offers (id TEXT PRIMARY KEY, payload TEXT NOT NULL, result TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS experiment (trial TEXT, day TEXT, offer TEXT NOT NULL, PRIMARY KEY (trial,day))")
    db.execute("CREATE TABLE IF NOT EXISTS protocol (id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS trial_only_offers (offer TEXT PRIMARY KEY)")
    try:
        with db:
            yield db
    finally:
        db.close()


# What a trial's slips depend on, and nothing else: the functions that pick and price its legs
# and build its slips, the thresholds they read, and the fitted model files. Caching, speed and
# display code can change freely; a change to any of these needs a new trial id. (Until
# 2026-12-10 the lock hashed whole source files, so any edit at all froze every trial.)
RULE_FUNCTIONS = {
    "tracking.nba_parlay": ["all_candidates", "candidate_legs", "_over_under_rows", "_x_plus_rows",
                            "_x_plus_stat_rows", "_leg_row", "to_legs", "suggest_parlays",
                            "_worthwhile_legs", "long_shot_slip", "steady_stack_slips", "bench_players"],
    "tracking.nba_paper": ["blend_weights", "model_weight", "passes_guardrails"],
    "tracking.quote_evidence": ["assess"],
    "api.suggestion_service": ["enrich", "injury_note", "archive_idea"],
    "api.service": ["slip_pool", "steady_stack_order", "_steady_items", "_threshold", "starred_mask",
                    "_started", "_value_slips", "_worth_it"],
}
RULE_CONSTANTS = {
    "tracking.nba_parlay": ["SUGGESTION_POOL", "SAME_GAME_POOL", "PRUNE_BELOW", "MIN_LEG_DECIMAL",
                            "MIN_LEG_EV", "BENCH_MINUTES", "LOCK_CHANCE", "STYLES", "MIN_PROFIT",
                            "REAL_LEG_DECIMAL", "LONG_SHOT_LEGS", "LONG_SHOT_MIN_LEGS",
                            "LONG_SHOT_PER_GAME", "STEADY_STACK_SIZES", "STEADY_STACK_PER_PLAYER",
                            "STEADY_STACK_PER_GAME"],
    "tracking.nba_paper": ["MODEL_WEIGHT", "MIN_MODEL_P", "MAX_DISAGREEMENT", "MIN_EV_TO_RECORD"],
    "tracking.quote_evidence": ["MAX_PRICE_AGE_MINUTES", "MIN_HISTORY", "MAX_MINUTES_CV"],
    "api.service": ["STEADY_GAMES", "STEADY_MIN_RATE", "STEADY_STACK_MAX_PRICE", "IDEAS_SHOWN"],
}
# small files whose every line is a rule: the correlation math, recalibration and fitted weights
RULE_FILES = ["betting/correlated.py", "models/nba_recalibration.py", "models/recalibration.json",
              "models/blend_weights.json"]
PACKAGE = Path(__file__).resolve().parents[1]


def _plain(value):
    """A constant as JSON that is the same on every run (sets sorted, tuples as lists)."""
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (set, frozenset)):
        return sorted(_plain(v) for v in value)
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def rules_fingerprint() -> dict[str, str]:
    """A hash of each rule the trials depend on (see RULE_FUNCTIONS, RULE_CONSTANTS, RULE_FILES)."""
    import importlib
    import inspect
    out = {}
    for module_name in sorted(set(RULE_FUNCTIONS) | set(RULE_CONSTANTS)):
        module = importlib.import_module(f"edgefinder.{module_name}")
        for name in RULE_FUNCTIONS.get(module_name, []):
            source = inspect.getsource(getattr(module, name)).replace("\r\n", "\n")
            out[f"{module_name}.{name}"] = hashlib.sha256(source.encode()).hexdigest()
        for name in RULE_CONSTANTS.get(module_name, []):
            value = json.dumps(_plain(getattr(module, name)), sort_keys=True)
            out[f"{module_name}.{name}"] = hashlib.sha256(value.encode()).hexdigest()
    for relative in RULE_FILES:
        text = (PACKAGE / relative).read_text(encoding="utf-8").replace("\r\n", "\n")
        out[relative] = hashlib.sha256(text.encode()).hexdigest()
    return out


def _protocol(spec: dict) -> str:
    return json.dumps(spec | {"rules_sha256": rules_fingerprint()}, sort_keys=True)


def freeze_protocol(db: sqlite3.Connection, spec: dict | None = None) -> None:
    """Reject new trial entries after a rule change; old results remain readable/gradable."""
    spec = spec or EXPERIMENT
    protocol = _protocol(spec)
    db.execute("INSERT OR IGNORE INTO protocol VALUES (?, ?)", (spec["id"], protocol))
    stored = db.execute("SELECT payload FROM protocol WHERE id=?", (spec["id"],)).fetchone()[0]
    if stored == protocol:
        return
    raise ValueError("Experiment rules changed: use a new experiment ID")


LEGACY_RECIPE_FILES = ["tracking/nba_parlay.py", "models/recalibration.json", "models/blend_weights.json",
                       "tracking/quote_evidence.py", "api/suggestion_service.py", "api/service.py",
                       "betting/correlated.py", "models/nba_recalibration.py"]


def upgrade_legacy_locks(files_at_lock: dict[str, str], path: Path | None = None) -> list[str]:
    """Move current trials locked the old way (whole-file hashes) to the rules fingerprint.

    `files_at_lock` is each legacy recipe file's text as it was when those trials locked (for
    example from the commit that was running), keyed like LEGACY_RECIPE_FILES. A trial moves
    only when its stored hashes match those texts exactly and its spec is unchanged; the caller
    vouches that the current rules are those files' rules (the move was made with no rule
    change). Returns the trial ids moved."""
    hashes = {Path(name).name: hashlib.sha256(text.encode()).hexdigest() for name, text in files_at_lock.items()}
    moved = []
    with connect(path) as db:
        for identifier, payload in db.execute("SELECT id, payload FROM protocol").fetchall():
            stored = json.loads(payload)
            spec = EXPERIMENTS.get(identifier)
            if spec is None or "recipe_sha256" not in stored:
                continue
            if stored["recipe_sha256"] != hashes or {k: v for k, v in stored.items() if k != "recipe_sha256"} != spec:
                continue
            db.execute("UPDATE protocol SET payload=? WHERE id=?", (_protocol(spec), identifier))
            moved.append(identifier)
    return moved


def _qualifies(payload: dict, spec: dict) -> bool:
    """The trial's own rules, checked again here so a caller cannot bypass the search."""
    legs = payload["legs"]
    if not (payload.get("model") == spec["model"] and payload.get("book") == spec["book"]
            and payload.get("style") == spec["style"] and not payload.get("game")
            and all(leg.get("evidence", {}).get("eligible") for leg in legs)):
        return False
    if spec["style"] == "Steady stack":
        return len(legs) == spec["legs"]
    if spec is LONG_SHOT_EXPERIMENT:
        per_game = max((sum(leg["event_id"] == other["event_id"] for other in legs) for leg in legs), default=0)
        return (spec["min_legs"] <= len(legs) <= spec["max_legs"] and per_game <= spec["max_per_game"]
                and len({leg["player_id"] for leg in legs}) == len(legs))
    return (len(legs) == 2 and len({leg["event_id"] for leg in legs}) == 2
            and payload["probability"] >= .60 and payload["payout"] >= 1.30
            and payload["probability"] * payload["payout"] - 1 >= .02)


def archive(payload: dict, now: dt.datetime, path: Path | None = None,
            experiment: bool | str = False, *, trial_only: bool = False) -> str | None:
    """No retrospective offers. Original prices and probabilities cannot be overwritten.
    `experiment` is True for the higher-hit trial, or another trial's id. Trial-only selections
    are kept only when they claim a trial slot and count as offers once shown on the board."""
    if not payload["legs"] or any(pd.Timestamp(leg["tip"]) <= pd.Timestamp(now) for leg in payload["legs"]):
        return None
    spec = None
    if experiment:
        spec = EXPERIMENT if experiment is True else EXPERIMENTS[experiment]
        if not _qualifies(payload, spec):
            return None
    if trial_only and spec is None:
        return None
    canonical = payload | {"legs": sorted(payload["legs"], key=lambda leg: json.dumps(leg, sort_keys=True))}
    identity = json.dumps(canonical, sort_keys=True, allow_nan=False)
    identifier = hashlib.sha256(identity.encode()).hexdigest()[:24]
    saved = json.dumps(payload | {"recorded_at": now.isoformat()}, sort_keys=True, allow_nan=False)
    with connect(path) as db:
        if spec:
            freeze_protocol(db, spec)
            entry = db.execute("INSERT OR IGNORE INTO experiment VALUES (?, ?, ?)",
                               (spec["id"], payload["day"], identifier))
            if trial_only and not entry.rowcount:
                return None
        offer = db.execute("INSERT OR IGNORE INTO offers VALUES (?, ?, NULL)", (identifier, saved))
        if trial_only:
            if offer.rowcount:
                db.execute("INSERT INTO trial_only_offers VALUES (?)", (identifier,))
        else:
            db.execute("DELETE FROM trial_only_offers WHERE offer=?", (identifier,))
    return identifier


def trial_offers(day: str, path: Path | None = None) -> list[dict]:
    """The slips the trials recorded for `day`, one per trial: {"trial", "id", "payload"}."""
    with connect(path) as db:
        rows = db.execute("SELECT e.trial, o.id, o.payload FROM experiment e JOIN offers o ON o.id = e.offer "
                          "WHERE e.day = ? ORDER BY e.trial", (day,)).fetchall()
    return [{"trial": trial, "id": identifier, "payload": json.loads(payload)}
            for trial, identifier, payload in rows]


def grade(games: pd.DataFrame, today: dt.date, path: Path | None = None) -> int:
    complete = settlement.completed_games(games)
    results = {(int(r.player_id), pd.Timestamp(r.game_date).date().isoformat()): r
               for r in games.itertuples()}
    changed = 0
    with connect(path) as db:
        for identifier, raw in db.execute("SELECT id,payload FROM offers WHERE result IS NULL").fetchall():
            slip = json.loads(raw)
            statuses, remaining_payout = [], float(slip["payout"])
            for leg in slip["legs"]:
                box = results.get((leg["player_id"], slip["day"]))
                if box is None:
                    row = pd.Series({"game_date": slip["day"], "game": leg["game"]})
                    status = "void" if settlement.can_void(row, today, complete) else "pending"
                else:
                    value = getattr(box, nba_stat_model.STATS[leg["stat"]].column, None)
                    if value is None or pd.isna(value):
                        status = "pending"
                    elif value == leg["line"]:
                        status = "void"  # push: stake on this leg returned
                    else:
                        hit = value < leg["line"] if leg["side"] == "Under" else value > leg["line"]
                        status = "win" if hit else "loss"
                statuses.append(status)
                if status == "void":
                    remaining_payout /= american_to_decimal(leg["odds"])
            if "pending" in statuses:
                continue
            status = "void" if all(s == "void" for s in statuses) else "loss" if "loss" in statuses else "win"
            result = {"status": status, "units": 0 if status == "void" else -1 if status == "loss" else remaining_payout - 1,
                      "legs": statuses, "graded_at": today.isoformat(), "has_void": "void" in statuses}
            db.execute("UPDATE offers SET result=? WHERE id=? AND result IS NULL", (json.dumps(result), identifier))
            changed += 1
    return changed


def summary(path: Path | None = None) -> dict:
    if not (path or DB_PATH).exists():
        return {"offered": facts([]), "experiment": facts([]), "protocol": EXPERIMENT,
                "long_shot": facts([]), "long_shot_protocol": LONG_SHOT_EXPERIMENT}
    with connect(path) as db:
        rows = [(i, json.loads(p), json.loads(r) if r else None)
                for i, p, r in db.execute("SELECT id,payload,result FROM offers")]
        trial, trial_protocol = _trial(db, rows, EXPERIMENT)
        long_shot, long_shot_protocol = _trial(db, rows, LONG_SHOT_EXPERIMENT)
        legacy, legacy_protocol = next(
            ((facts, spec) for facts, spec in (_trial(db, rows, s) for s in LONG_SHOT_PREVIOUS)
             if facts["offered"]), (facts([]), None))
        steady = [{"id": spec["id"], "book": book, "legs": size, **_trial(db, rows, spec)[0]}
                  for (book, size), spec in STEADY_STACK_TRIALS.items()]
        hidden = {offer for (offer,) in db.execute("SELECT offer FROM trial_only_offers")}
    return {"offered": facts([row for row in rows if row[0] not in hidden]),
            "experiment": trial, "protocol": trial_protocol,
            "steady": steady,
            "long_shot": long_shot, "long_shot_protocol": long_shot_protocol,
            "long_shot_previous": legacy if legacy["offered"] else None,
            "long_shot_previous_protocol": legacy_protocol if legacy["offered"] else None}


def _trial(db: sqlite3.Connection, rows: list, spec: dict) -> tuple[dict, dict]:
    selected = {r[0] for r in db.execute("SELECT offer FROM experiment WHERE trial=?", (spec["id"],))}
    stored = db.execute("SELECT payload FROM protocol WHERE id=?", (spec["id"],)).fetchone()
    return facts([r for r in rows if r[0] in selected]), json.loads(stored[0]) if stored else spec


def facts(rows: list) -> dict:
    graded = [(p, r) for _, p, r in rows if r and r["status"] != "void"]
    wins = sum(r["status"] == "win" for _, r in graded)
    units = sum(r["units"] for _, r in graded)
    # Voided legs change the wager: exclude those slips from probability calibration.
    clean = [(p, r) for p, r in graded if not r["has_void"]]
    def brier(key):
        return sum((p[key] - (r["status"] == "win")) ** 2 for p, r in clean) / len(clean) if clean else None
    return {"offered": len(rows), "graded": len(graded), "wins": wins, "losses": len(graded)-wins,
            "pending": sum(r is None for _, _, r in rows), "units": round(units, 3),
            "void": sum(bool(r and r["status"] == "void") for _, _, r in rows),
            "hit_pct": round(100*wins/len(graded), 1) if graded else None,
            "roi_pct": round(100*units/len(graded), 1) if graded else None,
            "brier": brier("probability"), "market_brier": brier("market_probability"),
            "calibration_n": len(clean), "game_days": len({p["day"] for p, _ in graded})}
