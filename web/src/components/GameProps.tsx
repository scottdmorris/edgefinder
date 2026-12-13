import { useState, type ReactNode } from 'react'
import type { BoardGame, Leg, XPlusRecord } from '../lib/api'
import { american } from '../lib/ladder'
import { priceSourceName, winChanceLabel } from '../lib/format'
import { featuredMatchupProps } from '../lib/signals'
import { sidePrice, tipTime } from './GameCards'
import { GamePlayerProps, PropViewMenu, type PropView } from './GamePlayerProps'
import { LegHistory, Photo, Pills } from './ui'

const MATCHUP_TABS = [{ id: 'overview', label: 'Overview' }, { id: 'props', label: 'Player props' },
  { id: 'breakdown', label: 'Game breakdown' }]
const OVERVIEW_VIEWS = [{ id: 'slip', label: 'Suggested slip' }, { id: 'lineup', label: 'Lineup notes' }]
const BREAKDOWN_VIEWS = [{ id: 'team', label: 'Team stats' }, { id: 'sim', label: 'Simulation' }]

export function GameProps({ game, legs, selected, toggle, kalshi, onBack, xPlusRecord = {}, suggestion, breakdown, simulation }: {
  game: BoardGame; legs: Leg[]; selected: number[]; toggle: (id: number) => void; kalshi: boolean
  onBack?: () => void
  /** each stat's X+ pick record, shown beside the X+ stars */
  xPlusRecord?: Record<string, XPlusRecord>
  suggestion?: ReactNode
  breakdown?: ReactNode
  simulation?: ReactNode
}) {
  const [tab, setTab] = useState('overview')
  const [overview, setOverview] = useState('slip')
  const [props, setProps] = useState<PropView>('all')
  const [analysis, setAnalysis] = useState('team')
  const [shortAway, shortHome] = game.short.split(' @ ')
  const away = game.away ?? shortAway
  const home = game.home ?? shortHome
  const prices = [{ code: away, price: sidePrice(game.moneyline, 'away') }, { code: home, price: sidePrice(game.moneyline, 'home') }]
  const locked = !!game.started
  const active = locked && tab === 'overview' ? 'props' : tab
  const featured = locked ? [] : featuredMatchupProps(legs)
  const tip = tipTime(game.tip, 'America/New_York')
  // when the prices on this page were recorded: they are snapshots, not live quotes
  const pricedAt = legs.map((l) => l.quality?.price_at).filter((t): t is string => !!t).sort().pop()

  return <section aria-label={`${game.short} player props`}>
    {onBack && <button type="button" onClick={onBack}
      className="mb-2 min-h-11 text-sm font-semibold text-accent hover:text-text">‹ All games</button>}
    <section aria-label={locked ? 'Archived matchup overview' : 'Pregame overview'}
      className="suggestion-shell rounded-2xl border border-line px-4 py-3.5 sm:px-5">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <h2 className="flex items-center gap-2 text-xl font-black tracking-tight sm:text-2xl">
          {game.away_logo && <img src={game.away_logo} alt="" className="size-8 object-contain" />}{away}
          <span className="text-sm text-muted">@</span>
          {game.home_logo && <img src={game.home_logo} alt="" className="size-8 object-contain" />}{home}
        </h2>
        <div className="text-xs text-muted">{locked ? `Started ${tip}` : tip}{tip !== 'Time TBD' && ' ET'}
          {pricedAt && ` · prices recorded ${tipTime(pricedAt, 'America/New_York')} ET`}</div>
      </div>
      {game.moneyline && <div className="mt-3 border-t border-line pt-3" title={winChanceLabel(game.moneyline.book)}>
        <p className="mb-1 text-xs font-semibold text-muted">
          Market win chances · {priceSourceName(game.moneyline.book)}{game.moneyline.book === 'kalshi' && ' · American odds equivalents'}
        </p>
        <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted">
          {prices.map(({ code, price }) => price && <span key={code} className="tabular-nums">
            <b className="text-text">{code}</b> {price.odds} · {price.pct} to win
          </span>)}
        </div>
      </div>}
    </section>
    {locked && <p role="status" className="mt-3 rounded-xl border border-warn/50 bg-warn/5 px-3 py-2 text-sm text-warn">
      This game has started. The props below show its pregame prices. <a href="#/live" className="font-bold underline">See scores on Live</a>
    </p>}
    <div className="mt-3">
      <Pills label="Matchup sections" value={active} onChange={setTab} hideLabel compact
        options={locked ? MATCHUP_TABS.slice(1) : MATCHUP_TABS} />
    </div>
    {active === 'overview' && <>
      <Pills label="Overview submenu" value={overview} onChange={setOverview} options={OVERVIEW_VIEWS} hideLabel underline />
      {overview === 'lineup' && <section aria-label="Matchup lineup notes" className="mt-3 rounded-xl border border-line bg-raised px-3 py-2">
        {game.lineup_notes?.length ? <>
          <ul className="divide-y divide-line pb-1">
            {game.lineup_notes.map(note => <li key={`${note.team}:${note.name}`} className="py-2 text-xs text-muted">
              <div><strong className="text-text">{note.name}</strong> · {note.team} · {note.status}</div>
              {note.detail && <p className="mt-0.5">{note.detail}</p>}
            </li>)}
          </ul>
          <p className="pb-2 text-xs text-muted">ESPN injury report</p>
        </> : <p className="py-2 text-sm text-muted">No lineup notes available for this matchup.</p>}
      </section>}
      {overview === 'slip' && <>
        {suggestion}
        <FeaturedProps items={featured} selected={selected} toggle={toggle} />
      </>}
    </>}
    {active === 'props' && <>
      <PropViewMenu value={props} onChange={setProps} />
      <GamePlayerProps legs={legs} selected={selected} toggle={toggle} kalshi={kalshi} locked={locked} xPlusRecord={xPlusRecord} view={props} />
    </>}
    {active === 'breakdown' && <>
      <Pills label="Game breakdown submenu" value={analysis} onChange={setAnalysis} options={BREAKDOWN_VIEWS} hideLabel underline />
      <div className="mt-3">{analysis === 'team' ? breakdown : simulation}</div>
    </>}
  </section>
}

function FeaturedProps({ items, selected, toggle }: {
  items: ReturnType<typeof featuredMatchupProps>; selected: number[]; toggle: (id: number) => void
}) {
  return <section aria-label="Featured props" className="mt-5">
      <h3 className="mb-2 text-base font-black tracking-tight">Featured props</h3>
      {items.length ? <ul className="grid gap-2.5 sm:grid-cols-2">
        {items.map(({ leg, reason }) => {
          const on = selected.includes(leg.id)
          return <li key={leg.id} className="flex flex-col gap-2.5 rounded-xl border border-line bg-raised p-3">
            <div className="flex items-start gap-2.5">
              {leg.photo && <Photo src={leg.photo} size={36} />}
              <div className="min-w-0">
                <div className="text-sm font-bold">{leg.player}</div>
                <div className="text-xs text-muted">{leg.bet}</div>
                <p className="mt-1 text-xs font-semibold text-accent">{reason}</p>
                <LegHistory leg={leg} />
              </div>
            </div>
            <button type="button" aria-pressed={on} aria-label={`${on ? 'Remove' : 'Add'} ${leg.player} ${leg.bet}`}
              onClick={() => toggle(leg.id)} className={`mt-auto flex min-h-11 items-center justify-between gap-2 rounded-lg border px-2.5 text-xs font-bold ${
                on ? 'border-accent bg-accent text-button-text' : 'border-line bg-raised-2 hover:border-line-strong'}`}>
              <span>{on ? '✓ On your slip' : 'Add to slip'}</span><span className="tabular-nums">{american(leg.odds)}</span>
            </button>
          </li>
        })}
      </ul> : <p className="text-sm text-muted">No props with enough current price and player data to feature.</p>}
  </section>
}
