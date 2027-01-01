<p align="center"><img src="assets/logo.svg" alt="Ball Knowledge" width="320"></p>

# Ball Knowledge

[![tests](https://github.com/scottdmorris/edgefinder/actions/workflows/tests.yml/badge.svg)](https://github.com/scottdmorris/edgefinder/actions/workflows/tests.yml)
[![license: PolyForm Noncommercial](https://img.shields.io/badge/license-PolyForm%20Noncommercial-blue)](LICENSE)

NBA player projections and a parlay builder, built to answer one question
honestly: **does a model add anything beyond the market's own price?** Every
line is priced by four competing models, paper-tracked in a tamper-evident
log, and graded against real results before anyone is asked to trust it.

<p align="center">
  <img src="docs/img/parlay.jpg" alt="The parlay builder with suggested slips" width="49%">
  <img src="docs/img/kalshi-list.jpg" alt="Kalshi-style list of every prop" width="49%">
</p>
<p align="center"><sub>Player photos and team logos are replaced with neutral silhouettes in these screenshots.</sub></p>

## The record so far

The model is not claimed to beat the market. It has been tracked live since
2026-11-04, and this is what the record shows (FanDuel points picks, graded
at a flat 1 unit):

<!-- record:start -->
| Model | Graded picks | Record | Units | Beat the closing price |
|---|---:|---:|---:|---:|
| Smartest (`context-v1`) | 791 | 410-381 | -16.03 | 48% of 567 |
| Sharpest (`context-v2`) | 551 | 277-274 | -27.19 | 48% of 385 |
| Simple (`ewma-v1`) | 1056 | 543-513 | -31.75 | 45% of 782 |
| Smarter (`minutes-v1`) | 694 | 356-338 | -20.76 | 47% of 505 |

55 game days graded (2026-11-04 to 2026-12-31), as of 2027-01-01.
<!-- record:end -->

That is still
too little to tell the models apart from a coin flip, and none of them has beaten
the closing price more often than not. The settle job
refreshes this table each morning; the live version is the Record tab.

## What is in it

- **Four models side by side**, each logged under its own version: a rolling
  average, a learned-minutes model, a model that also knows who is out, and a
  fourth that adds shot habits and sizes its uncertainty to each player.
- **Honest evaluation.** Walk-forward and leak-free: a game's own result never
  feeds its own features, and the tests enforce it. Model choices are made on
  one season and scored once on the next.
- **Parlay pricing that knows legs are linked.** Same-game bets are priced with
  a Gaussian copula using correlations measured from three seasons of logs,
  including how one player's points, rebounds and threes move together.
- **Three price sources.** FanDuel and DraftKings lines (one Odds API request
  returns both) and Kalshi's public prediction-market prices, with a source
  switch and a Kalshi-style list. Sportsbook props show the other book's price
  when a comparable pregame quote is available.
- **A tamper-evident record.** Every pick and result is written to an append-only
  hash-chained log, audited against the ledger, with a published fingerprint.
- **Live game center.** Scoreboard, shot chart on the home team's floor, box
  score, timeouts, fouls, and your slip tracked bet by bet.
- **A real web app.** A FastAPI service over the same Python, and a React,
  TypeScript and Tailwind front end that works on a phone: a sportsbook-style
  props list, a slip priced as you build it, a live game center that refreshes
  every 10 seconds, player lookup and the full record.
- **Built to run unattended**, with job heartbeats, retries, and an app notice
  when snapshots fall behind.

## Local Python modeling

Player projections, candidate filtering, parlay suggestions, odds and correlation
calculations run locally in Python. React displays the results through FastAPI.
No OpenAI or Anthropic API key is needed. The optional language-model analyst was
removed; there are no paid LLM calls. Price collection may still require the existing
Odds API key, separately from modeling.

The props screen opens on Points, with Rebounds, Assists and Threes tabs. Choose a
game and player, then an Over/Under price (or Yes/No for Kalshi). Alternate lines
are in each player's line selector. Model comparisons and local suggestions are
collapsed to keep the main list compact. Live games appear as rows; open a game
for its detailed box score and plays.

## How it fits together

```mermaid
flowchart LR
    subgraph Sources
        OA[The Odds API<br>FanDuel and DraftKings lines]
        KA[Kalshi<br>public markets]
        NB[NBA stats and live feed]
        EI[Injury report]
    end
    SN[Snapshot job<br>every 30 min, budgeted] --> M[Four models]
    OA --> SN
    KA --> SN
    NB --> M
    EI --> M
    M --> L[(Paper ledger)]
    L --> C[(Hash-chained log)]
    ST[Settle job<br>9:00 AM] --> L
    ST --> C
    L --> API[FastAPI service]
    NB --> API
    API --> WEB[React web app]
    C --> V[verify_record.py] --> D[record/DIGESTS.md<br>published fingerprint]
```

## Quick start

The main app is the React interface served by FastAPI at **http://localhost:8000**.

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.\scripts\start_app.ps1
```

The launcher installs front-end dependencies if missing, builds the interface, then starts
the server. Run it again after front-end changes. To start an existing build:

```powershell
.venv\Scripts\uvicorn edgefinder.api.app:app --app-dir src --port 8000
```

Then open http://localhost:8000 (the API is documented at
http://localhost:8000/api/docs). For front-end work, `npm run dev` in `web/`
serves the app with hot reload and passes `/api` through to port 8000.

The app only reads files the scheduled jobs
write, so it works without an API key and never spends Odds API requests. To
record live FanDuel lines, get a free key at https://the-odds-api.com (500
requests a month) and put it in `data/odds_api_key.txt` (git-ignored) or the
`ODDS_API_KEY` environment variable. To also archive FanDuel and DraftKings
rebounds, assists and threes lines, get a free PropLine key at https://prop-line.com
(1,000 requests a day) and put it in `data/propline_key.txt` (git-ignored) or the
`PROPLINE_API_KEY` environment variable.

### Create a Kalshi combo from a paper slip

Set `KALSHI_API_KEY_ID` and `KALSHI_PRIVATE_KEY_PATH` in the environment of the
local web server, then restart it. Keep the PEM key outside this repo and its
served files. Kalshi currently requires the `write::trade` scope for combo
market creation. The app uses the key only for the create-market endpoint.
The control is available on localhost after every selection matches an open
Kalshi contract. It opens the confirmed combo market for review. The public
preview exposes only the existing copy and individual market links.

```powershell
.venv\Scripts\python scripts\nba_props_snapshot.py --dry-run   # what is due; spends nothing
.venv\Scripts\python scripts\nba_props_snapshot.py             # one snapshot cycle
.venv\Scripts\python scripts\nba_props_settle.py               # grade picks, print the report
.venv\Scripts\python scripts\verify_record.py                  # check the log and the ledger
.venv\Scripts\python scripts\daily_post.py --preview           # the morning X card, caption and reply, in data\posts
.venv\Scripts\python scripts\tonight_post.py --preview         # the afternoon card of tonight's picks
powershell -ExecutionPolicy Bypass -File scripts\install_nba_tasks.ps1   # schedule both jobs
.venv\Scripts\python -m pytest                                 # about 1,430 tests
```

## The views

- **Parlay.** Every prop for a game day as stacked Points, Rebounds, Assists and
  3-pointer sections, filterable by game, in a list or grid. Suggested slips per
  risk style (each must pay enough to be worth the stake and hold a real leg),
  and a slip that prices the chance it all hits. **Long shot** stacks 8 to 10
  of the likeliest worthwhile legs for a big payout. Last season it lost money
  at real prices ([docs/MANY_LEG_BACKTEST.md](docs/MANY_LEG_BACKTEST.md)), so it
  is tracked on paper, one slip a night.
- **Live.** Scoreboard with a "+3" pop when a team scores, any game's shot
  chart, box score and plays, and your slip tracked while the games are on.
- **Players.** Search a player: averages, recent games, tonight's lines and both
  projections, and how often they have cleared a number.
- **Picks.** Suggested bets and every line next to the
  market's devigged probability.
- **Record.** Whether the log is intact, whether the price moved our way after
  each pick, each model's record, accuracy against the market, and every pick.

## How it works

The full explanation, with a worked example and the limits, is in
[docs/METHODOLOGY.md](docs/METHODOLOGY.md). In short:

- **Budgeted snapshots.** The free Odds API tier is 500 requests a month, so the
  job covers at most 8 games a night: one early snapshot 2.5 to 4 hours before
  tip (the price a pick is made at, after the injury report settles) and one
  inside 90 minutes (a closing-price proxy). A reserve of 50 requests stops it before the quota
  runs out. Kalshi costs nothing, so it is recorded alongside, and so are PropLine's
  FanDuel and DraftKings lines for all four stats (one request a run, archived in
  `data/nba_propline_lines.csv`). FanDuel's rebounds, assists and threes lines are priced
  into the ledger by the rolling-average model, graded and closed like points, and shown
  on the board and in the record's by-book table. FanDuel's points "X+" rungs (20+ and so
  on) also come from that request into the X+ points ledger. Its "X+" rungs for the other stats
  (6+ rebounds and so on) go into a separate paper trial (`data/nba_alt_stats_log.csv`),
  graded nightly and reported only in the settle log; nothing suggests them. The
  published record, the X posts and the slip trials stay FanDuel points only.
- **A projection becomes a chance** through a negative binomial whose spread
  depends on the size of the projection: a 6-point projection is far noisier,
  relative to its size, than a 25-point one. That change improved the log score
  about five times as much as the changes to the projection itself.
- **Chances are blended** 30% model and 70% the market's devigged price in the
  recorded picks, because the raw model is overconfident and a parlay multiplies
  overconfidence. What the board shows uses a weight learned from the live record
  for each book and stat (`scripts/fit_blend_weights.py`). As of 2026-12-04 that
  weight is 0 almost everywhere: the model adds nothing to the market's own price,
  so the board's chances are the market's and stars are rare.
- **The test** is whether a model's accuracy beats the market's own number on
  the same lines, and whether the price moves its way after a pick
  (closing-line value). Nothing is claimed before the record says so.

Measured offline, walk-forward, on 2025-26 after choosing on 2024-25:

| Step | Points error (MAE) |
|---|---:|
| Rolling-average baselines | about 5.2 |
| Learned minutes model | 5.137 |
| Plus who is out, opponent and pace | 5.108 |
| Plus shot habits and a blend | 5.090 |

Small, real gains against past games. They are not evidence of beating a
sportsbook, which needs the live record above.

## Verify the record yourself

The ledger is a spreadsheet, so it is also written to an append-only log where
each entry's SHA-256 fingerprint covers the previous one; changing any past
entry breaks every fingerprint after it. The latest fingerprint is published in
[`record/DIGESTS.md`](record/DIGESTS.md), where the commit time is a witness the
operator does not control.

```powershell
.venv\Scripts\python scripts\verify_record.py    # intact? does the ledger match?
```

Entries marked as imports carry the time they entered the chain, including
rows recovered later from the ledger. The time on an entry comes from the
machine that wrote it. Details are in the methodology document.

## Roadmap

1. **Evidence.** Weeks of settled results, with closing-line value, decide
   whether any model beats the market. Nothing is sold until that is known.
2. **Moneyline and game totals**, which need a team model; same-game bets that
   mix a player with the game's result are not covered yet.
3. **Accounts and hosting.** Needs a real database, a hosted scheduler, and
   licensed data (see below).

## Data and licensing

The code is licensed for noncommercial use (see below). Data and images have
their own terms. [The Odds API](https://the-odds-api.com/terms-and-conditions.html)
and [PropLine](https://prop-line.com/terms) permit certain in-app displays and
restrict redistribution. The NBA stats, live feeds, team logos, and headshots,
Kalshi market data, and ESPN injury reports must each be checked against the
rights you have for the proposed public site.

### Public feedback preview

Once public display rights for the feeds and images on the site are confirmed,
build `web/dist` and set `EDGEFINDER_PUBLIC_PREVIEW=1` on a separate hosted
instance. The visitor API keeps the live views, paper slip estimates, and
record available. Manual odds refreshes, visitor paper-offer writes, and the
interactive API docs are disabled. The preview caps concurrent API requests,
gives each client address a burst of 24 requests that refills at 2 per second,
and rejects slow request bodies. Scheduled collectors still run separately.

Serve the instance behind an HTTPS proxy that sets the client address. Keep
the origin private and trust forwarded headers only from that proxy. The
scheduled Windows server trusts the local Tailscale proxy at `127.0.0.1`. Store
provider keys in the host's secret store, and give the web process read-only
access to the scheduler's data. Verify the health endpoint advertises
`public_preview: true` and smoke-test from outside the hosting network before
sharing a URL. In particular, review the [NBA terms](https://www.nba.com/termsofuse)
and the [Kalshi developer agreement](https://kalshi-public-docs.s3.amazonaws.com/Kalshi-Developer-Agreement.pdf)
before making the current feeds public.

Run a single web worker for live quote sampling. The local app saves recent
moneyline history in `data/nba_live_moneylines.json`. For a hosted preview,
set `EDGEFINDER_LIVE_HISTORY_PATH` to a file on a separate writable volume
to keep the sampled history across restarts with the scheduler data read-only.
Without a separate file, the preview reads the operator’s saved history on
startup and keeps its own samples in memory.

## Does it beat the market? A full-season test

[docs/KALSHI_BACKTEST.md](docs/KALSHI_BACKTEST.md) tests every model on **13,443
settled Kalshi player-points markets from 2025-26** (136 game nights), a season
the models never trained on. Each market uses Kalshi's own bid and ask from the
last hour before tip-off, and the intervals resample whole game nights.

- **On its own, every model is less accurate than Kalshi's price.**
- **Blended 30/70 with Kalshi, the models added a little, early.** Over the
  whole season the blend beats Kalshi's price by a small margin (Brier 0.1837
  vs 0.1846 for the Smarter model). All of that comes from before late
  January, when these markets were new. From January 28 on, the blend and
  Kalshi are tied (a gap of -0.0001, interval -0.0008 to +0.0005).
- **Nothing survives the costs.** Kalshi's spread (4 cents at the median) plus
  its fee is larger than any edge. Betting every 2%+ value rung lost money
  (-12% for the Simple model, mostly on long shots at 20 cents or less). With
  the guardrails the results sit near break-even, with intervals of roughly
  ±15% that include both a profit and a loss.
- **Consistent players are not easy locks.** A player who reached a number in
  90%+ of his last 20 games reached it again 87% of the time, and Kalshi
  charged 88 cents. Those were the least costly bets on the board (-2%, against
  -15% for long shots), and a nightly three-leg slip of them won 74% of the
  time at an average cost of 77 cents.
- **Stacking them doesn't change that.** Across points, rebounds, assists and
  threes, stacks of steady legs came out about even at 3 to 10 legs and lost
  22% at 15 and 40% at 18 ([docs/STEADY_STACK_BACKTEST.md](docs/STEADY_STACK_BACKTEST.md)).
  The app's Steady stack style builds them anyway, labelled with that cost.

So the models are a useful second opinion next to the market, and nothing here
shows they make money.

## An honest note on profit

Sportsbooks price parlays with compounding vig; most parlays are negative
expected value on average. The realistic path to any edge is betting only
positive-EV singles a model finds, sizing small, and judging the model by
closing-line value over a long run, not short-term wins. This project does not
promise a profit and is not betting advice. Never bet money you cannot afford
to lose. Problem gambling help: 1-800-GAMBLER.

## Development

```powershell
.venv\Scripts\python -m pytest
cd web; npm run build      # type-checks the front end, then builds it
```

Layout: `src/edgefinder/betting` (odds, expected value, the negative binomial
and correlated-parlay math), `models` (baselines, minutes, context and shot
models, correlations), `data` (NBA, Kalshi and Odds API clients, job health),
`eval` (walk-forward scoring), `tracking` (ledgers, grading, the pick chain),
`api` (the FastAPI service the web app
reads). The front end is in `web/` (Vite, React, TypeScript, Tailwind): `lib`
for the typed API client, the slip and polling, then `components` and
`screens`. See [CHANGELOG.md](CHANGELOG.md) for what
changed and why.

## License

[PolyForm Noncommercial 1.0.0](LICENSE): free to read, run and learn from, not to
use commercially. Copyright (c) 2026 Scott Morris.
