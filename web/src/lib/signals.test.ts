import { expect, it } from 'vitest'
import type { Leg } from './api'
import { starred, topPicks, withStars } from './signals'

const leg = (id: number, over: Partial<Leg>): Leg => ({
  id, player: `P${id}`, player_id: id, photo: '', game: 'A @ B', game_short: 'A@B', stat: 'points',
  stat_label: 'Points', side: 'Over', line: 20.5, bet: 'Over 20.5', odds: -110, model_pct: 50,
  market_pct: 50, chance_pct: 50, ev_pct: 0, average: null, ...over,
} as Leg)

it('stars Over / Under only when model and price agree, and X+ on the model alone', () => {
  expect(starred(leg(1, { pick: true, signal: 'model' }))).toBe(false)
  expect(starred(leg(1, { pick: true, signal: 'both' }))).toBe(true)
  expect(starred(leg(1, { pick: true, signal: 'both', starred: false, ev_pct: 2.0 }))).toBe(false)
  expect(starred(leg(1, { signal: 'both', starred: true }))).toBe(true)
  expect(starred(leg(1, { signal: 'price' }))).toBe(false)
  expect(starred(leg(1, { side: '25+', pick: true, signal: 'model' }))).toBe(true)
  const [shown] = withStars([leg(1, { pick: true, signal: 'model' })])
  expect([shown.pick, shown.model_pick]).toEqual([false, true])
})

it('lists agreement first, then price, then X+ model picks, one per prop and none from started games', () => {
  const legs = withStars([
    leg(1, { signal: 'price', price_edge: 9 }),
    leg(2, { pick: true, signal: 'both', price_edge: 4 }),
    leg(3, { side: '20+', pick: true, signal: 'model', model_pct: 80 }),
    leg(3, { id: 4, side: '25+', pick: true, signal: 'model', model_pct: 60 }),
    leg(5, { pick: true, signal: 'model' }),                         // O/U model-only: not a top pick
    leg(6, { pick: true, signal: 'both', price_edge: 8, game: 'C @ D' }),
  ])
  const picks = topPicks(legs, new Set(['C @ D']), 10)
  expect(picks.map((p) => [p.leg.id, p.kind])).toEqual([[2, 'both'], [1, 'price'], [3, 'model']])
})
