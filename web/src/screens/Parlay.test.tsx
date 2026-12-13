// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { api, type Board, type BoardSlate, type Leg, type OpeningIdeas } from '../lib/api'
import { Parlay } from './Parlay'

afterEach(() => { cleanup(); localStorage.clear(); vi.restoreAllMocks(); vi.unstubAllGlobals() })

it('shows the slate with both logos before the suggestion and opens a game in one tap', async () => {
  window.history.replaceState(null, '', '#/parlay')
  const scrollTo = vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
  const date = '2032-12-10'
  const game = 'Dallas Mavericks @ Los Angeles Lakers'
  const tip = new Date(Date.now() + 3_600_000)
  vi.spyOn(api, 'boardSlate').mockRejectedValue(new Error('Opening slate unavailable'))
  vi.spyOn(api, 'board').mockResolvedValue({
    date, day_label: 'Today', days: [{ date, label: 'Today' }], book: 'fanduel', books: [{ id: 'fanduel', name: 'FanDuel' }],
    model: 'context-v2', models: [{ id: 'context-v2', short: 'Context v2', name: 'Context v2' }],
    summary: { games: 1, props: 0, gaps: 0 }, legs: [], gaps: [], steady: [],
    games: [{ game, short: 'DAL @ LAL', tip: tip.toISOString(), away: 'DAL', home: 'LAL', away_logo: '/dal.svg', home_logo: '/lal.svg',
      moneyline: { book: 'kalshi', away_odds: 128, home_odds: -150, away_pct: 48.5, home_pct: 51.5, as_of: tip.toISOString() },
      lineup_notes: [{ team: 'LAL', name: 'Out Guard', status: 'Out', detail: 'Ankle' }] }],
    styles: ['Higher hit rate'], default_style: 'Higher hit rate',
  } satisfies Board)
  const fetchIdeas = vi.spyOn(api, 'openingIdeas').mockResolvedValue({ market: {}, ideas: [], legs: [] })
  render(<Parlay />)

  const slate = await screen.findByRole('group', { name: 'Upcoming games' })
  expect(screen.getByText('1 upcoming').parentElement?.textContent).toBe('1 upcoming · 0 started · ET')
  const matchup = within(slate).getByRole('button', { name: /DAL @ LAL, .+ ET/ })
  expect([...matchup.querySelectorAll('img')].map((logo) => logo.getAttribute('src'))).toEqual(['/dal.svg', '/lal.svg'])
  expect(matchup.textContent).toContain('+12849%')
  expect(matchup.textContent).toContain('-15051%')
  expect(screen.getByText('Kalshi prices shown as American odds equivalents.')).toBeTruthy()
  const suggested = await screen.findByRole('region', { name: 'Suggested slip' })
  expect(slate.compareDocumentPosition(suggested) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  const search = screen.getByRole('heading', { name: 'Find a player' })
  const picks = screen.getByRole('heading', { name: 'Top picks' })
  expect(search.compareDocumentPosition(suggested) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  expect(search.compareDocumentPosition(picks) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Board settings' }))
  expect(document.activeElement).toBe(screen.getByRole('region', { name: 'Board settings' }))
  expect(screen.getByRole('combobox', { name: 'Game day' })).toBeTruthy()
  expect(screen.getByRole('combobox', { name: 'Price source' })).toBeTruthy()
  const maintenance = screen.getByText(/Model & maintenance/).closest('details')!
  expect(maintenance.open).toBe(false)
  fireEvent.click(maintenance.querySelector('summary')!)
  expect(maintenance.open).toBe(true)
  expect(screen.getByRole('button', { name: 'Fetch new odds' })).toBeTruthy()

  vi.stubGlobal('scrollY', 147)
  slate.scrollLeft = 225
  fireEvent.scroll(slate)
  fireEvent.click(matchup)
  const selected = await screen.findByRole('region', { name: 'DAL @ LAL player props' })
  const matchupSlip = within(selected).getByRole('region', { name: 'Suggested slip' })
  expect(screen.getByRole('region', { name: 'Pregame overview' })).toBeTruthy()
  expect(screen.getByRole('region', { name: 'Featured props' })).toBeTruthy()
  expect(matchupSlip).toBeTruthy()
  expect(screen.getAllByRole('region', { name: 'Suggested slip' })).toHaveLength(1)
  fireEvent.click(within(selected).getByRole('radio', { name: 'Lineup notes' }))
  expect(within(selected).getByText('Out Guard')).toBeTruthy()
  fireEvent.click(within(selected).getByRole('radio', { name: 'Player props' }))
  expect(screen.getByRole('heading', { name: 'All player props' })).toBeTruthy()
  expect(fetchIdeas).toHaveBeenLastCalledWith({ date, book: 'fanduel', model: 'context-v2' }, 'Higher hit rate', game)
  window.history.replaceState(null, '', '#/parlay')
  fireEvent(window, new HashChangeEvent('hashchange'))
  expect((await screen.findByRole('group', { name: 'Upcoming games' })).scrollLeft).toBe(225)
  expect(scrollTo).toHaveBeenLastCalledWith({ top: 147 })
})

it('shows and counts only the visible early suggestion while the full board is still loading', async () => {
  window.history.replaceState(null, '', '#/parlay')
  vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
  const date = '2032-12-10'
  const game = 'Dallas Mavericks @ Los Angeles Lakers'
  const opening: BoardSlate = {
    date, day_label: 'Today', days: [{ date, label: 'Today' }],
    book: 'fanduel', books: [{ id: 'fanduel', name: 'FanDuel' }],
    model: 'test', models: [{ id: 'test', short: 'Test', name: 'Test' }],
    games: [{ game, short: 'DAL @ LAL', tip: new Date(Date.now() + 3_600_000).toISOString() }],
    styles: ['Higher hit rate'], default_style: 'Higher hit rate',
  }
  vi.spyOn(api, 'boardSlate').mockResolvedValue(opening)
  let finishBoard!: (board: Board) => void
  const loadBoard = vi.spyOn(api, 'board').mockReturnValue(new Promise((resolve) => { finishBoard = resolve }))
  const selectedMarket = { date, book: 'fanduel', model: 'test' }
  const firstLeg: Leg = {
    id: 1, player: 'First Guard', player_id: 7, photo: '', game, game_short: 'DAL @ LAL', stat: 'points',
    stat_label: 'Points', side: 'Over', line: 20.5, bet: 'Over 20.5', odds: -110, model_pct: 70,
    market_pct: 52, chance_pct: 65, ev_pct: 10, average: { season: 23, last10: 25 },
  }
  const nextLeg = { ...firstLeg, id: 2, player: 'Second Guard', player_id: 8 }
  const result: OpeningIdeas = {
    market: selectedMarket, legs: [firstLeg, nextLeg],
    ideas: [{ legs: [1], chance_pct: 65, pays: 1.91, ev_pct: 10, offer_key: 'first' },
      { legs: [2], chance_pct: 64, pays: 1.91, ev_pct: 9, offer_key: 'second' }],
  }
  let finishOpening!: (ideas: OpeningIdeas) => void
  const fetchIdeas = vi.spyOn(api, 'openingIdeas')
    .mockReturnValueOnce(new Promise(resolve => { finishOpening = resolve }))
    .mockResolvedValue(result)
  const count = vi.spyOn(api, 'recordOffer').mockResolvedValue({ tracked_id: 'evidence-id' })
  render(<Parlay />)

  const strip = await screen.findByRole('group', { name: 'Upcoming games' })
  expect(screen.getByText('Building your suggested slip…')).toBeTruthy()
  expect(loadBoard).not.toHaveBeenCalled()
  await act(async () => finishOpening(result))
  const section = await screen.findByRole('region', { name: 'Suggested slip' })
  expect(await within(section).findByRole('button', { name: 'Use this slip' })).toBeTruthy()
  expect(within(section).getByText('First Guard')).toBeTruthy()
  expect(screen.getByText('Loading the full player board…')).toBeTruthy()
  const search = screen.getByRole('searchbox', { name: 'Find a player' })
  fireEvent.change(search, { target: { value: 'First Guard' } })
  expect(screen.getByText('Loading player props…')).toBeTruthy()
  await waitFor(() => expect(count).toHaveBeenCalledExactlyOnceWith(selectedMarket, 'Higher hit rate', undefined, 'first'))
  fireEvent.click(within(section).getByRole('button', { name: 'Another' }))
  expect(within(section).getByText('Second Guard')).toBeTruthy()
  await waitFor(() => expect(count).toHaveBeenLastCalledWith(selectedMarket, 'Higher hit rate', undefined, 'second'))
  expect(count).toHaveBeenCalledTimes(2)
  fireEvent.click(within(strip).getByRole('button', { name: /DAL @ LAL/ }))
  expect(screen.getByRole('heading', { name: 'DAL @ LAL' })).toBeTruthy()
  await act(async () => finishBoard({ ...opening, summary: { games: 1, props: 2 }, legs: [firstLeg, nextLeg] }))

  expect(await screen.findByRole('region', { name: 'DAL @ LAL player props' })).toBeTruthy()
  expect(screen.queryByText('Loading the full player board…')).toBeNull()
  expect(fetchIdeas).toHaveBeenLastCalledWith(selectedMarket, 'Higher hit rate', game)
  expect(fetchIdeas).toHaveBeenCalledTimes(2)
})
