// Live: tonight's suggested slips as the trials recorded them before tip-off, each followed leg
// by leg. They are fixed at their pregame prices, so this shows how a suggestion is doing, not
// a slip that can still be bet.
import type { SuggestedLive, TrackedLeg } from '../lib/api'
import { bettingStyleLabel } from '../lib/bettingStyles'
import { Photo } from './ui'

const BADGE: Record<string, string> = {
  Hit: 'bg-good/15 text-good', Alive: 'bg-button/10 text-text', Missed: 'bg-bad/15 text-bad',
  'Not started': 'bg-raised-2 text-muted', "Didn't play": 'bg-raised-2 text-muted',
}

/** "3 hit · 1 alive · 1 to start": how far along a slip is, in one line. */
export function tally(legs: TrackedLeg[]): string {
  const count = (status: string) => legs.filter((leg) => leg.status === status).length
  return [[count('Hit'), 'hit'], [count('Missed'), 'missed'], [count('Alive'), 'alive'],
    [count('Not started'), 'to start'], [count("Didn't play"), 'void']]
    .filter(([n]) => n).map(([n, word]) => `${n} ${word}`).join(' · ')
}

function LegRow({ leg }: { leg: TrackedLeg }) {
  const bar = leg.status === 'Missed' ? 'bg-bad' : leg.status === 'Hit' ? 'bg-good' : 'bg-text'
  return <li className="py-2">
    <div className="flex items-center gap-3">
      <Photo src={leg.photo} size={32} />
      <div className="min-w-0 flex-1">
        <div className="truncate text-sm font-bold">{leg.player} <span className="font-semibold text-muted">· {leg.bet}</span></div>
        <div className="truncate text-xs text-muted">{leg.detail} · {leg.game}</div>
      </div>
      {leg.have !== null && <span className="text-sm font-black tabular-nums">{leg.have}<span className="text-xs text-muted">/{leg.target}</span></span>}
      <span className={`shrink-0 rounded-full px-2 py-0.5 text-[11px] font-bold ${BADGE[leg.status] ?? ''}`}>{leg.status}</span>
    </div>
    {leg.have !== null && <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-line">
      <div className={`h-full rounded-full transition-all duration-700 ${bar}`} style={{ width: `${Math.round(leg.progress * 100)}%` }} />
    </div>}
    {leg.alert && <div className="mt-1 text-xs font-semibold text-warn">{leg.alert}.</div>}
  </li>
}

export function SuggestedTracker({ slips, error }: { slips: SuggestedLive[] | null; error: string | null }) {
  if (!slips) return error ? <p role="alert" className="mt-6 text-sm text-warn">Tonight’s suggested slips: {error}</p> : null
  return <section className="mt-6" aria-label="Tonight’s suggested slips">
    <h2 className="text-lg font-extrabold">Tonight’s suggested slips</h2>
    <p className="mb-2 text-xs text-muted">The first slip of each kind the app suggested before tip-off, at the prices it had then. Paper tracking, not bets.</p>
    {!slips.length && <p className="rounded-2xl border border-dashed border-line px-4 py-4 text-sm text-muted">
      No suggested slips were recorded for tonight yet. They are saved when each game’s early prices arrive, 2.5 to 4 hours before tip.
    </p>}
    <div className="space-y-2">
      {slips.map((slip) => {
        const legs = slip.tracked?.legs ?? []
        return <details key={slip.id} className="rounded-2xl border border-line bg-raised px-4 py-3">
          <summary className="flex min-h-10 cursor-pointer list-none items-center gap-3">
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-bold">{bettingStyleLabel(slip.style)} · {slip.legs_count} legs · {slip.book_name}</div>
              <div className="truncate text-xs text-muted">{legs.length ? tally(legs) : slip.error ?? 'Waiting for the games'} · paid {slip.pays.toFixed(2)}× · {slip.chance_pct.toFixed(0)}% chance</div>
            </div>
            {slip.tracked && <span className={`shrink-0 rounded-full px-2.5 py-1 text-xs font-bold ${BADGE[slip.tracked.status] ?? ''}`}>{slip.tracked.status}</span>}
          </summary>
          {legs.length > 0 && <ul className="mt-1 divide-y divide-line">{legs.map((leg) => <LegRow key={leg.id} leg={leg} />)}</ul>}
          {slip.error && <p className="mt-2 text-xs text-warn">{slip.error}</p>}
        </details>
      })}
    </div>
  </section>
}
