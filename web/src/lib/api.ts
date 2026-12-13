// Typed access to the Ball Knowledge API (src/edgefinder/api). Every number here comes from the
// Python side; the front end only shows it.

export type QuoteQuality = {
  eligible: boolean; warnings: string[]; history_games: number; recent_hit_pct: number | null
  historical_low: number | null; historical_high: number | null; price_at: string | null
  price_age_minutes: number | null; injuries: string
  /** tonight's injury-report status ("OUT", "DAY-TO-DAY"…), null when not listed */
  injury?: string | null
}
export type BookComparison = { book: string; line: number; odds: number; fetched_at: string;
  stale: boolean; same_line: boolean; better_payout: boolean }
export type LineCounts = { over: number; under: number; pushes: number }
export type PropHistory = Record<'last5' | 'last10' | 'last20' | 'season', LineCounts>
export type SuggestionFacts = { offered: number; graded: number; wins: number; losses: number;
  pending: number; void: number; units: number; hit_pct: number | null; roi_pct: number | null;
  brier: number | null; market_brier: number | null; calibration_n: number; game_days: number }
export type LineupContext = {
  teammate: string; with_avg: number; without_avg: number; with_games: number; without_games: number
}
export type Leg = {
  quality?: QuoteQuality | null
  comparisons?: BookComparison[]
  id: number
  player: string
  player_id: number
  /** the player's team code from the game logs; null when he has none yet */
  team?: string | null
  photo: string
  game: string
  game_short: string
  game_date?: string
  stat: string
  stat_label: string
  side: string // "Over", "Under" or "25+"
  line: number
  bet: string
  odds: number
  model_pct: number | null
  market_pct: number | null
  chance_pct: number | null
  ev_pct: number | null
  projection?: number | null
  projection_model?: string
  /** the chosen model's own tracked pick: the bets its published record counts */
  pick?: boolean
  starred?: boolean
  /** the model's own pick, kept when `pick` is turned into "starred" for display */
  model_pick?: boolean
  /** how the leg is suggested: model and price agree, price only, model only */
  signal?: 'both' | 'price' | 'model' | null
  /** % the book pays over the other books' no-vig price, when the price screen flagged it */
  price_edge?: number | null
  fair_pct?: number | null
  average: { season: number | null; last10: number | null } | null
  minutes_last10?: number | null
  lineup_context?: LineupContext
  /** Actual results for up to ten games before this quote's game day, oldest first. */
  trend?: number[]
  /** how often this exact bet won in the player's last games */
  recent?: { hits: number; games: number } | null
}

export type Gap = {
  leg_id: number | null
  player: string
  player_id: number
  photo: string
  game_short: string
  bet: string
  odds: number
  edge_pct: number
  price_pct: number
  reference: string
  reference_pct: number
  estimated: boolean
}

// A leg the player has reached in nearly all of his recent games, with what it costs.

export type Steady = {
  leg_id: number
  player: string
  player_id: number
  photo: string
  game: string
  game_short: string
  stat: string
  bet: string
  threshold: number
  odds: number
  hits: number
  games: number
  hit_pct: number
  price_pct: number
}

/** A game on the board, listed like a sportsbook: tip-off time (UTC ISO), each side's code
 * and logo, and how many players have props. */
export type BoardGame = {
  game: string; short: string; tip?: string | null
  close_at?: string | null
  /** tipped off: its pregame prices can no longer be bet */
  started?: boolean
  away?: string; home?: string; away_logo?: string; home_logo?: string; players?: number
  lineup_notes?: { team: string; name: string; status: string; detail: string }[]
  /** the latest moneyline, null until one is archived; display only, never in the record */
  moneyline?: Moneyline | null
}

/** A game's moneyline; the win chances are the market's, with the book's margin removed. */
export type Moneyline = {
  book: string; away_odds: number; home_odds: number; away_pct: number; home_pct: number; as_of: string
}

export type BoardSlate = {
  date: string
  day_label: string
  days: { date: string; label: string }[]
  book: string
  books: { id: string; name: string }[]
  model: string
  /** the recommended model first; `record` is its graded points record on this price source */
  models: { id: string; short: string; name: string; record?: string | null; settled?: number; recommended?: boolean }[]
  games: BoardGame[]
  styles: string[]
  default_style: string
}
export type Board = BoardSlate & {
  summary: { games: number; props: number; gaps?: number }
  legs: Leg[]
  gaps?: Gap[]
  steady?: Steady[]
  /** each stat's settled X+ picks on FanDuel's rungs, by the model whose X+ legs are shown */
  x_plus_record?: Record<string, XPlusRecord>
  /** Model, Price and Both picks graded over the same days */
  signal_record?: SignalRecord
}
export type SignalGroup = { wins: number; losses: number; units: number; roi_pct: number | null; pending: number }
export type SignalRecord = {
  since: string | null; model_name: string
  both: SignalGroup | null; price: SignalGroup | null; model: SignalGroup | null
}
export type XPlusRecord = { model: string; wins: number; losses: number; units: number; roi_pct: number }

export type Idea = { legs: number[]; chance_pct: number; pays: number; ev_pct: number;
  no_modeled_edge?: boolean
  tracked_id?: string | null; break_even_pct?: number; price_basis?: string
  offer_key?: string | null
  /** built from the starred legs only (the board's ★), not the whole slate */
  from_stars?: boolean
  /** "value": every leg beats its price; "likeliest": no leg did, so the likeliest slip at the style's bar */
  basis?: 'value' | 'likeliest' }
export type OpeningIdeas = { market: Market; ideas: Idea[]; legs: Leg[] }

export type SlipPrice = {
  legs: number
  chance_pct?: number
  one_in?: string
  independent_pct?: number
  decimal?: number
  fair_american?: number
  ev_pct?: number
  verdict?: string
  stake?: number
  to_win?: number
  total_return?: number
  expected?: number
}

export type Health = {
  public_preview?: boolean
  snapshot: { level: string; text: string }
  settle: { level: string; text: string }
}

export type Market = { date?: string; book?: string; model?: string }
export type HandoffBook = 'kalshi' | 'fanduel'
export type SlipHandoffLinks = {
  markets: Partial<Record<number, { ticker?: string; outcome?: 'Yes' | 'No'; url: string }>>
  partial: boolean
  slip_url?: string | null
  combo_creation_available?: boolean
}
export type KalshiCombo = { ticker: string; legs: number; url: string }

// ---- live -----------------------------------------------------------------------------------------

export type Side = {
  team: string
  logo: string
  color: string
  score: number
  timeouts: number
  bonus: boolean
  fouls: number | null
}

export type GameCard = {
  id: string
  state: 'upcoming' | 'live' | 'final'
  status: string
  tip?: string | null
  received_at?: string
  detail_received_at?: string | null
  detail_available?: boolean
  /** "ORL on a 9-2 run" while one team is heavily outscoring the other; empty otherwise */
  run?: string
  away: Side
  home: Side
}

export type MoneylinePoint = {
  at: string; live: boolean; away_odds: number; home_odds: number; away_pct: number; home_pct: number
}

export type InPlayProp = {
  player: string; player_id: string | number | null; stat: string; line: number
  over_odds: number | null; under_odds: number | null
}

export type GameMarkets = {
  checked_at: string | null
  books: { book: string; points: MoneylinePoint[]; moneyline_open: boolean; props: InPlayProp[] }[]
}

export type Shot = {
  n: number
  team: string
  x: number
  y: number
  made: boolean
  three: boolean
  period: number
  period_label: string
  text: string
}

export type BoxRow = {
  id: number
  photo: string
  on_court: boolean
  Player: string
  Min: number
  Pts: number
  Reb: number
  Ast: number
  FG: string
  '3PT': string
  FT: string
  Stl: number
  Blk: number
  TO: number
  PF: number
  '+/-': string
}

export type Play = { order: number; period: string; clock: string; team: string; text: string; score: string }

export type GameDetail = GameCard & {
  detail: null | {
    quarters: { columns: string[]; rows: { team: string; values: number[] }[] }
    shots: Shot[]
    compare: { label: string; away_text: string; home_text: string; away_share: number; ahead: string }[]
    leaders: { id: number; name: string; photo: string; team: string; stat: string; value: number }[]
    plays: Play[]
    box: Record<string, { starters: BoxRow[]; bench: BoxRow[] }>
    foul_trouble: { name: string; fouls: number; team: string }[]
  }
}

export type TrackedLeg = {
  id: number
  game_id?: string | null
  game_state?: 'upcoming' | 'live' | 'final' | null
  player: string
  bet: string
  photo: string
  status: string
  have: number | null
  target: number
  progress: number
  detail: string
  game: string
  /** why the player may be done for the night: fouled out, ejected, or a long stretch off the floor */
  alert?: string
}

export type Tracked = { status: string; legs: TrackedLeg[] }

/** One of tonight's trial slips, recorded before tip-off, tracked like a saved slip. */
export type SuggestedLive = {
  id: string; trial: string; style: string; book: string; book_name: string
  legs_count: number; pays: number; chance_pct: number
  tracked: Tracked | null; error: string | null
}

// ---- record ---------------------------------------------------------------------------------------

export type ModelRecord = {
  id: string
  name: string
  short: string
  record: string
  picks: number
  settled: number
  units: number
  roi_pct: number
  verdict: string
  calibration: { bucket: string; lines: number; model: number; market: number; actual: number }[]
}

type GapPart = { logged: number; record: string; units: number }

export type MissMetrics = {
  n: number; win_pct: number; break_even_pct: number | null; units: number | null
  roi_pct: number | null; miss: number | null
}

export type MissReportRow = MissMetrics & {
  book: string; stat: string; model: string; model_name: string
  sides: Record<string, MissMetrics>; prices: Record<string, MissMetrics>
  disagreement: { n: number; share: number; plus_minus: number } | null
}

export type SpreadTrialData = {
  wins: number; losses: number; pushes: number; pending: number; graded: number
  hit_pct: number | null; roi_pct: number | null; units: number
  recent: {
    event_id: string; away: string; home: string; locked_at: string
    model_away: number; model_home: number; model_margin: number; gap: number
    side: 'away' | 'home'; line: number; odds: number; result: 'win' | 'loss' | 'push' | 'pending'
  }[]
}

export type ScorecardRow = {
  book: string; stat: string; model: string; model_name: string; lines: number; nights: number
  brier_model: number; brier_market: number; log_loss_gap: number; beats_market: boolean
  picks: number; roi_pct: number | null; roi_low_pct: number | null; roi_high_pct: number | null; clv_pct: number | null
}
export type Scorecard = { rows: ScorecardRow[]; through: string | null; nights: number; beat: number }

export type RecordData = {
  scorecard?: Scorecard
  miss_report?: MissReportRow[]
  spread_trial?: SpreadTrialData
  suggestions?: { offered: SuggestionFacts; experiment: SuggestionFacts; long_shot?: SuggestionFacts;
    steady?: (SuggestionFacts & { id: string; book: string; legs: number })[];
    long_shot_previous?: SuggestionFacts | null; long_shot_protocol?: { id: string }
    long_shot_previous_protocol?: { id: string } | null;
    protocol: { id: string; review_after_slips: number; review_after_game_days: number } }
  empty: boolean
  integrity: { picks: number; graded: number; after_tip: number; first_lock: string | null; last_lock: string | null }
  chain: {
    started: boolean
    pending_commit?: boolean
    intact?: boolean
    entries?: number
    imported?: number
    first_at?: string
    head?: string
    rows?: number
    matched?: number
    clean?: boolean
    published?: { date: string; entry: number; ok: boolean }[]
    problems?: string[]
  }
  clv: { book: string; name: string; measured: number; avg_pct: number; beat_pct: number }[]
  gaps: null | { all: GapPart; exact: GapPart; estimated: GapPart }
  by_book: { book: string; name: string; stats: { stat: string; record: string; settled: number; units: number; roi_pct: number }[] }[]
  models: ModelRecord[]
  alt: { picks: number; settled: number; record: string }
  running: { day: string; model: string; units: number }[]
  days: { day: string; model: string; picks: number; graded: number; record: string; units: number }[]
  log: { day: string; player: string; bet: string; odds: number | null; model: string; locked: string | null; lead: string; result: string | null; units: number | null }[]
}

// ---- players and picks ----------------------------------------------------------------------------

export type PlayerOption = { id: number; name: string; team: string; plain: string }

export type TeamOption = { code: string; name: string; logo: string; plain: string }

export type TeammateSplit = {
  id: number
  name: string
  photo: string
  games_with: number
  games_without: number
  pts_with: number
  pts_without: number
  min_with: number
  min_without: number
}

export type PropStat = 'pts' | 'reb' | 'ast' | 'fg3m'
/** A per-game number and its league rank (for "allowed", 1 = gives up the most). */
export type RankedValue = { value: number; rank: number }

export type MatchupSide = {
  code: string
  name: string
  logo: string
  color: string
  record: string
  ppg: number
  opp_ppg: number
  ortg_rank: number
  drtg_rank: number
  pace_rank: number
  net_rank: number
  allowed: Record<PropStat, RankedValue>
}

export type RosterPlayer = {
  id: number; name: string; photo: string; games: number; minutes: number; last5_min: number
  status: string | null; pts: number; reb: number; ast: number; fg3m: number
}

export type TonightLine = {
  id: number; name: string; line: number; over: number; under: number
  projection: number | null; edge: number | null; cleared: number; games: number
}

export type TeamProfile = {
  code: string
  name: string
  season: string
  logo: string
  color: string
  record: { wins: number; losses: number; home: string; away: string; last10: string; streak: string }
  teams_in_league: number
  ratings: {
    games: number
    ppg: number; opp_ppg: number; ortg: number; drtg: number; net: number; pace: number
    ppg_rank: number; opp_ppg_rank: number; ortg_rank: number; drtg_rank: number; net_rank: number; pace_rank: number
  }
  allowed: Record<PropStat, RankedValue>
  next_game: { opponent: string; home: boolean; tip: string; date: string } | null
  matchup: { sides: MatchupSide[] } | null
  results: { date: string; opponent: string; home: boolean; result: string; score: string }[]
  roster: RosterPlayer[]
  tonight: TonightLine[]
  injury_report: boolean
  injuries: { name: string; status: string; detail: string }[]
  absences: { id: number; name: string; status: string; detail: string; with_games: number; without_games: number; teammates: TeammateSplit[] }[]
}

export type PlayerGame = {
  date: string
  opponent: string
  home: boolean
  result: string
  season: string
  minutes: number
  pts: number
  reb: number
  ast: number
  fg3m: number
}

/** One stat's FanDuel line for a player on the slate, beside his own averages for it. */
export type SlateLine = {
  stat: string
  label: string
  line: number
  over: number
  under: number
  season_avg: number | null
  last10_avg: number | null
  projections: { model: string; mean: number }[]
}

export type PlayerProfile = {
  id: number
  name: string
  team: string
  photo: string
  logo: string
  color: string
  season: string
  season_games: number
  averages: { pts: number; reb: number; ast: number; fg3m: number; minutes: number }
  tonight: null | {
    date: string
    game: string
    lines: SlateLine[]
  }
  games: PlayerGame[]
}

// ---- last night ------------------------------------------------------------------------------------

export type ReviewPick = {
  player: string
  player_id: number
  photo: string
  bet: string
  game_short: string
  odds: number | null
  models: string[]
  projects: number | null
  actual: number | null
  status: 'Hit' | 'Missed' | "Didn't play" | 'Not graded yet'
  off_by: number | null
  note: string
}

export type Review = {
  date: string
  label: string
  days: { date: string; label: string }[]
  models: { id: string; short: string; record: string; picks: number; settled: number; units: number | null }[]
  picks: ReviewPick[]
  misses: ReviewPick[]
  pending: number
  kalshi: { record: string; settled: number; units: number | null } | null
}

export type SlipLegQuery = { player_id: number; stat: string; side: string; line: number }
export type GradedSlip = {
  date: string
  status: string
  hit: number
  missed: number
  legs: (SlipLegQuery & { actual: number | null; status: string; note: string })[]
}

async function send<T>(path: string, body: unknown): Promise<T> {
  const response = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail ?? response.statusText)
  return response.json() as Promise<T>
}

/** One game run thousands of times from the players' projections (display only). */
export type SimRange = { low: number; median: number; high: number }
export type GameScoring = {
  projected: number; recent: number; adjustment: number; baseline_floor: number; coverage: number
  players: { name: string; change: number }[]
}
export type GameBreakdownData = {
  away: string; home: string; model: string; recent_window: number
  teams: Record<string, GameScoring> | null
  market: { book: string; home_spread: number; total: number | null; as_of: string
    away_score?: number; home_score?: number } | null
  home_margin: number | null; home_margin_gap: number | null
}
export type SimTeam = { win_pct: number; median: number; average: number }
export type SimPlayer = { player_id: number; player: string; team: string
  stats: Record<string, { average: number; low: number; high: number; lines: { line: number; over_pct: number }[] }> }
export type SimBoxRow = { player_id: number; player: string; team: string
  points?: number; rebounds?: number; assists?: number; threes?: number }
export type Simulation = {
  game: string; away: string; home: string; model: string; model_short: string; runs: number
  teams: Record<string, SimTeam>; total: SimRange; margin: SimRange
  margin_chart: { from: number; to: number; pct: number }[]
  players: SimPlayer[]
  typical: { score: Record<string, number>; rest: Record<string, number>; box: SimBoxRow[] }
  /** the most typical run, event by event, to watch; null when it was only box-score simulated */
  watch?: SimWatch | null
}
export type SimEvent = { t: number; period: number; clock: string
  kind: 'start' | 'period' | 'final' | 'make' | 'miss' | 'free_throws' | 'rebound' | 'turnover' | 'steal'
  team: string; text: string; away: number; home: number; on: Record<string, number[]>; home_win: number
  player?: number; assist?: number | null; against?: number; points?: number; x?: number; y?: number; three?: boolean }
export type SimWatch = { events: SimEvent[]; periods: number
  roster: { id: number; name: string; team: string; starter: boolean; photo: string }[] }

/** Lines a player has cleared in every game this season, and how the last finished day's did. */

async function get<T>(path: string, params: Record<string, string | undefined> = {}): Promise<T> {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) if (value) query.set(key, value)
  const response = await fetch(`${path}${query.size ? `?${query}` : ''}`)
  if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail ?? response.statusText)
  return response.json() as Promise<T>
}

export type Refreshed = { fetched_at: string; games: number; lines: number; rungs: number; requests_left: number | null }

export const api = {
  health: () => get<Health>('/api/health'),
  boardSlate: (market: Market) => get<BoardSlate>('/api/board/slate', market),
  board: (market: Market) => get<Board>('/api/board', { ...market, include_extras: 'false' }),
  ideas: (market: Market, style: string, game?: string) =>
    get<Idea[]>('/api/ideas', { ...market, style, game }),
  openingIdeas: (market: Market, style: string, game?: string) =>
    get<OpeningIdeas>('/api/ideas/opening', { ...market, style, game }),
  recordOffer: (market: Market, style: string, game: string | undefined, offer_key: string) =>
    send<{ tracked_id: string | null }>('/api/ideas/offer', { ...market, style, game, offer_key }),
  refresh: (date?: string, book?: string) => send<Refreshed>('/api/refresh', { date, book }),
  slip: (market: Market, legs: number[], stake: number) =>
    send<SlipPrice>('/api/slip', { ...market, legs, stake }),
  slipHandoff: (market: Market, legs: number[], destination: HandoffBook) =>
    send<SlipHandoffLinks>(`/api/slip/handoff/${destination}`, { ...market, legs }),
  createKalshiCombo: (market: Market, legs: number[]) =>
    send<KalshiCombo>('/api/slip/kalshi-combo', { ...market, legs }),
  live: () => get<GameCard[]>('/api/live'),
  game: (id: string) => get<GameDetail>(`/api/live/${encodeURIComponent(id)}`),
  gameMarkets: (id: string) => get<GameMarkets>(`/api/live/${encodeURIComponent(id)}/markets`),
  track: (market: Market, legs: number[]) => send<Tracked>('/api/live/track', { ...market, legs }),
  suggestedLive: () => get<SuggestedLive[]>('/api/live/suggested'),
  record: () => get<RecordData>('/api/record'),
  signals: () => get<SignalRecord>('/api/signals'),
  review: (date?: string) => get<Review>('/api/review', { date }),
  gradeSlip: (date: string, legs: SlipLegQuery[]) => send<GradedSlip>('/api/review/slip', { date, legs }),
  players: () => get<PlayerOption[]>('/api/players'),
  player: (id: number) => get<PlayerProfile>(`/api/players/${id}`),
  propHistory: (id: number, date: string, stat: string, line: number) =>
    get<PropHistory>(`/api/players/${id}/prop-history`, { date, stat, line: String(line) }),
  teams: () => get<TeamOption[]>('/api/teams'),
  team: (code: string) => get<TeamProfile>(`/api/teams/${encodeURIComponent(code)}`),
  simulate: (market: Market, game: string) => get<Simulation>('/api/simulate', { ...market, game }),
  gameBreakdown: (market: Market, game: string) => get<GameBreakdownData>('/api/game-breakdown', { ...market, game }),
}
