// Parlay opens on the slate and suggested slip. Selecting a matchup opens its overview.
// ★ marks a side the model and the price agree on (X+ rungs: the model's picks).
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { api, type Board, type BoardSlate, type OpeningIdeas, type Leg, type Market } from '../lib/api'
import { AllStarted } from '../components/AllStarted'
import { american, money } from '../lib/ladder'
import { useSlip } from '../lib/slip'
import { useLiveGames } from '../lib/live'
import { topPicks, withStars, type TopPick } from '../lib/signals'
import { loadPrices, savePrices } from '../lib/prefs'
import { loadBettingStyle, saveBettingStyle } from '../lib/bettingStyles'
import { Empty, Section } from '../components/ui'
import { SlipPanel } from '../components/SlipPanel'
import { PropsBrowser } from '../components/PropsBrowser'
import { GameCards, MatchupStrip } from '../components/GameCards'
import { GameProps } from '../components/GameProps'
import { GameSim } from '../components/GameSim'
import { GameBreakdown } from '../components/GameBreakdown'
import { QuickAdds, type QuickAdd, type QuickKind } from '../components/QuickAdds'
import { SuggestedSlip } from '../components/SuggestedSlip'

const ALL = '__all__'
const TOP_PICKS = 8
const ET_GAME_DAY = new Intl.DateTimeFormat('sv-SE', { timeZone: 'America/New_York' })
const BOARD_SELECT = 'min-h-11 min-w-0 w-full rounded-lg border border-line bg-raised-2 px-2 text-base text-text sm:px-3 sm:text-sm'

function gameFromHash(): string {
  return new URLSearchParams(window.location.hash.split('?')[1] ?? '').get('game') ?? ALL
}

export function Parlay({ operatorControls = true }: { operatorControls?: boolean }) {
  // the price source and model you picked last time; the day always starts on today
  const [market, setMarketState] = useState<Market>(loadPrices)
  const setMarket = (next: Market) => {
    setMarketState(next)
    savePrices({ book: next.book, model: next.model })
  }
  const [board, setBoard] = useState<Board | null>(null)
  const [openingSlate, setOpeningSlate] = useState<{ market: Market; slate: BoardSlate } | null>(null)
  const [readyForBoard, setReadyForBoard] = useState<Market | null>(null)
  const hasBoard = useRef(false)
  const [boardRevision, setBoardRevision] = useState(0)
  const [error, setError] = useState<string | null>(null)
  // the chosen game lives in the address (#/parlay?game=...), so Back returns to the games list
  const [game, setGameState] = useState(gameFromHash)
  const previousGame = useRef(game)
  const slateTop = useRef(0)
  const slateLeft = useRef(0)
  const settingsRef = useRef<HTMLElement>(null)
  useEffect(() => {
    const sync = () => setGameState(gameFromHash())
    const restoration = window.history.scrollRestoration
    window.history.scrollRestoration = 'manual'
    window.addEventListener('hashchange', sync)
    window.addEventListener('popstate', sync)
    return () => {
      window.removeEventListener('hashchange', sync)
      window.removeEventListener('popstate', sync)
      window.history.scrollRestoration = restoration
    }
  }, [])
  const setGame = (next: string) => {
    if (game === next) return
    if (game === ALL) slateTop.current = window.scrollY
    window.history.pushState(null, '', next === ALL ? '#/parlay' : `#/parlay?game=${encodeURIComponent(next)}`)
    setGameState(next)
  }
  useLayoutEffect(() => {
    if (previousGame.current === game) return
    previousGame.current = game
    window.scrollTo({ top: game === ALL ? slateTop.current : 0 })
  }, [game])
  const [style, setStyle] = useState(loadBettingStyle)
  const chooseStyle = (next: string) => {
    setStyle(next)
    saveBettingStyle(next)
  }
  const [ideaRequest, setIdeaRequest] = useState(0)
  const [suggestions, setSuggestions] = useState<{ key: string; result?: OpeningIdeas; error?: string } | null>(null)
  const [refresh, setRefresh] = useState(0)
  const [loading, setLoading] = useState(false)
  const [loadedAt, setLoadedAt] = useState<string | null>(null)
  const [updating, setUpdating] = useState(false)
  const [updateNote, setUpdateNote] = useState<{ text: string; inline: boolean; failed?: boolean } | null>(null)
  const [now, setNow] = useState(Date.now)
  const liveGames = useLiveGames(15_000).data
  // fresh prices for every game still to start: Kalshi's from Kalshi, a sportsbook's from PropLine
  const updatePrices = (date: string, book: string, inline = false) => {
    setUpdating(true)
    setUpdateNote(null)
    api.refresh(date, book)
      .then((r) => {
        setUpdateNote({ inline, text: `Prices updated for ${r.games} game${r.games === 1 ? '' : 's'}${r.requests_left != null ? ` · ${r.requests_left} PropLine requests left today` : ''}.` })
        setRefresh((n) => n + 1)
      })
      .catch((e: Error) => setUpdateNote({ inline, text: `Couldn't update prices: ${e.message}`, failed: true }))
      .finally(() => setUpdating(false))
  }

  useEffect(() => {
    if (hasBoard.current) return
    let live = true
    api.boardSlate(market)
      .then(slate => { if (live && !hasBoard.current) setOpeningSlate({ market, slate }) })
      .catch(() => { if (live) setReadyForBoard(market) })
    return () => { live = false }
  }, [market, refresh])

  useEffect(() => {
    if (!hasBoard.current && readyForBoard !== market) return
    let live = true
    setLoading(true)
    setError(null)
    api.board(market).then((b) => {
      if (!live) return
      hasBoard.current = true
      setBoard(b)
      setOpeningSlate(null)
      setBoardRevision((n) => n + 1)
      setError(null)
      setNow(Date.now())
      setLoadedAt(new Date().toLocaleTimeString())
    })
      .catch((e: Error) => live && setError(e.message))
      .finally(() => { if (live) setLoading(false) })
    return () => { live = false }
  }, [market, refresh, readyForBoard])

  const view = board ?? (openingSlate?.market === market ? openingSlate.slate : null)
  const date = view?.date
  const book = view?.book
  const modelId = view?.model
  const chosen: Market = { date, book, model: modelId }
  const marketKey = view ? `${date}|${book}|${modelId}` : null
  const legs = useMemo(() => withStars(board?.legs ?? []), [board])
  // a game from an old link that is not on this day's board falls back to the games list
  const activeGame = view?.games.some((g) => g.game === game) ? game : ALL
  const suggestionKey = `${marketKey}|${refresh}|${style}|${activeGame}|${ideaRequest}`
  const sameGame = activeGame === ALL ? undefined : activeGame
  const currentSuggestions = suggestions?.key === suggestionKey ? suggestions : null
  const openingLegs = currentSuggestions?.result?.legs
  const suggestionLegs = useMemo(() => new Map(withStars(openingLegs ?? []).map(l => [l.id, l])), [openingLegs])
  const legsById = useMemo(() => board ? new Map(legs.map(l => [l.id, l])) : suggestionLegs, [board, legs, suggestionLegs])
  const slip = useSlip(marketKey, legsById)

  useEffect(() => {
    if (!date || !book || !modelId) return
    let live = true
    api.openingIdeas({ date, book, model: modelId }, style, sameGame)
      .then((result) => live && setSuggestions({ key: suggestionKey, result }))
      .catch((e: Error) => live && setSuggestions({ key: suggestionKey, error: e.message }))
      .finally(() => { if (live && !hasBoard.current) setReadyForBoard(market) })
    return () => { live = false }
  }, [date, book, modelId, style, sameGame, suggestionKey, market])

  const submittedOffers = useRef(new Set<string>())
  const [offerReceipts, setOfferReceipts] = useState<Record<string, string | null>>({})
  const recordOffer = useCallback((key: string) => {
    if (submittedOffers.current.has(key)) return
    submittedOffers.current.add(key)
    api.recordOffer({ date, book, model: modelId }, style, sameGame, key)
      .then(receipt => setOfferReceipts(current => ({ ...current, [key]: receipt.tracked_id })))
      .catch(() => submittedOffers.current.delete(key))
  }, [date, book, modelId, style, sameGame])

  useEffect(() => {
    if (!view) return
    const next = Math.min(...view.games.flatMap(({ tip, close_at, started }) => {
      const cutoff = close_at === undefined ? tip : close_at
      const time = cutoff ? Date.parse(cutoff) : NaN
      return !started && time > now ? [time] : []
    }))
    if (!Number.isFinite(next)) return
    const timer = setTimeout(() => setNow(Date.now()), Math.max(1, next - Date.now()))
    return () => clearTimeout(timer)
  }, [view, now])

  if (error && !view) return <Empty title="Couldn't load the lines" hint={error} />
  if (!view) return <div className="max-w-3xl">
    <h1 className="text-2xl font-black tracking-tight sm:text-3xl">Parlay</h1>
    <Loading label="Loading games and prices…" slate />
  </div>

  const nbaStarted = new Set((liveGames ?? []).flatMap(game => {
    const tip = game.tip && new Date(game.tip)
    return tip && Number.isFinite(+tip) && ET_GAME_DAY.format(tip) === view.date && game.state !== 'upcoming'
      ? [`${game.away.team}|${game.home.team}`] : []
  }))
  const games = view.games.map((game) => {
    const cutoff = game.close_at === undefined ? game.tip : game.close_at
    return { ...game, started: game.started || nbaStarted.has(`${game.away}|${game.home}`) || (!!cutoff && Date.parse(cutoff) <= now) }
  })
    .sort((a, b) => Number(a.started) - Number(b.started))
  const chosenGame = games.find((g) => g.game === activeGame)
  const shown = legs.filter((l) => !chosenGame || l.game === chosenGame.game)
  const otherBook = view.books.find((b) => b.id === 'kalshi' && b.id !== view.book)
    ?? view.books.find((b) => b.id !== view.book)
  const model = view.models.find((m) => m.id === view.model)
  // games that have tipped off: their pregame prices are gone, so nothing in them is offered
  const startedGames = new Set(games.filter((g) => g.started).map((g) => g.game))
  const quick = chosenGame ? [] : topPicks(legs, startedGames, TOP_PICKS).map(quickAdd)
  const openGames = games.filter((g) => !g.started)
  const doneGames = games.filter((g) => g.started)
  const startedOnSlip = slip.legs.map((id) => legsById.get(id)).filter((l): l is Leg => !!l && startedGames.has(l.game))
  const slateTitle = view.day_label === 'Today' ? 'Tonight’s games' : `${view.day_label} · Games`
  const slate = openGames.length ? openGames : doneGames
  const recentDays = view.days.slice(0, 7)
  const archivedDays = view.days.slice(7)

  // Show the suggestion after the slate or the selected matchup header.
  const ideations = currentSuggestions?.result?.ideas
  const ideas = (board || ideations?.length) && ideations
    ? ideations.filter(idea => idea.legs.every(id => legsById.has(id) && !startedGames.has(suggestionLegs.get(id)?.game ?? '')))
      .map(idea => idea.offer_key && idea.offer_key in offerReceipts
        ? { ...idea, tracked_id: offerReceipts[idea.offer_key], offer_key: null } : idea)
    : null
  const suggested = (
    <SuggestedSlip key={`${view.date}|${view.book}|${view.model}|${activeGame}|${style}`} ideas={ideas} legs={suggestionLegs} sameGame={!!chosenGame}
      started={!!chosenGame?.started} open={shown.filter((l) => !startedGames.has(l.game))}
      error={currentSuggestions?.error ?? (!board && !ideations?.length ? error : null)}
      onRetry={() => setIdeaRequest((n) => n + 1)} onAllGames={() => setGame(ALL)} onShown={recordOffer}
      onFetchOdds={operatorControls ? () => updatePrices(view.date, view.book, true) : undefined} fetchingOdds={updating}
      oddsNotice={updateNote?.inline ? updateNote : undefined}
      book={view.book} market={chosen} styles={view.styles} style={style} onStyle={chooseStyle} inUse={slip.ids} onUse={slip.set} />
  )

  const settings = (
    <section ref={settingsRef} tabIndex={-1} aria-label="Board settings" className="mt-3 rounded-2xl border border-line bg-raised px-3 sm:px-4">
      <div className="grid grid-cols-2 gap-2 py-3 sm:gap-3">
        <label className="grid min-w-0 gap-1 text-xs font-semibold text-muted">
          Game day
          <select value={view.date} onChange={({ target }) => {
            slateLeft.current = 0
            slateTop.current = 0
            setMarket({ book: market.book, model: market.model, date: target.value })
            setGame(ALL)
          }} className={BOARD_SELECT}>
            {recentDays.map(day => <option key={day.date} value={day.date}>{day.label}</option>)}
            {archivedDays.length > 0 && <optgroup label="Earlier dates">
              {archivedDays.map(day => <option key={day.date} value={day.date}>{day.label} · {day.date.slice(0, 4)}</option>)}
            </optgroup>}
          </select>
        </label>
        <label className="grid min-w-0 gap-1 text-xs font-semibold text-muted">
          Price source
          <select value={view.book} onChange={({ target }) => setMarket({ date: view.date, book: target.value, model: market.model })}
            className={BOARD_SELECT}>
            {view.books.map(book => <option key={book.id} value={book.id}>{book.name}</option>)}
          </select>
        </label>
      </div>
      <details className="border-t border-line">
        <summary className="min-h-11 cursor-pointer py-3 text-xs font-semibold text-muted hover:text-text">
          Model &amp; maintenance{model && <span className="ml-2 font-normal">· {model.short}</span>}
        </summary>
        <div className="space-y-3 pb-3">
        <div>
          <label className="grid max-w-sm gap-1 text-xs font-semibold text-muted">Projection model
            <select value={view.model} onChange={({ target }) => setMarket({ ...chosen, model: target.value })} className={BOARD_SELECT}>
              {view.models.map(item => <option key={item.id} value={item.id}>
                {item.short}{item.record ? ` ${item.record}` : ''}{item.recommended ? ' ★' : ''}
              </option>)}
            </select>
          </label>
          {model && <p className="mt-2 text-xs text-muted">
            {model.name}.{' '}
            {view.models.some((m) => m.recommended)
              ? `★ is the most accurate on graded lines so far (${view.models.find((m) => m.recommended)?.short}); none has beaten the sportsbook yet.`
              : 'Too few graded lines to recommend one yet.'}
            {model.record && ` ${model.record} is its graded record on points picks.`}
          </p>}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" disabled={loading} onClick={() => setRefresh((n) => n + 1)}
            title={loadedAt ? `Loaded ${loadedAt}` : undefined}
            className="min-h-11 rounded-xl border border-line px-3 text-xs font-semibold text-muted hover:border-line-strong">
            {loading ? 'Reloading…' : 'Reload board'}
          </button>
          {operatorControls && <button type="button" disabled={updating} onClick={() => updatePrices(view.date, view.book)}
            className="min-h-11 rounded-xl border border-line px-3 text-xs font-semibold hover:border-line-strong">
            {updating ? 'Fetching…' : 'Fetch new odds'}
          </button>}
        </div>
        </div>
      </details>
    </section>
  )

  return (
    <div className="lg:grid lg:grid-cols-[minmax(0,1fr)_clamp(330px,24vw,440px)] lg:gap-8">
      <div className="min-w-0">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h1 className={chosenGame && games.length > 1 ? 'sr-only' : 'text-2xl font-black tracking-tight sm:text-3xl'}>
              {chosenGame ? 'Matchup' : slateTitle}
            </h1>
            {chosenGame && games.length > 1 && <select aria-label="Switch matchup"
              value={chosenGame.game} onChange={(event) => setGame(event.target.value)}
              className="min-h-11 max-w-full rounded-lg border border-line bg-raised px-2 text-sm font-semibold text-text">
              <option value={ALL}>All games</option>
              {games.map((matchup) => <option key={matchup.game} value={matchup.game}>
                {matchup.short}{matchup.started ? ' · Started' : ''}
              </option>)}
            </select>}
            {slate.length > 0 && !chosenGame && <p className="mt-1 text-xs text-muted">
              <span className="font-semibold text-text">{openGames.length} upcoming</span>
              {' · '}{doneGames.length} started · ET
            </p>}
          </div>
          <button type="button" className="min-h-11 shrink-0 rounded-lg border border-line bg-raised px-2.5 text-xs font-semibold sm:px-3 sm:text-sm"
            onClick={() => {
              settingsRef.current?.focus({ preventScroll: true })
              settingsRef.current?.scrollIntoView?.({ block: 'start' })
            }}>
            Board settings
          </button>
        </div>
        {board && loading && <p role="status" className="mt-2 text-xs font-semibold text-muted">Updating games and prices…</p>}
        {updateNote && (!updateNote.inline || (chosenGame?.started || (!chosenGame && !openGames.length))) &&
          <p role={updateNote.failed ? 'alert' : 'status'} className="mt-1 text-xs text-muted">{updateNote.text}</p>}
        {error && (board || chosenGame || (!openGames.length && doneGames.length > 0)) && <p role="alert" className="mt-2 text-sm text-warn">
          {board ? `Refresh failed: ${error}. Showing the previous board.` : `Couldn't load the player props: ${error}`}
        </p>}

        {!chosenGame && <>
          {slate.length > 0 && <div className="mt-3">
            <MatchupStrip key={view.date} games={slate} onChange={setGame} book={view.book} scrollPosition={slateLeft}
              label={openGames.length ? 'Upcoming games' : 'Started games'} />
            {slate.some(game => game.moneyline?.book === 'kalshi') && <p className="mt-1 text-xs text-muted">
              Kalshi prices shown as American odds equivalents.
            </p>}
          </div>}
          <section className="mt-3" aria-labelledby="slate-player-search">
            <h2 id="slate-player-search" className="sr-only">Find a player</h2>
            <PropsBrowser legs={shown.filter(leg => !startedGames.has(leg.game))} selected={slip.legs} toggle={slip.toggle}
              kalshi={view.book === 'kalshi'} searchOnly loading={!board && !error}
              other={otherBook && { name: otherBook.name, go: () => setMarket({ date: view.date, book: otherBook.id, model: market.model }) }} />
          </section>
          {openGames.length || !doneGames.length ? suggested : <div className="mt-4"><AllStarted day={view.day_label} /></div>}
        </>}

        {board && slip.unavailable.length > 0 && <details className="my-4 rounded-2xl border border-warn/50 bg-warn/5 px-4 py-2">
          <summary className="min-h-9 cursor-pointer py-1 text-sm font-bold text-warn">
            {slip.unavailable.length} saved bet{slip.unavailable.length === 1 ? ' is' : 's are'} no longer on the board · Review
          </summary>
          <h2 className="sr-only">Review saved selections</h2>
          <p role="alert" className="mt-2 text-sm text-muted">These bets are no longer on the board. They stay here for review and are left out of the estimate.</p>
          {slip.unavailable.map(({ id, leg }) => <div key={id} className="mt-3 border-t border-line pt-3 text-sm">
            <div className="font-bold">{leg?.player ?? 'Saved selection'} · No longer on the board</div>
            {leg && <p className="mt-1 text-muted">{leg.bet} · {american(leg.odds)} · original slip chance {leg.chance_pct?.toFixed(1) ?? '–'}%</p>}
            <button type="button" onClick={() => slip.toggle(id)} className="mt-2 min-h-11 text-sm font-bold text-accent">Remove {leg?.player ?? 'selection'}</button>
          </div>)}
          {slip.estimate && <p className="mt-3 text-xs text-muted">Original illustration: stake {money(slip.estimate.price.stake)}, estimated profit {money(slip.estimate.price.to_win)}. Saved {new Date(slip.estimate.recordedAt).toLocaleString()}. This is not the current payout.</p>}
        </details>}

        {startedOnSlip.length > 0 && <p role="status" className="mt-4 text-xs text-warn">
          {startedOnSlip.map((l) => l.player).join(', ')} {startedOnSlip.length === 1 ? 'is' : 'are'} on your slip from a game that has started: those were pregame prices, which can no longer be bet.
        </p>}

        {slip.moved.length > 0 && <p className="mt-4 text-xs text-muted">
          Price moved since you added: {slip.moved.map((m) => `${m.player} ${american(m.was)} → ${american(m.now)}`).join(' · ')}. The slip uses the new price.
        </p>}

        {!board ? <div className="mt-3">
          {chosenGame && <>
            {games.length === 1 && <button type="button" className="min-h-11 text-sm font-semibold text-accent" onClick={() => setGame(ALL)}>All games</button>}
            <h2 className="mb-3 text-xl font-bold">{chosenGame.short}</h2>
            {!chosenGame.started && suggested}
          </>}
          {!error && <Loading label="Loading the full player board…" />}
        </div> : chosenGame ? (
          <div className="mt-3">
            <GameProps key={chosenGame.game} game={chosenGame} legs={shown} selected={slip.legs} toggle={slip.toggle}
              kalshi={board.book === 'kalshi'} onBack={games.length > 1 ? undefined : () => setGame(ALL)}
              xPlusRecord={board.x_plus_record} suggestion={suggested}
              breakdown={<GameBreakdown key={`b|${marketKey}|${boardRevision}`} market={chosen} game={chosenGame.game} />}
              simulation={<GameSim key={marketKey} market={chosen} game={chosenGame} />} />
          </div>
        ) : (
          <>
            {openGames.length > 0 && <TopPicks items={quick} selected={slip.legs} toggle={slip.toggle} />}
            {openGames.length > 0 && doneGames.length > 0 && <details className="mt-3">
                <summary className="min-h-10 cursor-pointer py-2 text-sm font-semibold text-muted">
                  Started · {doneGames.length} game{doneGames.length === 1 ? '' : 's'}
                </summary>
                <GameCards games={doneGames} value={game} onChange={setGame} layout="list" />
              </details>}
          </>
        )}
        {settings}
      </div>

      {(board || (slip.legs.length > 0 && !slip.unavailable.length)) && <SlipPanel market={chosen} legs={slip.legs} legsById={legsById} revision={boardRevision}
        onRemove={slip.toggle} onClear={slip.clear} onPriced={slip.rememberEstimate}
        closed={startedOnSlip.length > 0} historical={!slip.unavailable.length ? slip.estimate : undefined} />}
    </div>
  )
}

const KIND: Record<TopPick['kind'], QuickKind> = { both: '★ Model + price', price: 'Price', model: 'Model X+' }

/** A top pick as a card: why it is here and its headline number. */
function quickAdd({ leg, kind }: TopPick): QuickAdd {
  const model = leg.projection_model || 'The model'
  const why = kind === 'model'
    ? `${model} gives it ${leg.model_pct?.toFixed(0) ?? '–'}% · no price check on X+ yet`
    : kind === 'both' ? 'Better odds than other books, and the model likes it' : 'Better odds than other books'
  const evidence = kind === 'model' ? undefined : [
    leg.fair_pct == null ? null : `Other books imply about a ${leg.fair_pct.toFixed(0)}% chance after removing their margin.`,
    kind === 'both' ? (leg.projection == null ? null : `${model} projects ${leg.projection.toFixed(1)}.`)
      : 'The model didn’t flag this as a pick.',
  ].filter(Boolean).join(' ')
  return {
    key: `${kind}-${leg.id}`, kind: KIND[kind], player: leg.player, photo: leg.photo,
    bet: leg.bet, odds: leg.odds, game: leg.game_short, why, evidence, legId: leg.id,
    figure: kind === 'model' ? `${leg.model_pct?.toFixed(0) ?? '–'}%` : `+${leg.price_edge?.toFixed(1) ?? '–'}%`,
  }
}

function TopPicks({ items, selected, toggle }: { items: QuickAdd[]; selected: number[]; toggle: (id: number) => void }) {
  return <Section title="Top picks" aside={<a href="#/record?view=models" className="underline">how each kind is doing</a>}>
    {items.length
      ? <QuickAdds items={items} selected={selected} toggle={toggle} />
      : <p className="text-sm text-muted">Nothing here clears the bar right now: no side the model and the price agree on, and no model X+ picks in games still to start.</p>}
  </Section>
}

function Loading({ label, slate = false }: { label: string; slate?: boolean }) {
  return (
    <div className="mt-3 space-y-2 rounded-2xl border border-line bg-raised p-4">
      <p role="status" className="text-sm font-semibold text-muted">{label}</p>
      <div aria-hidden="true" className={`grid gap-2 motion-safe:animate-pulse ${slate ? 'grid-cols-2 sm:grid-cols-3' : ''}`}>
        <div className={`rounded-lg bg-raised-2 ${slate ? 'h-16' : 'h-10'}`} />
        <div className={`rounded-lg bg-raised-2 ${slate ? 'h-16' : 'h-8'}`} />
        {slate && <div className="hidden h-16 rounded-lg bg-raised-2 sm:block" />}
      </div>
    </div>
  )
}
