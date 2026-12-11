"""The model scorecard: each model's accuracy against the market's own chance, and its picks' return."""

import numpy as np
import pandas as pd

from edgefinder.tracking import model_scorecard, nba_paper


def ledger(model_p: float, market_p: float, n: int = 200, model: str = "context-v2", book: str = "fanduel",
           seed: int = 1) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    truth = rng.random(n) < 0.6                               # lines go over 60% of the time
    rows = [{c: None for c in nba_paper.COLUMNS} | {
        "game_date": f"2026-11-{1 + i % 20:02d}", "status": "settled", "model_version": model, "book": book,
        "stat": "points", "model_p_over": model_p, "fair_p_over": market_p, "went_over": "1" if over else "0",
        "pick_side": "over", "pnl_units": 0.9 if over else -1.0, "clv_novig_pct": -4.5}
        for i, over in enumerate(truth)]
    return pd.DataFrame(rows, columns=nba_paper.COLUMNS)


def test_a_model_closer_to_the_truth_than_the_market_beats_it_and_one_further_off_does_not():
    card = model_scorecard.scorecard(pd.concat([ledger(.6, .5), ledger(.3, .5, model="ewma-v1")]))
    rows = {r["model"]: r for r in card["rows"]}
    assert rows["context-v2"]["beats_market"] and not rows["ewma-v1"]["beats_market"]
    assert rows["context-v2"]["log_loss_gap"] < 0 < rows["ewma-v1"]["log_loss_gap"]
    assert card["beat"] == 1 and card["nights"] == 20


def test_returns_get_a_range_from_whole_nights_and_the_fair_close_is_averaged():
    [row] = model_scorecard.scorecard(ledger(.6, .5))["rows"]
    assert row["roi_low_pct"] <= row["roi_pct"] <= row["roi_high_pct"]
    assert row["picks"] == 200 and row["clv_pct"] == -4.5


def test_too_few_lines_are_not_scored_and_an_empty_ledger_is_handled():
    assert model_scorecard.scorecard(ledger(.6, .5, n=100))["rows"] == []
    assert model_scorecard.scorecard(pd.DataFrame(columns=nba_paper.COLUMNS)) == {
        "rows": [], "through": None, "nights": 0, "beat": 0}


def test_rows_run_fanduel_then_draftkings_then_kalshi():
    card = model_scorecard.scorecard(pd.concat([ledger(.6, .5, book="kalshi"), ledger(.6, .5, book="fanduel")]))
    assert [r["book"] for r in card["rows"]] == ["fanduel", "kalshi"]
