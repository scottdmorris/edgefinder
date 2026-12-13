// Display labels can change independently of the API and the paper trial's stored style IDs.
export const DEFAULT_STYLE = 'Higher hit rate'
export const STEADY_STACK = 'Steady stack'
export const LONG_SHOT = 'Long shot'
export const MAIN_STYLES = [DEFAULT_STYLE, 'Balanced', 'Bigger payouts']
export const PAPER_STYLES = [STEADY_STACK, LONG_SHOT]

const LABELS: Record<string, string> = {
  [DEFAULT_STYLE]: 'Higher hit chance',
  Balanced: 'Mid payout',
  'Bigger payouts': 'Higher payout',
  Safer: 'Moderate payout',
}

export function bettingStyleLabel(style: string): string {
  return LABELS[style] ?? style
}

const STYLE_KEY = 'bk:betting-style'

export function loadBettingStyle(): string {
  try {
    const style = localStorage.getItem(STYLE_KEY)
    if (style && (Object.hasOwn(LABELS, style) || PAPER_STYLES.includes(style))) return style
  } catch { /* Use the default if storage is unavailable. */ }
  return DEFAULT_STYLE
}

export function saveBettingStyle(style: string): void {
  try { localStorage.setItem(STYLE_KEY, style) } catch { /* The selection still works for this visit. */ }
}
