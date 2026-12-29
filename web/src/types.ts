export type Year = 'current' | 'prior'
export type Kind = 'money' | 'per_share' | 'shares' | 'percent' | 'times' | 'days'
export type Verdict = 'correct' | 'wrong' | 'missed' | 'made_up'

/** One figure as a reader saw it. Short names keep the data file small; see _reading in study.py. */
export interface Reading {
  v?: number // value in dollars or shares
  p?: string // exactly as printed
  t?: string // table id
  r?: string // row id
  c?: string // column letter
  g?: number // page in the file
  a?: string // anchor on sec.gov
  l?: string // line name in the report
  ok?: boolean // the copied text matches the cited cell
  f?: string[] // reasons to check it
  m: Verdict
  k?: number // the company's own XBRL value
  ka?: string
  kc?: [string, string]
}

export interface Score {
  n: number
  accuracy: number
  low: number
  high: number
  correct: number
  wrong: number
  missed: number
  made_up: number
  by_metric: Record<string, number>
  flagged: number
  errors: number
  errors_flagged: number
  unflagged: number
  unflagged_accuracy: number
  citation_accuracy: number
  seconds_per_report: number
}

export interface Model { id: string; size_gb: number | null; test: Score; dev: Score | null }
export interface Metric { key: string; label: string; statement: 'income' | 'balance' | 'cashflow'; kind: Kind }
export interface Ratio { key: string; label: string; kind: Kind; formula: string; needs: string[]; extras: string[] }
export interface Company {
  ticker: string; name: string; group: string; period_end: string; filed: string; url: string
  pages: number; found: Record<string, number[]>
  extras: Record<Year, Record<string, { v: number; l: string; g: number }>> // read by a rule, not scored
}
export interface Table {
  page: number; heading: string[]; columns: Record<string, string>
  rows: { id: string; label: string; cells: Record<string, string> }[]
}
export interface Site {
  fingerprint: string; default: string; baseline: string
  models: Model[]
  versus_baseline: { a: string; b: string; difference: number; low: number; high: number }[]
  memory: { model: string; n: number; read_the_page: number; recited: number } | null
  metrics: Metric[]; ratios: Ratio[]; extraLabels: Record<string, string>; companies: Company[]
  readings: Record<string, Record<string, Record<Year, Record<string, Reading>>>>
  ratioValues: Record<string, Record<string, Record<Year, Record<string, number | null>>>>
}

export interface Pick { ticker: string; key: string; year: Year }
