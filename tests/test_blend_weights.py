"""The board's learned blend: one model weight per book and stat, 30% where none is fitted."""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from edgefinder.tracking import nba_paper

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fit_blend_weights as fit  # noqa: E402


def test_missing_pairs_and_files_fall_back_to_thirty_percent(tmp_path, monkeypatch):
    assert nba_paper.model_weight("kalshi", "points") == nba_paper.MODEL_WEIGHT
    path = tmp_path / "weights.json"
    path.write_text(json.dumps({"weights": {"kalshi|points": 0.05}}))
    monkeypatch.setattr(nba_paper, "BLEND_WEIGHTS_PATH", path)
    assert nba_paper.model_weight("kalshi", "points") == 0.05
    assert nba_paper.model_weight("kalshi", "threes") == nba_paper.MODEL_WEIGHT


def test_a_model_that_adds_nothing_gets_no_weight_and_a_useful_one_gets_some():
    rng = np.random.default_rng(3)
    truth = rng.uniform(0.2, 0.8, 4000)
    y = (rng.uniform(size=truth.size) < truth).astype(float)
    market = np.clip(truth + rng.normal(0, 0.02, truth.size), 0.01, 0.99)
    noise = np.clip(truth + rng.normal(0, 0.25, truth.size), 0.01, 0.99)
    assert fit.best_weight(noise, market, y) == 0.0
    noisy_market = np.clip(truth + rng.normal(0, 0.15, truth.size), 0.01, 0.99)
    assert fit.best_weight(truth, noisy_market, y) >= 0.3


def test_the_fit_skips_pairs_with_too_few_rows():
    rows = pd.DataFrame({"book": "kalshi", "stat": "points", "game_date": "2026-11-01",
                         "model_p_over": 0.5, "fair_p_over": 0.5, "y": 1.0}, index=range(10))
    assert fit.fit(rows, np.random.default_rng(0))["weights"] == {}
