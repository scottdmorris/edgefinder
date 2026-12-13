import { useId, useState } from 'react'
import type { BoxRow, GameCard, GameDetail, GameMarkets, MoneylinePoint } from '../lib/api'
import { american } from '../lib/ladder'
import { priceSourceName, winChanceLabel, winPercentages } from '../lib/format'
import { normalize, STATS } from './PropsBrowser'
import { Photo } from './ui'
import { BookBadge } from './BookBadge'

export type LiveBook = GameMarkets['books'][number]

const TIME = new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', hour: 'numeric', minute: '2-digit' })
const STAMP = new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', month: 'short', day: 'numeric',
  hour: 'numeric', minute: '2-digit' })
const PALETTE = ['var(--color-market-away)', 'var(--color-market-home)']

export function LiveMoneylines({ game, book, books, source, selectBook, checkedAt, pending }: {
  game: GameCard; book?: LiveBook; books: LiveBook[]; source: string; selectBook: (book: string) => void
  checkedAt?: string | null; pending: boolean
}) {
  const [withPregame, setWithPregame] = useState(false)
  const points = book?.points ?? []
  const inPlay = points.filter(point => point.live)
  const hasTwoWindows = inPlay.length > 0 && inPlay.length < points.length
  const gameOnly = inPlay.length > 0 && (!hasTwoWindows || !withPregame)
  const visible = gameOnly ? inPlay : points
  const latest = points.at(-1)
  const current = game.state === 'live' && Boolean(checkedAt) && book?.moneyline_open
  const label = current ? 'In play' : latest?.live ? 'Last in-play quote' : 'Pregame'
  const sources = [...new Set([...books.map(entry => entry.book), source, 'kalshi'])]
  return (
    <section aria-label="Moneyline market" className="live-market rounded-2xl border border-line px-4 py-4 sm:px-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-black tracking-tight">Moneyline</h2>
        <label className="text-xs font-semibold text-muted">
          <span className="sr-only">Moneyline source</span>
          <select value={source} onChange={e => selectBook(e.target.value)}
            className="min-h-10 rounded-lg border border-line bg-raised-2 px-2.5 text-sm text-text">
            {sources.map(name => <option key={name} value={name}>
              {priceSourceName(name)}
            </option>)}
          </select>
        </label>
      </div>
      {latest ? <>
        {hasTwoWindows && <div className="mt-2 flex flex-wrap gap-1" role="group" aria-label="Moneyline time range">
          <button type="button" aria-pressed={!withPregame} onClick={() => setWithPregame(false)}
            className={`min-h-11 rounded-lg px-2.5 text-xs font-bold ${!withPregame ? 'bg-raised-2 text-text' : 'text-muted'}`}>Whole game</button>
          <button type="button" aria-pressed={withPregame} onClick={() => setWithPregame(true)}
            className={`min-h-11 rounded-lg px-2.5 text-xs font-bold ${withPregame ? 'bg-raised-2 text-text' : 'text-muted'}`}>Include pregame</button>
        </div>}
        <MoneylineChart key={`${book?.book}:${withPregame}`} points={visible} game={game} source={book?.book ?? ''} gameOnly={gameOnly} />
        <div className="mt-1 flex flex-wrap items-center justify-between gap-x-3">
          <p className="py-1 text-xs text-muted">
            <span className={current ? 'font-bold text-good' : 'font-bold text-text'}>{label}</span>
            {' · '}{TIME.format(new Date(latest.at))} ET
            {game.state === 'live' && !current && ' · No current price'}
          </p>
        </div>
      </> : <div className="mt-3 flex min-h-28 items-center rounded-xl border border-dashed border-line px-3 text-sm text-muted">
        {pending ? 'Loading moneyline…' : `No ${priceSourceName(source)} moneyline available for this game.`}
      </div>}
    </section>
  )
}

function MoneylineChart({ points, game, source, gameOnly }: { points: MoneylinePoint[]; game: GameCard; source: string; gameOnly: boolean }) {
  const [inspected, setInspected] = useState<string | null>(null)
  const chartId = useId()
  const lastIndex = points.length - 1
  const found = points.findIndex(point => point.at === inspected)
  const focus = found < 0 ? lastIndex : found
  const following = focus === lastIndex && inspected === null
  const selected = points[focus]
  const percentages = winPercentages(selected.away_pct, 1)
  const times = points.map(point => Date.parse(point.at))
  const tip = Date.parse(game.tip ?? '')
  const start = gameOnly && Number.isFinite(tip) ? Math.min(tip, times[0]) : times[0]
  const missingStart = gameOnly && times[0] - start > 5 * 60_000
  const span = times[lastIndex] - start
  const x = (index: number) => span ? 5 + (times[index] - start) / span * 490 : 250
  const y = (percent: number) => 115 - percent * 1.1
  const legs = [
    { side: game.away, prob: 'away_pct', odds: 'away_odds', pct: percentages.away },
    { side: game.home, prob: 'home_pct', odds: 'home_odds', pct: percentages.home },
  ] as const
  const guides = [100, 75, 50, 25, 0]
  const choose = (index: number) => setInspected(index === lastIndex ? null : points[index].at)

  return <>
    <div className="mt-3 grid grid-cols-2 gap-2">
      {legs.map(({ side, odds, pct }, index) => <div key={side.team}
        className="min-w-0 rounded-xl border border-white/8 bg-ink/40 px-2.5 py-2 sm:px-3">
        <div className="flex items-center gap-1.5 text-xs font-bold">
          <img src={side.logo} className="size-5" alt="" />{side.team}
        </div>
        <div className="mt-1 flex flex-wrap items-baseline gap-x-1.5 tabular-nums">
          <strong className="text-2xl font-black leading-none" aria-label={`${pct} to win`}
            style={{ color: PALETTE[index] }}>{pct}</strong>
          <span className="text-xs text-muted">{american(selected[odds])}</span>
        </div>
      </div>)}
    </div>
    <div className="mt-4 flex justify-between gap-2 text-[11px] font-semibold text-muted">
      <span title={winChanceLabel(source)}>{source === 'kalshi' ? 'Market-implied · American equivalents' : 'No-vig win chance'}</span>
      <span className="tabular-nums">{selected.live ? 'In play' : 'Pregame'} · {TIME.format(times[focus])} ET</span>
    </div>
    {missingStart && <p className="mt-1 text-xs text-muted">First recorded in-play quote · {TIME.format(times[0])} ET</p>}
    {lastIndex > 0 && span > 0 ? <>
      <div className="mt-1 flex gap-2">
        <div aria-hidden="true" className="flex h-28 flex-col justify-between py-0.5 text-right text-[10px] tabular-nums text-muted sm:h-40">
          {guides.map(tick => <span key={tick}>{tick}%</span>)}
        </div>
        <svg role="img" aria-label={`${game.away.team} and ${game.home.team} moneyline history`}
          className="h-28 w-full min-w-0 sm:h-40" viewBox="0 0 500 120" preserveAspectRatio="none"
          onClick={event => {
            const box = event.currentTarget.getBoundingClientRect()
            const time = start + ((event.clientX - box.left) / box.width * 500 - 5) / 490 * span
            const nearest = times.reduce((best, at, i) => Math.abs(at - time) < Math.abs(times[best] - time) ? i : best, 0)
            choose(nearest)
          }}>
          {guides.map(tick => <line key={tick} x1="0" x2="500" y1={y(tick)} y2={y(tick)} stroke="currentColor"
            className={tick === 50 ? 'text-line-strong' : 'text-line'} strokeDasharray={tick === 50 ? '4 4' : undefined}
            vectorEffect="non-scaling-stroke" />)}
          <line x1={x(focus)} x2={x(focus)} y1="5" y2="115" stroke="#b6c6dc" opacity=".55" vectorEffect="non-scaling-stroke" />
          {legs.map(({ side, prob }, line) => {
            const path = points.map((point, i) => {
              const prior = points[i - 1]
              const gap = !prior || point.live !== prior.live || (point.live && times[i] - times[i - 1] > 180_000)
              return gap ? `M${x(i)} ${y(point[prob])}` : `H${x(i)} V${y(point[prob])}`
            }).join(' ')
            return <g key={side.team} stroke={PALETTE[line]} fill="none">
              <path d={path} strokeWidth="2" strokeDasharray={line ? '5 3' : undefined} vectorEffect="non-scaling-stroke" />
              {points.map((point, i) => <circle key={`${point.at}:${i}`} cx={x(i)} cy={y(point[prob])}
                r={i === focus ? 3 : 1} fill={PALETTE[line]} />)}
            </g>
          })}
        </svg>
      </div>
      <div className="ml-8 flex justify-between text-[10px] tabular-nums text-muted" aria-hidden="true">
        <span>{TIME.format(start)}</span><span>{TIME.format(times[lastIndex])} ET</span>
      </div>
      <div className="mt-1.5 flex items-center gap-3 text-xs text-muted">
        <label htmlFor={chartId}>History</label>
        <input id={chartId} type="range" min={0} max={lastIndex} step={1} value={focus}
          className="h-11 min-w-0 flex-1 accent-accent"
          aria-label="Inspect moneyline history"
          aria-valuetext={`${following ? 'Latest, ' : ''}${STAMP.format(times[focus])} ET, ${legs.map(leg =>
            `${leg.side.team} ${american(selected[leg.odds])}, ${leg.pct} to win`).join(', ')}`}
          onChange={event => choose(Number(event.target.value))} />
        <button type="button" className="min-h-11 shrink-0 rounded-lg border border-line px-2.5 font-bold text-accent disabled:text-muted"
          disabled={following} onClick={() => setInspected(null)}>Latest</button>
      </div>
    </> : <p className="mt-3 text-sm text-muted">One price snapshot. History appears when the next quote arrives.</p>}
  </>
}

export function InPlayProps({ book, detail, checkedAt, lineupOnly = false }: {
  book: LiveBook; detail: GameDetail['detail']; checkedAt: string; lineupOnly?: boolean
}) {
  const [query, setQuery] = useState('')
  const roster = Object.entries(detail?.box ?? {}).flatMap(([team, rows]) =>
    [...rows.starters, ...rows.bench].map(row => ({ ...row, team })))
  const quotesByPlayer = new Map<string, LiveBook['props']>()
  for (const quote of book.props) {
    const key = normalize(quote.player)
    quotesByPlayer.set(key, [...(quotesByPlayer.get(key) ?? []), quote])
  }
  const players = [...quotesByPlayer].map(([key, quotes]) => {
    const player = quotes[0].player
    const id = String(quotes[0].player_id ?? '').replace(/^nba:/, '')
    const row = (id && roster.find(row => String(row.id) === id)) || roster.find(row => normalize(row.Player) === key)
    return { key, player, row: row || undefined, quotes }
  }).sort((a, b) => (b.row?.Min ?? -1) - (a.row?.Min ?? -1)
    || (b.row?.Pts ?? -1) - (a.row?.Pts ?? -1) || a.player.localeCompare(b.player))
  const pool = lineupOnly ? players.filter(({ row }) => row?.on_court) : players
  const visible = pool.filter(({ key }) => key.includes(normalize(query)))
  const boxStats: Record<string, keyof BoxRow> = { points: 'Pts', rebounds: 'Reb', assists: 'Ast', threes: '3PT' }
  const stats = Object.keys(STATS)
  return (
    <section aria-label="In-play player props">
      <div className="flex flex-wrap items-center justify-between gap-1 text-xs text-muted">
        <p><span className="font-bold text-good">In play</span> · American odds · {TIME.format(new Date(checkedAt))} ET</p>
        <BookBadge book={book.book} />
      </div>
      <input type="search" aria-label="Find a player in this game" placeholder="Find a player" value={query}
        onChange={event => setQuery(event.target.value)} className="mt-3 min-h-11 w-full rounded-lg border border-line bg-ink/60 px-3 text-sm" />
      <div className="mt-3 space-y-2">
        {!visible.length && <p className="text-sm text-muted">
          {lineupOnly && !pool.length ? 'No current props match the reported lineup.' : 'No players match that search.'}
        </p>}
        {visible.map(({ key, player, row, quotes }) => (
          <article key={key} className="overflow-hidden rounded-xl border border-line bg-ink/40">
            <div className="flex items-center gap-2 px-3 py-2">
              {row && <Photo src={row.photo} size={35} />}
              <div>
                <h3 className="text-sm font-bold">{player}</h3>
                {row && <div className="flex items-center gap-1.5 text-xs text-muted">{row.team}
                  {row.on_court && <span className="text-good">· On court</span>}
                </div>}
              </div>
            </div>
            {[...quotes].sort((a, b) => stats.indexOf(a.stat) - stats.indexOf(b.stat) || a.line - b.line)
              .map(quote => {
                const value = row?.[boxStats[quote.stat]]
                const total = quote.stat === 'threes' && typeof value === 'string' ? value.split('-')[0] : value
                return <div key={`${quote.stat}:${quote.line}`} className="grid grid-cols-[1fr_auto_auto] items-center gap-1.5 border-t border-line px-3 py-1.5">
                  <div className="min-w-0 text-xs font-bold">{STATS[quote.stat] ?? quote.stat}
                    {total != null && <span className="block font-normal text-muted">{total} so far</span>}
                  </div>
                  {([['Over', quote.over_odds], ['Under', quote.under_odds]] as const).map(([side, odds]) =>
                    <div key={side} className="min-w-[68px] rounded-lg bg-raised-2 px-2 py-1 text-center tabular-nums">
                      <div className="text-[10px] font-semibold text-muted">{side} {quote.line}</div>
                      <div className="text-sm font-extrabold">{odds === null ? '—' : american(odds)}</div>
                    </div>)}
                </div>
              })}
          </article>
        ))}
      </div>
    </section>
  )
}
