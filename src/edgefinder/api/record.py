"""The Record screen's data: every FanDuel pick as locked, how it turned out, and whether the
record has been changed since. Read-only, and built from the functions in `tracking/`.
"""

import datetime as dt
from pathlib import Path

import pandas as pd

from ..data import safe_write
from ..tracking import gap_log, ledger_commit, miss_report, nba_alt, nba_paper, nba_record, pick_chain
from . import service
from ..tracking import model_scorecard, spread_trial, suggested_record

CHAIN_SECONDS = 600     # also re-checked whenever the ledger, its chain or the digests change

DIGESTS = Path(__file__).resolve().parents[3] / "record" / "DIGESTS.md"
LOG_ROWS = 400                # most recent picks sent to the page; the full ledger is in the repo
BOOKS = (("fanduel", "FanDuel"), ("draftkings", "DraftKings"), ("kalshi", "Kalshi"))


def _time(value) -> str | None:
    return None if value is None or pd.isna(value) else pd.Timestamp(value).isoformat()


def _plain(text: str) -> str:
    """Markdown bold markers out, for a page that styles its own text."""
    return text.replace("**", "")


def _stamp(path) -> int | None:
    try:
        return Path(path).stat().st_mtime_ns
    except OSError:
        return None


def chain() -> dict:
    """Is the record tamper-evident and unchanged right now? Checking takes seconds, so the answer
    is kept until the ledger, its chain or the published digests change on disk."""
    path = pick_chain.chain_path_for(nba_paper.LEDGER_PATH)
    key = ("chain", _stamp(nba_paper.LEDGER_PATH), _stamp(path), _stamp(DIGESTS))
    return service.cached(key, lambda: _check_chain(path), CHAIN_SECONDS)


def _check_chain(path) -> dict:
    with safe_write.locked(nba_paper.LEDGER_PATH):
        if ledger_commit.pending(nba_paper.LEDGER_PATH):
            return {"started": False, "pending_commit": True}
        verified = pick_chain.verify(path)
        if not verified.entries:
            return {"started": False}
        audit = pick_chain.audit(nba_paper.load_ledger(), path)
        checks = pick_chain.check_published(path, DIGESTS)
    return {
        "started": True, "intact": verified.intact, "entries": verified.entries,
        "imported": verified.imported, "first_at": verified.first_at, "head": verified.head,
        "rows": audit.rows, "matched": audit.matched, "clean": audit.clean,
        "published": [{"date": d, "entry": n, "ok": ok} for d, n, ok in checks],
        "problems": (verified.problems + audit.problems)[:5],
    }


def _models(ledger: pd.DataFrame) -> list[dict]:
    out = []
    for version in sorted(ledger["model_version"].dropna().unique(), reverse=True):
        picks = nba_paper.summary(ledger, model_version=version)
        accuracy = nba_paper.calibration_summary(ledger, model_version=version)
        bins = nba_record.calibration_bins(ledger, version)
        out.append({
            "id": version, "name": service.model_name(version),
            "short": service.model_short(version),
            "record": picks["record"], "picks": picks["picks"], "settled": picks["settled"],
            "units": service._num(picks["units"]), "roi_pct": service._num(picks["roi_pct"], 1),
            "verdict": _plain(nba_record.verdict(accuracy["brier_model"],
                                                 accuracy["brier_market"], accuracy["n"])),
            "calibration": [{"bucket": r["Model chance"], "lines": int(r["Lines"]),
                             "model": service._num(r["Model said"], 1),
                             "market": service._num(r["Market said"], 1),
                             "actual": service._num(r["Actually happened"], 1)}
                            for r in bins.to_dict("records")],
        })
    return out


def _gaps() -> dict | None:
    log = gap_log.load()
    if log.empty:
        return None
    s = gap_log.summary(log)
    pick = lambda part: {"logged": s[part].get("logged"), "record": s[part]["record"],  # noqa: E731
                         "units": service._num(s[part]["units"])}
    return {"all": pick("all"), "exact": pick("exact"), "estimated": pick("estimated")}


def _clv(ledger: pd.DataFrame) -> list[dict]:
    result = []
    for book, name in BOOKS:
        facts = nba_paper.summary(ledger, book=book)
        if facts["clv_novig_n"]:
            result.append({"book": book, "name": name, "measured": facts["clv_novig_n"],
                           "avg_pct": service._num(facts["avg_clv_novig_pct"], 1),
                           "beat_pct": service._num(facts["beat_fair_close_pct"], 0)})
    return result


def by_book(ledger: pd.DataFrame) -> list[dict]:
    """Every book's picks split by stat, all models together. Kept apart because a long-shot
    Kalshi ladder and a FanDuel main line are different bets, and mixing them hides both."""
    out = []
    for book, name in BOOKS:
        rows = []
        for stat in sorted(ledger.loc[ledger["book"] == book, "stat"].dropna().unique()):
            s = nba_paper.summary(ledger, stat=stat, book=book)
            if s["settled"]:
                rows.append({"stat": stat, "record": s["record"], "settled": s["settled"],
                             "units": service._num(s["units"]),
                             "roi_pct": service._num(s["roi_pct"], 1)})
        if rows:
            out.append({"book": book, "name": name, "stats": rows})
    return out


def _running(locked: pd.DataFrame) -> list[dict]:
    running = nba_record.cumulative_units(locked)
    return [{"day": r["Game day"], "model": r["Model"], "units": service._num(r["Units"])}
            for r in running.to_dict("records")]


def _days(locked: pd.DataFrame) -> list[dict]:
    daily = nba_record.daily_results(locked)
    return [{"day": r["Game day"], "model": r["Model"], "picks": int(r["Picks"]),
             "graded": int(r["Graded"]), "record": r["Record"], "units": service._num(r["Units"])}
            for r in daily.to_dict("records")]


def _log(locked: pd.DataFrame) -> list[dict]:
    recent = locked.sort_values("Locked", ascending=False).head(LOG_ROWS)
    return [{"day": r["Game day"], "player": r["Player"], "bet": r["Bet"],
             "odds": None if pd.isna(r["Odds"]) else int(r["Odds"]), "model": r["model_version"],
             "locked": _time(r["Locked"]), "lead": nba_record.lead_label(r["Min before tip"]),
             "result": None if pd.isna(r["Result"]) else r["Result"],
             "units": service._num(r["Units"])}
            for r in recent.to_dict("records")]


def scorecard() -> dict:
    """Every model against the market's own chance; worked out again only when the ledger
    changes (the nightly settle), since it reads every settled line."""
    def build() -> dict:
        card = model_scorecard.scorecard(service.load_ledger())
        for row in card["rows"]:
            row["model_name"] = service.model_short(row["model"])
        return card
    return service.by_file("scorecard", (nba_paper.LEDGER_PATH,), build)


def record() -> dict:
    def build() -> dict:
        everything = service.load_ledger()
        ledger = nba_paper.scope(everything, book=nba_paper.DEFAULT_BOOK,
                           stat=nba_paper.DEFAULT_STAT)
        if everything.empty:
            return {"empty": True}
        locked = nba_record.locked_picks(ledger)
        report = nba_record.integrity(ledger)
        alt = nba_alt.summary(service.load_alt())
        return {
            "empty": False,
            "integrity": {"picks": report["picks"], "graded": report["graded"],
                          "after_tip": report["after_tip"],
                          "first_lock": _time(report["first_lock"]),
                          "last_lock": _time(report["last_lock"])},
            "suggestions": suggested_record.summary(),
            "spread_trial": spread_trial.summary(),
            "chain": chain(), "clv": _clv(everything), "gaps": _gaps(),
            "by_book": by_book(everything),
            "miss_report": [{**row, "model_name": service.model_short(row["model"])}
                            for row in miss_report.record_breakdown(everything)],
            "models": _models(ledger),
            "scorecard": scorecard(),
            "alt": {"picks": alt["picks"], "settled": alt["settled"], "record": alt["record"]},
            "running": _running(locked), "days": _days(locked), "log": _log(locked),
            "built_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        }
    return service.cached(("record",), build, 120, stale_ok=True)
