import { useState } from 'react'
import { type Basket, day, type Compared, type Side, type Start, useApi } from './data'
import type { Picked } from './Facts'
import { SearchBox } from './SearchBox'
import { Workspace } from './Workspace'

export function ComparePage({ start, basket }: { start: Start; basket: Basket }) {
  const [kind, setKind] = useState<'year' | 'quarter'>('year')
  const [period, setPeriod] = useState('') // empty: the newest one that all companies have
  const [picked, setPicked] = useState<Picked>({ id: '', key: 'revenue' })
  const ciks = basket.basket.map((c) => c.cik).join(',')
  const query = `ciks=${ciks}&kind=${kind}&period=${encodeURIComponent(period)}`
  const { data, error, busy } = useApi<Compared>(ciks ? `compare?${query}` : null)
  const sides = (data?.sides ?? []).filter((s) => basket.has(s.about.cik))
  const side = sides.find((s) => String(s.about.cik) === picked.id && s.column) ?? sides.find((s) => s.column) ?? sides[0]

  return (
    <>
      <div className="title">
        <div>
          <h1>Company comparison</h1>
          <p>Up to 12 companies. Select any number to see its source.</p>
        </div>
        <SearchBox label="Add a company" onPick={basket.add} />
      </div>
      {basket.basket.length === 0 ? <p className="notice">No companies selected. Use the search above to add one.</p> : (
        <>
          <div className="controls">
            <div className="segments" role="group" aria-label="Period">
              <button aria-pressed={kind === 'year'} onClick={() => { setKind('year'); setPeriod('') }}>Annual</button>
              <button aria-pressed={kind === 'quarter'} onClick={() => { setKind('quarter'); setPeriod('') }}>Quarterly</button>
            </div>
            {data && data.periods.length > 0 && <label className="field">{kind === 'year' ? 'Fiscal year' : 'Quarter'}{' '}
              <select value={data.period} onChange={(e) => setPeriod(e.target.value)}>
                {data.periods.map((p) => <option key={p}>{p}</option>)}
              </select>
            </label>}
            <a className="button strong" href={`/api/compare.xlsx?ciks=${ciks}&kind=${kind}&period=${encodeURIComponent(data?.period ?? '')}`}>Download as Excel</a>
            {busy && <span className="working" role="status">Loading filings…</span>}
          </div>
          {kind === 'year' && sides.some((s) => s.column && Number(s.column.end.slice(5, 7)) <= 5) && <p className="hint">Fiscal years ending in January to May are shown under the previous calendar year. Exact dates are in the column headings.</p>}
          {error && <p className="problem" role="alert">{error}</p>}
          {warnings(sides).map((w) => <p className="warning" key={w}>{w}</p>)}
          {sides.length > 0 && (
            <Workspace start={start} about={side.about} column={side.column} below={sides.length > Math.floor((innerWidth * 0.52 - 330) / 110)}
              picked={{ id: String(side.about.cik), key: picked.key }} onPick={setPicked} heads={sides.map((s) => ({
                id: String(s.about.cik), column: s.column, currency: s.about.currency,
                title: <>
                  <a href={`#/c/${s.about.cik}`}>{s.about.name ?? s.about.cik}</a>
                  <small>{s.column ? `${s.about.currency}, ${s.column.kind === 'year' ? 'year' : 'quarter'} to ${day(s.column.end)}` : s.error}</small>
                  <button className="drop" aria-label={`Remove ${s.about.name}`} onClick={() => basket.remove(s.about.cik)}>Remove</button>
                </>,
              }))} />
          )}
        </>
      )}
    </>
  )
}

/** Things that limit how far the companies can be compared. */
export function warnings(sides: Side[]): string[] {
  const with_data = sides.filter((s) => s.column)
  const out: string[] = with_data.filter((s) => s.about.offline).map((s) => `${s.about.name}: ${s.about.offline}`)
  out.push(...with_data.filter((s) => s.about.outdated).map((s) => `${s.about.name}: ${s.about.outdated}`))
  if (new Set(with_data.map((s) => s.about.currency)).size > 1)
    out.push('The companies report in different currencies. Amounts are not converted. Compare ratios, not amounts.')
  const ends = with_data.map((s) => new Date(s.column!.end).getTime())
  if (ends.length > 1 && Math.max(...ends) - Math.min(...ends) > 120 * 86400e3)
    out.push('The reporting periods end more than four months apart.')
  if (with_data.some((s) => s.about.bank) && with_data.some((s) => !s.about.bank))
    out.push('The selection includes a bank or broker. Its debt and cash are not comparable with those of other companies.')
  return out
}
