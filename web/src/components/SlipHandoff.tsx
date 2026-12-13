import { useEffect, useRef, useState } from 'react'
import { api, type HandoffBook, type KalshiCombo, type Leg, type Market, type SlipHandoffLinks } from '../lib/api'

const NAMES: Record<HandoffBook, string> = { kalshi: 'Kalshi', fanduel: 'FanDuel' }

export function SlipHandoff({ market, legs }: { market: Market; legs: Leg[] }) {
  const [book, setBook] = useState<HandoffBook>(market.book === 'fanduel' ? 'fanduel' : 'kalshi')
  const [lookup, setLookup] = useState<{ book: HandoffBook; result?: SlipHandoffLinks; error?: boolean }>()
  const [copied, setCopied] = useState(false)
  const [manual, setManual] = useState(false)
  const [combo, setCombo] = useState<{ result?: KalshiCombo; error?: string }>()
  const request = useRef(0)
  const manualField = useRef<HTMLTextAreaElement>(null)

  const load = (destination: HandoffBook) => {
    const current = ++request.current
    setLookup({ book: destination })
    api.slipHandoff(market, legs.map(leg => leg.id), destination).then(result => {
      if (request.current === current) setLookup({ book: destination, result })
    }).catch(() => {
      if (request.current === current) setLookup({ book: destination, error: true })
    })
  }

  useEffect(() => {
    if (manual) {
      manualField.current?.focus()
      manualField.current?.select()
    }
  }, [manual])

  const result = lookup?.book === book ? lookup.result : undefined
  const linked = Object.keys(result?.markets ?? {}).length
  const waiting = !lookup || (!result && !lookup.error)
  const eligibleCombo = book === 'kalshi' && legs.length >= 2 && linked === legs.length
  const creatingCombo = combo != null && !combo.result && !combo.error
  const copyText = [
    `Ball Knowledge · ${market.date ?? 'Paper slip'} · ${NAMES[book]}`,
    ...legs.map((leg, index) => {
      const match = result?.markets[leg.id]
      return `${index + 1}. ${leg.player} — ${leg.bet} (${leg.game_short})${match?.outcome ? ` · ${match.outcome}` : ''}${match ? `\n${match.url}` : ''}`
    }),
    ...(result?.slip_url ? [`FanDuel betslip: ${result.slip_url}`] : []),
  ].join('\n')

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(copyText)
      setCopied(true)
    } catch {
      setManual(true)
    }
  }

  const createCombo = () => {
    setCombo({})
    api.createKalshiCombo(market, legs.map(leg => leg.id))
      .then(result => setCombo({ result }))
      .catch((error: Error) => setCombo({ error: error.message }))
  }

  return <details className="group mt-2 rounded-xl border border-line bg-raised px-3" onToggle={event => {
    if (event.currentTarget.open && !lookup) load(book)
  }}>
    <summary className="min-h-11 cursor-pointer py-3 text-sm font-bold">Copy or open at a sportsbook</summary>
    {lookup && <div className="space-y-2 border-t border-line py-3">
      <div className="flex flex-wrap gap-2">
        <select aria-label="Destination sportsbook" value={book} className="min-h-11 rounded-lg border border-line bg-raised-2 px-2 text-sm"
          onChange={event => {
            const destination = event.target.value as HandoffBook
            setBook(destination)
            setCopied(false)
            setManual(false)
            load(destination)
          }}>
          <option value="kalshi">Kalshi</option>
          <option value="fanduel">FanDuel</option>
        </select>
        <button type="button" className="min-h-11 rounded-lg border border-line px-3 text-sm font-semibold" onClick={() => void copy()}>Copy legs</button>
        {result?.slip_url && <a href={result.slip_url} target="_blank" rel="noopener noreferrer"
          className="inline-flex min-h-11 items-center rounded-lg bg-button px-3 text-sm font-bold text-button-text">Open FanDuel slip ↗</a>}
        {eligibleCombo && result?.combo_creation_available && (combo?.result ?
          <a href={combo.result.url} target="_blank" rel="noopener noreferrer"
            className="inline-flex min-h-11 items-center rounded-lg bg-button px-3 text-sm font-bold text-button-text">Open combo in Kalshi ↗</a> :
          <button type="button" disabled={creatingCombo} onClick={createCombo}
            className="min-h-11 rounded-lg bg-button px-3 text-sm font-bold text-button-text disabled:opacity-60">
            {creatingCombo ? 'Creating…' : 'Create Kalshi combo'}
          </button>)}
      </div>
      {eligibleCombo && result?.combo_creation_available === false &&
        <p className="text-xs text-muted">Set up local Kalshi API access to create a combo.</p>}
      {eligibleCombo && combo?.result && <p role="status" className="text-xs text-muted">
        Kalshi confirmed all {combo.result.legs} legs. <span className="break-all">{combo.result.ticker}</span>
      </p>}
      {eligibleCombo && combo?.error && <p role="alert" className="text-xs text-warn">{combo.error}</p>}
      {copied && <p role="status" className="text-xs text-muted">{linked ? 'Copied legs and available links.' : 'Copied legs.'}</p>}
      {manual && <label className="block text-xs text-muted">Select and copy these legs
        <textarea ref={manualField} readOnly value={copyText} rows={Math.min(legs.length + 2, 8)}
          className="mt-1 block w-full rounded-lg border border-line bg-raised-2 p-2 text-sm text-text" />
      </label>}
      {waiting ? <p role="status" className="text-xs text-muted">Looking up exact {NAMES[book]} lines…</p>
        : lookup?.error || result?.partial ? <div className="flex flex-wrap items-center gap-x-2">
          <p role="status" className="text-xs text-muted">Some {NAMES[book]} links couldn’t be checked.</p>
          <button type="button" className="min-h-11 text-xs font-bold text-accent" onClick={() => load(book)}>Retry links</button>
        </div> : <p className="text-xs text-muted">{linked} of {legs.length} legs matched at {NAMES[book]}.</p>}
      {result && <ul className="divide-y divide-line text-sm">
        {legs.map(leg => {
          const match = result.markets[leg.id]
          return <li key={leg.id} className="flex flex-wrap items-center justify-between gap-x-3 py-1">
            <span>{leg.player} · {leg.bet}</span>
            {match ? <a href={match.url} target="_blank" rel="noopener noreferrer"
              className="inline-flex min-h-11 items-center text-sm font-semibold text-accent" aria-label={`Open ${leg.player} ${leg.bet} on ${NAMES[book]}`}>
              {match.outcome ? `Open ${match.outcome}` : 'Open line'} ↗</a>
              : <span className="py-2 text-xs text-muted">{result.partial ? 'Link unavailable' : 'No exact match'}</span>}
          </li>
        })}
      </ul>}
      {linked > 0 && <p className="text-xs text-muted">Review the lines and current price at {NAMES[book]}.</p>}
    </div>}
  </details>
}
