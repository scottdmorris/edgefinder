"""Learn how much of each book's and stat's chance should come from the model.

The board, the paper ledger and the X+ ledgers blend the model with the market's no-vig
chance: weight * model + (1 - weight) * market. This fits that weight on the settled paper
record, for each book and stat with enough rows, by the lowest log loss on a 0.05 grid from 0
to 0.5. Every model's rows count (they price the same markets), and nights are resampled to
show how sure the fit is. Pairs with too few rows keep the 30% fallback.

Writes src/edgefinder/models/blend_weights.json. Re-run it as the record grows.

Usage:  python scripts/fit_blend_weights.py [--dry-run]
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from edgefinder.tracking import nba_paper  # noqa: E402

GRID = np.round(np.arange(0, 0.501, 0.05), 2)
MIN_ROWS = 300
RESAMPLES = 200


def log_loss(p: np.ndarray, y: np.ndarray) -> float:
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean())


def best_weight(model: np.ndarray, market: np.ndarray, y: np.ndarray) -> float:
    return float(GRID[int(np.argmin([log_loss(w * model + (1 - w) * market, y) for w in GRID]))])


def settled(ledger: pd.DataFrame) -> pd.DataFrame:
    rows = ledger.dropna(subset=["model_p_over", "fair_p_over", "went_over"]).copy()
    rows["y"] = rows["went_over"].astype(str).isin(["1", "1.0", "True"]).astype(float)
    rows["stat"] = rows["stat"].fillna("points")
    rows["book"] = rows["book"].fillna("fanduel")
    return rows


def fit(rows: pd.DataFrame, rng: np.random.Generator) -> dict:
    weights, detail = {}, {}
    for (book, stat), group in rows.groupby(["book", "stat"]):
        if len(group) < MIN_ROWS:
            continue
        model, market, y = (group[c].to_numpy(float) for c in ("model_p_over", "fair_p_over", "y"))
        weight = best_weight(model, market, y)
        days = group["game_date"].unique()
        boots = []
        for _ in range(RESAMPLES):
            keep = group["game_date"].isin(rng.choice(days, len(days))).to_numpy()
            boots.append(best_weight(model[keep], market[keep], y[keep]))
        weights[f"{book}|{stat}"] = weight
        detail[f"{book}|{stat}"] = {"rows": len(group), "nights": len(days),
                                    "interval_90": [float(np.percentile(boots, 5)),
                                                    float(np.percentile(boots, 95))]}
    return {"fitted_at": dt.date.today().isoformat(), "fallback": nba_paper.MODEL_WEIGHT,
            "through": str(rows["game_date"].max()), "weights": weights, "detail": detail}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    result = fit(settled(nba_paper.load_ledger()), np.random.default_rng(7))
    for key, weight in result["weights"].items():
        d = result["detail"][key]
        print(f"{key:20} weight {weight:.2f}  (90%: {d['interval_90'][0]:.2f}-{d['interval_90'][1]:.2f})"
              f"  {d['rows']:,} rows, {d['nights']} nights")
    if not args.dry_run:
        nba_paper.BLEND_WEIGHTS_PATH.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {nba_paper.BLEND_WEIGHTS_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
