// The day's games as cards, like a sportsbook's game list: both teams with their moneyline and
// the market's win chance, tip-off time and how many players have props. Choosing one opens
// that game's props by team.
import type { RefObject } from 'react'
import type { BoardGame, Moneyline } from '../lib/api'
import { priceSourceName, winChanceLabel, winPercentages } from '../lib/format'
import { american } from '../lib/ladder'
import { ScrollRow } from './ScrollRow'

export function tipTime(tip: string | null | undefined, timeZone?: string): string {
  if (!tip) return 'Time TBD'
  const when = new Date(tip)
  return Number.isNaN(when.getTime()) ? 'Time TBD' : when.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit', timeZone })
}

export function MatchupStrip({ games, onChange, book, scrollPosition, label = 'Upcoming games' }: {
  games: BoardGame[]; onChange: (game: string) => void; book?: string; scrollPosition?: RefObject<number>; label?: string
}) {
  return <ScrollRow label={label} scrollPosition={scrollPosition}>
    {games.map((game) => {
      const [away, home] = game.short.split(' @ ')
      const tip = tipTime(game.tip, 'America/New_York')
      const [awayPrice, homePrice] = [sidePrice(game.moneyline, 'away'), sidePrice(game.moneyline, 'home')]
      const source = game.moneyline?.book
      const priceLabel = source && awayPrice && homePrice
        ? `, ${priceSourceName(source)}, ${away} ${awayPrice.odds}, ${awayPrice.pct} to win, ${home} ${homePrice.odds}, ${homePrice.pct} to win` : ''
      return <button key={game.game} type="button" onClick={() => onChange(game.game)}
        aria-label={`${game.short}, ${game.started ? 'started, ' : ''}${tip}${game.tip && tip !== 'Time TBD' ? ' ET' : ''}${priceLabel}`}
        title={source ? winChanceLabel(source) : undefined}
        className={`min-w-0 shrink-0 basis-[calc((100%_-_2.25rem)/3)] rounded-xl border border-line bg-raised px-1.5 py-1.5 text-left hover:border-line-strong sm:basis-auto sm:grow sm:px-3.5 sm:py-2 ${
          source ? 'sm:min-w-[10rem]' : 'sm:min-w-[5.5rem]'}`}>
        <span className="mb-1 flex min-w-0 flex-wrap items-center justify-between gap-x-2 text-[10px] font-semibold text-muted tabular-nums sm:text-[11px]">
          <span className="whitespace-nowrap">{tip}</span>
          {source && <span className={source === book ? 'hidden sm:inline' : 'break-words'}>{priceSourceName(source)}</span>}
        </span>
        <span className="flex flex-col gap-1 text-xs">
          <Side code={game.away ?? away} logo={game.away_logo} price={awayPrice} compact />
          <Side code={game.home ?? home} logo={game.home_logo} price={homePrice} compact />
        </span>
      </button>
    })}
  </ScrollRow>
}

export type SidePrice = { odds: string; pct: string }

/** One side's moneyline and no-vig win chance as shown ("+128", "42%"), or null with no line. */
export function sidePrice(line: Moneyline | null | undefined, side: 'away' | 'home'): SidePrice | null {
  if (!line) return null
  return { odds: american(side === 'away' ? line.away_odds : line.home_odds), pct: winPercentages(line.away_pct)[side] }
}

function Side({ code, logo, price, compact = false }: { code?: string; logo?: string; price: SidePrice | null; compact?: boolean }) {
  const size = compact ? 'size-4 sm:size-5' : 'size-6'
  return <span className={`flex items-center gap-1.5 ${compact ? 'gap-x-1 gap-y-0 max-sm:flex-wrap' : ''}`}>
    {logo ? <img src={logo} alt="" className={`${size} shrink-0 object-contain`} loading="lazy" /> : <span className={`${size} shrink-0`} />}
    <span className="font-black">{code}</span>
    {price && <span className={`ml-auto flex gap-2 tabular-nums ${compact
      ? 'max-sm:ml-0 max-sm:w-full max-sm:justify-between max-sm:gap-1 max-sm:pl-0.5 max-sm:text-[11px]' : 'pl-3'}`}>
      <span className="font-bold">{price.odds}</span>
      <span className={`text-right text-muted ${compact ? 'sm:w-8' : 'w-8'}`}>{price.pct}</span>
    </span>}
  </span>
}

/** `list` lays the games out as a grid to choose from (the Parlay home); `row` is one sideways
 * strip. With `all`, the first card clears the choice. */
export function GameCards({ games, value, all, onChange, layout = 'row', picks = {} }: {
  games: BoardGame[]; value: string; all?: string; onChange: (game: string) => void; layout?: 'row' | 'list'
  /** how many of the model's tracked picks each game holds, by game name */
  picks?: Record<string, number>
}) {
  const card = `min-h-11 shrink-0 rounded-2xl border px-3 py-2 text-left text-sm transition-colors ${layout === 'list' ? 'w-full' : ''}`
  const tone = (on: boolean) => (on ? 'border-text bg-raised-2' : 'border-line bg-raised hover:border-line-strong')
  const cards = <>
    {all !== undefined && <button type="button" aria-pressed={value === all} onClick={() => onChange(all)} className={`${card} ${tone(value === all)} font-bold`}>
      All games
    </button>}
    {games.map((g) => {
      const on = value === g.game
      const players = `${g.players ?? 0} player${g.players === 1 ? '' : 's'}`
      const count = picks[g.game] ?? 0
      const pickText = count ? `${count} pick${count === 1 ? '' : 's'}` : ''
      const away = g.away ?? g.short.split(' @ ')[0]
      const home = g.home ?? g.short.split(' @ ')[1]
      const [awayPrice, homePrice] = [sidePrice(g.moneyline, 'away'), sidePrice(g.moneyline, 'home')]
      const odds = awayPrice && homePrice
        ? `, ${away} ${awayPrice.odds} ${awayPrice.pct} to win, ${home} ${homePrice.odds} ${homePrice.pct} to win` : ''
      return <button key={g.game} type="button" aria-pressed={on} onClick={() => onChange(g.game)}
        aria-label={`${g.short}, ${g.started ? 'started, ' : ''}${tipTime(g.tip)}${odds}, ${players}${pickText ? `, ${pickText}` : ''}`}
        title={g.moneyline ? winChanceLabel(g.moneyline.book) : undefined}
        className={`${card} ${tone(on)} ${g.moneyline ? 'min-w-48' : 'min-w-36'} ${g.started ? 'opacity-60' : ''}`}>
        <div className="flex flex-col gap-1">
          <Side code={away} logo={g.away_logo} price={awayPrice} />
          <Side code={home} logo={g.home_logo} price={homePrice} />
        </div>
        <div className="mt-1.5 text-[11px] text-muted">{g.started && <b className="text-warn">Started · </b>}{tipTime(g.tip)} · {players}
          {pickText && <> · <b className="text-good">★ {pickText}</b></>}</div>
      </button>
    })}
  </>
  return layout === 'list'
    ? <div role="group" aria-label="Games" className="grid gap-2 sm:grid-cols-2">{cards}</div>
    : <ScrollRow label="Games">{cards}</ScrollRow>
}
