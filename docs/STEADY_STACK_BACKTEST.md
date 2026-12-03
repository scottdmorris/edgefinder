# Do stacks of steady legs pay?

The Parlay screen's **Steady stack** style builds slips from legs a player nearly always
reaches: each player's own number, in 18 or more of his last 20 games. Stacking enough of
them gives a big payout from legs that each look close to certain. Before the style was added,
the idea was tested on last season's Kalshi markets. `scripts/nba_steady_stack_backtest.py`
reproduces these tables.

**The test.** Every night of 2025-26 with enough qualifying legs gets one slip of each size,
built with the app's rule:
- **Which legs qualify:** the player reached the number in 90%+ of his previous 20 games (this
  season or last, never the game being priced).
- **Leg choice:** for each player and stat, the highest number that qualifies. Legs priced over
  95% are left out. The steadiest come first, then the safest.
- **Limits:** one leg per player, at most two players per game.
- **Price:** bought at Kalshi's ask from the last hour before tip-off, plus Kalshi's fee on
  each leg.

Markets are points, rebounds, assists and threes: 45,531 settled markets matched to a box
score.

## All four stats

| Legs | Nights | Won | Price said | Profit per $1 if it hits | Leg price | Leg hit | Return | 95% interval |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 3 | 128 | 87% | 85% | +0.2 | 94.5¢ | 94.5% | +2% | -6% to +9% |
| 5 | 118 | 75% | 74% | +0.3 | 94.0¢ | 93.4% | -1% | -12% to +10% |
| 8 | 100 | 55% | 60% | +0.7 | 93.7¢ | 93.1% | -10% | -28% to +8% |
| 10 | 81 | 41% | 52% | +0.9 | 93.5¢ | 92.6% | -20% | -43% to +5% |
| 15 | 35 | 26% | 37% | +1.8 | 93.5¢ | 92.0% | -33% | -74% to +13% |

"Price said" is the product of the legs' asks: the chance the price gave the slip.

## One stat at a time

| Stat | Legs | Nights | Won | Price said | Return | 95% interval |
|---|---:|---:|---:|---:|---:|---:|
| Points | 3 | 105 | 67% | 70% | -7% | -21% to +6% |
| Points | 5 | 77 | 48% | 53% | -10% | -33% to +14% |
| Points | 8 | 31 | 26% | 32% | -7% | -71% to +74% |
| Rebounds | 3 | 118 | 81% | 84% | -5% | -14% to +3% |
| Rebounds | 5 | 104 | 71% | 73% | -6% | -18% to +6% |
| Rebounds | 8 | 65 | 55% | 60% | -13% | -33% to +9% |
| Rebounds | 10 | 40 | 50% | 55% | -10% | -41% to +20% |
| Assists | 3 | 109 | 82% | 83% | -2% | -11% to +7% |
| Assists | 5 | 79 | 61% | 72% | -18% | -33% to -3% |
| Assists | 8 | 47 | 55% | 57% | -3% | -29% to +25% |
| Threes | 3 | 81 | 72% | 78% | -10% | -22% to +3% |
| Threes | 5 | 65 | 65% | 64% | -0% | -20% to +19% |
| Threes | 8 | 29 | 41% | 46% | -15% | -55% to +23% |

## What it says

- **A steady leg is priced as one.** Across all four stats, legs that cost about 94 cents hit
  about 93% of the time. Consistency is real, but the price already knows about it.
- **Each extra leg adds the cut again.** Three legs come out about even. From 8 legs on, the
  slips lose 10% to 33%, and they hit less often than their price said.
- **No size is shown to make money.** Every interval includes zero, and the 15-leg row has only
  35 nights. A 20-leg stack never had enough nights to test.
- **Big payouts take many legs.** Steady legs near 94 cents pay little each. A 15-leg stack paid
  about 2.8 times the stake when it hit. A 26-leg slip like the one that prompted this test is a
  roughly 1-in-14 shot.

So the Steady stack is offered as the slip people build by hand, made faster and labelled
with what it costs. It is not offered as an edge.

## Limits

- **Single legs only.** Kalshi prices its own multi-leg combos separately. These slips are
  priced as the product of single-leg asks, which may differ from a combo quote.
- **No team bets.** Game-winner markets are not in the archive.
- **A little missing data.** 104 of 46,361 price histories failed to download and are left out.
- **One season.** These are 2025-26 markets only.
