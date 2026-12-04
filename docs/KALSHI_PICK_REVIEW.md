# Where do the Kalshi picks lose?

This is a review of the live paper record's Kalshi picks after 27 nights: 7,086 settled picks
from 2026-11-05 to 2026-12-02, about 170 a night across the four models.
`scripts/kalshi_pick_review.py` reproduces it. Every pick is 1 unit at the price recorded. The
intervals resample whole nights.

## By stat

| Stat | Picks | Won | ROI | 95% interval |
|---|---:|---:|---:|---:|
| Points | 4,602 | 49% | -4.4% | -9% to +0% |
| Rebounds | 803 | 51% | +3.7% | -3% to +11% |
| Assists | 740 | 47% | -5.3% | -13% to +2% |
| Threes | 941 | 47% | -2.3% | -11% to +6% |

## The picks are where the model is overconfident

These are points picks. "Model said" and "Kalshi said" are the chance each gave the side that
was picked.

| Model | Picks | Model said | Kalshi said | Happened | ROI | 95% interval |
|---|---:|---:|---:|---:|---:|---:|
| Sharpest | 1,032 | 57.7% | 48.4% | 49.0% | -1.4% | -8% to +5% |
| Simple | 1,226 | 58.9% | 49.1% | 48.6% | -3.6% | -9% to +2% |
| Smarter | 1,159 | 57.8% | 48.2% | 46.7% | -7.8% | -14% to -1% |
| Smartest | 1,185 | 60.0% | 50.2% | 49.7% | -4.4% | -10% to +1% |

A pick exists only where the model disagrees with Kalshi. On those bets Kalshi was right, and
the model was about 9 points too high. The 30/70 blend keeps about 2 of those points, which is
enough to clear the 2% value bar on a bet that was only fairly priced.

Picks where the model disagreed most did not do better:

| Model minus Kalshi | Picks | Won | ROI | 95% interval |
|---|---:|---:|---:|---:|
| Under 5 points | 222 | 32% | -11.1% | -28% to +6% |
| 5 to 8 points | 1,227 | 44% | -5.7% | -13% to +1% |
| 8 to 12 points | 2,048 | 51% | -3.5% | -10% to +3% |
| 12 points or more | 1,105 | 52% | -3.2% | -10% to +4% |

## The losses are in cheap contracts

| Price paid | Picks | Won | ROI | 95% interval |
|---|---:|---:|---:|---:|
| Under 20 cents | 40 | 2% | -80.8% | |
| 20 to 35 cents | 852 | 25% | -19.1% | -31% to -6% |
| 35 to 50 cents | 1,726 | 42% | -0.9% | -10% to +7% |
| 50 to 65 cents | 1,138 | 57% | +0.4% | -8% to +9% |
| 65 to 80 cents | 663 | 73% | +1.1% | -5% to +7% |
| 80 cents or more | 183 | 84% | -1.1% | -13% to +10% |

The season backtest ([KALSHI_BACKTEST.md](KALSHI_BACKTEST.md)) agrees about long shots: Simple
model picks at 20 cents or less lost 25% there. Between 20 and 35 cents it was mixed: -4%, or
about even once the role correction was applied.

## What changed

**From 2026-12-03, a Kalshi pick must cost at least 35 cents** (`nba_paper.KALSHI_MIN_PRICE`).
It joins Kalshi's other guardrails: the model must give the side 35% or more, and the model
and Kalshi must be within 15 points. Rows recorded before that date are left exactly as they
were, so the published record and its hash chain are unchanged. The Record tab's numbers mix
both periods until enough nights pass under the new rule to read them on their own.

What this does not fix: the model is still overconfident where it disagrees with Kalshi, and
picks from 35 cents up are break-even, not winners. The floor stops a clear loss. It does not
create an edge.
