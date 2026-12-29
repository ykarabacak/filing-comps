import { useState } from 'react'
import { date, percent, show } from './format'
import { Source } from './Source'
import type { Kind, Pick, Site, Year } from './types'

const STATEMENTS = { income: 'Income statement', balance: 'Balance sheet', cashflow: 'Cash flow' } as const

function savedPrices(): Record<string, string> {
  try {
    return JSON.parse(localStorage.getItem('prices') ?? '{}')
  } catch {
    return {}
  }
}

export function Compare({ site, pick, open }: { site: Site; pick: Pick | null; open: (p: Pick) => void }) {
  const groups = [...new Set(site.companies.map((c) => c.group))]
  const [reader, setReader] = useState(site.default)
  const [prices, setPrices] = useState(savedPrices)

  const pickGroup = site.companies.find((c) => c.ticker === pick?.ticker)?.group
  const group = pickGroup ?? groups[0]
  const companies = site.companies.filter((c) => c.group === group)
  const year: Year = pick?.year ?? 'current'
  const active: Pick = pick && pickGroup ? pick : { ticker: companies[0].ticker, key: 'revenue', year }
  const best = site.models.find((m) => m.id === reader)!.test

  const changeYear = (next: Year) => open({ ...active, year: next })
  const setPrice = (ticker: string, text: string) => {
    const next = { ...prices, [ticker]: text }
    setPrices(next)
    try { localStorage.setItem('prices', JSON.stringify(next)) } catch { /* private mode: keep it in memory */ }
  }

  const choose = (next: Pick) => {
    open(next)
    // On narrow screens the source sits below the table, so bring it into view.
    if (matchMedia('(max-width: 1080px)').matches) document.getElementById('source')?.scrollIntoView({ block: 'start' })
  }

  const cell = (ticker: string, key: string, kind: Kind) => {
    const ratio = site.ratios.find((r) => r.key === key)
    const readings = site.readings[reader][ticker][year]
    const parts = ratio ? ratio.needs.map((n) => readings[n]) : [readings[key]]
    if (key === 'growth' && year === 'current') parts.push(site.readings[reader][ticker].prior.revenue)
    const value = ratio ? site.ratioValues[reader][ticker][year][key] : readings[key].v
    const wrong = parts.some((p) => p.m !== 'correct')
    const flagged = parts.some((p) => p.f?.length)
    const selected = active.ticker === ticker && active.key === key
    const name = site.companies.find((c) => c.ticker === ticker)!.name
    const label = ratio?.label ?? site.metrics.find((m) => m.key === key)!.label
    return (
      <td key={ticker} className={selected ? 'selected' : undefined}>
        <button
          className={wrong ? 'wrong' : flagged ? 'flagged' : undefined}
          aria-pressed={selected}
          aria-label={`${name}, ${label}: ${show(value, kind)}${wrong ? ', AI mistake' : flagged ? ', flagged to check' : ''}`}
          onClick={() => choose({ ticker, key, year })}
        >
          {show(value, kind)}
        </button>
      </td>
    )
  }

  const valuation = (ticker: string) => {
    const price = Number.parseFloat((prices[ticker] ?? '').replace(',', '.'))
    const figures = site.readings[reader][ticker].current
    const ratios = site.ratioValues[reader][ticker].current
    const shares = figures.shares_diluted.v
    if (!(price > 0)) return {}
    const market = shares ? price * shares : null
    const ev = market !== null && ratios.net_debt !== null ? market + ratios.net_debt : null
    const eps = figures.eps_diluted.v
    return {
      market, ev,
      ebitda: ev !== null && ratios.ebitda && ratios.ebitda > 0 ? ev / ratios.ebitda : null,
      pe: eps && eps > 0 ? price / eps : null,
      yield: market && ratios.fcf !== null ? ratios.fcf / market : null,
    } as Record<string, number | null>
  }
  const VALUATION: [string, string, Kind][] = [
    ['market', 'Market value', 'money'], ['ev', 'Enterprise value', 'money'], ['ebitda', 'EV / EBITDA', 'times'],
    ['pe', 'Price / earnings', 'times'], ['yield', 'Free cash flow yield', 'percent'],
  ]
  const section = (title: string) => (
    <tr className="section"><th colSpan={companies.length + 1} scope="colgroup">{title}</th></tr>
  )

  return (
    <>
      <div className="intro">
        <h1>Click any number to see where it came from</h1>
        <p>
          An AI model on a laptop read {site.companies.length} annual reports and copied these figures. Checked against the
          companies' own data, it got <a href="#/accuracy">{percent(best.accuracy)} right</a>. Its mistakes are shown in red.
        </p>
      </div>
      <div className="controls">
        <div className="segments" role="group" aria-label="Industry">
          {groups.map((g) => <button key={g} aria-pressed={g === group} onClick={() => { open({ ticker: site.companies.find((c) => c.group === g)!.ticker, key: active.key, year }) }}>{g}</button>)}
        </div>
        <div className="segments" role="group" aria-label="Fiscal year">
          <button aria-pressed={year === 'current'} onClick={() => changeYear('current')}>Latest year</button>
          <button aria-pressed={year === 'prior'} onClick={() => changeYear('prior')}>Year before</button>
        </div>
        <label className="field">Read by{' '}
          <select id="reader" value={reader} onChange={(e) => setReader(e.target.value)}>
            {site.models.map((m) => <option key={m.id} value={m.id}>{m.id === site.baseline ? 'Keyword rules, no AI' : m.id}</option>)}
          </select>
        </label>
        <a className="download" href="./filing-comps.xlsx" download>Download Excel</a>
      </div>
      <div className="workspace">
        <div className="sheet" id="table" tabIndex={0} role="region" aria-label="Comparison table">
          <table className="comps">
            <thead>
              <tr>
                <th scope="col">USD millions</th>
                {companies.map((c) => (
                  <th key={c.ticker} scope="col">{c.name}<small>{date(c.period_end)}</small></th>
                ))}
              </tr>
            </thead>
            <tbody>
              {section('Ratios')}
              {site.ratios.map((r) => (
                <tr key={r.key}><th scope="row">{r.label}</th>{companies.map((c) => cell(c.ticker, r.key, r.kind))}</tr>
              ))}
              {(Object.keys(STATEMENTS) as (keyof typeof STATEMENTS)[]).map((s) => [
                <tr className="section" key={s}><th colSpan={companies.length + 1} scope="colgroup">{STATEMENTS[s]}</th></tr>,
                ...site.metrics.filter((m) => m.statement === s).map((m) => (
                  <tr key={m.key}><th scope="row">{m.label}</th>{companies.map((c) => cell(c.ticker, m.key, m.kind))}</tr>
                )),
              ])}
              {section('Valuation, latest year')}
              <tr>
                <th scope="row">Share price you enter, USD</th>
                {companies.map((c) => (
                  <td key={c.ticker} className="price">
                    <input id={`price-${c.ticker}`} inputMode="decimal" placeholder="Price" aria-label={`${c.name} share price in dollars`}
                      value={prices[c.ticker] ?? ''} onChange={(e) => setPrice(c.ticker, e.target.value)} />
                  </td>
                ))}
              </tr>
              {VALUATION.map(([key, label, kind]) => (
                <tr key={key}><th scope="row">{label}</th>
                  {companies.map((c) => <td key={c.ticker} className="plain">{show(valuation(c.ticker)[key], kind)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Source site={site} pick={active} reader={reader} open={open} />
      </div>
      <ul className="legend">
        <li><span className="key wrong">123</span> The AI got this wrong, or a ratio uses a wrong figure</li>
        <li><span className="key flagged">123</span> Right, but the automatic checks ask for a look</li>
        <li><span className="key">–</span> The company does not print this line, or the ratio would mislead</li>
      </ul>
    </>
  )
}
