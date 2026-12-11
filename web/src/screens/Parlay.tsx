// Parlay: the day's top picks, the games, then a game's props, a suggested slip and your slip.
// ★ marks a side the model and the price agree on (X+ rungs: the model's picks). The day, price
// source and model sit in one summary row that opens into the full choices.
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, type Board, type Idea, type Leg, type Market } from '../lib/api'
import { AllStarted } from '../components/AllStarted'
import { american, money } from '../lib/ladder'
import { useSlip } from '../lib/slip'
import { topPicks, withStars, type TopPick } from '../lib/signals'
import { loadPrices, savePrices } from '../lib/prefs'
import { Empty, Pills, Section } from '../components/ui'
import { BookBadge } from '../components/BookBadge'
import { SlipPanel } from '../components/SlipPanel'
import { PropsBrowser } from '../components/PropsBrowser'
import { GameCards } from '../components/GameCards'
import { GameProps, countPicks } from '../components/GameProps'
import { GameSim } from '../components/GameSim'
import { GameBreakdown } from '../components/GameBreakdown'
import { QuickAdds, type QuickAdd, type QuickKind } from '../components/QuickAdds'
import { SuggestedSlip } from '../components/SuggestedSlip'

const ALL = '__all__'
const TOP_PICKS = 8

function gameFromHash(): string {
  return new URLSearchParams(window.location.hash.split('?')[1] ?? '').get('game') ?? ALL
}

export function Parlay() {
  // the price source and model you picked last time; the day always starts on today
  const [market, setMarketState] = useState<Market>(loadPrices)
  const setMarket = (next: Market) => {
    setMarketState(next)
    savePrices({ book: next.book, model: next.model })
  }
  const [board, setBoard] = useState<Board | null>(null)
  const [boardRevision, setBoardRevision] = useState(0)
  const [error, setError] = useState<string | null>(null)
  // the chosen game lives in the address (#/parlay?game=...), so Back returns to the games list
  const [game, setGameState] = useState(gameFromHash)
  useEffect(() => {
    const sync = () => setGameState(gameFromHash())
    window.addEventListener('hashchange', sync)
    return () => window.removeEventListener('hashchange', sync)
  }, [])
  const setGame = (next: string) => {
    window.location.hash = next === ALL ? '/parlay' : `/parlay?game=${encodeURIComponent(next)}`
    setGameState(next)
    window.scrollTo({ top: 0 })                // a new page, like a sportsbook's game screen
  }
  const [style, setStyle] = useState('Higher hit rate')
  const [ideaRequest, setIdeaRequest] = useState(0)
  const [suggestions, setSuggestions] = useState<{ key: string; ideas: Idea[]; error?: string } | null>(null)
  const [refresh, setRefresh] = useState(0)
  const [loading, setLoading] = useState(false)
  const [loadedAt, setLoadedAt] = useState<string | null>(null)
  const [choosing, setChoosing] = useState(false)
  const [updating, setUpdating] = useState(false)
  const [updateNote, setUpdateNote] = useState<string | null>(null)
  const [now, setNow] = useState(Date.now)
  // fresh prices for every game still to start: Kalshi's from Kalshi, a sportsbook's from PropLine
  const updatePrices = (date: string, book: string) => {
    setUpdating(true)
    setUpdateNote(null)
    api.refresh(date, book)
      .then((r) => {
        setUpdateNote(`Prices updated for ${r.games} game${r.games === 1 ? '' : 's'}${r.requests_left != null ? ` · ${r.requests_left} PropLine requests left today` : ''}.`)
        setRefresh((n) => n + 1)
      })
      .catch((e: Error) => setUpdateNote(`Couldn't update prices: ${e.message}`))
      .finally(() => setUpdating(false))
  }

  useEffect(() => {
    let live = true
    setLoading(true)
    api.board(market).then((b) => {
      if (!live) return
      setBoard(b)
      setBoardRevision((n) => n + 1)
      setError(null)
      setNow(Date.now())
      setLoadedAt(new Date().toLocaleTimeString())
    })
      .catch((e: Error) => live && setError(e.message))
      .finally(() => { if (live) setLoading(false) })
    return () => { live = false }
  }, [market, refresh])

  const chosen: Market = board ? { date: board.date, book: board.book, model: board.model } : {}
  const marketKey = board ? `${board.date}|${board.book}|${board.model}` : null
  // `pick` becomes "starred": model and price agreeing on Over / Under, the model's picks on X+
  const legs = useMemo(() => withStars(board?.legs ?? []), [board])
  const legsById = useMemo(() => new Map(legs.map((l) => [l.id, l])), [legs])
  const slip = useSlip(marketKey, legsById)
  // a game from an old link that is not on this day's board falls back to the games list
  const activeGame = board?.games.some((g) => g.game === game) ? game : ALL
  const suggestionKey = `${marketKey}|${boardRevision}|${style}|${activeGame}|${ideaRequest}`

  useEffect(() => {
    if (!board) return
    let live = true
    api.ideas(chosen, style, activeGame === ALL ? undefined : activeGame)
      .then((ideas) => live && setSuggestions({ key: suggestionKey, ideas }))
      .catch((e: Error) => live && setSuggestions({ key: suggestionKey, ideas: [], error: e.message }))
    return () => { live = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [board, suggestionKey])

  useEffect(() => {
    if (!board) return
    const next = Math.min(...board.games.flatMap(({ tip, started }) => {
      const time = tip ? Date.parse(tip) : NaN
      return !started && time > now ? [time] : []
    }))
    if (!Number.isFinite(next)) return
    const timer = setTimeout(() => setNow(Date.now()), Math.max(1, next - Date.now()))
    return () => clearTimeout(timer)
  }, [board, now])

  if (error && !board) return <Empty title="Couldn't load the lines" hint={error} />
  if (!board) return <Loading />

  const games = board.games.map((game) => ({ ...game, started: game.started || (!!game.tip && Date.parse(game.tip) <= now) }))
    .sort((a, b) => Number(a.started) - Number(b.started))
  const chosenGame = games.find((g) => g.game === activeGame)
  const shown = legs.filter((l) => !chosenGame || l.game === chosenGame.game)
  const otherBook = board.books.find((b) => b.id === 'kalshi' && b.id !== board.book)
    ?? board.books.find((b) => b.id !== board.book)
  const model = board.models.find((m) => m.id === board.model)
  // games that have tipped off: their pregame prices are gone, so nothing in them is offered
  const startedGames = new Set(games.filter((g) => g.started).map((g) => g.game))
  const quick = topPicks(shown, startedGames, TOP_PICKS).map(quickAdd)
  const openGames = games.filter((g) => !g.started)
  const doneGames = games.filter((g) => g.started)
  const startedOnSlip = slip.legs.map((id) => legsById.get(id)).filter((l): l is Leg => !!l && startedGames.has(l.game))
  const picksByGame = Object.fromEntries(board.games.map((g) =>
    [g.game, countPicks(legs.filter((l) => l.game === g.game))]))

  // the suggested slip: first on the all-games page, after the props once a game is open
  const currentSuggestions = suggestions?.key === suggestionKey ? suggestions : null
  const ideas = currentSuggestions?.ideas.filter((idea) => idea.legs.every((id) => !startedGames.has(legsById.get(id)?.game ?? ''))) ?? null
  const suggested = (
    <SuggestedSlip key={`${marketKey}|${activeGame}|${style}`} ideas={ideas} legs={legsById} sameGame={!!chosenGame}
      started={!!chosenGame?.started} open={shown.filter((l) => !startedGames.has(l.game))}
      error={currentSuggestions?.error} onRetry={() => setIdeaRequest((n) => n + 1)} onAllGames={() => setGame(ALL)}
      styles={board.styles} style={style} onStyle={setStyle} inUse={slip.legs} onUse={slip.set} />
  )

  return (
    <div className="lg:grid lg:grid-cols-[minmax(0,1fr)_360px] lg:gap-8">
      <div className="min-w-0">
        <div className="flex flex-wrap items-end justify-between gap-3 border-b border-line pb-4">
          <div>
            <h1 className="text-3xl font-black tracking-tight sm:text-4xl">Build a parlay</h1>
            <p className="mt-1.5 text-sm text-muted">{openGames.length} {openGames.length === 1 ? 'game' : 'games'} before tip-off</p>
          </div>
          <div className="flex items-center gap-2">
            <button type="button" disabled={loading} onClick={() => setRefresh((n) => n + 1)}
              title={loadedAt ? `Loaded ${loadedAt}` : undefined}
              className="min-h-10 rounded-full border border-line px-3 text-xs font-semibold text-muted hover:border-line-strong hover:text-text">
              {loading ? 'Refreshing…' : 'Refresh board'}
            </button>
            <button type="button" disabled={updating} onClick={() => updatePrices(board.date, board.book)}
              title={board.book === 'kalshi' ? 'Fetches every game’s latest Kalshi prices (free).' : 'Fetches every game’s latest sportsbook prices (one PropLine request).'}
              className="min-h-10 rounded-full border border-line px-3 text-xs font-semibold hover:border-line-strong">
              {updating ? 'Updating…' : 'Update prices'}
            </button>
          </div>
        </div>
        {updateNote && <p role="status" className="mt-1 text-xs text-muted">{updateNote}</p>}
        {error && <p role="alert" className="mt-2 text-sm text-warn">Refresh failed: {error}. Showing the previous board.</p>}

        {/* what is being shown, in one row; "Change" opens the full choices */}
        <div className="mt-3 flex flex-wrap items-center gap-1.5" aria-label="Showing">
          {[board.day_label, board.books.find((b) => b.id === board.book)?.name ?? board.book,
            `${model?.short ?? board.model}${model?.record ? ` ${model.record}` : ''}${model?.recommended ? ' ★' : ''}`].map((text, i) => (
            <button key={i} type="button" onClick={() => setChoosing(true)}
              className="min-h-9 rounded-full border border-line px-3 text-xs font-semibold hover:border-line-strong">{i === 1 ? <BookBadge book={board.book} /> : text}</button>
          ))}
          <button type="button" aria-expanded={choosing} onClick={() => setChoosing((open) => !open)}
            className="min-h-9 px-2 text-xs font-semibold text-muted underline hover:text-text">{choosing ? 'Done' : 'Board settings'}</button>
        </div>
        {choosing && (
          <div className="rise mt-3 space-y-4 rounded-2xl border border-line bg-raised p-4">
            <Pills label="Game day" value={board.date}
              options={board.days.map((d) => ({ id: d.date, label: d.label }))}
              onChange={(date) => { setMarket({ book: market.book, model: market.model, date }); setGame(ALL) }} />
            <Pills label="Prices" value={board.book} options={board.books.map((b) => ({ id: b.id, label: <BookBadge book={b.id} /> }))}
              onChange={(book) => setMarket({ date: board.date, book, model: market.model })} />
            <div>
              <Pills label="Model" value={board.model} onChange={(id) => setMarket({ ...chosen, model: id })}
                options={board.models.map((m) => ({ id: m.id, label: `${m.short}${m.record ? ` ${m.record}` : ''}${m.recommended ? ' ★' : ''}` }))} />
              {model && <p className="mt-2 text-xs text-muted">
                {model.name}.{' '}
                {board.models.some((m) => m.recommended)
                  ? `★ is the most accurate on graded lines so far (${board.models.find((m) => m.recommended)?.short}); none has beaten the sportsbook yet.`
                  : 'Too few graded lines to recommend one yet.'}
                {model.record && ` ${model.record} is its graded record on points picks.`}
              </p>}
            </div>
          </div>
        )}


        {slip.unavailable.length > 0 && <details className="my-4 rounded-2xl border border-warn/50 bg-warn/5 px-4 py-2">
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

        {!chosenGame && suggested}

        {chosenGame ? (
          <div className="mt-6">
            {games.length > 1 && <div className="mb-4">
              <GameCards games={games} value={game} all={ALL} onChange={setGame} />
            </div>}
            <GameProps key={chosenGame.game} game={chosenGame} legs={shown} selected={slip.legs} toggle={slip.toggle}
              kalshi={board.book === 'kalshi'} onBack={games.length > 1 ? undefined : () => setGame(ALL)} xPlusRecord={board.x_plus_record}>
              <div className="mt-3 flex flex-wrap gap-2">
                <Reveal key={`b|${marketKey}|${boardRevision}|${chosenGame.game}`} label="📊 Game breakdown">
                  <GameBreakdown market={chosen} game={chosenGame.game} />
                </Reveal>
                <Reveal key={`s|${chosenGame.game}`} label="▶ Watch sim">
                  <GameSim market={chosen} game={chosenGame} />
                </Reveal>
              </div>
            </GameProps>
          </div>
        ) : (
          <>
            {openGames.length > 0 && <TopPicks items={quick} selected={slip.legs} toggle={slip.toggle} />}
            <Section title="Browse games" aside={openGames.length ? 'Tap a game for its props' : undefined}>
              {openGames.length
                ? <GameCards games={openGames} value={game} onChange={setGame} layout="list" picks={picksByGame} />
                : <AllStarted day={board.day_label} />}
              {doneGames.length > 0 && <details className="mt-3">
                <summary className="min-h-10 cursor-pointer py-2 text-sm font-semibold text-muted">
                  Started · {doneGames.length} game{doneGames.length === 1 ? '' : 's'}
                </summary>
                <GameCards games={doneGames} value={game} onChange={setGame} layout="list" picks={picksByGame} />
              </details>}
            </Section>
            <Section title="Find a player" aside="Recorded prices, not live quotes">
              <PropsBrowser legs={shown} selected={slip.legs} toggle={slip.toggle} kalshi={board.book === 'kalshi'} searchOnly
                other={otherBook && { name: otherBook.name, go: () => setMarket({ date: board.date, book: otherBook.id, model: market.model }) }} />
            </Section>
          </>
        )}

        {chosenGame && suggested}

        {chosenGame && <TopPicks items={quick} selected={slip.legs} toggle={slip.toggle} />}
      </div>

      <SlipPanel market={chosen} legs={slip.legs} legsById={legsById} revision={boardRevision}
        onRemove={slip.toggle} onClear={slip.clear} onPriced={slip.rememberEstimate} />
    </div>
  )
}

const KIND: Record<TopPick['kind'], QuickKind> = { both: '★ Model + price', price: 'Price', model: 'Model X+' }

/** A top pick as a card: why it is here and its headline number. */
function quickAdd({ leg, kind }: TopPick): QuickAdd {
  const model = leg.projection_model || 'The model'
  const why = kind === 'model'
    ? `${model} gives it ${leg.model_pct?.toFixed(0) ?? '–'}% · no price check on X+ yet`
    : `Pays over the other books' no-vig ${leg.fair_pct?.toFixed(0) ?? '–'}%`
      + (kind === 'both' ? ` · ${model} projects ${leg.projection?.toFixed(1) ?? '–'}` : ' · the model disagrees or has no pick')
  return {
    key: `${kind}-${leg.id}`, kind: KIND[kind], player: leg.player, photo: leg.photo,
    bet: leg.bet, odds: leg.odds, game: leg.game_short, why, legId: leg.id,
    figure: kind === 'model' ? `${leg.model_pct?.toFixed(0) ?? '–'}%` : `+${leg.price_edge?.toFixed(1) ?? '–'}%`,
  }
}

function TopPicks({ items, selected, toggle }: { items: QuickAdd[]; selected: number[]; toggle: (id: number) => void }) {
  return <Section title="Top picks" aside={<a href="#/record" className="underline">how each kind is doing</a>}>
    {items.length
      ? <QuickAdds items={items} selected={selected} toggle={toggle} />
      : <p className="text-sm text-muted">Nothing here clears the bar right now: no side the model and the price agree on, and no model X+ picks in games still to start.</p>}
  </Section>
}

/** Extras (the breakdown, the simulation) are fetched only when asked for, so a game's props
 * come first and the page loads one request lighter. Open, they take the full width. */
function Reveal({ label, children }: { label: string; children: ReactNode }) {
  const [open, setOpen] = useState(false)
  if (open) return <div className="w-full">{children}</div>
  return <button type="button" onClick={() => setOpen(true)}
    className="min-h-10 rounded-full border border-line px-4 text-sm font-bold hover:border-line-strong">{label}</button>
}

function Loading() {
  return (
    <div className="space-y-3">
      {[0, 1, 2].map((i) => <div key={i} className="h-24 animate-pulse rounded-2xl bg-raised" />)}
    </div>
  )
}
