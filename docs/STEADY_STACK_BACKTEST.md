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
  95% are left out. The legs most likely to hit come first (steadiest, then safest price).
- **Limits:** up to three stats a player and eight legs a game. These caps only stop one game
  from taking over; the order is what picks the legs.
- **Price:** bought at Kalshi's ask from the last hour before tip-off, plus Kalshi's fee on
  each leg.

Markets are points, rebounds, assists and threes: 45,531 settled markets matched to a box
score.

## All four stats

| Legs | Nights | Won | Price said | Pays | Leg price | Leg hit | Return | 95% interval |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 3 | 130 | 88% | 85% | 1.2x | 94.6¢ | 95.4% | +4% | -4% to +10% |
| 5 | 126 | 75% | 74% | 1.3x | 94.0¢ | 93.3% | -0% | -12% to +10% |
| 8 | 116 | 60% | 59% | 1.7x | 93.5¢ | 93.1% | +1% | -16% to +18% |
| 10 | 112 | 52% | 51% | 2.0x | 93.3¢ | 92.9% | +1% | -20% to +21% |
| 15 | 101 | 28% | 34% | 3.2x | 92.8¢ | 92.3% | -22% | -50% to +9% |
| 18 | 89 | 19% | 27% | 4.0x | 92.6¢ | 92.3% | -40% | -70% to -8% |
| 20 | 83 | 13% | 23% | 4.6x | 92.5¢ | 91.2% | -51% | -84% to -12% |

"Price said" is the product of the legs' asks: the chance the price gave the slip. "Pays" is
the median total return per $1 when the slip hits.

**The earlier caps.** The first version allowed one leg a player and two a game. With so few
legs a game it had to reach further down the list for big stacks, and it did worse:

| Legs | Nights | Won | Return | 95% interval |
|---:|---:|---:|---:|---:|
| 3 | 128 | 87% | +2% | -6% to +9% |
| 5 | 118 | 75% | -1% | -12% to +10% |
| 8 | 100 | 55% | -10% | -28% to +8% |
| 10 | 81 | 41% | -20% | -43% to +5% |
| 15 | 35 | 26% | -33% | -74% to +13% |

## One stat at a time

| Stat | Legs | Nights | Won | Price said | Return | 95% interval |
|---|---:|---:|---:|---:|---:|---:|
| Points | 3 | 106 | 67% | 69% | -6% | -19% to +7% |
| Points | 5 | 83 | 47% | 53% | -11% | -33% to +13% |
| Points | 8 | 43 | 26% | 33% | -12% | -62% to +49% |
| Points | 10 | 24 | 12% | 24% | -58% | -109% to +1% |
| Rebounds | 3 | 119 | 81% | 84% | -5% | -14% to +3% |
| Rebounds | 5 | 107 | 72% | 73% | -3% | -16% to +8% |
| Rebounds | 8 | 84 | 60% | 59% | -5% | -23% to +13% |
| Rebounds | 10 | 66 | 47% | 50% | -7% | -35% to +20% |
| Rebounds | 15 | 31 | 23% | 40% | -55% | -86% to -17% |
| Assists | 3 | 109 | 82% | 83% | -2% | -11% to +7% |
| Assists | 5 | 83 | 61% | 71% | -16% | -32% to -1% |
| Assists | 8 | 56 | 52% | 55% | -4% | -32% to +25% |
| Assists | 10 | 39 | 46% | 48% | -7% | -42% to +27% |
| Threes | 3 | 82 | 72% | 78% | -9% | -21% to +3% |
| Threes | 5 | 69 | 59% | 63% | -9% | -28% to +9% |
| Threes | 8 | 37 | 43% | 45% | -3% | -41% to +37% |
| Threes | 10 | 16 | 19% | 40% | -68% | -106% to -27% |

(Assists at 15 legs won +66% on 21 nights, with an interval from -17% to +156%: too few nights
to read.)

## What it says

- **A steady leg is priced as one.** Across all four stats, legs that cost about 93 cents hit
  about 93% of the time. Consistency is real, but the price already knows about it.
- **Mixing stats is what keeps the legs steady.** Rebounds and assists give the safest legs;
  a stack of one stat runs out of them and reaches for weaker ones. All four stats together,
  several from one player, did best.
- **Up to 10 legs comes out about even; past that it loses.** At 15 legs the slips lost 22%,
  at 18 legs 40% and at 20 legs 51%, the last two with intervals wholly below zero. Each extra
  leg adds the cut again, and past about 10 the stack also reaches for legs that hit less
  often than their price said.
- **No size is shown to make money.** The intervals from 3 to 10 legs include zero both ways.
- **Big payouts take many legs.** Steady legs near 93 cents pay little each. An 18-leg stack
  paid about 4 times the stake when it hit, about one night in five.

So the Steady stack is offered as the slip people build by hand, made faster and labelled
with what it costs, at 3, 5, 8, 10 and 15 legs. It is not offered as an edge.

## Does leaving out short games help?

A player who left a game early, or sat in a blowout, misses his number for a reason that
says little about tonight. Counting only games where he played at least 60% of his usual
minutes (with at least 15 such games in his last 20) was tested the same way:

| Rule | Qualifying legs | Hit | Price | 3 legs | 5 legs | 8 legs | 10 legs |
|---|---:|---:|---:|---:|---:|---:|---:|
| Last 20 games | 4,197 | 89.1% | 90.2¢ | +4% | -0% | +1% | +1% |
| Full-minute games only | 4,090 | 88.8% | 90.1¢ | +1% | +1% | +1% | +2% |

No better: the legs it picks hit no more often, so the app keeps the plain last-20 rule.

## Is 18 of 20 too strict?

The same season, each leg priced at Kalshi's ask plus the taker fee, stacks built the app's
way (steadiest first, three a player, eight a game). Return per slip, 95% interval in brackets;
"nights" counts the nights with enough legs for a 10-leg stack, out of 136.

| Needs | Legs a night | Hit | 3 legs | 5 legs | 8 legs | 10 legs | Nights (10) |
|---|---:|---:|---:|---:|---:|---:|---:|
| 18 of 20 | 22.2 | 86.5% | +0% | -9% | -15% | -22% (-50%..+7%) | 98 |
| 17 of 20 | 34.8 | 84.2% | +2% | -7% | -17% | -21% (-48%..+7%) | 114 |
| 16 of 20 | 48.4 | 81.7% | -1% | -6% | -15% | -32% (-58%..-6%) | 121 |
| 17 of 20, priced 90-95% | 12.9 | 92.3% | +3% | +3% | +3% | +3% (-19%..+27%) | 77 |

17 of 20 did as well as 18 and finds about half again as many legs, so more nights have a full
stack. 16 of 20 starts to cost at 10 legs. The app now needs 17 of 20. Keeping only legs
priced 90-95% did best but leaves fewer legs, so it is not the default. Every interval but
one includes zero.

## Limits

- **Single legs only.** Kalshi prices its own multi-leg combos separately. These slips are
  priced as the product of single-leg asks, which may differ from a combo quote.
- **No team bets.** Game-winner markets are not in the archive.
- **A little missing data.** 104 of 46,361 price histories failed to download and are left out.
- **One season.** These are 2025-26 markets only.
