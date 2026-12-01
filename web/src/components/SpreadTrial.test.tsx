// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import { SpreadTrial } from './SpreadTrial'

afterEach(cleanup)

it('shows the prospective record and the original forecast and odds', () => {
  render(<SpreadTrial trial={{
    wins: 2, losses: 1, pushes: 1, pending: 1, graded: 4, hit_pct: 66.7, roi_pct: 15, units: 0.6,
    recent: [{
      event_id: '001', away: 'BOS', home: 'NYK', locked_at: '2026-11-29T23:00:00+00:00',
      model_away: 118, model_home: 109, model_margin: -9, gap: -13,
      side: 'away', line: 4, odds: 110, result: 'win',
    }],
  }} />)
  expect(screen.getByText('66.7%')).toBeTruthy()
  expect(screen.getByText('15.0%')).toBeTruthy()
  expect(screen.getByText(/4 graded · 1 pending/)).toBeTruthy()
  fireEvent.click(screen.getByText('Recent locked picks'))
  expect(screen.getByText('BOS +4 (+110)')).toBeTruthy()
  expect(screen.getByText(/BOS 118.0 @ NYK 109.0 projected/)).toBeTruthy()
})

it('has an empty record until a qualifying matchup is captured', () => {
  render(<SpreadTrial trial={{
    wins: 0, losses: 0, pushes: 0, pending: 0, graded: 0,
    hit_pct: null, roi_pct: null, units: 0, recent: [],
  }} />)
  expect(screen.getByText('No qualifying games locked yet.')).toBeTruthy()
  expect(screen.getAllByText('—')).toHaveLength(2)
})
