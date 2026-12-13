// Small text helpers shared by screens.

/** "4th Qtr 3:12" -> "Q4 3:12", "2nd Qtr" -> "Q2"; anything else as it is. */
export function shortStatus(status: string): string {
  return status.replace(/\b([1-4])(st|nd|rd|th) Qtr\b/, 'Q$1')
}

const PRICE_SOURCES: Record<string, string> = { fanduel: 'FanDuel', draftkings: 'DraftKings', kalshi: 'Kalshi' }

export function priceSourceName(source: string): string {
  return PRICE_SOURCES[source] ?? source
}

export function winChanceLabel(source: string): string {
  return source === 'kalshi'
    ? 'Market-implied win chance · American odds equivalents'
    : 'Win chance with the sportsbook margin removed'
}

/** Round the paired display together so a rounding tie cannot add an extra percent. */
export function winPercentages(awayPct: number, places = 0) {
  const scale = 10 ** places
  const away = Math.round(awayPct * scale)
  const home = 100 * scale - away
  return { away: `${(away / scale).toFixed(places)}%`, home: `${(home / scale).toFixed(places)}%` }
}
