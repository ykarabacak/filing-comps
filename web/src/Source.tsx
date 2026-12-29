import { useEffect, useRef, useState } from 'react'
import { exact, say, show } from './format'
import type { Pick, Reading, Site, Table } from './types'

const cache = new Map<string, Promise<Record<string, Table>>>()
function loadTables(ticker: string) {
  if (!cache.has(ticker)) cache.set(ticker, fetch(`./data/tables/${ticker}.json`).then((r) => r.json()))
  return cache.get(ticker)!
}

function Verdict({ reading, kind }: { reading: Reading; kind: Parameters<typeof say>[1] }) {
  if (reading.m === 'correct')
    return <p className="verdict good">{reading.k === undefined ? 'Right: the company does not print this line on the statement.' : "Matches the company's own XBRL data."}</p>
  const text = {
    wrong: `Wrong. The filing's XBRL data says ${exact(reading.k, kind)}, and the AI copied ${exact(reading.v, kind)}.`,
    missed: `Missed. The report does print this line: ${exact(reading.k, kind)}.`,
    made_up: 'Should be empty. The company does not print this line on the statement.',
  }[reading.m]
  return <p className="verdict bad">{text}</p>
}

export function Source({ site, pick, reader, open }: { site: Site; pick: Pick; reader: string; open: (p: Pick) => void }) {
  const [tables, setTables] = useState<{ ticker: string; data: Record<string, Table> } | null>(null)
  const box = useRef<HTMLDivElement>(null)
  const company = site.companies.find((c) => c.ticker === pick.ticker)!
  const metric = site.metrics.find((m) => m.key === pick.key)
  const ratio = site.ratios.find((r) => r.key === pick.key)
  const readings = site.readings[reader][pick.ticker][pick.year]
  const reading = metric ? readings[metric.key] : null
  const before = site.readings[reader][pick.ticker].prior.revenue

  useEffect(() => {
    let live = true
    loadTables(pick.ticker).then((data) => { if (live) setTables({ ticker: pick.ticker, data }) }).catch(() => {})
    return () => { live = false }
  }, [pick.ticker])

  // When the reader found nothing, open the table where the answer really is.
  const tableId = reading?.t ?? reading?.kc?.[0].split('R')[0]
  const table = tables?.ticker === pick.ticker && tableId ? tables.data[tableId] : undefined

  useEffect(() => {
    const holder = box.current
    const row = holder?.querySelector<HTMLElement>('tr.hit, tr.truth')
    if (holder && row) holder.scrollTop = row.offsetTop - holder.clientHeight / 2
  }, [table, reading?.r, reading?.kc])

  const back = <button className="back" onClick={() => document.getElementById('table')?.scrollIntoView()}>Back to the table</button>

  if (ratio) {
    const value = site.ratioValues[reader][pick.ticker][pick.year][ratio.key]
    return (
      <aside className="source" id="source" aria-live="polite">
        <h2>{company.name}: {ratio.label}</h2>
        <p className="figure">{value === null ? 'Not available' : say(value, ratio.kind)}</p>
        <p>{ratio.formula}</p>
        <table className="working">
          <tbody>
            {ratio.needs.map((key) => {
              const m = site.metrics.find((x) => x.key === key)!
              const r = readings[key]
              return (
                <tr key={key}>
                  <th scope="row">{m.label}</th>
                  <td><button className={r.m !== 'correct' ? 'wrong' : undefined} onClick={() => open({ ...pick, key })}>{show(r.v, m.kind)}</button></td>
                </tr>
              )
            })}
            {ratio.extras.map((key) => {
              const line = company.extras[pick.year][key]
              return line && (
                <tr key={key}>
                  <th scope="row">{site.extraLabels[key]}<small>Read by a rule, not the AI. Page {line.g}: {line.l}</small></th>
                  <td>{show(line.v, 'money')}</td>
                </tr>
              )
            })}
            {ratio.key === 'growth' && pick.year === 'current' && (
              <tr>
                <th scope="row">Revenue, year before</th>
                <td><button className={before.m !== 'correct' ? 'wrong' : undefined} onClick={() => open({ ...pick, key: 'revenue', year: 'prior' })}>{show(before.v, 'money')}</button></td>
              </tr>
            )}
          </tbody>
        </table>
        <p className="note">Ordinary code does this sum, not the AI. Click a figure to see it in the report.
          {value === null && ' The ratio is empty because a figure is missing, or because the result would mislead: a negative base, or an unusual tax rate.'}</p>
      {back}
    </aside>
    )
  }
  if (!metric || !reading) return null

  const page = reading.g ?? table?.page
  const anchor = reading.a ?? reading.ka
  return (
    <aside className="source" id="source" aria-live="polite">
      <h2>{company.name}: {metric.label}</h2>
      <p className="figure">{say(reading.v, metric.kind)}</p>
      <Verdict reading={reading} kind={metric.kind} />
      {reading.f?.map((f) => <p className="flag" key={f}>{f}.</p>)}
      {table && (
        <>
          <p className="where">Page {page} of {company.pages} in the filing
            <a href={anchor ? `${company.url}#${anchor}` : company.url} target="_blank" rel="noreferrer">Open on sec.gov</a>
          </p>
          <div className="paper" ref={box} tabIndex={0} role="region" aria-label="The statement in the report">
            <table>
              <caption>{table.heading.filter((h) => !/table of contents/i.test(h)).slice(-3).join('\n')}</caption>
              <thead>
                <tr><th />{Object.entries(table.columns).map(([k, v]) => <th key={k} scope="col">{v}</th>)}</tr>
              </thead>
              <tbody>
                {table.rows.map((row) => {
                  const hit = row.id === reading.r
                  const truth = !hit && reading.m !== 'correct' && row.id === reading.kc?.[0]
                  return (
                    <tr key={row.id} className={hit ? 'hit' : truth ? 'truth' : Object.keys(row.cells).length ? undefined : 'title'}>
                      <th scope="row">{row.label}</th>
                      {Object.keys(table.columns).map((c) => (
                        <td key={c}>{(hit && c === reading.c) || (truth && c === reading.kc?.[1]) ? <mark>{row.cells[c]}</mark> : row.cells[c]}</td>
                      ))}
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          {reading.m !== 'correct' && reading.kc && reading.kc[0] !== reading.r && (
            <p className="note">Yellow is what the AI copied. The red outline is the right line.</p>
          )}
        </>
      )}
      {back}
    </aside>
  )
}
