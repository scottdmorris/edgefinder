// One suggested slip, front and centre: its legs, the chance they all hit, and what it pays.
// The style switch changes how safe it is; "Another" steps through the other suggestions.
import { useState } from 'react'
import type { Idea, Leg } from '../lib/api'
import { american, money } from '../lib/ladder'
import { Photo, Pills } from './ui'

const EXAMPLE_STAKE = 10
const LONG_SHOT = 'Long shot'
const STEADY_STACK = 'Steady stack'
const MANY_LEGS = [LONG_SHOT, STEADY_STACK]

/** What each style is, said once under the switch. */
const STYLE_NOTES: Record<string, string> = {
  'Higher hit rate': 'Higher hit rate uses at most two legs and seeks a 60%+ model estimate. That is a target to test, not a proven win rate.',
  [LONG_SHOT]: 'Long shot stacks 8 to 10 of the likeliest legs worth betting, at most two players a game, for a big payout. Every leg adds the book’s cut again: on last season’s markets slips like this lost money at real prices. It is tracked on paper in the Record tab. Kalshi usually has enough legs; FanDuel and DraftKings rarely do.',
  [STEADY_STACK]: 'Steady stack piles up the legs most likely to hit: numbers each player reached in 17+ of his last 20 games, up to three stats a player and eight legs a game: 3, 5, 8, 10 or 15 legs (Another steps up). These hit about as often as their price says, so each leg adds the cut again. On last season’s Kalshi markets, nightly stacks came out about even at 3 to 10 legs and lost 22% at 15 (40% at 18). A convenience, not an edge.',
}

const STALE = 'Price not checked in the last 90 minutes'

/** Why there is no slip to show, in words that say what to do about it. `open` is the legs in
 * games still to start (in the chosen game, when there is one). */
export function emptyReason({ style, sameGame, started, open }: {
  style: string; sameGame: boolean; started: boolean; open: Leg[]
}): string {
  if (started) return 'This game has started, so there is nothing left to suggest in it.'
  if (MANY_LEGS.includes(style) && sameGame) return `${style} needs legs from several games; clear the game filter to see one.`
  const games = new Set(open.map((l) => l.game)).size
  if (!games) return 'Every game on this day has started, so there is nothing left to suggest. The next games’ slips show up from about noon ET.'
  const left = sameGame ? 'this game' : `the ${games === 1 ? 'one game' : `${games} games`} still to start`
  // most legs failing only on price age: the snapshot schedule left a gap, and a refresh fixes it
  const stale = open.filter((l) => l.quality?.warnings.includes(STALE)).length
  if (stale * 2 >= open.length) {
    return `Prices for ${left} are over 90 minutes old, so their legs can't be suggested yet. Tap Update prices at the top to refresh them.`
  }
  if (style === STEADY_STACK) return `Not enough steady legs in ${left} for a 3-leg stack.`
  return 'No qualifying slip in this style right now. Passing is part of it: don’t add legs just to get one.'
}

export function SuggestedSlip({ ideas, legs, sameGame, styles, style, onStyle, inUse, onUse, started = false, open = [],
  error, onRetry, onAllGames }: {
  /** the chosen game has tipped off: nothing in it can be suggested */
  started?: boolean
  /** legs in games still to start, to say why nothing qualifies */
  open?: Leg[]
  /** null while the suggestions load */
  ideas: Idea[] | null
  legs: Map<number, Leg>
  sameGame: boolean
  styles: string[]
  style: string
  onStyle: (style: string) => void
  /** the legs on the slip now, to show when this suggestion is already the slip */
  inUse: number[]
  onUse: (legs: number[]) => void
  error?: string | null
  onRetry?: () => void
  onAllGames?: () => void
}) {
  const [at, setAt] = useState(0)
  const [replacement, setReplacement] = useState<string | null>(null)
  const available = ideas?.filter((idea) => idea.legs.every((id) => legs.has(id))) ?? []
  const idea = available.length ? available[at % available.length] : null
  const selection = idea?.legs.join(',') ?? ''
  const using = idea !== null && idea.legs.length === inUse.length && idea.legs.every((id) => inUse.includes(id))
  const confirming = !!idea && replacement === selection && inUse.length > 0 && !using
  const context = sameGame ? 'Same game' : style === STEADY_STACK ? 'Up to eight legs a game'
    : style === LONG_SHOT ? 'Up to two players a game' : idea?.basis === 'likeliest' ? 'Up to two legs a game' : 'One leg per game'
  return (
    <section className="suggestion-shell mt-5 overflow-hidden rounded-3xl border border-line" aria-label="Suggested slip" aria-busy={!error && ideas === null}>
      <div className="border-b border-line px-4 py-4 sm:px-6 sm:py-5">
        <h2 className="text-xl font-black tracking-tight sm:text-2xl">Suggested slip</h2>
        <label className="mt-3 flex items-center gap-2 text-xs font-semibold text-muted sm:hidden">
          Style
          <select value={style} onChange={(event) => onStyle(event.target.value)}
            className="min-h-10 min-w-0 flex-1 rounded-lg border border-line bg-raised-2 px-2 text-sm font-bold text-text">
            {styles.map((name) => <option key={name} value={name}>{name}</option>)}
          </select>
        </label>
        <div className="mt-3 hidden min-w-0 max-w-full sm:block">
          <Pills label="Betting style" options={styles.map((name) => ({ id: name, label: name }))}
            value={style} onChange={onStyle} />
        </div>
      </div>
      {error && <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-5 sm:px-6">
        <p role="alert" className="text-sm text-warn">Couldn’t load suggestions. {error}</p>
        {onRetry && <button type="button" onClick={onRetry} className="min-h-11 rounded-xl border border-line-strong px-4 text-sm font-bold">Try again</button>}
      </div>}
      {!error && ideas === null && <div role="status" className="px-4 py-5 sm:px-6">
        <span className="sr-only">Loading suggestions</span><div className="h-28 animate-pulse rounded-2xl bg-raised-2" />
      </div>}
      {!error && ideas !== null && !idea && <div className="px-4 py-5 sm:px-6">
        <p className="text-sm text-muted">{ideas.length ? 'These selections changed on the board. Refresh the lines to see available slips.' : emptyReason({ style, sameGame, started, open })}</p>
        {sameGame && onAllGames && <button type="button" onClick={onAllGames}
          className="mt-2 min-h-11 text-sm font-bold text-accent">See all games</button>}
      </div>}
      {!error && idea && (
        <div key={selection} className="rise px-4 pb-4 pt-4 sm:px-6 sm:pb-5">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-xs text-muted" aria-live="polite">
            <span>{context} · {idea.legs.length} {idea.legs.length === 1 ? 'leg' : 'legs'}</span>
            {available.length > 1 && <span>Slip {(at % available.length) + 1} of {available.length}</span>}
          </div>
          <dl className="grid grid-cols-3 gap-px overflow-hidden rounded-2xl border border-line bg-line">
            <Figure value={`${idea.chance_pct.toFixed(idea.chance_pct < 10 ? 1 : 0)}%`} label="estimated to hit" />
            <Figure value={`${(idea.break_even_pct ?? 100 / idea.pays).toFixed(1)}%`} label="break-even chance" />
            <Figure value={money(idea.pays * EXAMPLE_STAKE)} label={`total back on $${EXAMPLE_STAKE}`} />
          </dl>
          {idea.basis === 'likeliest' && <p className="mt-3 text-xs font-semibold leading-relaxed text-warn">
            No modelled edge. The suggested slip meets this style’s chance and payout targets.
          </p>}
          {idea.from_stars && <p className="mt-3 text-xs font-semibold text-good">Built from starred picks</p>}
          <ul className="mt-3 divide-y divide-line border-y border-line">
            {idea.legs.map((id) => {
              const leg = legs.get(id)!
              return (
                <li key={id} className="flex items-center gap-3 py-2.5">
                  {leg.photo ? <Photo src={leg.photo} size={40} /> : <span aria-hidden="true"
                    className="grid size-10 shrink-0 place-items-center rounded-full bg-raised-2 text-xs font-bold text-muted">
                    {leg.player.split(/\s+/).slice(0, 2).map((name) => name[0]).join('')}
                  </span>}
                  <div className="min-w-0 flex-1 [overflow-wrap:anywhere]">
                    <div className="text-sm font-bold">{leg.player}</div>
                    <div className="text-xs text-muted">{leg.bet} · {leg.game_short}</div>
                  </div>
                  <div className="shrink-0 rounded-lg border border-line bg-raised-2 px-2.5 py-1 text-xs font-bold tabular-nums">{american(leg.odds)}</div>
                </li>
              )
            })}
          </ul>
          <p className="mt-3 text-xs text-muted">Estimated return before fees. The book’s quote may differ.</p>
          <div className="mt-4 flex flex-wrap gap-2">
            <button type="button" aria-pressed={using} onClick={() => {
              if (using) return
              if (inUse.length && !confirming) setReplacement(selection)
              else { onUse(idea.legs); setReplacement(null) }
            }} className={`min-h-11 flex-1 rounded-xl px-4 text-sm font-bold sm:flex-none ${using ? 'border border-line text-muted' : 'bg-accent text-button-text'}`}>
              {using ? '✓ On your slip' : confirming ? 'Confirm replacement' : inUse.length ? 'Replace your slip' : 'Use this slip'}
            </button>
            {confirming ? <button type="button" onClick={() => setReplacement(null)}
              className="min-h-11 rounded-xl border border-line px-4 text-sm font-semibold">Cancel</button>
              : available.length > 1 && <button type="button" onClick={() => { setAt((n) => n + 1); setReplacement(null) }}
                className="min-h-11 rounded-xl border border-line px-4 text-sm font-semibold hover:border-line-strong">Another</button>}
          </div>
          {confirming && <p role="status" className="mt-2 text-xs text-muted">This will replace your {inUse.length} current {inUse.length === 1 ? 'selection' : 'selections'}.</p>}
          <details className="mt-3 text-xs leading-relaxed text-muted">
            <summary className="min-h-9 cursor-pointer py-2 font-semibold">How this slip is estimated</summary>
            <p>Break-even hit rate: {(idea.break_even_pct ?? 100 / idea.pays).toFixed(1)}% at this payout.{' '}
              {idea.price_basis ?? 'Simulated payout from recorded leg prices'}.{' '}
              {idea.tracked_id ? `Recorded for paper grading: ${idea.tracked_id.slice(0, 8)}` : 'Paper grading unavailable for this suggestion.'}</p>
            {STYLE_NOTES[style] && <p className="mt-2">{STYLE_NOTES[style]}</p>}
          </details>
        </div>
      )}
    </section>
  )
}

function Figure({ value, label }: { value: string; label: string }) {
  return (
    <div className="flex flex-col-reverse justify-end gap-1 bg-raised-2 px-2 py-3 sm:px-4 sm:py-4">
      <dt className="text-[11px] leading-tight text-muted sm:text-xs">{label}</dt>
      <dd className="break-words text-lg leading-none font-black tracking-tight tabular-nums sm:text-2xl">{value}</dd>
    </div>
  )
}
