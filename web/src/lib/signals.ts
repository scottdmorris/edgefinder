// How a leg is suggested. Over / Under lines are starred only when the model and the price agree
// ("both"): the model likes the side and the book pays over the other books' no-vig price. X+
// rungs have no price check yet (too few books list them), so their stars stay the model's picks.
import type { Leg } from './api'

export type Signal = 'both' | 'price' | 'model'
export type TopPick = { leg: Leg; kind: Signal }

const isRung = (leg: Leg): boolean => leg.side.endsWith('+')

/** Whether a leg carries the ★ on the board. */
export function starred(leg: Leg): boolean {
  return isRung(leg) ? !!leg.pick : leg.signal === 'both'
}

/** The board's legs with `pick` meaning "starred", and the model's own pick kept as `model_pick`. */
export function withStars(legs: Leg[]): Leg[] {
  return legs.map((leg) => ({ ...leg, model_pick: !!leg.pick, pick: starred(leg) }))
}

const RANK: Record<Signal, number> = { both: 0, price: 1, model: 2 }

/** The day's best suggestions, one per prop: model and price agreeing first (biggest edge first),
 * then price-only, then the model's X+ picks (likeliest first). Games that started are left out. */
export function topPicks(legs: Leg[], started: Set<string>, limit: number): TopPick[] {
  const picks = legs.flatMap((leg): TopPick[] => {
    if (started.has(leg.game)) return []
    if (!isRung(leg) && (leg.signal === 'both' || leg.signal === 'price')) return [{ leg, kind: leg.signal }]
    if (isRung(leg) && leg.model_pick) return [{ leg, kind: 'model' }]
    return []
  })
  const seen = new Set<string>()
  return picks
    .sort((a, b) => RANK[a.kind] - RANK[b.kind]
      || (b.leg.price_edge ?? 0) - (a.leg.price_edge ?? 0)
      || (b.leg.model_pct ?? 0) - (a.leg.model_pct ?? 0))
    .filter(({ leg }) => {
      const key = `${leg.player_id}|${leg.stat}`
      if (seen.has(key)) return false
      seen.add(key)
      return true
    })
    .slice(0, limit)
}
