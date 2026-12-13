import { Fragment, useEffect, useRef, useState } from 'react'
import type { Leg } from '../lib/api'
import { american, defaultStep, ladderRows, type Row, type Step } from '../lib/ladder'
import { PropEvidence } from './PropEvidence'
import { Empty, InjuryBadge, Photo, Pills, RecentRecord } from './ui'

export const STATS: Record<string, string> = { points: 'Points', rebounds: 'Rebounds', assists: 'Assists', threes: '3PM' }
const SHOWN = 6     // players listed before "Show all"; the biggest names come first
export const normalize = (text: string) => text.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim()

export function PropsBrowser({ legs, selected, toggle, kalshi, expanded = false, other, searchOnly = false, loading = false }: {
  legs: Leg[]; selected: number[]; toggle: (id: number) => void; kalshi: boolean
  /** list everyone from the start (one game is chosen, so the list is already short) */
  expanded?: boolean
  /** another price source to offer when this one has no lines for the chosen stat */
  other?: { name: string; go: () => void }
  /** list nothing until a name is typed (or "On my slip" is ticked): a finder, not a list */
  searchOnly?: boolean
  loading?: boolean
}) {
  const [query, setQuery] = useState('')
  const [stat, setStat] = useState('points')
  const [onlySelected, setOnlySelected] = useState(false)
  const [all, setAll] = useState(false)
  const hasLines = legs.some((leg) => leg.stat === stat)
  const rows = ladderRows(legs).filter((row) => row.stat === stat
    && normalize(row.player).includes(normalize(query))
    && (!onlySelected || row.steps.some((step) => selected.includes(step.yes.id) || (step.no && selected.includes(step.no.id)))))
  const open = all || expanded || query !== '' || onlySelected
  const idle = searchOnly && query === '' && !onlySelected
  return <section aria-label="Player props">
    <div className="flex flex-wrap items-center gap-2">
      {!searchOnly && <Pills value={stat} onChange={setStat} options={Object.entries(STATS).map(([id, label]) => ({ id, label }))} />}
      <input aria-label="Find a player" type="search" placeholder="Search players" value={query} onChange={(e) => setQuery(e.target.value)}
        className="min-h-11 min-w-40 flex-1 rounded-xl border border-line bg-raised px-4 text-base sm:text-sm" />
      <label className="flex min-h-11 shrink-0 cursor-pointer items-center gap-2 text-xs text-muted">
        <input type="checkbox" checked={onlySelected} onChange={(e) => setOnlySelected(e.target.checked)} className="size-4 accent-accent" />On my slip
      </label>
    </div>
    {searchOnly && !idle && !loading && <div className="mt-2">
      <Pills label="Player prop stat" value={stat} onChange={setStat} options={Object.entries(STATS).map(([id, label]) => ({ id, label }))} compact />
    </div>}
    {loading ? (!idle && <p role="status" className="mt-2 text-sm text-muted">Loading player props…</p>)
      : idle && legs.length ? null : !hasLines ? <div className="mt-3 rounded-2xl border border-dashed border-line px-5 py-6 text-center">
      <div className="font-bold">No {STATS[stat]} lines from this price source</div>
      {other && <button type="button" onClick={other.go} className="mt-3 min-h-10 rounded-full bg-button px-4 text-sm font-bold text-button-text">See {other.name} lines</button>}
    </div> : idle ? null : rows.length === 0 ? <div className="mt-3"><Empty title="No matching props" hint="Try another game or player." /></div> : <>
      <p className="mt-3 text-xs text-muted">Tap a price to add it to your slip. ⓘ shows other lines and the numbers behind a prop.</p>
      <div className="mt-2 divide-y divide-line overflow-hidden rounded-2xl border border-line bg-raised">{(open ? rows : rows.slice(0, SHOWN)).map((row) => <PropRow key={row.key} row={row} slip={selected} toggle={toggle} kalshi={kalshi} />)}</div>
      {!open && rows.length > SHOWN && <button type="button" onClick={() => setAll(true)}
        className="mt-3 min-h-11 w-full rounded-full border border-line text-sm font-semibold hover:border-line-strong">Show all {rows.length} players</button>}
    </>}
  </section>
}

/** The share over the other books' no-vig price, e.g. "4.2% over fair". */
const edgeText = (leg: Leg) => (leg.price_edge != null ? `${leg.price_edge.toFixed(1)}% over fair` : '')

/** The corner mark on a starred price button. */
export function PickStar({ on = false }: { on?: boolean }) {
  return <span aria-hidden className={`absolute -right-1 -top-1.5 grid size-4 place-items-center rounded-full text-[9px] font-black ${on ? 'bg-text text-ink' : 'bg-good text-ink'}`}>★</span>
}

/** `compact` is for a row under its player's own heading: no photo, the stat named instead. */
export function PropRow({ row, slip, toggle, kalshi, compact = false, locked = false, preferMain = false }: {
  row: Row; slip: number[]; toggle: (id: number) => void; kalshi: boolean; compact?: boolean
  /** the game has started: its pregame prices can't be added, only taken off the slip */
  locked?: boolean
  /** Use the market's default line first unless the player already selected another. */
  preferMain?: boolean
}) {
  const selected = row.steps.find((s) => slip.includes(s.yes.id) || (s.no && slip.includes(s.no.id)))
  const selection = selected ? `${selected.yes.id}:${slip.includes(selected.yes.id) ? 'yes' : 'no'}` : ''
  // the model's tracked pick on this prop, if it made one: the row opens on that line
  const pickStep = preferMain ? undefined : row.steps.find((s) => s.yes.pick || s.no?.pick)
  // the step being looked at; a new selection (from an idea, say) brings its own step into view
  const [choice, setChoice] = useState({ id: (selected ?? pickStep ?? defaultStep(row)).yes.id, selection })
  const step = (choice.selection === selection ? row.steps.find((s) => s.yes.id === choice.id) : selected) ?? defaultStep(row)
  const noSelected = step.no !== null && slip.includes(step.no.id)
  const label = STATS[row.stat] ?? row.stat
  const stepText = (s: Step) => (kalshi || s.yes.side.endsWith('+') ? `${s.threshold}+` : String(s.yes.line))

  const strip = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)
  // the other lines live in the details; keep the chosen one in the middle of their strip
  useEffect(() => {
    const box = strip.current
    const on = box?.querySelector<HTMLElement>('[data-on]')
    if (box && on) box.scrollLeft = on.offsetLeft - box.clientWidth / 2 + on.offsetWidth / 2
  }, [step.yes.id, open])

  // a sportsbook price button: the bet on top, the price underneath
  const button = (leg: Leg, no = false) => {
    const on = slip.includes(leg.id)
    const plus = kalshi || leg.side.endsWith('+')
    const word = plus ? (no ? 'No' : 'Yes') : (no ? 'Under' : 'Over')
    const name = kalshi ? word : leg.side.endsWith('+') ? 'At least' : word
    const top = kalshi ? `${word} ${stepText(step)}` : plus ? stepText(step) : `${compact ? word : no ? 'U' : 'O'} ${leg.line}`
    const price = american(leg.odds)
    return <button type="button" aria-pressed={on} aria-label={`${name} ${row.player} ${stepText(step)} ${label}${leg.pick ? (leg.signal === 'both' ? ', model and price pick' : ', model pick') : leg.signal === 'price' ? ', price over fair' : ''}`} onClick={() => toggle(leg.id)} disabled={locked && !on}
      className={`relative flex h-12 disabled:cursor-not-allowed disabled:opacity-40 w-[4.25rem] shrink-0 sm:w-[5.25rem] flex-col items-center justify-center rounded-lg border leading-tight transition-colors ${on ? 'border-button bg-button text-button-text' : leg.pick ? 'border-good bg-raised-2 hover:border-good' : 'border-line bg-raised-2 hover:border-line-strong'}`}>
      {leg.pick && <PickStar on={on} />}
      {!leg.pick && leg.signal === 'price' && <span aria-hidden className={`absolute -top-1.5 right-0.5 rounded px-0.5 text-[9px] font-black leading-tight ${on ? 'bg-raised text-accent' : 'bg-accent/15 text-accent'}`}>+EV</span>}
      <span className={`text-[11px] font-semibold ${on ? '' : 'text-muted'}`}>{top}</span>
      <span className={`text-sm font-black tabular-nums ${on ? '' : 'text-accent'}`}>{price}</span>
    </button>
  }
  const picked = step.yes.pick ? step.yes : step.no?.pick ? step.no : null
  const pickModel = picked?.projection_model || 'Model'
  const pickText = picked && (kalshi ? `${picked === step.no ? 'No' : 'Yes'} ${stepText(step)}`
    : picked.side.endsWith('+') ? stepText(step) : `${picked.side} ${picked.line}`)
  const projection = step.yes.projection ?? step.no?.projection
  // a side only the price screen likes: worth a look, not starred
  const priced = [step.yes, step.no].find((l): l is Leg => !!l && l.signal === 'price' && !l.side.endsWith('+'))

  const average = row.average && (row.average.season != null || row.average.last10 != null) ? row.average : null

  // like a sportsbook: who, their averages, two prices; everything else behind the details button
  return <div className="px-3 py-2">
    <div className="flex items-center gap-2 sm:gap-2.5">
      {!compact && <div className="hidden sm:block"><Photo src={row.photo} size={36} /></div>}
      <div className="min-w-0 flex-1">
        <div className="line-clamp-2 text-sm font-bold leading-tight">{compact ? label : row.player}<InjuryBadge status={step.yes.quality?.injury} /></div>
        {pickText && <div className="mt-0.5 text-xs font-bold text-good">★ {compact
          ? (picked?.signal === 'both' ? 'Model + price' : `${pickModel} pick`)
          : picked?.signal === 'both'
            ? <>{pickModel} + price: {pickText} · {edgeText(picked)}</> : <>{pickModel} pick: {pickText}</>}</div>}
        {!pickText && priced && <div className="mt-0.5 text-xs font-bold text-accent">{compact
          ? 'Price signal' : `+EV price: ${priced.side} ${priced.line} · ${edgeText(priced)}`}</div>}
        {compact ? <div className="mt-1 space-y-0.5 text-xs leading-snug text-muted tabular-nums">
          {projection != null && <p>Projection <b className="text-text">{projection.toFixed(1)}</b></p>}
          {average?.last10 != null ? <p>Last 10 avg <b className="text-text">{average.last10.toFixed(1)}</b></p>
            : average?.season != null && <p>Season avg <b className="text-text">{average.season.toFixed(1)}</b></p>}
        </div> : <div className="mt-0.5 text-xs leading-snug tabular-nums text-muted">
          {[row.game_short,
            average && <>avg <b className="text-text">{average.season?.toFixed(1) ?? '–'}</b> · L10 <b className="text-text">{average.last10?.toFixed(1) ?? '–'}</b></>,
            projection != null && <>proj <b className="text-text">{projection.toFixed(1)}</b></>,
            <RecentRecord recent={(noSelected && step.no ? step.no : step.yes).recent} />]
            .filter(Boolean).map((part, i) => <Fragment key={i}>{i > 0 && ' · '}<span>{part}</span></Fragment>)}
        </div>}
      </div>
      <div className="flex shrink-0 gap-1 sm:gap-1.5">{button(step.yes)}{step.no && button(step.no, true)}</div>
      <button type="button" aria-expanded={open} aria-label={`Details for ${row.player} ${label}`} onClick={() => setOpen((v) => !v)}
        className={`grid size-7 shrink-0 place-items-center sm:size-8 rounded-full text-sm ${open ? 'bg-raised-2 text-text' : 'text-muted hover:text-text'}`}>
        {open ? '✕' : 'ⓘ'}
      </button>
    </div>
    {open && <div className="mt-2 space-y-2 rounded-xl bg-raised-2/60 p-3 text-xs text-muted">
      {compact && average?.season != null && <p>Season avg <b className="text-text">{average.season.toFixed(1)}</b></p>}
      {row.steps.length > 1 && <div>
        <div className="mb-1">Other lines</div>
        <div ref={strip} className="no-scrollbar -mx-1 flex gap-1 overflow-x-auto px-1">
          {row.steps.map((s) => {
            const on = s.yes.id === step.yes.id
            const picked = slip.includes(s.yes.id) || (s.no !== null && slip.includes(s.no.id))
            return <button key={s.yes.id} type="button" data-on={on || undefined} aria-current={on || undefined}
              onClick={() => setChoice({ id: s.yes.id, selection })}
              className={`min-h-8 shrink-0 rounded-full px-2.5 font-semibold tabular-nums ${on ? 'bg-button text-button-text' : picked ? 'text-accent ring-1 ring-line' : 'ring-1 ring-line hover:text-text'}`}>
              {stepText(s)}
            </button>
          })}
        </div>
      </div>}
      <PropEvidence key={`${step.yes.id}:${noSelected}`} step={step}
        initialUnder={noSelected} kalshi={kalshi} lineLabel={stepText(step)} />
    </div>}
  </div>
}
