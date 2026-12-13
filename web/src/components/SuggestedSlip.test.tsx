// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { api, type Idea, type Leg } from '../lib/api'
import { QuickAdds, type QuickAdd } from './QuickAdds'
import { SuggestedSlip } from './SuggestedSlip'

afterEach(cleanup)
const leg = (id: number, player: string) => ({ id, player, photo: '', bet: '20+ points', side: '20+', line: 19.5, odds: -120, game: 'Toronto @ Philadelphia', game_short: 'TOR @ PHI',
  projection: 25.1, recent: { hits: 17, games: 20 }, average: { season: 24.1, last10: 25 } }) as Leg
const legs = new Map([[1, leg(1, 'First Player')], [2, leg(2, 'Second Player')], [3, leg(3, 'Third Player')]])
const ideas: Idea[] = [{ legs: [1, 2], chance_pct: 33.4, pays: 3.35, ev_pct: 2 }, { legs: [3], chance_pct: 61, pays: 1.6, ev_pct: 1 }]
// legs in games still to start, with fresh prices unless a test says otherwise
const open = (warnings: string[] = [], game = 'TOR @ PHI') => [1, 2, 3].map((id) =>
  ({ ...leg(id, `P${id}`), game, quality: { eligible: !warnings.length, warnings } }) as unknown as Leg)
const base = { legs, sameGame: false, styles: ['Safer', 'Balanced', 'Bigger payouts'], style: 'Balanced', onStyle: vi.fn(), inUse: [] as number[], onUse: vi.fn(), open: open() }

it('leads with one slip, its chance and what ten dollars returns, and puts it on the slip', () => {
  const onUse = vi.fn()
  render(<SuggestedSlip {...base} ideas={ideas} onUse={onUse} />)
  expect(screen.getByText('First Player')).toBeTruthy()
  expect(screen.getByText('33%')).toBeTruthy()
  expect(screen.getByText('$33.50')).toBeTruthy()
  expect(screen.getAllByText('Hit in 17 of last 20')).toHaveLength(2)
  const firstLeg = screen.getByText('First Player').closest('details')!
  const use = screen.getByRole('button', { name: 'Use this slip' })
  expect(use.compareDocumentPosition(firstLeg) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  expect(firstLeg.open).toBe(false)
  fireEvent.click(firstLeg.querySelector('summary')!)
  expect(firstLeg.open).toBe(true)
  expect(firstLeg.textContent).toContain('Last 10 avg 25.0 · Season avg 24.1')
  expect(firstLeg.textContent).toContain('Hit in 17 of last 20')
  expect(firstLeg.textContent).toContain('Pick evidence · Projects 25.1 vs a 20+ target')
  expect(screen.queryByText('Third Player')).toBeNull()
  fireEvent.click(use)
  expect(onUse).toHaveBeenCalledWith([1, 2])
})

it('steps to another suggestion and wraps around', () => {
  render(<SuggestedSlip {...base} ideas={ideas} />)
  fireEvent.click(screen.getByRole('button', { name: 'Another' }))
  expect(screen.getByText('Third Player')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Another' }))
  expect(screen.getByText('First Player')).toBeTruthy()
})

it('shows exact game results and distinguishes hits, misses, and pushes without color', () => {
  const entries = new Map(legs)
  entries.set(1, { ...legs.get(1)!, side: 'Under', line: 20, trend: [18, 20, 22], chance_pct: 64 })
  entries.set(2, { ...legs.get(2)!, side: '20+', line: 19.5, trend: [19, 20] })
  render(<SuggestedSlip {...base} legs={entries} ideas={ideas} />)
  const first = screen.getByText('First Player').closest('details')!
  const second = screen.getByText('Second Player').closest('details')!
  expect(first.open).toBe(false)
  expect(first.querySelector('summary')?.textContent).not.toContain('Last 3 vs. the line')
  fireEvent.click(first.querySelector('summary')!)
  fireEvent.click(second.querySelector('summary')!)
  expect(screen.getByText('Last 3 vs. the line')).toBeTruthy()
  expect(screen.getByText('First Player, oldest to newest. 18, Hit; 20, Push; 22, Miss.')).toBeTruthy()
  expect(screen.getByText('Second Player, oldest to newest. 19, Miss; 20, Hit.')).toBeTruthy()
  expect(screen.getByText(/64%/)).toBeTruthy()
})

it('shows a supporting lineup split beside the average and keeps a contrary split in details', () => {
  const lineup = { teammate: 'Out Guard', with_avg: 3.2, without_avg: 4.8, with_games: 8, without_games: 5 }
  const contextual = new Map(legs)
  contextual.set(1, { ...legs.get(1)!, stat_label: 'Assists', side: 'Over', line: 3.5,
    bet: 'Over 3.5 assists', projection: 4.9, lineup_context: lineup })
  contextual.set(2, { ...legs.get(2)!, stat_label: 'Assists', side: 'Under', lineup_context: lineup })
  render(<SuggestedSlip {...base} legs={contextual} ideas={ideas} />)
  const first = screen.getByText('First Player').closest('details')!
  const second = screen.getByText('Second Player').closest('details')!
  expect(first.querySelector('summary')?.textContent).toContain('4.8 assists avg without Out Guard')
  expect(first.querySelector('summary')?.textContent).toContain('Last 10 avg 25.0')
  expect(second.querySelector('summary')?.textContent).not.toContain('Out Guard')
  fireEvent.click(first.querySelector('summary')!)
  expect(first.textContent).toContain('3.2 with him (8 games)')
  expect(first.textContent).toContain('Pick evidence · Projects 4.9')
})

it('says when the suggestion is already the slip, and switches style', () => {
  const onStyle = vi.fn()
  render(<SuggestedSlip {...base} ideas={ideas} inUse={[2, 1]} onStyle={onStyle} />)
  expect(screen.getByRole('button', { name: '✓ On your slip' }).getAttribute('aria-pressed')).toBe('true')
  fireEvent.change(screen.getByRole('combobox', { name: 'Betting style' }), { target: { value: 'Safer' } })
  expect(onStyle).toHaveBeenCalledWith('Safer')
})

it('keeps existing selections until replacement is confirmed', () => {
  const onUse = vi.fn()
  render(<SuggestedSlip {...base} ideas={ideas} inUse={[3]} onUse={onUse} />)
  fireEvent.click(screen.getByRole('button', { name: 'Replace your slip' }))
  expect(onUse).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
  expect(screen.queryByRole('button', { name: 'Confirm replacement' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Replace your slip' }))
  fireEvent.click(screen.getByRole('button', { name: 'Confirm replacement' }))
  expect(onUse).toHaveBeenCalledWith([1, 2])
})

it('offers a retry for a failed request and skips suggestions with missing legs', () => {
  const onRetry = vi.fn()
  const { rerender } = render(<SuggestedSlip {...base} ideas={[]} error="Request timed out" onRetry={onRetry} />)
  expect(screen.getByRole('alert').textContent).toContain('Request timed out')
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
  expect(onRetry).toHaveBeenCalledOnce()
  rerender(<SuggestedSlip {...base} ideas={[{ ...ideas[0], legs: [1, 99] }, ideas[1]]} />)
  expect(screen.getByText('Third Player')).toBeTruthy()
  expect(screen.queryByText('First Player')).toBeNull()
})

it('explains an empty result instead of showing a blank card', () => {
  render(<SuggestedSlip {...base} ideas={[]} />)
  expect(screen.getByText(/No qualifying slip in this style right now/)).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Use this slip' })).toBeNull()
  expect(screen.queryByText(/uses at most two legs/)).toBeNull()      // no style note without a slip
})

it('says a started game has nothing left to suggest', () => {
  render(<SuggestedSlip {...base} ideas={[]} sameGame started />)
  expect(screen.getByText(/This game has started/)).toBeTruthy()
})

const quick = (kind: QuickAdd['kind'], player: string, legId: number | null): QuickAdd => ({
  key: `${kind}-${player}`, kind, player, photo: '', bet: 'Under 9.5 points', odds: -118, game: 'BKN @ NOP',
  why: 'Projects 6.5', figure: '+11.3%', legId })

it('lists quick adds of every kind, filters by kind, and adds one to the slip', () => {
  const toggle = vi.fn()
  render(<QuickAdds items={[quick('★ Model + price', 'Pick Guy', 7), quick('Model X+', 'Steady Guy', 8)]} selected={[8]} toggle={toggle} />)
  expect(screen.getByRole('button', { name: 'Remove Steady Guy Under 9.5 points' }).getAttribute('aria-pressed')).toBe('true')
  fireEvent.click(screen.getByRole('button', { name: 'Add Pick Guy Under 9.5 points' }))
  expect(toggle).toHaveBeenCalledWith(7)
  fireEvent.click(screen.getByRole('radio', { name: 'Model X+' }))
  expect(screen.queryByText('Pick Guy')).toBeNull()
})

it('says why a pick cannot be added when this price source lacks its number', () => {
  render(<QuickAdds items={[{ ...quick('★ Model + price', 'Pick Guy', null), missing: "FanDuel line. Kalshi doesn't offer this number." }]} selected={[]} toggle={vi.fn()} />)
  expect(screen.getByText('Pick Guy')).toBeTruthy()
  expect(screen.getByText("FanDuel line. Kalshi doesn't offer this number.")).toBeTruthy()
  expect(screen.queryByRole('button')).toBeNull()
})


it('shows break-even separately from the estimated chance and labels the paper record', () => {
  render(<SuggestedSlip {...base} ideas={[{ ...ideas[0], tracked_id: '12345678abcdef', break_even_pct: 29.9 }]} />)
  expect(screen.getByText(/Break-even hit rate: 29.9%/)).toBeTruthy()
  expect(screen.getByText(/Recorded for paper grading: 12345678/)).toBeTruthy()
  expect(screen.getByText('estimated to hit')).toBeTruthy()
})

it('explains the Long shot style, its two-a-game rule and a small chance to one decimal', () => {
  const many = new Map(Array.from({ length: 8 }, (_, i) => [i + 1, leg(i + 1, `Player ${i + 1}`)] as [number, Leg]))
  render(<SuggestedSlip {...base} legs={many} style="Long shot" ideas={[{ legs: [...many.keys()], chance_pct: 6.64, pays: 21.3, ev_pct: 30 }]} />)
  expect(screen.getByText(/Up to two players a game · 8 legs/)).toBeTruthy()
  expect(screen.getByText(/lost money at real prices/)).toBeTruthy()
  expect(screen.getByText('6.6%')).toBeTruthy()
  expect(screen.getAllByText(/^Player \d/)).toHaveLength(3)
  fireEvent.click(screen.getByRole('button', { name: 'Show 5 more legs' }))
  expect(screen.getAllByText(/^Player \d/)).toHaveLength(8)
})

it('points a single-game Long shot to the whole board instead of an empty card', () => {
  render(<SuggestedSlip {...base} sameGame style="Long shot" ideas={[]} />)
  expect(screen.getByText(/clear the game filter/)).toBeTruthy()
})

it('selects a larger Steady stack and adds the extra legs without replacing current picks', () => {
  const many = new Map(Array.from({ length: 15 }, (_, i) => [i + 1, leg(i + 1, `Player ${i + 1}`)] as [number, Leg]))
  const stacks: Idea[] = [3, 5, 8, 10, 15].map(size => ({
    legs: [...many.keys()].slice(0, size), chance_pct: 55, pays: 1.6, ev_pct: -3,
  }))
  const onUse = vi.fn()
  render(<SuggestedSlip {...base} legs={many} style="Steady stack" ideas={stacks} inUse={[1, 2, 3]} onUse={onUse} />)
  expect(screen.getByText('3 legs across 1 game')).toBeTruthy()
  expect(screen.getByText('No modeled edge')).toBeTruthy()
  expect(screen.queryByRole('radio', { name: '15 legs' })).toBeNull()
  expect(screen.getByText(/backtest/)).toBeTruthy()
  fireEvent.click(screen.getByRole('radio', { name: '5 legs' }))
  const expand = screen.getByRole('button', { name: 'Show 2 more legs' })
  expect(screen.queryByText('Player 5')).toBeNull()
  fireEvent.click(expand)
  expect(screen.getByText('Player 5')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Show fewer legs' }).getAttribute('aria-expanded')).toBe('true')
  expect(screen.getByText('5 legs across 1 game')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Add 2 legs' }))
  expect(onUse).toHaveBeenCalledWith([1, 2, 3, 4, 5])
})

it('keeps unmatched legs in the handoff and lets the visitor copy the full list', async () => {
  const url = 'https://kalshi.com/markets/kxnbapts/kxnbapts-test?marketTicker=TEST'
  const lookup = vi.spyOn(api, 'slipHandoff').mockResolvedValue({ markets: { 1: { url, outcome: 'Yes' } }, partial: false })
  try {
    render(<SuggestedSlip {...base} ideas={ideas} market={{ book: 'kalshi', date: '2026-12-12' }} />)
    expect(lookup).not.toHaveBeenCalled()
    fireEvent.click(screen.getByText('Copy or open at a sportsbook'))
    const link = await screen.findByRole('link', { name: /Open First Player/ })
    expect(link.getAttribute('href')).toBe(url)
    expect(screen.getByText('No exact match')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Copy legs' }))
    const text = (await screen.findByRole<HTMLTextAreaElement>('textbox', { name: 'Select and copy these legs' })).value
    expect(text).toContain(url)
    expect(text).toContain('Second Player — 20+ points')
  } finally {
    lookup.mockRestore()
  }
})

it('creates a Kalshi market only from the explicit control and opens the verified combo', async () => {
  const url = 'https://kalshi.com/markets/kx/test/kxmvesportsmultigameextended-s2026test?marketTicker=TEST'
  const lookup = vi.spyOn(api, 'slipHandoff').mockResolvedValue({ markets: {
    1: { url: 'https://kalshi.com/markets/first', outcome: 'Yes' },
    2: { url: 'https://kalshi.com/markets/second', outcome: 'No' },
  }, partial: false, combo_creation_available: true })
  const create = vi.spyOn(api, 'createKalshiCombo').mockResolvedValue({ url, ticker: 'TEST', legs: 2 })
  try {
    const market = { book: 'kalshi', date: '2026-12-12' }
    render(<SuggestedSlip {...base} ideas={ideas} market={market} />)
    fireEvent.click(screen.getByText('Copy or open at a sportsbook'))
    const button = await screen.findByRole('button', { name: 'Create Kalshi combo' })
    expect(create).not.toHaveBeenCalled()
    fireEvent.click(button)
    const link = await screen.findByRole('link', { name: /Open combo in Kalshi/ })
    expect(link.getAttribute('href')).toBe(url)
    expect(screen.getByRole('status').textContent).toContain('confirmed all 2 legs')
    expect(create).toHaveBeenCalledExactlyOnceWith(market, [1, 2])
  } finally {
    lookup.mockRestore()
    create.mockRestore()
  }
})

it('orders the main styles and groups paper experiments under their own label', () => {
  render(<SuggestedSlip {...base} styles={['Higher hit rate', 'Safer', 'Balanced', 'Bigger payouts', 'Long shot', 'Steady stack']} ideas={ideas} />)
  const select = screen.getByRole('combobox', { name: 'Betting style' })
  expect(Array.from(select.querySelectorAll('option'), option => option.textContent)).toEqual([
    'Higher hit chance', 'Mid payout', 'Higher payout', 'Moderate payout', 'Steady stack', 'Long shot',
  ])
  expect(select.querySelector('optgroup[label="Paper experiments"]')?.textContent).toBe('Steady stackLong shot')
  expect(screen.queryByText('No modeled edge')).toBeNull()
})

it('says when there are too few steady legs, and sends a single game to the whole board', () => {
  render(<SuggestedSlip {...base} style="Steady stack" ideas={[]} />)
  expect(screen.getByText('Not enough steady legs in the one game still to start for a 3-leg stack.')).toBeTruthy()
  cleanup()
  render(<SuggestedSlip {...base} sameGame style="Steady stack" ideas={[]} />)
  expect(screen.getByText(/Steady stack needs legs from several games/)).toBeTruthy()
})

it('says when old prices are why nothing qualifies, and how to refresh them', () => {
  const onFetchOdds = vi.fn()
  const stale = { ...base, style: 'Steady stack', ideas: [], open: open(['Price not checked in the last 90 minutes']), onFetchOdds }
  const { rerender } = render(<SuggestedSlip {...stale} />)
  expect(screen.getByText('Prices for the one game still to start are over 90 minutes old.')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Fetch new odds' }))
  expect(onFetchOdds).toHaveBeenCalledOnce()
  rerender(<SuggestedSlip {...stale} fetchingOdds />)
  expect((screen.getByRole('button', { name: 'Fetching odds…' }) as HTMLButtonElement).disabled).toBe(true)
  rerender(<SuggestedSlip {...stale} oddsNotice={{ text: 'Price source is unavailable', failed: true }} />)
  expect(screen.getByRole('alert').textContent).toBe('Price source is unavailable')
  cleanup()
  render(<SuggestedSlip {...base} ideas={[]} open={[]} onFetchOdds={onFetchOdds} />)
  expect(screen.getByText(/Every game on this day has started/)).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Fetch new odds' })).toBeNull()
})

it('labels a likeliest slip as no value pick and says legs can share a game', () => {
  render(<SuggestedSlip {...base} ideas={[{ ...ideas[0], basis: 'likeliest' }]} />)
  expect(screen.getByText(/No modeled edge/)).toBeTruthy()
  expect(screen.getByText(/Up to two legs a game/)).toBeTruthy()
  cleanup()
  render(<SuggestedSlip {...base} ideas={[{ ...ideas[0], basis: 'value' }]} />)
  expect(screen.queryByText(/No modelled edge/)).toBeNull()
  expect(screen.getByText(/One leg per game/)).toBeTruthy()
})
