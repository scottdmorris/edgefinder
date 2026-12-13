// Live: every game at a glance, your slip bet by bet, tonight's suggested slips, and the chosen
// game in full.
// Everything refreshes every 10 seconds from NBA's own live feed while the page is open.
import { useRef, useState } from 'react'
import { api, type GameCard, type GameDetail, type Side, type Tracked, type TrackedLeg } from '../lib/api'
import { shortStatus } from '../lib/format'
import { usePoll, usePrevious } from '../lib/poll'
import { useLiveGames } from '../lib/live'
import { savedSlip } from '../lib/slip'
import { Empty, Photo, Pills } from '../components/ui'
import { Box, GameCenter } from '../components/GameCenter'
import { LiveCourt } from '../components/LiveCourt'
import { InPlayProps, LiveMoneylines } from '../components/LiveMarkets'
import { GamePlayerProps, PropViewMenu, type PropView } from '../components/GamePlayerProps'
import { loadPrices } from '../lib/prefs'
import { withStars } from '../lib/signals'
import { Freshness } from '../components/Freshness'
import { SuggestedTracker } from '../components/SuggestedTracker'

const REFRESH_MS = 10_000
const SUGGESTED_MS = 20_000     // several slips at once: a little slower than your own
const MARKETS_MS = 60_000
const VIEWS = [{ id: 'court', label: 'On court' }, { id: 'box', label: 'Box score' },
  { id: 'props', label: 'Player props' }]
const COURT_VIEWS = [{ id: 'lineups', label: 'Lineups' }, { id: 'plays', label: 'Recent plays' }]
const LIVE_PROP_VIEWS = [{ id: 'all', label: 'All players' }, { id: 'court', label: 'On court' }]
const STAT_VIEWS = [{ id: 'stats', label: 'Team stats' }, { id: 'shots', label: 'Shot chart' }] as const

export function Live() {
  const games = useLiveGames(REFRESH_MS)
  const [chosen, setChosen] = useState<string | null>(null)
  const slip = savedSlip()
  const slipKey = slip ? `${slip.market.date}|${slip.market.book}|${slip.market.model}|${slip.legs.join(',')}` : 'none'
  const tracked = usePoll<Tracked | null>(
    () => (slip ? api.track(slip.market, slip.legs) : Promise.resolve(null)), REFRESH_MS, slipKey)
  const suggested = usePoll(() => api.suggestedLive(), SUGGESTED_MS, 'suggested')
  const list = games.data ?? []
  const id = chosen && list.some((g) => g.id === chosen) ? chosen : list[0]?.id ?? null

  return (
    <div>
      <div className="flex items-baseline justify-between gap-3">
        <h1 className="text-3xl font-black tracking-tight">Live</h1>
        <Freshness receivedAt={games.receivedAt} error={games.error} label="Board received" />
      </div>
      {games.error && <p role="alert" className="mt-3 text-sm text-warn">{games.data && 'Showing the last successful board. '}{games.error}</p>}
      {!games.data && (games.error
        ? <Empty title="NBA's live feed isn't answering" hint="It tries again on its own." />
        : <Loading />)}
      {games.data && !list.length && <Empty title="No NBA games on the board right now" hint="Tonight's games show up here once NBA posts the day's schedule." />}
      {list.length > 0 && <Overview games={list} chosen={id} onChoose={setChosen} legs={tracked.error ? [] : tracked.data?.legs ?? []} />}
      {id && <Game key={id} id={id} card={list.find((g) => g.id === id)!}
        legs={(tracked.error ? [] : tracked.data?.legs ?? []).filter((leg) => leg.game_id === id)} />}
      {/* the whole slip, across every game, sits under the game being watched */}
      <SlipTracker slip={slip} tracked={tracked} />
      <SuggestedTracker slips={suggested.data} error={suggested.error} />
    </div>
  )
}

export function Overview({ games, chosen, onChoose, legs }: {
  games: GameCard[]; chosen: string | null; onChoose: (id: string) => void; legs: TrackedLeg[]
}) {
  return (
    <div className="no-scrollbar -mx-4 mt-4 flex gap-2 overflow-x-auto px-4 pb-1 sm:mx-0 sm:px-0" aria-label="Games">
      {games.map((g) => {
        const on = g.id === chosen
        const mine = legs.filter((leg) => leg.game_id === g.id).length
        return (
          <button key={g.id} type="button" aria-pressed={on} aria-label={`${g.away.team} at ${g.home.team}`} onClick={() => onChoose(g.id)}
            className={`min-w-[150px] shrink-0 rounded-2xl border px-3 py-2 text-left transition-colors ${on ? 'border-line-strong bg-raised-2' : 'border-line hover:border-line-strong'}`}>
            <div className="flex items-center justify-between gap-2 text-[11px] font-semibold text-muted">
              <span className="flex items-center gap-1">
                {g.state === 'live' && <span className="live-dot size-1.5 rounded-full bg-bad" />}
                {g.state === 'final' ? 'Final' : shortStatus(g.status)}
              </span>
              {mine > 0 && <span className="rounded-full bg-accent/15 px-1.5 text-accent">{mine} on slip</span>}
            </div>
            {[g.away, g.home].map((side) => {
              // the team in front reads at full strength; the one behind steps back
              const behind = g.state !== 'upcoming' && side.score < Math.max(g.away.score, g.home.score)
              return (
                <div key={side.team} className={`mt-0.5 flex items-center gap-1.5 text-sm ${behind ? 'text-muted' : ''}`}>
                  <img src={side.logo} alt="" className={`size-4 ${behind ? 'opacity-60' : ''}`} />
                  <span className={`flex-1 ${behind ? 'font-semibold' : 'font-bold'}`}>{side.team}</span>
                  {g.state !== 'upcoming' && <span className={`tabular-nums ${behind ? 'font-semibold' : 'font-black'}`}>{side.score}</span>}
                </div>
              )
            })}
            {g.state === 'live' && g.detail_available === false && <div className="mt-0.5 text-[11px] text-warn">Score only for now</div>}
          </button>
        )
      })}
    </div>
  )
}

function Game({ id, card, legs = [] }: { id: string; card: GameCard; legs?: TrackedLeg[] }) {
  const started = card.state !== 'upcoming'
  const detail = usePoll(() => api.game(id), card.state === 'live' ? REFRESH_MS : 3_600_000, `${id}:${card.state}`)
  const markets = usePoll(() => api.gameMarkets(id), MARKETS_MS, `${id}:${card.state}`)
  const shown = { ...detail.data, ...card, detail: detail.data?.detail ?? null }
  const [view, setView] = useState<string | null>(null)
  const [court, setCourt] = useState('lineups')
  const [propView, setPropView] = useState('all')
  const [stats, setStats] = useState<'stats' | 'shots'>('stats')
  const tab = view ?? (card.state === 'live' ? 'court' : started ? 'box' : 'props')
  const [preferredBook] = useState(() => loadPrices().book)
  const [selectedBook, setBook] = useState<string>()
  const info = useRef<HTMLElement>(null)
  const books = markets.data?.books ?? []
  const marketTime = markets.data?.checked_at
  const lastReceipt = Math.max(markets.receivedAt ?? 0, detail.receivedAt ?? 0)
  const checkedAt = !markets.error && marketTime && lastReceipt - Date.parse(marketTime) < 2 * MARKETS_MS
    ? marketTime : null
  const moneylineBook = selectedBook ? books.find(b => b.book === selectedBook)
    : books.find(b => b.book === preferredBook && b.points.length)
      ?? books.find(b => b.moneyline_open) ?? books.find(b => b.points.length)
  const source = selectedBook ?? moneylineBook?.book ?? preferredBook ?? 'fanduel'
  const propBook = selectedBook ? books.find(b => b.book === selectedBook)
    : books.find(b => b.book === preferredBook && b.props.length) ?? books.find(b => b.props.length)
  const fullGame = shown.detail ? { ...shown, detail: shown.detail } : null
  const waitingForDetails = !detail.error && !detail.data
  const lineupOnly = card.state === 'live' && propView === 'court'
  const showAllPlays = () => {
    setView('court')
    setCourt('plays')
    info.current?.scrollIntoView?.({ block: 'start' })
  }
  return (
    <div className="mt-4">
      <div className="sticky top-2 z-30"><Hero game={shown} /></div>
      <div className="mt-3 grid items-start gap-3 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]">
        <div className="min-w-0 space-y-3">
          <LiveMoneylines game={shown} book={moneylineBook} books={books} source={source} selectBook={setBook} checkedAt={checkedAt}
            pending={!markets.data && !markets.error} />
          <section aria-label="Game stats" className="rounded-2xl border border-line bg-raised px-3 py-3 sm:px-4">
            <h2 className="text-lg font-black tracking-tight">Game stats</h2>
            {fullGame ? <>
              <Pills label="Game stats submenu" options={STAT_VIEWS} value={stats} onChange={setStats} hideLabel underline />
              <div className="mt-3">
                {stats === 'shots' && <details className="mb-3 rounded-xl border border-line px-3">
                  <summary className="cursor-pointer py-3 text-sm font-bold">Court view</summary>
                  <LiveCourt game={fullGame} />
                </details>}
                <GameCenter game={fullGame} mine={legs.map(leg => leg.player)} view={stats} onAllPlays={showAllPlays} />
              </div>
            </> : <p className="mt-2 text-sm text-muted">
              {started ? waitingForDetails ? 'Loading NBA game stats…' : 'NBA game stats are temporarily unavailable.'
                : 'Game stats appear after tip-off.'}
            </p>}
          </section>
          <MyPlayers legs={legs} />
        </div>
        <section ref={info} aria-label="Game information" className="min-w-0 scroll-mt-28 rounded-2xl border border-line bg-raised px-3 py-3 sm:px-4">
          <Pills label="Game information" value={tab} onChange={setView} options={VIEWS} hideLabel compact />
          {tab === 'court' && <Pills label="On court submenu" options={COURT_VIEWS} value={court} onChange={setCourt} hideLabel underline />}
          {tab === 'props' && card.state === 'live' && <Pills label="Live props submenu" options={LIVE_PROP_VIEWS}
            value={propView} onChange={setPropView} hideLabel underline />}
          <div className="mt-3">
            {tab !== 'props' && card.state === 'live' && <Freshness receivedAt={detail.data?.detail_received_at} error={detail.error} label="NBA feed received" />}
            {tab !== 'props' && started && (detail.error || (detail.data && !detail.data.detail)) &&
              <p role="alert" className="mb-3 text-sm text-warn">{shown.detail
                ? 'Showing the last available NBA update.' : 'NBA game details are temporarily unavailable. Retrying automatically.'}</p>}
            {tab === 'props' ? (checkedAt && propBook?.props.length
              ? <InPlayProps key={propBook.book} book={propBook} detail={shown.detail} checkedAt={checkedAt} lineupOnly={lineupOnly} />
              : lineupOnly ? <p className="text-sm text-muted">No current props to match against this lineup.</p>
              : <PregameProps game={shown} book={selectedBook ?? propBook?.book}
                pending={!markets.data && !markets.error && card.state === 'live'} />)
              : !started ? <p className="text-sm text-muted">Game stats appear after tip-off.</p>
              : !fullGame ? waitingForDetails && <p className="text-sm text-muted">Loading NBA game details…</p>
              : <>
                {tab === 'court' && (court === 'lineups' ? <OnCourt game={shown} /> :
                  <GameCenter game={fullGame} mine={legs.map(leg => leg.player)} view="plays" />)}
                <section aria-label="Full box score" className={tab === 'court' ? 'mt-5 border-t border-line pt-4' : undefined}>
                  <h2 className="text-base font-black tracking-tight">Full box score</h2>
                  <Box game={fullGame} />
                </section>
              </>}
          </div>
        </section>
      </div>
    </div>
  )
}

function OnCourt({ game }: { game: GameDetail }) {
  const lastPlay = game.detail?.plays[0]
  if (game.state !== 'live') return <p className="text-sm text-muted">The game has ended. Final player totals are below.</p>
  return <>
    {lastPlay && <p className="mb-3 rounded-lg bg-ink/45 px-3 py-2 text-sm">
      <strong className="mr-2 text-xs text-muted">Last play · {lastPlay.period} {lastPlay.clock}</strong>{lastPlay.text}
    </p>}
    <div className="grid gap-2 sm:grid-cols-2">
      {[game.away, game.home].map(side => {
        const team = game.detail?.box[side.team]
        const players = [...(team?.starters ?? []), ...(team?.bench ?? [])].filter(player => player.on_court)
        return <section key={side.team} aria-label={`${side.team} on court`} className="min-w-0 overflow-hidden rounded-xl border border-line bg-ink/35">
          <div className="flex items-center justify-between gap-2 border-b border-line px-3 py-2">
            <h3 className="flex items-center gap-2 text-sm font-black"><img src={side.logo} alt="" className="size-6" />{side.team}</h3>
            <Notes side={side} />
          </div>
          {players.length > 0 ? <table className="w-full table-fixed tabular-nums">
            <thead className="text-[10px] font-semibold uppercase text-muted">
              <tr>
                <th scope="col" className="px-2 py-1.5 text-left">On court</th>
                {['Pts', 'Reb', 'Ast'].map(col => <th key={col} scope="col" className="w-7 text-center">{col}</th>)}
              </tr>
            </thead>
            <tbody className="divide-y divide-white/5">
              {players.map(player => <tr key={player.id}>
                <th scope="row" className="px-2 py-1.5 text-left text-xs font-semibold">
                  <div className="flex items-center gap-1.5"><Photo src={player.photo} size={26} />
                    <span className="min-w-0 leading-tight">{player.Player}</span>
                  </div>
                </th>
                <td className="text-center text-sm font-black">{player.Pts}</td>
                <td className="text-center text-xs text-muted">{player.Reb}</td>
                <td className="text-center text-xs text-muted">{player.Ast}</td>
              </tr>)}
            </tbody>
          </table> : <p className="px-3 py-3 text-sm text-muted">NBA hasn’t reported the on-court lineup.</p>}
        </section>
      })}
    </div>
    {!!game.detail?.foul_trouble.length && <p className="mt-3 text-xs text-warn">
      Foul trouble · {game.detail.foul_trouble.map(f => `${f.name} (${f.fouls})`).join(', ')}
    </p>}
  </>
}

function PregameProps({ game, book, pending }: { game: GameCard; book?: string; pending: boolean }) {
  const [prefs] = useState(loadPrices)
  const [view, setView] = useState<PropView>('all')
  const date = game.tip ? new Date(game.tip).toLocaleDateString('sv-SE', { timeZone: 'America/New_York' }) : undefined
  const source = book ?? prefs.book ?? 'fanduel'
  const board = usePoll(() => api.board({ date, ...prefs, book: source }), MARKETS_MS, `${game.id}:${source}`)
  const data = !date || board.data?.date === date ? board.data : null
  const matchup = data?.games.find(g => g.away === game.away.team && g.home === game.home.team)
  const legs = matchup ? data?.legs.filter(leg => leg.game === matchup.game) ?? [] : []
  if (pending || (!board.data && !board.error)) return <p className="text-sm text-muted">Loading player props…</p>
  if (!legs.length) return <p className="text-sm text-muted">{game.state === 'live'
    ? 'No current player props from this sportsbook.' : 'No player props available for this game.'}</p>
  return <>
    <p className="text-xs text-muted">
      {game.state === 'live' && 'No in-play props from this sportsbook. '}
      <strong className="text-text">Pregame prices</strong> · {data?.books.find(b => b.id === data.book)?.name}
    </p>
    {game.state === 'upcoming' && matchup && <a href={`#/parlay?game=${encodeURIComponent(matchup.game)}`}
      className="mt-1 inline-flex min-h-10 items-center text-sm font-bold text-accent">Build a paper slip →</a>}
    <PropViewMenu value={view} onChange={setView} />
    <GamePlayerProps legs={withStars(legs)} selected={[]} toggle={() => {}} kalshi={data?.book === 'kalshi'} locked xPlusRecord={{}} view={view} />
  </>
}

function Hero({ game }: { game: GameCard }) {
  const live = game.state === 'live'
  const started = game.state !== 'upcoming'
  return (
    <div className="relative overflow-hidden rounded-2xl border border-line px-3 py-2.5 shadow-xl sm:px-5"
      style={{ background: `linear-gradient(110deg, color-mix(in srgb, ${game.away.color} 24%, #101724), #101724 42%, #101724 58%, color-mix(in srgb, ${game.home.color} 24%, #101724))` }}>
      <div className="grid grid-cols-[1fr_auto_1fr] items-center gap-2 sm:gap-4">
        <TeamSide side={game.away} started={started} gameId={game.id} />
        <div className="flex flex-col items-center gap-1">
          <div className={`flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-bold ${live ? 'bg-bad/15 text-bad' : 'bg-raised text-muted'}`}>
            {live && <span className="live-dot size-1.5 rounded-full bg-bad" />}
            {live && <span className="uppercase">Live</span>}
            {game.state === 'final' ? 'Final' : shortStatus(game.status)}
          </div>
          {live && game.run && <div key={game.run} className="ticker whitespace-nowrap text-[11px] font-semibold text-muted">{game.run}</div>}
        </div>
        <TeamSide side={game.home} started={started} gameId={game.id} right />
      </div>
    </div>
  )
}

function TeamSide({ side, started, gameId, right }: { side: Side; started: boolean; gameId: string; right?: boolean }) {
  const before = usePrevious(`${gameId}:${side.score}`)
  const scored = before !== undefined && before.startsWith(`${gameId}:`) && Number(before.split(':')[1]) < side.score
  return (
    <div className={`flex min-w-0 items-center gap-2 sm:gap-3 ${right ? 'flex-row-reverse text-right' : ''}`}>
      <img src={side.logo} alt="" className="size-9 shrink-0 sm:size-12" />
      <div className={`flex min-w-0 items-baseline gap-2 max-sm:flex-col max-sm:gap-0 ${right ? 'sm:flex-row-reverse' : ''}`}>
        <div className="text-sm font-bold text-text">{side.team}</div>
        {started && <div key={side.score} className={`text-3xl font-black tabular-nums sm:text-4xl ${scored ? 'score-pop' : ''}`}>{side.score}</div>}
      </div>
    </div>
  )
}

// The bets on your slip that belong to this game, right under its score: how far along each is,
// and a warning on the card when the player looks done for the night.
export function MyPlayers({ legs }: { legs: TrackedLeg[] }) {
  if (!legs.length) return null
  return (
    <section className="mt-3" aria-label="Your players in this game">
      <h2 className="mb-2 text-xs font-extrabold uppercase tracking-wider text-muted">Your players in this game</h2>
      <div className="grid gap-2 sm:grid-cols-2">{legs.map((leg) => <MyPlayer key={leg.id} leg={leg} />)}</div>
    </section>
  )
}

function MyPlayer({ leg }: { leg: TrackedLeg }) {
  const before = usePrevious(leg.have)
  const moved = before !== undefined && before !== null && leg.have !== null && leg.have > before
  const tone = leg.alert ? 'warn' : leg.status === 'Hit' ? 'good' : leg.status === 'Missed' ? 'bad' : 'text'
  const bar = { warn: 'bg-warn', good: 'bg-good', bad: 'bg-bad', text: 'bg-text' }[tone]
  return (
    <div key={leg.have} className={`rounded-2xl border bg-raised p-3 ${leg.alert ? 'border-warn/60' : 'border-line'} ${moved ? 'flash' : ''}`}>
      <div className="flex items-center gap-3">
        <Photo src={leg.photo} size={36} />
        <div className="min-w-0 flex-1">
          <div className="truncate text-sm font-bold">{leg.player}</div>
          <div className="truncate text-xs text-muted">{leg.bet}</div>
        </div>
        {leg.have !== null && (
          <div className="text-right">
            <div className={`text-xl font-black tabular-nums ${moved ? 'score-pop' : ''}`}>{leg.have}<span className="text-sm font-semibold text-muted">/{leg.target}</span></div>
          </div>
        )}
        <span className={`shrink-0 rounded-full px-2.5 py-1 text-xs font-bold ${BADGE[leg.status] ?? ''}`}>{leg.status}</span>
      </div>
      {leg.have !== null && (
        <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-line">
          <div className={`h-full rounded-full transition-all duration-700 ${bar}`} style={{ width: `${Math.round(leg.progress * 100)}%` }} />
        </div>
      )}
      {leg.alert && <div className="mt-2 text-xs font-semibold text-warn">{leg.alert}.</div>}
    </div>
  )
}

function Notes({ side }: { side: Side }) {
  return (
    <div className="flex flex-wrap items-center justify-end gap-x-2 gap-y-1 text-[10px] text-muted">
      <span role="img" aria-label={`${side.timeouts} timeouts left`} title="Timeouts left" className="flex gap-0.5">
        {Array.from({ length: 7 }, (_, i) => <span key={i} className={`h-1 w-2 rounded-full ${i < side.timeouts ? 'bg-text' : 'bg-line'}`} />)}
      </span>
      {side.fouls !== null && <span>{side.fouls} fouls</span>}
      {side.bonus && <span className="font-bold text-warn">Bonus</span>}
    </div>
  )
}

const BADGE: Record<string, string> = {
  Hit: 'bg-good/15 text-good', Alive: 'bg-button/10 text-text', Missed: 'bg-bad/15 text-bad',
  'Not started': 'bg-raised-2 text-muted', "Didn't play": 'bg-raised-2 text-muted',
}

function SlipTracker({ slip, tracked }: {
  slip: ReturnType<typeof savedSlip>
  tracked: { data: Tracked | null; error: string | null; receivedAt: number | null }
}) {
  const previous = usePrevious(tracked.data)
  if (!slip) return null
  const before = new Map(previous?.legs.map((l) => [l.id, l.status]) ?? [])
  const data = tracked.data
  return (
    <section className="mt-6">
      <div className="mb-2 flex items-center justify-between">
        <h2 className="text-lg font-extrabold">Your slip</h2>
        {data && <span className={`rounded-full px-3 py-1 text-xs font-bold ${BADGE[data.status] ?? ''}`}>{data.status}</span>}
      </div>
      {data?.legs.some((leg) => leg.alert) && <div role="alert" className="mb-2 rounded-2xl border border-warn/50 bg-warn/10 px-4 py-3 text-sm text-warn">
        {data.legs.filter((leg) => leg.alert).map((leg) => <p key={leg.id}><b>{leg.player}</b>: {leg.alert}.</p>)}
      </div>}
      {tracked.error && <p role="alert" className="text-sm text-warn">{tracked.error}{data ? ". Displayed progress is from the last successful update." : ""}</p>}
      {data && <Freshness receivedAt={tracked.receivedAt} error={tracked.error} label="Slip progress received" />}
      {tracked.error && <div className="mt-3 space-y-2 rounded-2xl border border-warn/40 p-4">
        <p className="text-sm text-muted">Saved selections for {slip.market.date}. Results cannot be verified from the current feed.</p>
        {slip.legs.map((id) => {
          const leg = slip.snapshots[id]
          return <p key={id} className="text-sm">{leg ? `${leg.player} · ${leg.bet}` : 'Saved selection'} <span className="text-warn">· Needs review</span></p>
        })}
        <a href="#/parlay" className="inline-block min-h-11 py-2 text-sm font-bold text-accent">Review the saved slip →</a>
      </div>}
      {!data && !tracked.error && <div className="h-20 animate-pulse rounded-2xl bg-raised" />}
      {data && data.legs.every((leg) => leg.game === 'no live game') && (
        <div className="rounded-2xl border border-dashed border-line px-4 py-4 text-sm text-muted">
          This slip is for {new Date(`${slip.market.date}T12:00:00`).toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' })}, and
          none of its games are on NBA's board today. <a href="#/parlay" className="font-semibold text-text underline">Build one for tonight</a>.
        </div>
      )}
      {data && !data.legs.every((leg) => leg.game === 'no live game') && (
        <div className="space-y-2">
          {data.legs.map((leg) => {
            const flipped = before.has(leg.id) && before.get(leg.id) !== leg.status
            return (
              <div key={leg.id} className={`rounded-2xl border bg-raised p-3 ${leg.alert ? 'border-warn/60' : 'border-line'} ${flipped ? 'flash' : ''}`}>
                <div className="flex items-center gap-3">
                  <Photo src={leg.photo} size={40} />
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-bold">{leg.player} <span className="font-semibold text-muted">· {leg.bet}</span></div>
                    <div className="truncate text-xs text-muted">{leg.game_state === 'final' ? 'Final · ' : leg.game_state === 'upcoming' ? 'Pending · ' : ''}{leg.status === "Didn't play" ? 'Void · ' : ''}{leg.detail} · {leg.game}</div>
                  </div>
                  <span className={`shrink-0 rounded-full px-2.5 py-1 text-xs font-bold ${BADGE[leg.status] ?? ''}`}>{leg.status}</span>
                </div>
                {leg.have !== null && (
                  <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-line">
                    <div className={`h-full rounded-full transition-all duration-700 ${leg.status === 'Missed' ? 'bg-bad' : leg.status === 'Hit' ? 'bg-good' : 'bg-text'}`}
                      style={{ width: `${Math.round(leg.progress * 100)}%` }} />
                  </div>
                )}
              </div>
            )
          })}
        </div>
      )}
      <p className="mt-2 text-xs text-muted">The slip built on the Parlay screen in this browser. Change it there.</p>
    </section>
  )
}

function Loading() {
  return (
    <div className="space-y-3">
      <div className="h-20 animate-pulse rounded-2xl bg-raised" />
      <div className="h-40 animate-pulse rounded-3xl bg-raised" />
    </div>
  )
}
