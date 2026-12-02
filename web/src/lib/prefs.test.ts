// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { loadPrices, savePrices } from './prefs'

afterEach(() => { localStorage.clear(); vi.restoreAllMocks() })

it('remembers the picked price source and model, never the day', () => {
  expect(loadPrices()).toEqual({ book: undefined, model: undefined })
  savePrices({ book: 'kalshi', model: 'minutes-v1', date: '2026-11-30' } as never)
  expect(loadPrices()).toEqual({ book: 'kalshi', model: 'minutes-v1' })
  expect(localStorage.getItem('bk:prices')).not.toContain('2026-11-30')
})

it('falls back to the defaults when storage is blocked or holds junk', () => {
  localStorage.setItem('bk:prices', '{not json')
  expect(loadPrices()).toEqual({})
  localStorage.setItem('bk:prices', JSON.stringify({ book: 7, model: 'x'.repeat(99) }))
  expect(loadPrices()).toEqual({ book: undefined, model: undefined })
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('blocked') })
  expect(() => savePrices({ book: 'fanduel' })).not.toThrow()
})
