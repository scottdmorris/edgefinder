// The price source and model you last picked on Parlay, kept in this browser so the app opens on
// them next time (and keeps them when you change the day). The day itself is never kept: the app
// always opens on today's games. Storage can be blocked or empty; then the app's defaults apply.
import type { Market } from './api'

const KEY = 'bk:prices'

export type PricePrefs = Pick<Market, 'book' | 'model'>

export function loadPrices(): PricePrefs {
  try {
    const stored = JSON.parse(localStorage.getItem(KEY) ?? '{}') as Record<string, unknown>
    const pick = (value: unknown) => (typeof value === 'string' && value.length <= 40 ? value : undefined)
    return { book: pick(stored.book), model: pick(stored.model) }
  } catch {
    return {}
  }
}

export function savePrices(prefs: PricePrefs): void {
  try {
    localStorage.setItem(KEY, JSON.stringify({ book: prefs.book, model: prefs.model }))
  } catch {
    // private window or blocked storage: the choice still holds for this visit
  }
}
