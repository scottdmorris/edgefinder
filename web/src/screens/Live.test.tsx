// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { Live, MyPlayers, Overview } from './Live'
import { api, type BoxRow, type GameCard, type MoneylinePoint, type TrackedLeg } from '../lib/api'
import { LiveMoneylines } from '../components/LiveMarkets'

afterEach(() => { cleanup(); vi.restoreAllMocks() })
const side = (team: string, score: number) => ({ team, score, logo: '', color: '#fff', timeouts: 3, bonus: false, fouls: 0 })
const games: GameCard[] = [['MIL', 'BOS'], ['NYK', 'CHI'], ['DEN', 'LAL']].map(([away, home], i) => ({
  id: String(i), state: 'live', status: '1st Qtr 8:00', away: side(away, 8), home: side(home, 10), detail_available: i !== 2,
}))

it('keeps an inspected moneyline when new quotes arrive and can return to the latest', () => {
  const quote = (minute: string, odds: number, pct: number, live = true): MoneylinePoint => ({
    at: `2026-12-12T22:${minute}:00Z`, live, away_odds: odds, home_odds: -odds,
    away_pct: pct, home_pct: 100 - pct,
  })
  const points = [quote('00', 150, 40, false), quote('03', 125, 44), quote('05', 120, 45)]
  const chart = (quotes: MoneylinePoint[]) => {
    const book = { book: 'kalshi', points: quotes, moneyline_open: true, props: [] }
    return <LiveMoneylines game={games[0]} book={book} books={[book]} source="kalshi"
      selectBook={vi.fn()} checkedAt={quotes.at(-1)!.at} pending={false} />
  }
  const { rerender } = render(chart(points))
  expect(screen.getByRole('button', { name: 'Whole game' }).getAttribute('aria-pressed')).toBe('true')
  expect(screen.getByRole('slider', { name: 'Inspect moneyline history' }).getAttribute('max')).toBe('1')
  fireEvent.click(screen.getByRole('button', { name: 'Include pregame' }))
  const slider = screen.getByRole<HTMLInputElement>('slider', { name: 'Inspect moneyline history' })
  expect(slider.value).toBe('2')
  fireEvent.change(slider, { target: { value: '0' } })
  expect(screen.getByText('+150')).toBeTruthy()
  rerender(chart([...points, quote('06', 110, 48)]))
  expect(slider.value).toBe('0')
  expect(screen.getByText('+150')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Latest' }))
  expect(slider.value).toBe('3')
  rerender(chart([...points, quote('06', 110, 48), quote('07', 102, 49)]))
  expect(slider.value).toBe('4')
  expect(screen.getByText('+102')).toBeTruthy()
})

it('shows every simultaneous game, marks the ones on the slip, and reports the chosen game', () => {
  const choose = vi.fn()
  render(<Overview games={games} chosen="0" onChoose={choose}
    legs={[{ id: 1, game_id: '1', player: 'Example', bet: '20+ points', detail: '8 points so far', status: 'Alive' } as TrackedLeg]} />)
  expect(screen.getAllByRole('button')).toHaveLength(3)
  expect(screen.getByRole('button', { name: 'MIL at BOS' }).getAttribute('aria-pressed')).toBe('true')
  expect(screen.getByText('1 on slip')).toBeTruthy()
  expect(screen.getByText('Score only for now')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'DEN at LAL' }))
  expect(choose).toHaveBeenCalledWith('2')
})

it('dims the trailing team in the score strip', () => {
  render(<Overview games={games} chosen={null} onChoose={vi.fn()} legs={[]} />)
  const card = screen.getByRole('button', { name: 'MIL at BOS' })
  const row = (text: string) => [...card.querySelectorAll('div')].find((d) => d.textContent === text)!
  expect(row('MIL8').className).toContain('text-muted')
  expect(row('BOS10').className).not.toContain('text-muted')
})

it('puts slip players under the score with progress and any warning', () => {
  const leg = { id: 1, game_id: '1', player: 'Example Player', bet: '25+ points', photo: '', status: 'Alive', have: 22,
    target: 25, progress: 0.88, detail: '', game: '', alert: 'Off the floor for the last 11 minutes of game time. May be hurt or benched' } as TrackedLeg
  render(<MyPlayers legs={[leg, { ...leg, id: 2, player: 'Other Player', alert: '', status: 'Hit', have: 25, progress: 1 }]} />)
  expect(screen.getByText('Your players in this game')).toBeTruthy()
  expect(screen.getByText(/Off the floor for the last 11 minutes/)).toBeTruthy()
  expect(screen.getByText('Hit')).toBeTruthy()
})

it('shows no slip section for a game with none of your players', () => {
  render(<MyPlayers legs={[]} />)
  expect(screen.queryByText('Your players in this game')).toBeNull()
})

it('opens real game views and filters live props using the on-court flags', async () => {
  const game = games[0]
  const starter = { id: 1, Player: 'Active Guard', on_court: true, Pts: 10, Reb: 2, Ast: 4, Min: 18 } as BoxRow
  const bench = { ...starter, id: 2, Player: 'Bench Guard', on_court: false }
  vi.spyOn(api, 'live').mockResolvedValue([game])
  vi.spyOn(api, 'suggestedLive').mockResolvedValue([])
  vi.spyOn(api, 'game').mockResolvedValue({ ...game, detail: {
    box: { MIL: { starters: [starter], bench: [bench] }, BOS: { starters: [], bench: [] } },
    foul_trouble: [], shots: [], compare: [], leaders: [], quarters: { columns: [], rows: [] },
    plays: [{ order: 1, period: 'Q1', clock: '8:00', text: 'Active Guard scores', team: 'MIL', score: '' }],
  } })
  const checked = new Date().toISOString()
  vi.spyOn(api, 'gameMarkets').mockResolvedValue({ checked_at: checked, books: [{
    book: 'fanduel', moneyline_open: false, points: [],
    props: [starter, bench].map(p => ({ player: p.Player, player_id: `nba:${p.id}`, stat: 'points',
      line: 19.5, over_odds: 105, under_odds: -125 })),
  }, { book: 'kalshi', moneyline_open: true, props: [], points: [
    { at: checked, live: true, away_odds: 120, home_odds: -140, away_pct: 43.8, home_pct: 56.2 },
  ] }] })
  render(<Live />)
  expect(await screen.findByRole('rowheader', { name: 'Active Guard' })).toBeTruthy()
  const info = screen.getByRole('region', { name: 'Game information' })
  const stats = screen.getByRole('region', { name: 'Game stats' })
  const market = screen.getByRole('region', { name: 'Moneyline market' })
  expect(stats.previousElementSibling).toBe(market)
  const box = within(info).getByRole('region', { name: 'Full box score' })
  expect(within(box).getByRole('region', { name: 'MIL bench box score' })).toBeTruthy()
  fireEvent.click(screen.getByRole('radio', { name: 'Recent plays' }))
  expect(within(info).getByRole('list').textContent).toContain('Active Guard scores')
  fireEvent.click(screen.getByRole('radio', { name: 'Box score' }))
  expect(screen.getByRole('region', { name: 'MIL bench box score' })).toBeTruthy()
  fireEvent.click(screen.getByRole('radio', { name: 'Player props' }))
  expect(await screen.findByRole('heading', { name: 'Bench Guard' })).toBeTruthy()
  fireEvent.click(within(screen.getByRole('radiogroup', { name: 'Live props submenu' })).getByRole('radio', { name: 'On court' }))
  expect(screen.queryByRole('heading', { name: 'Bench Guard' })).toBeNull()
  expect(screen.getByText('+105')).toBeTruthy()
  fireEvent.change(screen.getByRole('combobox', { name: 'Moneyline source' }), { target: { value: 'kalshi' } })
  expect(screen.getByText('Market-implied · American equivalents')).toBeTruthy()
  expect(screen.getByText('+120').parentElement?.textContent).toContain('43.8%')
  expect(screen.getByText('-140').parentElement?.textContent).toContain('56.2%')
  expect(within(market).getByText('43.8%').tagName).toBe('STRONG')
  expect(within(market).getByText('56.2%').tagName).toBe('STRONG')
  fireEvent.click(within(stats).getByRole('radio', { name: 'Shot chart' }))
  expect(screen.getByText('No shots with a location yet.')).toBeTruthy()
})

it('keeps Kalshi selectable without inventing a price', async () => {
  const game = { ...games[0], state: 'upcoming' } satisfies GameCard
  vi.spyOn(api, 'live').mockResolvedValue([game])
  vi.spyOn(api, 'suggestedLive').mockResolvedValue([])
  vi.spyOn(api, 'game').mockResolvedValue({ ...game, detail: null })
  vi.spyOn(api, 'board').mockRejectedValue(new Error('No props'))
  vi.spyOn(api, 'gameMarkets').mockResolvedValue({ checked_at: null, books: [] })
  render(<Live />)
  const source = await screen.findByRole('combobox', { name: 'Moneyline source' })
  fireEvent.change(source, { target: { value: 'kalshi' } })
  expect(await screen.findByText('No Kalshi moneyline available for this game.')).toBeTruthy()
})
