import type { Kind } from './types'

const whole = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 })
const one = new Intl.NumberFormat('en-US', { minimumFractionDigits: 1, maximumFractionDigits: 1 })
const two = new Intl.NumberFormat('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

/** Table format: money and shares in millions, brackets for negatives. */
export function show(value: number | null | undefined, kind: Kind): string {
  if (value === null || value === undefined) return '–'
  const wrap = (text: string) => (value < 0 ? `(${text})` : text)
  const size = Math.abs(value)
  if (kind === 'percent') return wrap(`${one.format(size * 100)}%`)
  if (kind === 'times') return wrap(`${one.format(size)}x`)
  if (kind === 'days') return whole.format(size)
  if (kind === 'per_share') return wrap(two.format(size))
  return wrap(whole.format(size / 1e6))
}

/** Sentence format: "$478.8 billion". */
export function say(value: number | null | undefined, kind: Kind): string {
  if (value === null || value === undefined) return 'Not printed'
  if (kind !== 'money' && kind !== 'shares') return kind === 'per_share' ? `${value < 0 ? '-' : ''}$${two.format(Math.abs(value))}` : show(value, kind)
  const size = Math.abs(value)
  const text = size >= 1e9 ? `${one.format(size / 1e9)} billion` : `${one.format(size / 1e6)} million`
  return `${value < 0 ? '-' : ''}${kind === 'money' ? '$' : ''}${text}`
}

/** Every printed digit, for places where two close figures are compared. */
export function exact(value: number | null | undefined, kind: Kind): string {
  if (value === null || value === undefined) return 'Not printed'
  if (kind !== 'money' && kind !== 'shares') return say(value, kind)
  const text = new Intl.NumberFormat('en-US', { maximumFractionDigits: 3 }).format(Math.abs(value) / 1e6)
  return `${value < 0 ? '-' : ''}${kind === 'money' ? '$' : ''}${text} million`
}

export const percent = (x: number, digits = 1) => `${(x * 100).toFixed(digits)}%`
export const date = (iso: string) =>
  new Date(`${iso}T12:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
