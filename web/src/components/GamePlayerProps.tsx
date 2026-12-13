import { useState } from 'react'
import type { Leg, XPlusRecord } from '../lib/api'
import { american, ladderRows } from '../lib/ladder'
import { normalize, PickStar, PropRow, STATS } from './PropsBrowser'
import { Empty, InjuryBadge, Photo, Pills } from './ui'

const isMilestone = (leg: Leg) => leg.side.endsWith('+')
const STAT_ORDER = Object.keys(STATS)
const PROP_VIEWS = [{ id: 'all', label: 'All players' }, { id: 'stars', label: 'Starred picks' },
  { id: 'milestones', label: 'Milestones' }] as const
export type PropView = (typeof PROP_VIEWS)[number]['id']

export function PropViewMenu({ value, onChange }: { value: PropView; onChange: (view: PropView) => void }) {
  return <Pills label="Player props submenu" value={value} onChange={onChange} options={PROP_VIEWS} hideLabel underline />
}

export function GamePlayerProps({ legs, selected, toggle, kalshi, locked, xPlusRecord, view = 'all' }: {
  legs: Leg[]; selected: number[]; toggle: (id: number) => void; kalshi: boolean
  locked: boolean; xPlusRecord: Record<string, XPlusRecord>
  view?: PropView
}) {
  const [query, setQuery] = useState('')
  const grouped = new Map<number, Leg[]>()
  for (const leg of legs) {
    if (view === 'milestones' && !isMilestone(leg)) continue
    const player = grouped.get(leg.player_id)
    if (player) player.push(leg)
    else grouped.set(leg.player_id, [leg])
  }
  const players = [...grouped.values()].map((quotes) => {
    const player = quotes[0]
    const minutes = quotes.find((leg) => leg.minutes_last10 != null)?.minutes_last10 ?? null
    const points = quotes.find((leg) => leg.stat === 'points')?.average
    return { player, minutes, scoring: points?.season ?? points?.last10 ?? -1, quotes }
  }).sort((a, b) => (b.minutes ?? -1) - (a.minutes ?? -1) || b.scoring - a.scoring || a.player.player.localeCompare(b.player.player))
  const onlyStarred = view === 'stars'
  const visible = players.filter(({ player, quotes }) => normalize(player.player).includes(normalize(query))
    && (!onlyStarred || quotes.some((leg) => leg.pick)))

  return <section aria-label="Player prop list" className="mt-5">
    <h3 className="text-base font-black tracking-tight">{view === 'all' ? 'All player props' : view === 'stars' ? 'Starred player props' : 'Player milestones'}</h3>
    {players.length ? <>
      <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-2">
        <input type="search" aria-label="Find a player in this game" placeholder="Find a player" value={query}
          onChange={(event) => setQuery(event.target.value)}
          className="min-h-11 min-w-36 flex-1 rounded-lg border border-line bg-raised px-3 text-sm" />
      </div>
      <p className="mt-2 text-xs text-muted">Sorted by average minutes in the last 10 games.</p>
      {!visible.length && <p className="mt-3 text-sm text-muted">{onlyStarred && !query ? 'No starred picks for this game.' : 'No players match these filters.'}</p>}
      <div className="mt-3 grid gap-2.5">
        {visible.map(({ player, minutes, quotes }) => <PlayerProps key={player.player_id}
          player={player} minutes={minutes} quotes={quotes} selected={selected} toggle={toggle}
          kalshi={kalshi} locked={locked} onlyStarred={onlyStarred} milestonesOnly={view === 'milestones'} />)}
      </div>
      {Object.entries(xPlusRecord).filter(([stat]) => legs.some((leg) => leg.stat === stat && isMilestone(leg)))
        .map(([stat, record]) => <p key={stat} className="mt-2 text-xs text-muted">
          {record.model}’s {STATS[stat]?.toLowerCase() ?? stat} X+ picks: {record.wins}-{record.losses},
          {' '}{record.units >= 0 ? '+' : ''}{record.units.toFixed(1)} units ({record.roi_pct >= 0 ? '+' : ''}{record.roi_pct}%).
        </p>)}
    </> : <div className="mt-2"><Empty title={view === 'milestones' ? 'No milestones for this game yet' : 'No props for this game yet'}
      hint="Lines appear after the next snapshot." /></div>}
  </section>
}

function PlayerProps({ player, minutes, quotes, selected, toggle, kalshi, locked, onlyStarred, milestonesOnly }: {
  player: Leg; minutes: number | null; quotes: Leg[]; selected: number[]; toggle: (id: number) => void
  kalshi: boolean; locked: boolean; onlyStarred: boolean; milestonesOnly: boolean
}) {
  const markets = [false, true].flatMap((milestone) => ladderRows(quotes.filter((leg) => isMilestone(leg) === milestone)))
    .filter((row) => !onlyStarred || row.steps.some((step) => step.yes.pick || step.no?.pick))
    .sort((a, b) => STAT_ORDER.indexOf(a.stat) - STAT_ORDER.indexOf(b.stat))
  const [main, ...otherStats] = markets
  const milestones = quotes.filter((leg) => isMilestone(leg) && (!onlyStarred || leg.pick))
    .sort((a, b) => STAT_ORDER.indexOf(a.stat) - STAT_ORDER.indexOf(b.stat) || a.line - b.line)
  const otherLines = otherStats.filter((row) => row.steps.some((step) => !isMilestone(step.yes)))
  if (!main) return null
  const moreMilestones = milestones.length > 0 && (milestones.length > 1 || !isMilestone(main.steps[0].yes))
  const injury = quotes.find((leg) => leg.quality?.injury)?.quality?.injury
  const milestonePrices = (milestonesOnly || moreMilestones) && <div className="flex flex-wrap gap-2">
          {milestones.map((leg) => {
            const on = selected.includes(leg.id)
            const stat = STATS[leg.stat] ?? leg.stat
            return <button key={leg.id} type="button" aria-pressed={on} disabled={locked && !on} onClick={() => toggle(leg.id)}
              aria-label={`At least ${player.player} ${leg.side} ${stat}${leg.pick ? ', model pick' : ''}`}
              className={`relative min-h-11 rounded-lg border px-2.5 py-1.5 text-left text-xs font-bold ${
                on ? 'border-button bg-button text-button-text' : 'border-line bg-raised-2 hover:border-line-strong'}`}>
              {leg.pick && <PickStar on={on} />}
              <span className="block">{leg.side} {stat}</span><span className="tabular-nums">{american(leg.odds)}</span>
              {leg.model_pct != null && <span className="ml-1 font-medium" aria-label="Model estimate">· {Math.round(leg.model_pct)}%</span>}
            </button>
          })}
    </div>

  return <article aria-label={player.player} className="rounded-xl border border-line bg-raised">
    <div className="flex items-center gap-2.5 border-b border-line px-3 py-2.5">
      {player.photo && <Photo src={player.photo} size={38} />}
      <div>
        <h4 className="text-sm font-black">{player.player}<InjuryBadge status={injury} /></h4>
        {(player.team || minutes != null) && <p className="text-xs text-muted">
          {[player.team, minutes != null && `${minutes.toFixed(1)} min · last 10`].filter(Boolean).join(' · ')}
        </p>}
      </div>
    </div>
    {milestonesOnly ? <div className="p-3">{milestonePrices}</div> : <>
      <PropRow row={main} slip={selected} toggle={toggle} kalshi={kalshi} compact locked={locked} preferMain={!onlyStarred} />
      {(otherLines.length > 0 || moreMilestones) && <details className="border-t border-line px-3">
        <summary className="min-h-11 cursor-pointer py-3 text-xs font-bold text-accent" aria-label={`More props for ${player.player}`}>
          More props and alternate lines
        </summary>
        {otherLines.map((row) => <PropRow key={row.key} row={row} slip={selected} toggle={toggle} kalshi={kalshi}
          compact locked={locked} preferMain={!onlyStarred} />)}
        {moreMilestones && <div className="pb-3">
          <p className="mb-2 text-xs font-semibold text-muted">Milestones</p>
          {milestonePrices}
        </div>}
      </details>}
    </>}
  </article>
}
