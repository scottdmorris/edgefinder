// Every model against the market's own chance, per price source and stat: is it more accurate
// than the price, and what did its picks return. Updated after each night's settle.
import type { Scorecard as ScorecardData, ScorecardRow } from '../lib/api'
import { Section } from './ui'

const BOOKS: Record<string, string> = { fanduel: 'FanDuel', draftkings: 'DraftKings', kalshi: 'Kalshi' }
const STATS: Record<string, string> = { points: 'Points', rebounds: 'Rebounds', assists: 'Assists', threes: '3PM' }

const pct = (v: number | null) => (v == null ? '–' : `${v > 0 ? '+' : ''}${v.toFixed(1)}%`)

/** One line on where things stand, for the top of the section. */
export function headline(card: ScorecardData): string {
  if (!card.rows.length) return 'Not enough settled lines to score any model yet.'
  if (!card.beat) return `None of the ${card.rows.length} model and market pairs is more accurate than the market's own chance yet.`
  return `${card.beat} of ${card.rows.length} model and market pairs are more accurate than the market's own chance.`
}

function Row({ row }: { row: ScorecardRow }) {
  const roiSure = row.roi_low_pct != null && row.roi_high_pct != null && (row.roi_low_pct > 0 || row.roi_high_pct < 0)
  return <tr className="border-t border-line">
    <td className="py-2 pr-3"><div className="font-bold">{row.model_name}</div><div className="text-xs text-muted">{BOOKS[row.book] ?? row.book} · {STATS[row.stat] ?? row.stat}</div></td>
    <td className={`py-2 pr-3 font-bold ${row.beats_market ? 'text-good' : 'text-bad'}`}>
      {row.beats_market ? 'Beats it' : 'Worse'}
      <div className="text-xs font-normal text-muted">{row.brier_model.toFixed(3)} vs {row.brier_market.toFixed(3)}</div>
    </td>
    <td className="py-2 pr-3 tabular-nums">
      <span className={roiSure ? (row.roi_pct! > 0 ? 'font-bold text-good' : 'font-bold text-bad') : ''}>{pct(row.roi_pct)}</span>
      <div className="text-xs text-muted">{pct(row.roi_low_pct)} to {pct(row.roi_high_pct)} · {row.picks} picks</div>
    </td>
    <td className="py-2 tabular-nums">{pct(row.clv_pct)}</td>
  </tr>
}

export function Scorecard({ card }: { card: ScorecardData }) {
  return <Section title="Model scorecard" aside={card.through ? `${card.nights} nights through ${card.through}` : undefined}>
    <p className="text-sm font-semibold">{headline(card)}</p>
    <p className="mt-1 text-xs text-muted">
      Accuracy: each model’s chance on every settled line against the market’s own no-vig chance (Brier score, lower is better;
      “beats it” means lower log loss). Return: its picks at one unit each, with a 95% range from resampling whole nights.
      Fair close: each pick’s price against the closing price with the margin removed. Only pairs with 150+ settled lines.
    </p>
    {card.rows.length > 0 && <div className="mt-3 overflow-x-auto rounded-2xl border border-line bg-raised px-3" role="region" aria-label="Model scorecard" tabIndex={0}>
      <table className="w-full min-w-[34rem] text-sm">
        <thead><tr className="text-left text-xs text-muted">
          <th className="py-2 pr-3 font-semibold">Model</th><th className="py-2 pr-3 font-semibold">vs market</th>
          <th className="py-2 pr-3 font-semibold">Return on picks</th><th className="py-2 font-semibold">vs fair close</th>
        </tr></thead>
        <tbody>{card.rows.map((row) => <Row key={`${row.book}|${row.stat}|${row.model}`} row={row} />)}</tbody>
      </table>
    </div>}
  </Section>
}
