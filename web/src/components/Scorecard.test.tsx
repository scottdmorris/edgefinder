// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import type { ScorecardRow } from '../lib/api'
import { Scorecard, headline } from './Scorecard'

afterEach(cleanup)

const row = (overrides: Partial<ScorecardRow> = {}): ScorecardRow => ({
  book: 'fanduel', stat: 'points', model: 'context-v2', model_name: 'Shot profile', lines: 2281, nights: 32,
  brier_model: 0.2572, brier_market: 0.2495, log_loss_gap: 0.0165, beats_market: false,
  picks: 307, roi_pct: -8, roi_low_pct: -19.4, roi_high_pct: 3.6, clv_pct: -4.93, ...overrides,
})

it('says plainly when no model beats the market, and when some do', () => {
  expect(headline({ rows: [row(), row()], through: '2026-12-08', nights: 34, beat: 0 })).toMatch(/None of the 2/)
  expect(headline({ rows: [row(), row({ beats_market: true })], through: null, nights: 1, beat: 1 })).toMatch(/^1 of 2/)
  expect(headline({ rows: [], through: null, nights: 0, beat: 0 })).toMatch(/Not enough/)
})

it('shows each model’s accuracy against the market, its return with a range, and its fair-close value', () => {
  render(<Scorecard card={{ rows: [row(), row({ book: 'kalshi', model_name: 'Recent average', beats_market: true, roi_pct: 6, roi_low_pct: 1, roi_high_pct: 11 })], through: '2026-12-08', nights: 34, beat: 1 }} />)
  expect(screen.getByText('34 nights through 2026-12-08')).toBeTruthy()
  expect(screen.getByText('Worse')).toBeTruthy()
  expect(screen.getByText('Beats it')).toBeTruthy()
  expect(screen.getByText('-19.4% to +3.6% · 307 picks')).toBeTruthy()
  expect(screen.getByText('+6.0%').className).toContain('text-good')        // its whole range is above zero
  expect(screen.getByText('-8.0%').className).not.toContain('text-bad')     // its range includes zero
  expect(screen.getAllByText('-4.9%')).toHaveLength(2)
})
