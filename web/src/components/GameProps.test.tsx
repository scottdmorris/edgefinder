// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import type { BoardGame, Leg } from '../lib/api'
import { GameCards } from './GameCards'
import { GameProps } from './GameProps'

afterEach(cleanup)
const game: BoardGame = { game: 'Memphis Grizzlies @ Charlotte Hornets', short: 'MEM @ CHA',
  tip: '2026-11-24T00:00:00Z', away: 'MEM', home: 'CHA', away_logo: '', home_logo: '', players: 2 }
const base = { photo: '', game: game.game, game_short: game.short, stat_label: 'Points', odds: -110,
  market_pct: 52, model_pct: 55, chance_pct: 53, average: null } as const
const leg = (id: number, player: string, player_id: number, team: string, stat: string, side: string, line: number, odds = -110) =>
  ({ ...base, id, player, player_id, team, stat, side, line, odds, bet: `${side} ${line} ${stat}` }) as Leg
const legs = [
  leg(1, 'Coby White', 1, 'CHA', 'points', 'Over', 17.5), leg(2, 'Coby White', 1, 'CHA', 'points', 'Under', 17.5),
  leg(3, 'Coby White', 1, 'CHA', 'threes', 'Over', 1.5), leg(4, 'Coby White', 1, 'CHA', 'threes', 'Under', 1.5),
  leg(5, 'Ja Morant', 2, 'MEM', 'points', 'Over', 24.5), leg(6, 'Ja Morant', 2, 'MEM', 'points', 'Under', 24.5),
]
const rungs = [leg(7, 'Ja Morant', 2, 'MEM', 'points', '20+', 19.5, -250), leg(8, 'Ja Morant', 2, 'MEM', 'points', '30+', 29.5, 260),
  leg(9, 'Ja Morant', 2, 'MEM', 'points', '25+', 24.5, 110)]
const openProps = () => fireEvent.click(screen.getByRole('radio', { name: 'Player props' }))

it('lists games as cards in the order given, with a choice for every game', () => {
  const choose = vi.fn()
  const other = { ...game, game: 'Bulls @ Knicks', short: 'CHI @ NYK', away: 'CHI', home: 'NYK', players: 9 }
  render(<GameCards games={[game, other]} value="__all__" all="__all__" onChange={choose} />)
  const cards = screen.getAllByRole('button')
  expect(cards.map((c) => c.getAttribute('aria-label') ?? c.textContent)).toEqual([
    'All games', expect.stringMatching(/^MEM @ CHA, .+, 2 players$/), expect.stringMatching(/^CHI @ NYK, .+, 9 players$/)])
  expect(cards[0].getAttribute('aria-pressed')).toBe('true')
  fireEvent.click(cards[2])
  expect(choose).toHaveBeenCalledWith('Bulls @ Knicks')
})

it('lays the games out as a list to choose from, with no "All games" card', () => {
  render(<GameCards games={[game]} value="" onChange={vi.fn()} layout="list" />)
  expect(screen.queryByRole('button', { name: 'All games' })).toBeNull()
  expect(screen.getByRole('button', { name: /^MEM @ CHA/ })).toBeTruthy()
})

it('shows players from both teams by recent minutes and opens another stat within a player', () => {
  const back = vi.fn()
  const averaged = legs.map((l) => ({ ...l,
    average: l.player === 'Coby White' ? { season: 29.2, last10: 31 } : { season: 25.1, last10: 24 },
    minutes_last10: l.player === 'Coby White' ? 27.8 : 34.2,
  }))
  render(<GameProps game={game} legs={averaged} selected={[]} toggle={vi.fn()} kalshi={false} onBack={back} />)
  openProps()
  expect(screen.getAllByRole('article').map((card) => card.getAttribute('aria-label'))).toEqual(['Ja Morant', 'Coby White'])
  const overs = screen.getAllByRole('button', { name: /^Over .* Points$/ })
  expect(overs.map((b) => b.getAttribute('aria-label'))).toEqual(['Over Ja Morant 24.5 Points', 'Over Coby White 17.5 Points'])
  expect(overs[0].textContent).toBe('Over 24.5-110')
  expect(screen.getByText(/MEM · 34.2 min/)).toBeTruthy()
  const more = screen.getByLabelText('More props for Coby White')
  expect(more.closest('details')?.open).toBe(false)
  fireEvent.click(more)
  expect(more.closest('details')?.open).toBe(true)
  expect(screen.getByRole('button', { name: 'Over Coby White 1.5 3PM' })).toBeTruthy()
  expect(screen.getByRole('article', { name: 'Ja Morant' })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '‹ All games' }))
  expect(back).toHaveBeenCalled()
})

it('opens on main Over and Under prices and discloses the selected milestone with other rungs', () => {
  const toggle = vi.fn()
  const record = { points: { model: 'Shot profile', wins: 47, losses: 68, units: -15.6, roi_pct: -13.6 } }
  render(<GameProps game={game} legs={[...legs, ...rungs]} selected={[9]} toggle={toggle} kalshi={false} xPlusRecord={record} />)
  openProps()
  expect(screen.getByRole('button', { name: 'Over Ja Morant 24.5 Points' })).toBeTruthy()
  const more = screen.getByLabelText('More props for Ja Morant')
  expect(more.closest('details')?.open).toBe(false)
  fireEvent.click(more)
  expect(more.closest('details')?.open).toBe(true)
  const ladder = screen.getAllByRole('button', { name: /^At least Ja Morant/ })
  expect(ladder.map((b) => b.textContent)).toEqual(['20+ Points-250· 55%', '25+ Points+110· 55%', '30+ Points+260· 55%'])
  expect(ladder[1].getAttribute('aria-pressed')).toBe('true')
  fireEvent.click(ladder[2])
  expect(toggle).toHaveBeenCalledWith(8)
  expect(screen.getByRole('article', { name: 'Coby White' })).toBeTruthy()
  expect(screen.getByText(/47-68/).textContent).toMatch(/47-68,\s+-15.6 units \(-13.6%\)/)
})

it('drops a player’s unavailable markets after a switch of book or day', () => {
  const props = { game, selected: [], toggle: vi.fn(), kalshi: false }
  const threesRung = leg(10, 'Coby White', 1, 'CHA', 'threes', '2+', 1.5, 120)
  const { rerender } = render(<GameProps {...props} legs={[...legs, ...rungs, threesRung]} />)
  openProps()
  fireEvent.click(screen.getByLabelText('More props for Coby White'))
  expect(screen.getByRole('button', { name: 'Over Coby White 1.5 3PM' })).toBeTruthy()
  rerender(<GameProps {...props} legs={[...legs, ...rungs].filter((l) => l.stat === 'points')} />)
  expect(screen.queryByLabelText('More props for Coby White')).toBeNull()
  expect(screen.getByRole('button', { name: 'Over Coby White 17.5 Points' })).toBeTruthy()
})

it('skips the alternate control when a player has only a main line', () => {
  render(<GameProps game={game} legs={legs} selected={[]} toggle={vi.fn()} kalshi={false} />)
  openProps()
  expect(screen.queryByLabelText('More props for Ja Morant')).toBeNull()
})

const priced: BoardGame = { ...game, moneyline: { book: 'fanduel', away_odds: 128, home_odds: -150,
  away_pct: 42.2, home_pct: 57.8, as_of: '2026-11-23T23:00:00+00:00' } }

it("shows each side's moneyline and no-vig win chance on its game card", () => {
  render(<GameCards games={[priced]} value="__all__" all="__all__" onChange={vi.fn()} />)
  const card = screen.getByRole('button', { name: /^MEM @ CHA/ })
  expect(card.getAttribute('aria-label')).toMatch(/MEM \+128 42% to win, CHA -150 58% to win/)
  expect(card.textContent).toContain('+128')
  expect(card.textContent).toContain('58%')
})

it('leaves the odds off a card whose game has no moneyline yet', () => {
  render(<GameCards games={[game]} value="__all__" all="__all__" onChange={vi.fn()} />)
  const card = screen.getByRole('button', { name: /^MEM @ CHA/ })
  expect(card.getAttribute('aria-label')).not.toMatch(/to win/)
  expect(card.textContent).not.toMatch(/%/)
})

it("shows both teams' moneylines and win chances under the matchup", () => {
  render(<GameProps game={priced} legs={legs} selected={[]} toggle={vi.fn()} kalshi={false} />)
  expect(screen.getByText('MEM', { selector: 'b' }).parentElement?.textContent).toMatch(/MEM \+128 · 42% to win/)
  expect(screen.getByText('CHA', { selector: 'b' }).parentElement?.textContent).toMatch(/CHA -150 · 58% to win/)
  expect(screen.getByTitle('Win chance with the sportsbook margin removed')).toBeTruthy()
})

it('features two different players on Overview and explains the signals', () => {
  const toggle = vi.fn()
  const quality = { eligible: true } as Leg['quality']
  const watched = [
    { ...legs[0], quality, signal: 'both' as const, price_edge: 3, recent: { hits: 12, games: 20 } },
    { ...legs[2], quality, signal: 'price' as const, price_edge: 8 },
    { ...legs[4], quality, chance_pct: 65, average: { last10: 24.6, season: 25.1 } },
    { ...leg(12, 'Injury listing', 3, 'MEM', 'points', 'Over', 9.5), chance_pct: 95,
      quality: { ...quality, injury: 'QUESTIONABLE' } as Leg['quality'] },
  ]
  const { rerender } = render(<GameProps game={priced} legs={watched} selected={[]} toggle={toggle} kalshi={false} />)
  const featured = screen.getByRole('region', { name: 'Featured props' })
  expect(screen.queryByRole('heading', { name: 'All player props' })).toBeNull()
  expect(within(featured).getAllByRole('listitem')).toHaveLength(2)
  expect(within(featured).getByText('Model and price agree')).toBeTruthy()
  expect(within(featured).getByText('Hit in 12 of last 20')).toBeTruthy()
  expect(within(featured).getByText('65% estimated to hit')).toBeTruthy()
  expect(within(featured).getByText('Last 10 avg 24.6 · Season avg 25.1')).toBeTruthy()
  expect(within(featured).queryByText('Injury listing')).toBeNull()
  const add = within(featured).getByRole('button', { name: 'Add Coby White Over 17.5 points' })
  fireEvent.click(add)
  expect(toggle).toHaveBeenCalledWith(1)
  rerender(<GameProps game={{ ...priced, started: true }} legs={watched} selected={[1]} toggle={toggle} kalshi={false} />)
  expect(screen.queryByRole('region', { name: 'Featured props' })).toBeNull()
  expect(screen.getByRole('link', { name: 'See scores on Live' }).getAttribute('href')).toBe('#/live')
})

it("marks the model's tracked picks on their prices and can filter to players with picks", () => {
  const picked = legs.map((l) => (l.id === 6 ? { ...l, pick: true, projection: 21.3 } : l))
  render(<GameProps game={game} legs={[...picked, ...rungs.map((r) => (r.id === 9 ? { ...r, pick: true } : r))]}
    selected={[]} toggle={vi.fn()} kalshi={false} />)
  openProps()
  expect(screen.getByRole('button', { name: 'Under Ja Morant 24.5 Points, model pick' })).toBeTruthy()
  fireEvent.click(screen.getByLabelText('More props for Ja Morant'))
  expect(screen.getByRole('button', { name: 'At least Ja Morant 25+ Points, model pick' })).toBeTruthy()
  fireEvent.click(screen.getByRole('radio', { name: 'Starred picks' }))
  expect(screen.getByRole('button', { name: 'Under Ja Morant 24.5 Points, model pick' })).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'At least Ja Morant 20+ Points' })).toBeNull()
  expect(screen.getByText('★ Model pick')).toBeTruthy()
  expect(screen.getByText('21.3')).toBeTruthy()                         // the model's number on the row
  expect(screen.queryByText('Coby White')).toBeNull()
})

it('lets users find a player by name and explains an empty starred submenu', () => {
  render(<GameProps game={game} legs={legs} selected={[]} toggle={vi.fn()} kalshi={false} />)
  openProps()
  fireEvent.change(screen.getByRole('searchbox', { name: 'Find a player in this game' }), { target: { value: 'morant' } })
  expect(screen.getByRole('article', { name: 'Ja Morant' })).toBeTruthy()
  expect(screen.queryByRole('article', { name: 'Coby White' })).toBeNull()
  fireEvent.change(screen.getByRole('searchbox', { name: 'Find a player in this game' }), { target: { value: '' } })
  fireEvent.click(screen.getByRole('radio', { name: 'Starred picks' }))
  expect(screen.getByText('No starred picks for this game.')).toBeTruthy()
})

it("counts each game's model picks on its card", () => {
  render(<GameCards games={[game]} value="" onChange={vi.fn()} layout="list" picks={{ [game.game]: 3 }} />)
  expect(screen.getByRole('button', { name: /3 picks$/ }).textContent).toContain('★ 3 picks')
})

it('keeps each starred milestone accessible from the player card', () => {
  const ladder = rungs.map((r) => ({ ...r, pick: r.id !== 7 }))      // 25+ and 30+
  render(<GameProps game={game} legs={[...legs, ...ladder]} selected={[]} toggle={vi.fn()} kalshi={false} />)
  openProps()
  fireEvent.click(screen.getByRole('radio', { name: 'Starred picks' }))
  fireEvent.click(screen.getByLabelText('More props for Ja Morant'))
  expect(screen.getByRole('button', { name: 'At least Ja Morant 25+ Points, model pick' })).toBeTruthy()
  expect(screen.getByRole('button', { name: 'At least Ja Morant 30+ Points, model pick' })).toBeTruthy()
})

it('opens milestone prices directly and preserves the chosen props submenu', () => {
  render(<GameProps game={game} legs={[...legs, ...rungs]} selected={[]} toggle={vi.fn()} kalshi={false}
    breakdown={<p>Team stats sample</p>} simulation={<p>Simulation sample</p>} />)
  openProps()
  fireEvent.click(screen.getByRole('radio', { name: 'Milestones' }))
  expect(screen.getAllByRole('button', { name: /^At least Ja Morant/ })).toHaveLength(3)
  expect(screen.queryByRole('article', { name: 'Coby White' })).toBeNull()
  fireEvent.click(screen.getByRole('radio', { name: 'Game breakdown' }))
  expect(screen.getByText('Team stats sample')).toBeTruthy()
  fireEvent.click(screen.getByRole('radio', { name: 'Simulation' }))
  expect(screen.getByText('Simulation sample')).toBeTruthy()
  openProps()
  expect(screen.getByRole('radio', { name: 'Milestones', checked: true })).toBeTruthy()
})

it("locks a started game's pregame prices but lets a leg already on the slip come off", () => {
  const toggle = vi.fn()
  render(<GameProps game={{ ...game, started: true }} legs={legs} selected={[6]} toggle={toggle} kalshi={false} />)
  expect(screen.getByRole('status').textContent).toMatch(/This game has started/)
  expect((screen.getByRole('button', { name: 'Over Ja Morant 24.5 Points' }) as HTMLButtonElement).disabled).toBe(true)
  const onSlip = screen.getByRole('button', { name: 'Under Ja Morant 24.5 Points' }) as HTMLButtonElement
  expect(onSlip.disabled).toBe(false)
  fireEvent.click(onSlip)
  expect(toggle).toHaveBeenCalledWith(6)
})

it("names the model behind a pick and when the page's prices were recorded", () => {
  const priced = legs.map((l) => ({ ...l, quality: { price_at: '2026-11-23T22:02:00Z' } as Leg['quality'],
    ...(l.id === 3 ? { pick: true, projection_model: 'Recent average' } : {}) }))
  render(<GameProps game={game} legs={priced} selected={[]} toggle={vi.fn()} kalshi={false} />)
  expect(screen.getByText(/prices recorded/)).toBeTruthy()
  openProps()
  fireEvent.click(screen.getByLabelText('More props for Coby White'))
  expect(screen.getByText('★ Recent average pick')).toBeTruthy()
})

it('shows a started game on its card and says so', () => {
  render(<GameCards games={[{ ...game, started: true }]} value="" onChange={vi.fn()} layout="list" />)
  const card = screen.getByRole('button', { name: /^MEM @ CHA, started/ })
  expect(card.textContent).toContain('Started')
})
