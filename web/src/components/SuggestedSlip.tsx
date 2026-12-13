// One suggested slip, front and centre: its legs, the chance they all hit, and what it pays.
// The style sets the suggestion criteria. Stacks can be explored by leg count.
import { useEffect, useId, useRef, useState } from 'react'
import type { Idea, Leg, Market } from '../lib/api'
import { american, money } from '../lib/ladder'
import { priceSourceName } from '../lib/format'
import { bettingStyleLabel, DEFAULT_STYLE, LONG_SHOT, MAIN_STYLES, PAPER_STYLES, STEADY_STACK } from '../lib/bettingStyles'
import { BookBadge } from './BookBadge'
import { QuoteNotes } from './QuoteNotes'
import { SlipHandoff } from './SlipHandoff'
import { LegHistory, Photo, Pills } from './ui'

const EXAMPLE_STAKE = 10
const MAX_STACK_SIZE = 10
const LEG_PREVIEW = 3

/** What each style is, said once under the switch. */
const STYLE_NOTES: Record<string, string> = {
  [DEFAULT_STYLE]: 'Higher hit chance uses two legs and targets a 60%+ estimated chance.',
  Balanced: 'Mid payout targets at least a 20% estimated chance and $30 total back on $10.',
  'Bigger payouts': 'Higher payout targets at least an 8% estimated chance and $70 total back on $10.',
  Safer: 'Moderate payout targets at least a 35% estimated chance and $20 total back on $10.',
  [LONG_SHOT]: 'Long shot stacks 8 to 10 of the likeliest legs worth betting, at most two players a game, for a big payout. Every leg adds the book’s cut again: on last season’s markets slips like this lost money at real prices. It is tracked on paper in the Record tab. Kalshi usually has enough legs; FanDuel and DraftKings rarely do.',
  [STEADY_STACK]: 'Steady stack starts with lines players reached in at least 17 of their last 20 games. Choose 3, 5, 8, or 10 legs when available. In last season’s Kalshi backtest, stacks of 3 to 10 legs came out about even.',
}

const STALE = 'Price not checked in the last 90 minutes'

/** Why there is no slip to show, in words that say what to do about it. `open` is the legs in
 * games still to start (in the chosen game, when there is one). */
function emptyReason({ style, sameGame, started, open }: {
  style: string; sameGame: boolean; started: boolean; open: Leg[]
}): { message: string; stale?: boolean } {
  if (started) return { message: 'This game has started, so there is nothing left to suggest in it.' }
  if (PAPER_STYLES.includes(style) && sameGame) return { message: `${style} needs legs from several games; clear the game filter to see one.` }
  const games = new Set(open.map((l) => l.game)).size
  if (!games) return { message: 'Every game on this day has started, so there is nothing left to suggest. The next games’ slips show up from about noon ET.' }
  const left = sameGame ? 'this game' : `the ${games === 1 ? 'one game' : `${games} games`} still to start`
  // most legs failing only on price age: the snapshot schedule left a gap, and a refresh fixes it
  const stale = open.filter((l) => l.quality?.warnings.includes(STALE)).length
  if (stale * 2 >= open.length) {
    return { message: `Prices for ${left} are over 90 minutes old.`, stale: true }
  }
  if (style === STEADY_STACK) return { message: `Not enough steady legs in ${left} for a 3-leg stack.` }
  return { message: 'No qualifying slip in this style right now. Passing is part of it: don’t add legs just to get one.' }
}

export function SuggestedSlip({ ideas, legs, sameGame, styles, style, onStyle, inUse, onUse, started = false, open = [],
  error, onRetry, onAllGames, onShown, book, market, onFetchOdds, fetchingOdds = false, oddsNotice }: {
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
  onShown?: (offerKey: string) => void
  book?: string
  market?: Market
  onFetchOdds?: () => void
  fetchingOdds?: boolean
  oddsNotice?: { text: string; failed?: boolean }
}) {
  const [at, setAt] = useState(0)
  const [stackSize, setStackSize] = useState('3')
  const [replacement, setReplacement] = useState<string | null>(null)
  const [expandedSlip, setExpandedSlip] = useState<string | null>(null)
  const moreId = useId()
  const isStack = style === STEADY_STACK
  const available = ideas?.filter(idea => idea.legs.every(id => legs.has(id))
    && (!isStack || idea.legs.length <= MAX_STACK_SIZE)) ?? []
  const idea = isStack
    ? available.find(item => String(item.legs.length) === stackSize) ?? available[0]
    : available.length ? available[at % available.length] : undefined
  const exposure = useRef<HTMLDivElement>(null)
  const offerKey = !error && !started ? idea?.offer_key : null
  useEffect(() => {
    const card = exposure.current
    if (!offerKey || !card || !onShown) return
    if (typeof IntersectionObserver === 'undefined') {
      onShown(offerKey)
      return
    }
    let visible = false
    const countOffer = () => {
      if (!visible || document.hidden) return
      onShown(offerKey)
      observer.disconnect()
    }
    const observer = new IntersectionObserver(([entry]) => { visible = entry.intersectionRatio >= 0.15; countOffer() },
      { threshold: 0.15 })
    observer.observe(card)
    document.addEventListener('visibilitychange', countOffer)
    return () => {
      observer.disconnect()
      document.removeEventListener('visibilitychange', countOffer)
    }
  }, [offerKey, onShown])
  const empty = !error && ideas !== null && !idea
    ? ideas.length ? { message: 'These selections changed on the board. Refresh the lines to see available slips.' }
      : emptyReason({ style, sameGame, started, open })
    : null
  const selection = idea?.legs.join(',') ?? ''
  const showMore = expandedSlip === selection
  const ideaLegs = idea?.legs.map(id => legs.get(id)!) ?? []
  const extraLegs = ideaLegs.slice(LEG_PREVIEW)
  const using = !!idea && idea.legs.length === inUse.length && idea.legs.every((id) => inUse.includes(id))
  const adding = !!idea && isStack && inUse.length > 0 && inUse.length < idea.legs.length
    && inUse.every(id => idea.legs.includes(id))
  const addedCount = idea ? idea.legs.length - inUse.length : 0
  const confirming = !!idea && replacement === selection && inUse.length > 0 && !using
  const noEdge = idea && (idea.no_modeled_edge ?? (idea.basis === 'likeliest' || idea.ev_pct <= 0))
  const mainStyles = MAIN_STYLES.filter(name => styles.includes(name))
  const paperStyles = PAPER_STYLES.filter(name => styles.includes(name))
  const otherStyles = styles.filter(name => !MAIN_STYLES.includes(name) && !PAPER_STYLES.includes(name))
  const styleOption = (name: string) => <option key={name} value={name}>{bettingStyleLabel(name)}</option>
  const context = sameGame ? 'Same game' : style === LONG_SHOT ? 'Up to two players a game'
    : idea?.basis === 'likeliest' ? 'Up to two legs a game' : 'One leg per game'
  const gamesInSlip = new Set(ideaLegs.map(leg => leg.game)).size
  return (
    <section className="suggestion-shell mt-3 overflow-hidden rounded-2xl border border-line sm:mt-4 sm:rounded-3xl" aria-label="Suggested slip" aria-busy={!error && ideas === null}>
      <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1 border-b border-line px-3 py-1 sm:items-end sm:gap-x-3 sm:px-5 sm:py-3">
        <div className="flex min-w-0 flex-wrap items-baseline gap-x-1.5 sm:block">
          {book && <div className="mb-1 hidden sm:block"><BookBadge book={book} /></div>}
          <h2 className="suggestion-heading text-xl font-black tracking-tight sm:text-3xl">Suggested slip</h2>
          {book && <span className="text-[10px] font-semibold text-muted sm:hidden">{priceSourceName(book)}</span>}
        </div>
        <label className="flex min-w-0 items-center gap-2 text-xs font-semibold text-muted">
          <span className="sr-only">Betting style</span>
          <select value={style} onChange={(event) => onStyle(event.target.value)}
            className="min-h-11 min-w-0 max-w-full rounded-lg border border-line bg-raised-2 px-2 text-xs font-bold text-text sm:text-sm">
            {mainStyles.map(styleOption)}
            {otherStyles.length > 0 && <optgroup label="More styles">{otherStyles.map(styleOption)}</optgroup>}
            {paperStyles.length > 0 && <optgroup label="Paper experiments">{paperStyles.map(styleOption)}</optgroup>}
          </select>
        </label>
      </div>
      {oddsNotice && <p role={oddsNotice.failed ? 'alert' : 'status'} className={`px-3.5 pt-3 text-xs sm:px-5 ${
        oddsNotice.failed ? 'text-warn' : 'text-muted'}`}>{oddsNotice.text}</p>}
      {error && <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-5 sm:px-6">
        <p role="alert" className="text-sm text-warn">Couldn’t load suggestions. {error}</p>
        {onRetry && <button type="button" onClick={onRetry} className="min-h-11 rounded-xl border border-line-strong px-4 text-sm font-bold">Try again</button>}
      </div>}
      {!error && ideas === null && <div className="space-y-3 px-4 py-4 sm:px-5">
        <p role="status" className="text-sm font-semibold text-muted">Building your suggested slip…</p>
        <div aria-hidden="true" className="space-y-2 motion-safe:animate-pulse">
          <div className="grid grid-cols-3 gap-1">
            {[0, 1, 2].map((item) => <div key={item} className="h-10 rounded-lg bg-raised-2" />)}
          </div>
          <div className="h-16 rounded-xl bg-raised-2" />
        </div>
      </div>}
      {empty && <div className="px-4 py-5 sm:px-6">
        <p className="text-sm text-muted">{empty.message}</p>
        <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1">
          {empty.stale && onFetchOdds && <button type="button" onClick={onFetchOdds} disabled={fetchingOdds}
            className="min-h-11 rounded-xl bg-accent px-4 text-sm font-bold text-button-text">
            {fetchingOdds ? 'Fetching odds…' : 'Fetch new odds'}
          </button>}
          {sameGame && onAllGames && <button type="button" onClick={onAllGames}
            className="min-h-11 text-sm font-bold text-accent">See all games</button>}
        </div>
      </div>}
      {!error && idea && <>
        {isStack && <div className="px-3 pt-1.5 sm:px-5 sm:pt-3">
          <Pills label="Stack size" hideLabel compact
            options={available.map(item => ({ id: String(item.legs.length), label: `${item.legs.length} legs` }))}
            value={String(idea.legs.length)} onChange={size => { setStackSize(size); setReplacement(null); setExpandedSlip(null) }} />
        </div>}
        <div key={selection} className="rise px-3 pb-3 pt-1.5 sm:px-5 sm:pb-4 sm:pt-3">
          <div ref={exposure}>
          <div className={isStack ? 'flex flex-wrap items-center justify-between gap-x-2 gap-y-1' : ''}>
          <div className={`flex flex-wrap items-center justify-between gap-2 text-xs text-muted ${isStack ? 'py-1' : 'mb-1.5'}`} aria-live="polite">
            <span>{isStack ? `${idea.legs.length} legs across ${gamesInSlip} ${gamesInSlip === 1 ? 'game' : 'games'}`
              : `${context} · ${idea.legs.length} ${idea.legs.length === 1 ? 'leg' : 'legs'}`}</span>
            {!isStack && available.length > 1 && <span>Slip {(at % available.length) + 1} of {available.length}</span>}
          </div>
          <div className={`flex flex-wrap gap-2 ${isStack ? 'ml-auto' : ''}`}>
            <button type="button" aria-pressed={using} onClick={() => {
              if (using) return
              if (inUse.length && !confirming && !adding) setReplacement(selection)
              else { onUse(idea.legs); setReplacement(null) }
            }} className={`min-h-11 flex-1 rounded-lg px-3 text-sm font-bold sm:flex-none sm:rounded-xl sm:px-4 ${using ? 'border border-line text-muted' : 'bg-accent text-button-text'}`}>
              {using ? '✓ On your slip' : adding ? `Add ${addedCount} ${addedCount === 1 ? 'leg' : 'legs'}`
                : confirming ? 'Confirm replacement' : inUse.length ? 'Replace your slip' : 'Use this slip'}
            </button>
            {confirming ? <button type="button" onClick={() => setReplacement(null)}
              className="min-h-11 rounded-xl border border-line px-4 text-sm font-semibold">Cancel</button>
              : !isStack && available.length > 1 && <button type="button" onClick={() => { setAt((n) => n + 1); setReplacement(null) }}
                className="min-h-11 rounded-xl border border-line px-4 text-sm font-semibold hover:border-line-strong">Another</button>}
          </div>
          </div>
          {confirming && <p role="status" className="mt-2 text-xs text-muted">This will replace your {inUse.length} current {inUse.length === 1 ? 'selection' : 'selections'}.</p>}
          <dl className="mt-1.5 grid grid-cols-3 gap-px overflow-hidden rounded-xl border border-line bg-line sm:mt-3 sm:rounded-2xl">
            <Figure value={`${idea.chance_pct.toFixed(idea.chance_pct < 10 ? 1 : 0)}%`} label="estimated to hit" />
            <Figure value={`${(idea.break_even_pct ?? 100 / idea.pays).toFixed(1)}%`} label="break-even chance" />
            <Figure value={money(idea.pays * EXAMPLE_STAKE)} label={`total back on $${EXAMPLE_STAKE}`} />
          </dl>
          {noEdge && <p className="mt-1.5 px-0.5 text-xs font-bold text-warn">
            No modeled edge
          </p>}
          </div>
          <ul className="mt-1.5 divide-y divide-line overflow-hidden rounded-xl border border-line bg-raised sm:mt-3">
            {ideaLegs.slice(0, LEG_PREVIEW).map(leg => <SuggestedLeg key={leg.id} leg={leg} idea={idea} style={style} />)}
          </ul>
          {extraLegs.length > 0 && <>
            <button type="button" aria-expanded={showMore} aria-controls={moreId} onClick={() => setExpandedSlip(showMore ? null : selection)}
              className="mt-1.5 min-h-11 w-full rounded-lg border border-line bg-raised px-3 text-sm font-bold text-accent">
              {showMore ? 'Show fewer legs' : `Show ${extraLegs.length} more ${extraLegs.length === 1 ? 'leg' : 'legs'}`}
            </button>
            <div id={moreId} hidden={!showMore}>
              {showMore && <ul className="mt-1.5 divide-y divide-line overflow-hidden rounded-xl border border-line bg-raised">
                {extraLegs.map(leg => <SuggestedLeg key={leg.id} leg={leg} idea={idea} style={style} />)}
              </ul>}
            </div>
          </>}
          {market && <SlipHandoff market={market} legs={ideaLegs} />}
          <details className="mt-3 text-xs leading-relaxed text-muted">
            <summary className="min-h-9 cursor-pointer py-2 font-semibold">How this slip is estimated</summary>
            <p>Break-even hit rate: {(idea.break_even_pct ?? 100 / idea.pays).toFixed(1)}% at this payout. Estimated return is before fees and the book’s quote may differ.{' '}
              {idea.price_basis ?? 'Simulated payout from recorded leg prices'}.{' '}
              {idea.tracked_id ? `Recorded for paper grading: ${idea.tracked_id.slice(0, 8)}`
                : idea.offer_key ? 'Eligible for paper grading.' : 'Paper grading unavailable for this suggestion.'}</p>
            {STYLE_NOTES[style] && <p className="mt-2">{STYLE_NOTES[style]}</p>}
          </details>
        </div>
      </>}
    </section>
  )
}

function legReason(leg: Leg, idea: Idea, style: string): string {
  if (idea.basis === 'likeliest') {
    return leg.chance_pct == null ? 'Fits the slip’s chance and payout targets' : `${leg.chance_pct.toFixed(0)}% estimated to hit`
  }
  if (style === STEADY_STACK) {
    return 'Cleared the recent hit-rate screen'
  }
  if (idea.from_stars && leg.signal === 'both') return 'Model and price agree'
  const milestone = leg.side.endsWith('+')
  const threshold = milestone ? parseInt(leg.side, 10) : leg.line
  if (leg.projection != null && (leg.side === 'Under' ? leg.projection < threshold : leg.projection > threshold)) {
    return `Projects ${leg.projection.toFixed(1)} vs ${milestone ? `a ${leg.side} target` : `a ${threshold} line`}`
  }
  if (milestone && idea.from_stars) return 'Model pick at this milestone'
  if (leg.ev_pct != null && leg.ev_pct > 0) return `+${leg.ev_pct.toFixed(1)}% estimated value at this price`
  return 'Cleared the value screen'
}

function SuggestedLeg({ leg, idea, style }: { leg: Leg; idea: Idea; style: string }) {
  const lineup = leg.lineup_context
  const reason = legReason(leg, idea, style)
  const recent = leg.recent
  const hitHistory = recent?.games ? `Hit in ${recent.hits} of last ${recent.games}` : null
  const stat = leg.stat_label?.toLowerCase() || leg.stat
  const threshold = leg.side.endsWith('+') ? parseInt(leg.side, 10) : leg.line
  const supportsPick = lineup && (leg.side === 'Under'
    ? lineup.without_avg < Math.min(lineup.with_avg, threshold)
    : lineup.without_avg > lineup.with_avg && (leg.side.endsWith('+')
      ? lineup.without_avg >= threshold : lineup.without_avg > threshold))
  const evidence = supportsPick ? `${lineup.without_avg.toFixed(1)} ${stat} avg without ${lineup.teammate}` : hitHistory ?? reason
  return <li className="min-w-0">
    <details className="group">
      <summary className="flex min-h-11 cursor-pointer list-none items-center gap-2 px-2.5 py-2 hover:bg-raised-2 focus-visible:outline-offset-[-2px] sm:gap-3 sm:px-3 [&::-webkit-details-marker]:hidden">
        {leg.photo ? <Photo src={leg.photo} size={30} /> : <span aria-hidden="true"
          className="grid size-[30px] shrink-0 place-items-center rounded-full bg-raised-2 text-[10px] font-bold text-muted">
          {leg.player.split(/\s+/).slice(0, 2).map((name) => name[0]).join('')}
        </span>}
        <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">
          <span className="flex flex-wrap items-baseline gap-x-2 text-sm leading-snug">
            <span className="font-extrabold">{leg.player}</span>
            <span className="font-semibold text-muted">{leg.bet}</span>
          </span>
          <span className="mt-0.5 flex flex-wrap gap-x-2 text-xs leading-snug">
            <span className="font-semibold text-accent">{evidence}</span>
            {supportsPick && hitHistory && <span className="text-muted">{hitHistory}</span>}
            {leg.average?.last10 != null && <span className="text-muted">Last 10 avg {leg.average.last10.toFixed(1)}</span>}
          </span>
        </span>
        <span className="flex shrink-0 flex-col items-end text-xs leading-snug tabular-nums">
          <span className="font-bold">{american(leg.odds)}</span>
          {leg.chance_pct != null && <span title="Estimated chance this leg hits"
            className="text-[11px] font-semibold tabular-nums text-muted">
            <span className="sr-only">Estimated chance </span>{leg.chance_pct.toFixed(0)}% <span aria-hidden="true">est.</span>
          </span>}
        </span>
        <span aria-hidden="true" className="shrink-0 text-sm leading-none text-muted group-open:rotate-180">⌄</span>
      </summary>
      <div className="mx-2.5 mb-2.5 space-y-2 rounded-lg bg-raised-2 p-3 text-xs text-muted sm:mx-3">
        <p className="font-semibold text-text">{leg.game_short}</p>
        {lineup && <div className="space-y-1 border-b border-line pb-2">
          <p className="font-semibold text-text">{lineup.teammate} is listed out</p>
          <p>{lineup.without_avg.toFixed(1)} {stat} per game without him ({lineup.without_games} games) · {lineup.with_avg.toFixed(1)} with him ({lineup.with_games} games)</p>
        </div>}
        {evidence !== reason && <p>Pick evidence · {reason}</p>}
        {leg.trend && leg.trend.length > 0 && <LegTrend leg={leg} values={leg.trend} />}
        <LegHistory leg={leg} showRecent={false} />
        <div className="flex flex-wrap gap-x-3 gap-y-1 tabular-nums">
          {leg.projection != null && <span>Projection <b className="text-text">{leg.projection.toFixed(1)}</b></span>}
          {leg.model_pct != null && <span>Model estimate <b className="text-text">{leg.model_pct.toFixed(1)}%</b></span>}
          {leg.market_pct != null && <span>Market estimate <b className="text-text">{leg.market_pct.toFixed(1)}%</b></span>}
        </div>
        <QuoteNotes quality={leg.quality} comparisons={leg.comparisons} side={leg.side} showRecentHit={false} />
      </div>
    </details>
  </li>
}

function LegTrend({ leg, values }: { leg: Leg; values: number[] }) {
  const milestone = leg.side.endsWith('+')
  const target = milestone ? parseInt(leg.side, 10) : leg.line
  const under = leg.side === 'Under'
  const result = (value: number) => {
    if (!milestone && value === target) return 'Push'
    return (milestone ? value >= target : under ? value < target : value > target) ? 'Hit' : 'Miss'
  }
  const max = Math.max(target, ...values, 1) * 1.12
  const status = { Hit: 'bg-accent', Miss: 'suggestion-trend-miss', Push: 'border border-line-strong bg-raised' }
  const hits = values.filter(value => result(value) === 'Hit').length
  return <figure className="rounded-lg border border-line bg-raised px-2.5 py-2">
    <figcaption className="flex justify-between gap-2 text-[11px] font-semibold text-muted">
      <span>Last {values.length} vs. the line</span><span>{hits} hit · {milestone ? `${target}+` : target} line</span>
    </figcaption>
    <div className="relative mt-1.5 flex h-10 items-end gap-1" aria-hidden="true">
      {values.map((value, index) => <span key={index} title={`${value} · ${result(value)}`}
        className={`min-w-0 flex-1 rounded-t-sm ${status[result(value)]}`}
        style={{ height: `${Math.max(value / max * 100, 4)}%` }} />)}
      <span className="pointer-events-none absolute inset-x-0 border-t border-dashed border-text/70"
        style={{ bottom: `${target / max * 100}%` }} />
    </div>
    <p className="sr-only">{leg.player}, oldest to newest. {values.map(value => `${value}, ${result(value)}`).join('; ')}.</p>
  </figure>
}

function Figure({ value, label }: { value: string; label: string }) {
  return (
    <div className="flex flex-col-reverse justify-end gap-0.5 bg-raised-2 px-2 py-2 sm:gap-1 sm:px-4 sm:py-4">
      <dt className="text-[11px] leading-tight text-muted sm:text-xs">{label}</dt>
      <dd className="break-words text-lg leading-none font-black tracking-tight tabular-nums sm:text-2xl">{value}</dd>
    </div>
  )
}
