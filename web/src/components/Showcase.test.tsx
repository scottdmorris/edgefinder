// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { api, type BoardGame, type Simulation } from '../lib/api'
import { GameSim } from './GameSim'

afterEach(() => { cleanup(); vi.restoreAllMocks() })

const game: BoardGame = { game: 'Boston Celtics @ Washington Wizards', short: 'BOS @ WAS', away: 'BOS', home: 'WAS',
  moneyline: { book: 'fanduel', away_odds: -450, home_odds: 350, away_pct: 79.1, home_pct: 20.9, as_of: '' } }
const sim: Simulation = {
  game: game.game, away: 'BOS', home: 'WAS', model: 'context-v2', model_short: 'Shot profile', runs: 5000,
  teams: { BOS: { win_pct: 60.1, median: 108, average: 107.8 }, WAS: { win_pct: 39.9, median: 104, average: 104.1 } },
  total: { low: 188, median: 212, high: 236 }, margin: { low: -21, median: -4, high: 13 },
  margin_chart: [{ from: -6, to: -3, pct: 60 }, { from: 0, to: 3, pct: 40 }],
  players: [],
  typical: { score: { BOS: 108, WAS: 104 }, rest: { BOS: 22, WAS: 1 },
    box: [{ player_id: 1, player: 'Jayson Tatum', team: 'BOS', points: 86, rebounds: 11, assists: 4, threes: 5 },
      { player_id: 2, player: 'Trae Young', team: 'WAS', points: 103, rebounds: 2, assists: 7, threes: 3 }] },
}

it("shows each side's simulated win chance beside the market's, the typical score and its box score", async () => {
  const simulate = vi.spyOn(api, 'simulate').mockResolvedValue(sim)
  render(<GameSim market={{ date: '2026-11-24', book: 'fanduel' }} game={game} />)
  expect(simulate).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: 'Run game simulation' }))
  expect(await screen.findByText('60%')).toBeTruthy()
  expect(screen.getByText('40%')).toBeTruthy()
  expect(screen.getByText('market 79%')).toBeTruthy()
  expect(screen.getByText('108–104')).toBeTruthy()
  expect(screen.getByText('BOS by 4')).toBeTruthy()
  expect(screen.queryByText('Jayson Tatum')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: /typical game’s box score/ }))
  expect(screen.getByText('Jayson Tatum')).toBeTruthy()
  expect(screen.getAllByText('Rest of the team')).toHaveLength(2)
})

it('offers retry when the simulation cannot be run', async () => {
  vi.spyOn(api, 'simulate').mockRejectedValueOnce(new Error('no')).mockResolvedValue(sim)
  render(<GameSim market={{}} game={game} />)
  fireEvent.click(screen.getByRole('button', { name: 'Run game simulation' }))
  expect(await screen.findByRole('alert')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Retry simulation' }))
  expect(await screen.findByText('108–104')).toBeTruthy()
})
