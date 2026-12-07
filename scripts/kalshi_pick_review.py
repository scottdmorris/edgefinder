"""Where Kalshi picks win and lose: the live paper ledger's settled Kalshi picks broken down by
stat, model, side, price paid and how far the model disagreed with Kalshi, with 95% intervals
from resampling whole nights. Results and the decision they led to: docs/KALSHI_PICK_REVIEW.md.

Usage:  python scripts/kalshi_pick_review.py
"""
import os
from pathlib import Path

import numpy as np
import pandas as pd

os.chdir(Path(__file__).resolve().parents[1])
l = pd.read_csv("data/nba_paper_log.csv", low_memory=False)
l["stat"] = l.stat.fillna("points")
l["book"] = l.book.fillna("fanduel")
k = l[(l.book == "kalshi") & (l.status == "settled") & l.pick_side.notna() & l.pnl_units.notna()].copy()
NAMES = {"ewma-v1": "Simple", "minutes-v1": "Smarter", "context-v1": "Smartest", "context-v2": "Sharpest"}
k["model"] = k.model_version.map(NAMES)
odds = k.pick_odds.astype(float)
k["price"] = np.where(odds < 0, -odds / (-odds + 100), 100 / (odds + 100))
k["model_p"] = np.where(k.pick_side.str.lower() == "over", k.model_p_over, 1 - k.model_p_over)
k["fair_p"] = np.where(k.pick_side.str.lower() == "over", k.fair_p_over, 1 - k.fair_p_over)
k["won"] = (k.result == "win").astype(float)
rng = np.random.default_rng(7)

def ci(d):
    nights = [g.pnl_units.to_numpy() for _, g in d.groupby("game_date")]
    if len(nights) < 5:
        return ""
    draws = [np.concatenate([nights[i] for i in rng.integers(0, len(nights), len(nights))]).mean() for _ in range(1000)]
    lo, hi = np.percentile(draws, [2.5, 97.5])
    return f"{lo:+.0%}..{hi:+.0%}"

def table(d, by):
    rows = []
    for key, g in d.groupby(by, observed=True):
        rows.append({by if isinstance(by, str) else "/".join(by): key, "picks": len(g), "won": f"{g.won.mean():.0%}",
                     "price": f"{g.price.mean():.2f}", "model said": f"{g.model_p.mean():.2f}", "market said": f"{g.fair_p.mean():.2f}",
                     "ROI": f"{g.pnl_units.mean():+.1%}", "95%": ci(g)})
    print(pd.DataFrame(rows).to_string(index=False))
    print()

print(f"Kalshi picks settled: {len(k):,} on {k.game_date.nunique()} nights ({k.game_date.min()} to {k.game_date.max()})\n")
table(k, "stat")
pts = k[k.stat == "points"]
print("## Points, by model")
table(pts, "model")
print("## Points, by side")
table(pts, "pick_side")
pts = pts.assign(band=pd.cut(pts.price, [0, .2, .35, .5, .65, .8, 1], labels=["<20c", "20-35c", "35-50c", "50-65c", "65-80c", "80c+"]))
print("## Points, by price paid")
table(pts, "band")
pts = pts.assign(gap=pd.cut(pts.model_p - pts.fair_p, [-1, .05, .08, .12, 1], labels=["<5pt", "5-8pt", "8-12pt", "12pt+"]))
print("## Points, by how far the model disagreed with Kalshi")
table(pts, "gap")
print("## Points, Smarter by side x price")
table(pts[pts.model == "Smarter"], ["pick_side", "band"])
# calibration: does the model's own probability hold up on its picks?
print("## Calibration on picks (points): model said vs happened, by model")
for m, g in pts.groupby("model"):
    print(f"  {m:9} model {g.model_p.mean():.3f}  Kalshi fair {g.fair_p.mean():.3f}  happened {g.won.mean():.3f}  (n={len(g)})")
# fee/spread: what the price cost vs fair
print(f"\nAverage price paid {pts.price.mean():.3f} vs Kalshi's devigged fair {pts.fair_p.mean():.3f}: {(pts.price-pts.fair_p).mean()*100:+.1f} cents a contract over fair")
print(pts.groupby("game_date").size().describe()[["count","mean","min","max"]].round(1).to_dict())
