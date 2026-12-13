// Small building blocks shared by every screen.
import type { ReactNode } from 'react'
import type { Leg } from '../lib/api'

export function Pills<T extends string>({ options, value, onChange, label, hideLabel, compact, underline }: {
  options: readonly { id: T; label: ReactNode }[]
  value: T
  onChange: (id: T) => void
  label?: string
  hideLabel?: boolean
  compact?: boolean
  underline?: boolean
}) {
  return (
    <div>
      {label && !hideLabel && <div className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-muted">{label}</div>}
      <div className={underline ? 'flex flex-wrap gap-x-3 border-b border-line' :
        compact ? 'flex gap-1' : 'flex flex-wrap gap-1.5'} role="radiogroup" aria-label={label ?? 'Options'}>
        {options.map((option, index) => {
          const active = option.id === value
          const focusable = active || (!options.some((item) => item.id === value) && index === 0)
          return (
            <button key={option.id} type="button" role="radio" aria-checked={active}
              tabIndex={focusable ? 0 : -1}
              onClick={() => onChange(option.id)}
              onKeyDown={(event) => {
                let next = index
                if (event.key === 'ArrowRight' || event.key === 'ArrowDown') next = (index + 1) % options.length
                else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') next = (index + options.length - 1) % options.length
                else if (event.key === 'Home') next = 0
                else if (event.key === 'End') next = options.length - 1
                else return
                event.preventDefault()
                onChange(options[next].id)
                ;(event.currentTarget.parentElement?.children[next] as HTMLButtonElement)?.focus()
              }}
              className={underline ? `min-h-11 border-b-2 px-1 text-xs font-semibold transition-colors ${
                active ? 'border-accent text-accent' : 'border-transparent text-muted hover:text-text'}`
                : `border font-semibold transition-colors ${compact
                ? 'min-h-11 min-w-0 flex-1 rounded-lg px-1 text-xs leading-tight'
                : 'min-h-10 rounded-full px-4 text-sm'} ${
                active ? 'border-button bg-button text-button-text'
                  : 'border-line text-text hover:border-line-strong'}`}>
              {option.label}
            </button>
          )
        })}
      </div>
    </div>
  )
}

export function StatStrip({ items }: { items: { value: ReactNode; label: string }[] }) {
  return (
    <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
      {items.map((item) => (
        <div key={item.label} className="rounded-2xl border border-line bg-raised px-4 py-3">
          <div className="text-2xl font-black leading-tight">{item.value}</div>
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted">{item.label}</div>
        </div>
      ))}
    </div>
  )
}

export function Section({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <section className="mt-8">
      <div className="mb-3 flex items-baseline justify-between gap-3">
        <h2 className="text-lg font-extrabold">{title}</h2>
        {aside && <div className="text-xs text-muted">{aside}</div>}
      </div>
      {children}
    </section>
  )
}

export function Photo({ src, size = 44 }: { src: string; size?: number }) {
  return <img src={src} alt="" width={size} height={size * 0.82} loading="lazy"
    className="shrink-0 object-contain object-bottom" style={{ width: size, height: size * 0.82 }} />
}

export function Empty({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="rounded-2xl border border-dashed border-line px-5 py-8 text-center">
      <div className="font-bold">{title}</div>
      {hint && <div className="mt-1 text-sm text-muted">{hint}</div>}
    </div>
  )
}

/** "19/20": how often this exact bet won in the player's last games; green at 90%+. */
export function RecentRecord({ recent }: { recent?: { hits: number; games: number } | null }) {
  if (!recent || recent.games === 0) return null
  const steady = recent.hits / recent.games >= 0.85
  return <span title={`Won in ${recent.hits} of his last ${recent.games} games`}
    className={steady ? 'font-bold text-good' : ''}>L{recent.games} <b className={steady ? '' : 'text-text'}>{recent.hits}/{recent.games}</b></span>
}

export function LegHistory({ leg, showRecent = true }: { leg: Leg; showRecent?: boolean }) {
  const { recent, average } = leg
  const showHits = showRecent && !!recent?.games
  const averages = [average?.last10 != null && `Last 10 avg ${average.last10.toFixed(1)}`,
    average?.season != null && `Season avg ${average.season.toFixed(1)}`].filter(Boolean).join(' · ')
  if (!showHits && !averages) return null
  return <div className="mt-1 flex flex-wrap gap-x-2 gap-y-0.5 text-xs leading-snug tabular-nums">
    {showHits && <span className="font-semibold text-text">Hit in {recent.hits} of last {recent.games}</span>}
    {averages && <span className="text-muted">{averages}</span>}
  </div>
}

/** Tonight's injury-report status, e.g. OUT or DAY-TO-DAY. */
export function InjuryBadge({ status }: { status?: string | null }) {
  if (!status) return null
  return <span className={`ml-1.5 inline-block rounded px-1 align-middle text-[10px] font-black ${status === 'OUT' ? 'bg-bad/20 text-bad' : 'bg-warn/20 text-warn'}`}>{status}</span>
}
