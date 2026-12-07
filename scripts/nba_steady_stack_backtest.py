"""Steady stacks across points, rebounds, assists and threes on last season's Kalshi markets.

The app's rule: legs reached in 90%+ of the player's last 20 games, priced 95% or less, steadiest
then safest, one a player and stat, up to three a player and eight a game, bought each night at the ask plus Kalshi's fee per leg.
Needs the archive from scripts/kalshi_history_download.py for each series. Results are in
docs/STEADY_STACK_BACKTEST.md.

Usage:  python scripts/nba_steady_stack_backtest.py [KXNBAPTS KXNBAREB ...]
"""
import datetime as dt
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
import nba_kalshi_backtest as bt  # noqa: E402
from edgefinder.data import kalshi_history as kh, nba_stats  # noqa: E402

COLUMN = {"points": "pts", "rebounds": "reb", "assists": "ast", "threes": "fg3m"}
SERIES = {"KXNBAPTS": "points", "KXNBAREB": "rebounds", "KXNBAAST": "assists", "KXNBA3PT": "threes"}
only = sys.argv[1:]   # optional: limit to these series
PER_PLAYER, PER_GAME = 3, 8   # the app's caps (nba_parlay.STEADY_STACK_PER_PLAYER / _PER_GAME)

games = pd.concat([nba_stats.load_season(s, today=dt.date.today()) for s in bt.base.SEASONS], ignore_index=True)
games = games.sort_values(["player_id", "game_date"]).reset_index(drop=True)
games["date"] = games["game_date"].dt.strftime("%Y-%m-%d")
games["key"] = games["player_name"].map(bt.name_key)
unique = games.groupby(["date", "key"]).filter(lambda g: len(g) == 1)

frames = []
for series, stat in SERIES.items():
    if only and series not in only:
        continue
    if not (bt.DATA / f"{series}_candles.jsonl").exists():
        continue
    bt.SERIES = series
    markets, counts = bt.load_markets()
    rows = markets.merge(unique[["date", "key", "player_id", "game_id", COLUMN[stat]]],
                         left_on=["game_date", "key"], right_on=["date", "key"], how="inner")
    rows = rows[(rows[COLUMN[stat]] >= rows["threshold"]) == (rows["hit"] == 1)]
    rates = []
    for number in sorted(rows["threshold"].unique()):
        reached = (games[COLUMN[stat]] >= number).astype(float)
        rate = reached.groupby(games["player_id"]).transform(
            lambda s: s.shift().rolling(20, min_periods=20).mean())
        rates.append(games[["player_id", "game_id"]].assign(threshold=number, recent_rate=rate))
    rows = rows.merge(pd.concat(rates), on=["player_id", "game_id", "threshold"], how="left")
    print(f"{stat}: {len(markets):,} quoted, {len(rows):,} matched", flush=True)
    frames.append(rows.assign(stat=stat)[["game_date", "player_id", "game_id", "stat", "threshold",
                                          "hit", "yes_bid", "yes_ask", "mid", "recent_rate"]])
frame = pd.concat(frames, ignore_index=True)
frame = frame[(frame["yes_ask"] > 0) & (frame["yes_ask"] < 1)]
frame.to_csv(ROOT / "data" / "kalshi_history" / "steady_rows.csv", index=False)
rng = np.random.default_rng(7)

def run(pool, legs):
    ret, won, leg_ask, leg_hit, priced = [], [], [], [], []
    for _, night in pool.groupby("game_date"):
        # Steady list rule: per player and stat, the highest number that qualifies
        night = night.sort_values("threshold", ascending=False).drop_duplicates(["player_id", "stat"])
        night = night.sort_values(["recent_rate", "mid"], ascending=False)
        night = night[night.groupby("player_id").cumcount() < PER_PLAYER]
        night = night[night.groupby("game_id").cumcount() < PER_GAME]
        slip = night.head(legs)
        if len(slip) < legs:
            continue
        ask = slip["yes_ask"].to_numpy()
        hit = bool((slip["hit"] == 1).all())
        ret.append((1 / np.prod(ask) - 1 if hit else -1.0) - float(np.sum(kh.taker_fee(ask) / ask)))
        won.append(hit)
        priced.append(np.prod(ask))
        leg_ask += list(ask)
        leg_hit += list(slip["hit"])
    if len(won) < 15:
        return None
    a = np.array(ret)
    lo, hi = np.percentile([a[rng.integers(0, len(a), len(a))].mean() for _ in range(2000)], [2.5, 97.5])
    return {"legs": legs, "nights": len(won), "won": f"{np.mean(won):.0%}", "ask says": f"{np.mean(priced):.0%}",
            "pays": f"{1/np.median(priced):.1f}x", "leg ask": f"{np.mean(leg_ask):.3f}",
            "leg hit": f"{np.mean(leg_hit):.3f}", "return": f"{a.mean():+.0%}", "95%": f"{lo:+.0%} to {hi:+.0%}"}

steady = frame[(frame["recent_rate"] >= 0.9) & (frame["mid"] <= 0.95)]
for label, pool in [("all stats", steady)] + [(s, steady[steady["stat"] == s]) for s in steady["stat"].unique()]:
    out = [r for n in (3, 5, 8, 10, 15, 18, 20) if (r := run(pool, n))]
    print(f"\n## {label} ({len(pool):,} steady markets)")
    if out:
        print(pd.DataFrame(out).to_string(index=False))
