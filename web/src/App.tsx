import { Component, lazy, Suspense, useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { api } from './lib/api'
import { useLiveGames } from './lib/live'
import { usePoll } from './lib/poll'

const Live = lazy(() => import('./screens/Live').then((module) => ({ default: module.Live })))
const Parlay = lazy(() => import('./screens/Parlay').then((module) => ({ default: module.Parlay })))
const Players = lazy(() => import('./screens/Players').then((module) => ({ default: module.Players })))
const Record = lazy(() => import('./screens/Record').then((module) => ({ default: module.Record })))

// Keep failures local to the screen. Reload only when requested, including after a deploy
// removes an old chunk; automatically reloading could trap users in a reload loop.
class ScreenBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  render() {
    if (this.state.failed) {
      return (
        <div role="alert" className="rounded-2xl border border-warn/40 p-5">
          <p>This section could not load. Try another section or reload the page to try again.</p>
          <button type="button" onClick={() => window.location.reload()}
            className="mt-3 rounded-full bg-button px-4 py-2 font-bold text-button-text">
            Reload page
          </button>
        </div>
      )
    }
    return this.props.children
  }
}

// Screens are switched by the address (#/parlay, #/live…) so the back button and links work.
// Three tabs; a player or team page opens from a tap on a name (#/players?id=…), not a tab.
const SCREENS = [
  { id: 'parlay', label: 'Parlay', tab: true },
  { id: 'live', label: 'Live', tab: true },
  { id: 'record', label: 'Record', tab: true },
  { id: 'players', label: 'Players', tab: false },
] as const
type ScreenId = (typeof SCREENS)[number]['id']
type Theme = 'system' | 'light' | 'dark'
const THEME_KEY = 'bk:theme'
const LIVE_CHECK_MS = 60_000
// old links: last night's results now open Record, the picks list Parlay
const MOVED: Record<string, ScreenId> = { review: 'record', picks: 'parlay' }

function current(): ScreenId {
  const id = window.location.hash.replace('#/', '').split('?')[0]
  return (SCREENS.find((s) => s.id === id)?.id ?? MOVED[id] ?? 'parlay') as ScreenId
}

function loadTheme(): Theme {
  try {
    const stored = localStorage.getItem(THEME_KEY)
    if (stored === 'light' || stored === 'dark') return stored
  } catch { /* Theme still follows the device when storage is blocked. */ }
  return 'system'
}

export default function App() {
  const [screen, setScreen] = useState<ScreenId>(current)
  const [theme, setTheme] = useState<Theme>(loadTheme)
  const main = useRef<HTMLElement>(null)
  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme
    try { localStorage.setItem(THEME_KEY, theme) } catch { /* Theme still works for this session. */ }
    const system = theme === 'system' ? window.matchMedia?.('(prefers-color-scheme: dark)') : undefined
    const updateBrowserColor = () => {
      const dark = theme === 'dark' || (theme === 'system' && system?.matches)
      document.querySelector('meta[name="theme-color"]')?.setAttribute('content', dark ? '#070a10' : '#f2f5fa')
    }
    updateBrowserColor()
    system?.addEventListener?.('change', updateBrowserColor)
    return () => system?.removeEventListener?.('change', updateBrowserColor)
  }, [theme])
  const health = usePoll(api.health, LIVE_CHECK_MS, 'health').data
  const games = useLiveGames(screen === 'live' ? 10_000 : LIVE_CHECK_MS)
  const live = games.data?.filter((g) => g.state === 'live').length ?? 0

  useEffect(() => {
    const onHash = () => {
      const next = current()
      if (screen !== 'parlay' || next !== 'parlay') window.scrollTo(0, 0)
      setScreen(next)
    }
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [screen])

  useEffect(() => {
    document.title = `${SCREENS.find((s) => s.id === screen)?.label} · Ball Knowledge`
  }, [screen])

  return (
    <div className="mx-auto max-w-6xl px-4 pb-28 pt-4 sm:px-6 lg:max-w-none xl:px-8 2xl:px-10">
      <a href="#main-content" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-3 focus:z-50 focus:rounded-lg focus:bg-button focus:px-4 focus:py-3 focus:font-bold focus:text-button-text"
        onClick={event => { event.preventDefault(); main.current?.focus(); main.current?.scrollIntoView?.() }}>
        Skip to main content
      </a>
      <header className="flex items-center justify-between gap-3">
        <a href="#/parlay" className="flex items-center gap-2.5">
          <span className="grid size-10 shrink-0 place-items-center">
            <img src="/logo-mark.svg?v=court-vision-1" alt="" className="brand-mark brand-mark-dark size-10" />
            <img src="/logo-mark-light.svg" alt="" className="brand-mark brand-mark-light size-10" />
          </span>
          <span className="text-xl font-black tracking-tight sm:text-2xl">Ball Knowledge</span>
        </a>
        <div className="flex items-center gap-2">
          {live > 0 && (
            <a href="#/live" className="flex items-center gap-1.5 rounded-full border border-bad/40 px-3 py-1.5 text-xs font-bold text-bad">
              <span className="live-dot size-1.5 rounded-full bg-bad" />{live} live
            </a>
          )}
          {health && (
            <span className={`hidden rounded-full border px-3 py-1.5 text-xs font-bold sm:inline-block ${
              health.snapshot.level === 'ok' ? 'border-line text-muted' : 'border-warn/50 text-warn'}`}>
              {health.snapshot.text.replace('Lines last checked ', 'Lines ')}
            </span>
          )}
        </div>
      </header>


      {health && health.snapshot.level !== 'ok' && (
        <div className="mt-3 rounded-2xl border border-warn/40 bg-warn/5 px-4 py-2.5 text-sm text-warn sm:hidden">{health.snapshot.text}</div>
      )}

      <div className="mt-4 mb-6 flex flex-wrap items-center justify-between gap-2">
      <nav aria-label="Sections">
        <div className="inline-flex gap-1 rounded-full border border-line bg-raised p-1">
          {SCREENS.filter((s) => s.tab).map((s) => (
            <a key={s.id} href={`#/${s.id}`} aria-current={screen === s.id ? 'page' : undefined}
              className={`inline-flex min-h-11 items-center whitespace-nowrap rounded-full px-3 py-2 text-sm font-bold transition-colors sm:px-4 ${
                screen === s.id ? 'bg-button text-button-text' : 'text-muted hover:text-text'}`}>
              {s.label}
            </a>
          ))}
        </div>
      </nav>
      <label className="flex items-center gap-2 text-xs font-semibold text-muted">
        <span className="sr-only sm:not-sr-only">Color theme</span>
        <select value={theme} onChange={event => setTheme(event.target.value as Theme)}
          className="min-h-11 rounded-lg border border-line-strong bg-raised px-2 text-sm text-text">
          <option value="system">System</option>
          <option value="light">Light</option>
          <option value="dark">Dark</option>
        </select>
      </label>
      </div>

      <main id="main-content" ref={main} tabIndex={-1}>
        <ScreenBoundary key={screen}>
          <Suspense fallback={<p role="status" className="py-8 text-muted">Loading {SCREENS.find((s) => s.id === screen)?.label}…</p>}>
            {screen === 'parlay' && <Parlay operatorControls={!!health && !health.public_preview} />}
            {screen === 'live' && <Live />}
            {screen === 'players' && <Players />}
            {screen === 'record' && <Record />}
          </Suspense>
        </ScreenBoundary>
      </main>

      <footer className="mt-16 border-t border-line pt-5 text-xs leading-relaxed text-muted">
        <p>
          Paper tracking only: no money is staked, and no model wins every night. Nothing here is betting advice. Never
          stake money you can't afford to lose. Problem gambling help: 1-800-GAMBLER.
        </p>
        <p className="mt-2">
          Player and game data from NBA.com. Prices from FanDuel and DraftKings via The Odds API and PropLine, and from Kalshi.
          {health && !health.public_preview && <> · <a href="/api/docs" className="underline hover:text-text">API</a></>}
        </p>
      </footer>
    </div>
  )
}
