"""Every model against the market, per price source and stat, on the settled paper record.

Accuracy is scored on every settled line a model priced: its chance that the line went over
against the market's own no-vig chance (`fair_p_over`), by Brier score and log loss. A model
"beats the market" only when its log loss is lower. Picks are the sides it chose to bet, one
unit each; their return gets a 95% interval from resampling whole nights, since one night's
games move together.
"""
import numpy as np
import pandas as pd

from . import nba_paper

MIN_LINES = 150            # fewer settled lines than this and a score says little
RESAMPLES = 1000
BOOK_ORDER = {"fanduel": 0, "draftkings": 1, "kalshi": 2}
STAT_ORDER = {"points": 0, "rebounds": 1, "assists": 2, "threes": 3}


def _log_loss(p: np.ndarray, y: np.ndarray) -> float:
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean())


def _night_interval(pnl: np.ndarray, nights: np.ndarray, rng: np.random.Generator) -> tuple[float, float]:
    """A 95% interval for the mean return per pick, resampling nights rather than picks."""
    labels, index = np.unique(nights, return_inverse=True)
    sums = np.bincount(index, weights=pnl, minlength=len(labels))
    counts = np.bincount(index, minlength=len(labels))
    draws = rng.integers(0, len(labels), size=(RESAMPLES, len(labels)))
    means = sums[draws].sum(axis=1) / np.maximum(counts[draws].sum(axis=1), 1)
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def scorecard(ledger: pd.DataFrame, min_lines: int = MIN_LINES, seed: int = 7) -> dict:
    """{"rows": one per book, stat and model with enough settled lines, "through": last night,
    "nights": nights scored, "beat": how many rows beat the market}."""
    if ledger.empty:
        return {"rows": [], "through": None, "nights": 0, "beat": 0}
    frame = ledger.assign(stat=ledger["stat"].fillna(nba_paper.DEFAULT_STAT),
                          book=ledger["book"].fillna(nba_paper.DEFAULT_BOOK))
    settled = frame[frame["status"] == "settled"].dropna(subset=["model_p_over", "fair_p_over", "went_over"])
    if settled.empty:
        return {"rows": [], "through": None, "nights": 0, "beat": 0}
    settled = settled.assign(y=settled["went_over"].astype(str).isin(["1", "1.0", "True"]).astype(float))
    rng = np.random.default_rng(seed)
    rows = []
    for (book, stat, model), group in settled.groupby(["book", "stat", "model_version"]):
        if len(group) < min_lines:
            continue
        model_p = group["model_p_over"].astype(float).to_numpy()
        market_p = group["fair_p_over"].astype(float).to_numpy()
        y = group["y"].to_numpy()
        gap = _log_loss(model_p, y) - _log_loss(market_p, y)
        picks = group[group["pick_side"].notna() & group["pnl_units"].notna()]
        pnl = picks["pnl_units"].astype(float).to_numpy()
        low, high = _night_interval(pnl, picks["game_date"].astype(str).to_numpy(), rng) if len(pnl) else (None, None)
        clv = pd.to_numeric(picks.get("clv_novig_pct", pd.Series(dtype=float)), errors="coerce").dropna()
        rows.append({
            "book": book, "stat": stat, "model": model, "lines": len(group),
            "nights": int(group["game_date"].nunique()),
            "brier_model": round(float(((model_p - y) ** 2).mean()), 4),
            "brier_market": round(float(((market_p - y) ** 2).mean()), 4),
            "log_loss_gap": round(gap, 4), "beats_market": gap < 0,
            "picks": len(pnl),
            "roi_pct": round(100 * float(pnl.mean()), 1) if len(pnl) else None,
            "roi_low_pct": round(100 * low, 1) if low is not None else None,
            "roi_high_pct": round(100 * high, 1) if high is not None else None,
            "clv_pct": round(float(clv.mean()), 2) if len(clv) else None,
        })
    rows.sort(key=lambda r: (BOOK_ORDER.get(r["book"], 9), STAT_ORDER.get(r["stat"], 9), r["log_loss_gap"]))
    return {"rows": rows, "through": str(settled["game_date"].max()),
            "nights": int(settled["game_date"].nunique()), "beat": sum(r["beats_market"] for r in rows)}
