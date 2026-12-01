import type { SpreadTrialData } from '../lib/api'
import { american } from '../lib/ladder'
import { Section } from './ui'

const percent = (value: number | null) => value === null ? '—' : `${value.toFixed(1)}%`
const lockedTime = (iso: string) => new Date(iso).toLocaleString('en-US', {
  month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit', timeZone: 'America/New_York',
})

export function SpreadTrial({ trial }: { trial: SpreadTrialData }) {
  return <Section title="6+ point spread trial" aside="Prospective paper record">
    <div className="rounded-2xl border border-line bg-raised p-4">
      <p className="text-sm text-muted">Shot profile on FanDuel’s prop board against the DraftKings spread. The first qualifying pregame snapshot locks one unit per game.</p>
      <dl className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
        {[
          ['Record (W–L–P)', `${trial.wins}–${trial.losses}–${trial.pushes}`],
          ['Hit rate', percent(trial.hit_pct)],
          ['Flat-unit ROI', percent(trial.roi_pct)],
          ['Net units', `${trial.units > 0 ? '+' : ''}${trial.units.toFixed(2)}`],
        ].map(([label, value]) => <div key={label} className="rounded-xl bg-ink p-2.5">
          <dt className="text-xs font-semibold text-muted">{label}</dt>
          <dd className="text-xl font-black tabular-nums">{value}</dd>
        </div>)}
      </dl>
      <p className="mt-2 text-xs text-muted">{trial.graded} graded · {trial.pending} pending. Pushes refund the stake and are excluded from hit rate.</p>
      {trial.recent.length ? <details className="mt-3 border-t border-line pt-2">
        <summary className="cursor-pointer py-2 text-sm font-semibold">Recent locked picks</summary>
        <ul className="divide-y divide-line">
          {trial.recent.map((row) => <li key={row.event_id} className="py-2 text-sm">
            <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
              <b>{row[row.side]} {row.line > 0 ? '+' : ''}{row.line} ({american(row.odds)})</b>
              <span className="capitalize text-muted">{row.result}</span>
            </div>
            <p className="mt-0.5 text-xs tabular-nums text-muted">
              {row.away} {row.model_away.toFixed(1)} @ {row.home} {row.model_home.toFixed(1)} projected
              {' · '}{Math.abs(row.gap).toFixed(1)} pt gap · Locked {lockedTime(row.locked_at)} ET
            </p>
          </li>)}
        </ul>
      </details> : <p className="mt-3 text-sm text-muted">No qualifying games locked yet.</p>}
    </div>
  </Section>
}
