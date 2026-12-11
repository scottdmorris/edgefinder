// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import type { Idea, Leg } from '../lib/api'
import { QuickAdds, type QuickAdd } from './QuickAdds'
import { SuggestedSlip } from './SuggestedSlip'

afterEach(cleanup)
const leg = (id: number, player: string) => ({ id, player, photo: '', bet: '20+ points', odds: -120, game_short: 'TOR @ PHI',
  average: { season: 24.1, last10: 25 } }) as Leg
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
  expect(screen.queryByText('Third Player')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Use this slip' }))
  expect(onUse).toHaveBeenCalledWith([1, 2])
})

it('steps to another suggestion and wraps around', () => {
  render(<SuggestedSlip {...base} ideas={ideas} />)
  fireEvent.click(screen.getByRole('button', { name: 'Another' }))
  expect(screen.getByText('Third Player')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Another' }))
  expect(screen.getByText('First Player')).toBeTruthy()
})

it('says when the suggestion is already the slip, and switches style', () => {
  const onStyle = vi.fn()
  render(<SuggestedSlip {...base} ideas={ideas} inUse={[2, 1]} onStyle={onStyle} />)
  expect(screen.getByRole('button', { name: '✓ On your slip' }).getAttribute('aria-pressed')).toBe('true')
  fireEvent.click(screen.getByRole('radio', { name: 'Safer' }))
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
  expect(screen.getAllByText(/^Player \d/)).toHaveLength(8)
})

it('points a single-game Long shot to the whole board instead of an empty card', () => {
  render(<SuggestedSlip {...base} sameGame style="Long shot" ideas={[]} />)
  expect(screen.getByText(/clear the game filter/)).toBeTruthy()
})

it('explains the Steady stack, steps up through its sizes and says what it cost last season', () => {
  const many = new Map(Array.from({ length: 5 }, (_, i) => [i + 1, leg(i + 1, `Player ${i + 1}`)] as [number, Leg]))
  const stacks: Idea[] = [{ legs: [1, 2, 3], chance_pct: 70, pays: 1.6, ev_pct: -3 },
    { legs: [1, 2, 3, 4, 5], chance_pct: 55, pays: 2.1, ev_pct: -6 }]
  render(<SuggestedSlip {...base} legs={many} style="Steady stack" ideas={stacks} />)
  expect(screen.getByText(/· 3 legs/)).toBeTruthy()
  expect(screen.getByText(/not an edge/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Another' }))
  expect(screen.getByText(/· 5 legs/)).toBeTruthy()
})

it('says when there are too few steady legs, and sends a single game to the whole board', () => {
  render(<SuggestedSlip {...base} style="Steady stack" ideas={[]} />)
  expect(screen.getByText('Not enough steady legs in the one game still to start for a 3-leg stack.')).toBeTruthy()
  cleanup()
  render(<SuggestedSlip {...base} sameGame style="Steady stack" ideas={[]} />)
  expect(screen.getByText(/Steady stack needs legs from several games/)).toBeTruthy()
})

it('says when old prices are why nothing qualifies, and how to refresh them', () => {
  render(<SuggestedSlip {...base} style="Steady stack" ideas={[]} open={open(['Price not checked in the last 90 minutes'])} />)
  expect(screen.getByText(/Prices for the one game still to start are over 90 minutes old.*Tap Update prices/)).toBeTruthy()
  cleanup()
  render(<SuggestedSlip {...base} ideas={[]} open={[]} />)
  expect(screen.getByText(/Every game on this day has started/)).toBeTruthy()
})

it('labels a likeliest slip as no value pick and says legs can share a game', () => {
  render(<SuggestedSlip {...base} ideas={[{ ...ideas[0], basis: 'likeliest' }]} />)
  expect(screen.getByText(/No modelled edge/)).toBeTruthy()
  expect(screen.getByText(/Up to two legs a game/)).toBeTruthy()
  cleanup()
  render(<SuggestedSlip {...base} ideas={[{ ...ideas[0], basis: 'value' }]} />)
  expect(screen.queryByText(/No modelled edge/)).toBeNull()
  expect(screen.getByText(/One leg per game/)).toBeTruthy()
})
