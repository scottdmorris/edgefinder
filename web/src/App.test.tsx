// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import App from './App'

const mocks = vi.hoisted(() => {
  function deferred() {
    let resolve!: () => void
    let reject!: (error: Error) => void
    const promise = new Promise<void>((yes, no) => { resolve = yes; reject = no })
    return { promise, resolve, reject }
  }
  return {
    parlay: deferred(), players: deferred(),
    imports: vi.fn(),
    live: vi.fn(() => ({ data: [{ state: 'live' }], error: null, receivedAt: 123 })),
    poll: vi.fn(() => ({ data: { snapshot: { level: 'ok', text: 'Lines last checked just now' } } })),
  }
})

vi.mock('./lib/live', () => ({ useLiveGames: mocks.live }))
vi.mock('./lib/poll', () => ({ usePoll: mocks.poll }))
vi.mock('./screens/Parlay', async () => {
  mocks.imports('parlay')
  await mocks.parlay.promise
  return { Parlay: () => <h1>Parlay screen</h1> }
})
vi.mock('./screens/Live', () => {
  mocks.imports('live')
  return { Live: () => <h1>Live screen</h1> }
})
vi.mock('./screens/Players', async () => {
  mocks.imports('players')
  await mocks.players.promise
  return { Players: () => <h1>Players screen</h1> }
})
vi.mock('./screens/Record', () => {
  mocks.imports('record')
  return { Record: () => <h1>Record screen</h1> }
})

function navigate(hash: string) {
  act(() => {
    window.history.replaceState(null, '', hash)
    window.dispatchEvent(new HashChangeEvent('hashchange'))
  })
}

beforeEach(() => {
  window.history.replaceState(null, '', '#/parlay')
  vi.spyOn(window, 'scrollTo').mockImplementation(() => {})
  mocks.live.mockClear()
  mocks.poll.mockClear()
})
afterEach(() => {
  cleanup()
  localStorage.removeItem('bk:theme')
  delete document.documentElement.dataset.theme
  vi.restoreAllMocks()
})

it('loads only the initial screen on demand and keeps header and navigation visible', async () => {
  render(<App />)
  expect(screen.getByRole('status').textContent).toBe('Loading Parlay…')
  expect(screen.getByRole('navigation', { name: 'Sections' })).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Ball Knowledge' })).toBeTruthy()
  expect(screen.getByRole('link', { name: '1 live' })).toBeTruthy()
  expect(screen.getByText('Lines just now')).toBeTruthy()
  await waitFor(() => expect(mocks.imports).toHaveBeenCalledWith('parlay'))
  expect(mocks.imports.mock.calls.map(([id]) => id)).toEqual(['parlay'])
  await act(async () => { mocks.parlay.resolve() })
  expect(await screen.findByRole('heading', { name: 'Parlay screen' })).toBeTruthy()
  expect(screen.queryByRole('status')).toBeNull()
  expect(mocks.live).toHaveBeenLastCalledWith(60_000)
  expect(mocks.poll).toHaveBeenLastCalledWith(expect.any(Function), 60_000, 'health')
})

it('has three tabs, and old Last night and Picks links open Record and Parlay', async () => {
  render(<App />)
  const tabs = screen.getByRole('navigation', { name: 'Sections' }).querySelectorAll('a')
  expect([...tabs].map((a) => a.textContent)).toEqual(['Parlay', 'Live', 'Record'])
  navigate('#/review')
  expect(await screen.findByRole('heading', { name: 'Record screen' })).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Record' }).getAttribute('aria-current')).toBe('page')
  navigate('#/picks')
  expect(document.title).toBe('Parlay · Ball Knowledge')
})

it('remembers the selected theme and can focus main without changing the route', () => {
  const view = render(<App />)
  const theme = screen.getByRole('combobox', { name: 'Color theme' })
  expect(document.documentElement.dataset.theme).toBe('system')
  fireEvent.change(theme, { target: { value: 'light' } })
  expect(document.documentElement.dataset.theme).toBe('light')
  view.unmount()
  render(<App />)
  expect((screen.getByRole('combobox', { name: 'Color theme' }) as HTMLSelectElement).value).toBe('light')
  fireEvent.click(screen.getByRole('link', { name: 'Skip to main content' }))
  expect(document.activeElement).toBe(screen.getByRole('main'))
  expect(window.location.hash).toBe('#/parlay')
})

it('navigates between screens and updates title, active link and live polling', async () => {
  navigate('#/record')
  render(<App />)
  expect(await screen.findByRole('heading', { name: 'Record screen' })).toBeTruthy()
  expect(document.title).toBe('Record · Ball Knowledge')
  navigate('#/live')
  expect(await screen.findByRole('heading', { name: 'Live screen' })).toBeTruthy()
  expect(document.title).toBe('Live · Ball Knowledge')
  expect(screen.getByRole('link', { name: 'Live' }).getAttribute('aria-current')).toBe('page')
  expect(mocks.live).toHaveBeenLastCalledWith(10_000)
  navigate('#/record')
  expect(await screen.findByRole('heading', { name: 'Record screen' })).toBeTruthy()
  expect(mocks.live).toHaveBeenLastCalledWith(60_000)
  expect(window.scrollTo).toHaveBeenCalledWith(0, 0)
})

it('supports hashes with query parameters and falls back to Parlay for unknown hashes', async () => {
  navigate('#/parlay?game=BOS')
  render(<App />)
  expect(await screen.findByRole('heading', { name: 'Parlay screen' })).toBeTruthy()
  navigate('#/unknown')
  expect(await screen.findByRole('heading', { name: 'Parlay screen' })).toBeTruthy()
  expect(document.title).toBe('Parlay · Ball Knowledge')
})

it('contains a failed chunk, offers an explicit reload and allows navigation to recover', async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  navigate('#/players?team=BOS')
  render(<App />)
  expect(screen.getByRole('status').textContent).toBe('Loading Players…')
  await waitFor(() => expect(mocks.imports).toHaveBeenCalledWith('players'))
  await act(async () => { mocks.players.reject(new Error('Failed to fetch dynamically imported module')) })
  expect((await screen.findByRole('alert')).textContent).toContain('This section could not load')
  expect(screen.getByRole('button', { name: 'Reload page' })).toBeTruthy()
  expect(screen.getByRole('navigation', { name: 'Sections' })).toBeTruthy()
  navigate('#/live')
  expect(await screen.findByRole('heading', { name: 'Live screen' })).toBeTruthy()
  expect(screen.queryByRole('alert')).toBeNull()
  // A rejected lazy import remains rejected; revisiting shows the recovery UI again.
  navigate('#/players?team=BOS')
  expect(await screen.findByRole('alert')).toBeTruthy()
  expect(mocks.imports.mock.calls.filter(([id]) => id === 'players')).toHaveLength(1)
})
