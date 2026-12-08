// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import type { SuggestedLive, TrackedLeg } from '../lib/api'
import { SuggestedTracker, tally } from './SuggestedTracker'

afterEach(cleanup)

const leg = (id: number, status: string, have: number | null = null): TrackedLeg => ({
  id, player: `P${id}`, bet: '20+ points', photo: '', status, have, target: 20,
  progress: have === null ? 0 : have / 20, detail: 'Q3 6:12', game: 'BOS @ ATL',
})

const slip = (overrides: Partial<SuggestedLive> = {}): SuggestedLive => ({
  id: 'a', trial: 'steady-kalshi-3-v2', style: 'Steady stack', book: 'kalshi', book_name: 'Kalshi',
  legs_count: 3, pays: 1.29, chance_pct: 77.5,
  tracked: { status: 'Alive', legs: [leg(1, 'Hit', 22), leg(2, 'Alive', 14), leg(3, 'Not started')] },
  error: null, ...overrides,
})

it('counts a slip’s legs by where they stand', () => {
  expect(tally([leg(1, 'Hit'), leg(2, 'Hit'), leg(3, 'Missed'), leg(4, 'Not started')])).toBe('2 hit · 1 missed · 1 to start')
})

it('lists each trial slip with its tally, pregame payout and every leg', () => {
  render(<SuggestedTracker slips={[slip()]} error={null} />)
  expect(screen.getByText('Steady stack · 3 legs · Kalshi')).toBeTruthy()
  expect(screen.getByText('1 hit · 1 alive · 1 to start · paid 1.29× · 78% chance')).toBeTruthy()
  expect(screen.getAllByText(/20\+ points/)).toHaveLength(3)
})

it('says why a slip can’t be followed, and when none were recorded yet', () => {
  render(<SuggestedTracker slips={[slip({ tracked: null, error: 'Some saved selections are no longer on the board.' })]} error={null} />)
  expect(screen.getAllByText(/no longer on the board/).length).toBeGreaterThan(0)
  cleanup()
  render(<SuggestedTracker slips={[]} error={null} />)
  expect(screen.getByText(/No suggested slips were recorded for tonight yet/)).toBeTruthy()
})
