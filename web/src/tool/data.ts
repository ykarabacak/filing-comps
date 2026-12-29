import { useEffect, useState } from 'react'

export type Kind = 'money' | 'per_share' | 'shares' | 'percent' | 'times'
export type State = 'reported' | 'calculated' | 'not_reported' | 'unconfirmed' | 'not_found' | 'not_shown'
export type Item = { key: string; label: string; group: string; kind: Kind; explain: string; formula?: string; pattern?: string; statement?: string; source?: { name: string; url: string }; note?: string }
export type Part = {
  label: string; value: number | null; state?: string; line?: string; tag?: string; accession?: string
  form?: string; filed?: string; end?: string; url?: string
}
export type Figure = {
  state: State; value: number | null; why?: string; tag?: string; accession?: string; form?: string; filed?: string
  start?: string; end?: string; url?: string; formula?: string; parts?: Part[]; changes?: Part[]
  closest?: { label: string; value: number }[]
  definition?: { label: string; text: string; source: string }
}
export type Column = {
  id: string; name: string; kind: 'year' | 'quarter'; start: string; end: string; days: number; number: number; short: boolean
  checked: boolean; figures: Record<string, Figure>
}
export type Filing = { form: string; name: string; filed: string; url: string }
export type About = {
  cik: number; name: string; ticker: string; exchange: string; industry: string; bank: boolean; currency: string
  last: string | null; years: number; quarters: number; us: boolean; home: string; outdated: string
  newest: Filing | null; last_filing: Filing | null; new_report: (Filing & { added: boolean }) | null
  offline: string; checked: string; tickers: string[]; filings: Filing[]
}
export type Hit = { cik: number; name: string; ticker: string; exchange: string }
export type Start = { version?: string; contact: boolean; groups: Record<string, string>; first: string[]; lines: Item[]; ratios: Item[] }
export type Compared = { periods: string[]; period: string; sides: Side[] }
export type Side = { about: About; column: Column | null; error?: string }

export class Problem extends Error {
  need?: string
  constructor(message: string, need?: string) {
    super(message)
    this.need = need
  }
}

export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  let answer: Response
  try {
    answer = await fetch(`/api/${path}`, options)
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw e
    throw new Problem('The program is not running. Open filing-comps again, then reload this page.')
  }
  if (!answer.ok) {
    const body = await answer.json().catch(() => ({}))
    throw new Problem(typeof body.detail === 'string' ? body.detail : 'Something went wrong. Please try again.', body.need)
  }
  return answer.json()
}

/** Load something, and load it again when the path changes. The old answer stays visible while the new one loads. */
export function useApi<T>(path: string | null): { data: T | null; error: string; busy: boolean } {
  const [got, setGot] = useState<{ path: string | null; data: T | null; error: string }>({ path: null, data: null, error: '' })
  useEffect(() => {
    if (!path) return
    const stop = new AbortController()
    api<T>(path, { signal: stop.signal })
      .then((data) => setGot({ path, data, error: '' }))
      .catch((e) => { if (e.name !== 'AbortError') setGot({ path, data: null, error: e.message }) })
    return () => stop.abort()
  }, [path])
  return { data: path ? got.data : null, error: got.path === path ? got.error : '', busy: path !== null && got.path !== path }
}

/** The companies you chose to compare. Remembered by this browser. */
const KEY = 'compare'
export function useBasket() {
  const [basket, set] = useState<Hit[]>(() => {
    try { return JSON.parse(localStorage.getItem(KEY) ?? '[]') } catch { return [] }
  })
  const save = (next: Hit[]) => {
    set(next)
    try { localStorage.setItem(KEY, JSON.stringify(next)) } catch { /* private window: keep it in memory */ }
  }
  return {
    basket,
    has: (cik: number) => basket.some((c) => c.cik === cik),
    add: (c: Hit) => { if (!basket.some((x) => x.cik === c.cik) && basket.length < 12) save([...basket, c]) },
    addAll: (all: Hit[]) => save([...basket, ...all.filter((c) => !basket.some((x) => x.cik === c.cik))].slice(0, 12)),
    remove: (cik: number) => save(basket.filter((c) => c.cik !== cik)),
  }
}
export type Basket = ReturnType<typeof useBasket>

export function useNarrow(width = 720): boolean {
  const query = `(max-width: ${width}px)`
  const [narrow, set] = useState(() => matchMedia(query).matches)
  useEffect(() => {
    const media = matchMedia(query)
    const change = () => set(media.matches)
    media.addEventListener('change', change)
    return () => media.removeEventListener('change', change)
  }, [query])
  return narrow
}

const SIGNS: Record<string, string> = { USD: '$', EUR: '€', GBP: '£' }
export const EMPTY: Record<string, string> = { not_reported: 'not reported', unconfirmed: 'not confirmed', not_found: 'not found', not_shown: 'not shown' }
const digits = (n: number, value: number) =>
  value.toLocaleString('en-US', { minimumFractionDigits: n, maximumFractionDigits: n })

/** The unit of a table: what the companies use in their own statements, and never finer than the coarsest of them. */
export type Unit = { size: number; name: string }
const UNITS: Unit[] = [{ size: 1e6, name: 'millions' }, { size: 1e3, name: 'thousands' }, { size: 1, name: 'units' }]
export function unitOf(columns: (Column | null)[]): Unit {
  const sizes = columns.flatMap((c) => {
    const main = ['revenue', 'net_income', 'total_assets', 'cash'].map((k) => c?.figures[k]).filter((f) => f?.state === 'reported' && f.value)
    if (!main.length) return []
    // 0.1 million is still a statement in millions with one decimal.
    const fits = (step: number) => main.every((f) => Math.abs(f!.value!) % step === 0)
    return [fits(1e5) ? 1e6 : fits(1e3) ? 1e3 : 1]
  })
  const size = sizes.length ? Math.max(...sizes) : 1e6
  return UNITS.find((u) => u.size === size)!
}

/** A company that files 1,686.7 also prints 71.0, so its whole column gets one decimal. */
export const placesOf = (column: Column | null, unit: Unit): number =>
  unit.size === 1e6 && ['revenue', 'net_income', 'total_assets', 'cash'].some((k) => {
    const f = column?.figures[k]
    return f?.state === 'reported' && f.value !== null && f.value % 1e6 !== 0 && f.value % 1e5 === 0
  }) ? 1 : 0

/** For tables: amounts with the digits of the filing (47,941), ratios with two decimals, and brackets for a minus. */
export function brief(value: number | null | undefined, kind: Kind, unit: Unit = UNITS[0], places = 0): string {
  if (value === null || value === undefined) return ''
  const size = Math.abs(value)
  const text = kind === 'percent' ? `${digits(2, size * 100)}%`
    : kind === 'times' ? `${digits(2, size)}x`
      : kind === 'per_share' ? size.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 4 })
        : (size / unit.size).toLocaleString('en-US', { minimumFractionDigits: kind === 'money' ? places : 0, maximumFractionDigits: 3 })
  return value < 0 ? `(${text})` : text
}

/** Every digit, for the source panel. */
export function full(value: number, kind: Kind, currency: string): string {
  if (kind === 'percent' || kind === 'times') return `${value < 0 ? '-' : ''}${brief(Math.abs(value), kind)}`
  const sign = kind === 'shares' ? '' : SIGNS[currency] ?? `${currency} `
  const size = Math.abs(value)
  const text = kind === 'per_share' ? size.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 4 })
    : size >= 1e6 ? `${(size / 1e6).toLocaleString('en-US', { maximumFractionDigits: 3 })} million`
      : size.toLocaleString('en-US')
  return `${value < 0 ? '-' : ''}${sign}${text}`
}

export const day = (iso: string) =>
  new Date(`${iso}T12:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
export const month = (iso: string) =>
  new Date(`${iso}T12:00:00`).toLocaleDateString('en-GB', { month: 'short', year: 'numeric' })
/** Every number that has a value was either filed or calculated. */
export const known = (f?: Figure) => f !== undefined && f.value !== null

/** Where a number comes from. A hit is a cell of the filed statement that certainly holds it. */
export type Term = {
  id: string; label: string; line: string; period: string; when: string; value: number | null; kind: Kind; state: string
  colour: number; missing: { label: string; why: string }[]
  minus: boolean; parts: { value: number; note: string }[]
}
export type Place = { row: number; column: number; term: string; note: string; value: number }
export type Source = {
  form: string; filed: string; filing: string; url: string; title: string; currency: string; money: number; shares: number
  columns: { end: string | null; months: number | null; text: string; currency: string | null }[]
  rows: { label: string; cells: string[]; head?: string }[]; hits: Place[]
}
export type Trace = { key: string; period: string; when: string; pattern: string; terms: Term[]; sources: Source[] }

/** A short amount with its currency: $7.55 bn. For labels. The tables show every digit of the filing. */
export function short(value: number, kind: Kind, currency: string): string {
  if (kind !== 'money' && kind !== 'shares') return full(value, kind, currency)
  const size = Math.abs(value)
  const [step, name] = size >= 1e12 ? [1e12, ' tn'] : size >= 1e9 ? [1e9, ' bn'] : size >= 1e6 ? [1e6, ' m'] : [1, '']
  const n = size / step
  const text = step === 1 ? n.toLocaleString('en-US') : n.toLocaleString('en-US', { maximumFractionDigits: n >= 100 ? 0 : n >= 10 ? 1 : 2, minimumFractionDigits: step < 1e9 || n >= 100 ? 0 : n >= 10 ? 1 : 2 })
  return `${value < 0 ? '−' : ''}${kind === 'shares' ? '' : SIGNS[currency] ?? `${currency} `}${text}${name}${kind === 'shares' ? ' shares' : ''}`
}

/** The unit beside a line, such as "USD m". It stays visible while the page scrolls. */
export function unitText(kind: Kind, unit: Unit, currency: string): string {
  const size = unit.size === 1e6 ? 'm' : unit.size === 1e3 ? 'k' : ''
  if (kind === 'percent') return '%'
  if (kind === 'times') return 'times'
  if (kind === 'per_share') return `${currency || 'own currency'} per share`
  if (kind === 'shares') return size ? `${size} shares` : 'shares'
  if (!currency) return unit.name // several currencies: each number carries its own
  return size ? `${currency} ${size}` : currency
}
