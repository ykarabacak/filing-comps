import { useState } from 'react'
import { api, type Hit, Problem } from './data'
import { post } from './Protect'
import { SearchBox } from './SearchBox'

type Match = { status: 'one' | 'ask' | 'none'; options: Hit[] }
type Read = { row: number; ticker: string; name: string; text: string; shares: number | null; cost: number | null; currency: string; doubts: string[]; match: Match }
type File1 = { sheet: string; columns: Record<string, string>; rows: Read[]; ignored: { row: number; text: string; why: string }[] }
type Row = { read: Read; company: Hit | null; shares: string; cost: string; currency: string; skip: boolean; sure: boolean }
type Short = { shares: number; cost: number; cost_currency: string }
type Change = { what: 'new' | 'changed' | 'same' | 'kept' | 'removed'; cik: number; ticker: string; name: string; after: Short | null; before: Short | null; rows: number; lost_cost: boolean }

const CURRENCIES = ['USD', 'EUR', 'GBP', 'TRY', 'CHF', 'JPY', 'CAD', 'AUD', 'SEK', 'NOK', 'DKK', 'TWD', 'HKD', 'INR', 'CNY', 'PLN']
const LABELS: Record<string, string> = { ticker: 'ticker', name: 'company', shares: 'number of shares', cost: 'average cost', total: 'total cost', currency: 'currency' }
/** The fields show plain numbers with a decimal point, so there is one way to read them. */
const value = (text: string) => (/^\d*\.?\d+$|^\d+\.$/.test(text.trim()) ? Number(text) : null)
const show = (n: number) => n.toLocaleString('en-US', { maximumFractionDigits: 4 })
const cost = (s: Short) => (s.cost ? `${s.cost_currency} ${s.cost.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 4 })}` : 'no cost')

/** What is still open on a row. Empty means that it is ready. */
function asks(r: Row): string[] {
  if (r.skip) return []
  const out: string[] = []
  if (!r.company) out.push(r.read.match.options.length ? 'Which company is this?' : 'No company found with this name. Search for it, or leave the row out.')
  const shares = value(r.shares)
  if (!shares) out.push('Enter the number of shares.')
  if (r.cost.trim() && value(r.cost) === null) out.push('The average cost is not a number. Use a point for decimals.')
  return out
}

export function Import({ has, done, cancel }: { has: number; done: (message: string) => void; cancel: () => void }) {
  const [file, setFile] = useState<File1 | null>(null)
  const [name, setName] = useState('')
  const [rows, setRows] = useState<Row[]>([])
  const [replace, setReplace] = useState(false)
  const [changes, setChanges] = useState<Change[] | null>(null)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')

  const read = async (f: File) => {
    setBusy('Reading the file…'); setError('')
    try {
      const got = await api<File1>('portfolio/read', { method: 'POST', body: f, headers: { 'x-name': encodeURIComponent(f.name), 'content-type': 'application/octet-stream' } })
      setName(f.name); setFile(got); setChanges(null)
      setRows(got.rows.map((r) => ({
        read: r, company: r.match.status === 'one' ? r.match.options[0] : null, shares: r.shares === null ? '' : String(r.shares),
        cost: r.cost === null ? '' : String(Math.round(r.cost * 1e4) / 1e4), currency: r.currency || 'USD', skip: false, sure: r.doubts.length === 0,
      })))
    } catch (e) { setError((e as Problem).message) }
    setBusy('')
  }
  const edit = (i: number, part: Partial<Row>) => setRows(rows.map((r, n) => (n === i ? { ...r, ...part } : r)))
  const body = () => ({ replace, rows: rows.filter((r) => !r.skip).map((r) => ({ cik: r.company!.cik, ticker: r.company!.ticker, shares: value(r.shares), cost: value(r.cost) ?? 0, cost_currency: r.currency })) })
  const send = async (path: 'plan' | 'import') => {
    setBusy(path === 'plan' ? 'Comparing with your portfolio…' : 'Saving…'); setError('')
    try {
      if (path === 'plan') { setChanges((await post<{ changes: Change[] }>('portfolio/plan', body())).changes); scrollTo(0, 0) }
      else done(`Saved. Your portfolio now has ${(await post<{ saved: number }>('portfolio/import', body())).saved} holdings.`)
    } catch (e) { setError((e as Problem).message) }
    setBusy('')
  }

  const open = rows.filter((r) => asks(r).length > 0 || (!r.sure && !r.skip)).length
  const used = rows.filter((r) => !r.skip).length
  const status = <>{error && <p className="problem" role="alert">{error}</p>}{busy && <p className="working" role="status">{busy}</p>}</>

  if (!file) return (
    <div className="import">
      <h1>Portfolio from Excel</h1>
      <p>The file needs one row of column names, with a ticker or company, and a number of shares. Average cost is optional. You check everything before it is saved.</p>
      <label className="drop-file" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) read(f) }}>
        <b>Choose your file, or drop it here</b><span>.xlsx or .csv. It is read on this Mac and sent nowhere.</span>
        <input type="file" accept=".xlsx,.csv,.txt" onChange={(e) => { const f = e.target.files?.[0]; if (f) read(f); e.target.value = '' }} />
      </label>
      {status}
      <p className="buttons"><a className="button" href="/api/sample/sample">Get the sample file</a><a className="button" href="/api/sample/messy">Get a messy file</a><button className="button" onClick={cancel}>Cancel</button></p>
    </div>
  )

  if (changes) {
    const count = (what: Change['what']) => changes.filter((c) => c.what === what).length
    return (
      <div className="import">
        <h1>Check what will change</h1>
        <p>{[`${count('new')} new`, `${count('changed')} changed`, `${count('same') + count('kept')} unchanged`, `${count('removed')} removed`].join(', ')}. Nothing is saved yet.</p>
        <table className="review">
          <thead><tr><th scope="col">What happens</th><th scope="col">Company</th><th scope="col">Now</th><th scope="col">After</th></tr></thead>
          <tbody>{changes.map((c) => (
            <tr key={`${c.cik} ${c.ticker}`}>
              <td><b className={`badge ${c.what}`}>{{ new: 'New', changed: 'Changed', same: 'Same', kept: 'Not in the file, stays', removed: 'Removed' }[c.what]}</b></td>
              <th scope="row">{c.name} {c.ticker && <small>{c.ticker}</small>}{c.rows > 1 && <small className="why">{c.rows} rows of the file added together{c.lost_cost ? '. Average cost left empty, because a row has none or another currency' : ', average cost weighted by shares'}</small>}</th>
              <td>{c.before ? <>{show(c.before.shares)} shares<small className="why">{cost(c.before)}</small></> : '–'}</td>
              <td>{c.after ? <>{show(c.after.shares)} shares<small className="why">{cost(c.after)}</small></> : '–'}</td>
            </tr>
          ))}</tbody>
        </table>
        {status}
        <p className="buttons"><button className="button strong" disabled={busy !== ''} onClick={() => send('import')}>Confirm and save</button>
          <button className="button" onClick={() => setChanges(null)}>Back to the rows</button><button className="button" onClick={cancel}>Cancel</button></p>
      </div>
    )
  }

  return (
    <div className="import">
      <h1>What we understood</h1>
      <p>From “{name}”, sheet “{file.sheet}”: {Object.entries(file.columns).map(([k, v]) => `“${v}” is the ${LABELS[k]}`).join(', ')}.</p>
      <p role="status" className={open ? 'warning' : 'success'}><b>{open ? `${open} ${open === 1 ? 'row needs' : 'rows need'} your answer.` : `All ${used} rows are ready.`}</b> Correct anything below. Nothing is saved yet.</p>
      <table className="review">
        <thead><tr><th scope="col">Row</th><th scope="col">In your file</th><th scope="col">Company</th><th scope="col">Shares</th><th scope="col">Average cost per share</th><th scope="col">Status</th></tr></thead>
        <tbody>{rows.map((r, i) => {
          const need = asks(r)
          const waits = need.length > 0 || (!r.sure && !r.skip)
          return (
            <tr key={r.read.row} className={r.skip ? 'skipped' : waits ? 'asks' : undefined}>
              <td>{r.read.row}</td>
              <td className="said">{r.read.text}</td>
              <td>{r.skip ? '–' : r.company ? <><b>{r.company.name}</b> {r.company.ticker && <small>{r.company.ticker}</small>} <button className="link" onClick={() => edit(i, { company: null })}>Change</button></> : (
                <div className="pick">
                  {r.read.match.options.slice(0, 4).map((c) => <button key={c.cik} className="option" onClick={() => edit(i, { company: c })}>{c.name}{c.ticker && ` (${c.ticker})`}</button>)}
                  <SearchBox label="Search for another" onPick={(c) => edit(i, { company: c })} />
                </div>
              )}</td>
              <td><input inputMode="decimal" aria-label={`Shares, row ${r.read.row}`} disabled={r.skip} value={r.shares} onChange={(e) => edit(i, { shares: e.target.value })} /></td>
              <td className="money"><select aria-label={`Currency of the cost, row ${r.read.row}`} disabled={r.skip} value={r.currency} onChange={(e) => edit(i, { currency: e.target.value })}>{CURRENCIES.map((c) => <option key={c}>{c}</option>)}</select>
                <input inputMode="decimal" aria-label={`Average cost, row ${r.read.row}`} placeholder="none" disabled={r.skip} value={r.cost} onChange={(e) => edit(i, { cost: e.target.value })} /></td>
              <td>
                {r.skip ? <b>Left out</b> : !waits ? <b className="ok">Ready</b> : <ul>{[...(r.sure ? [] : r.read.doubts), ...need].map((x) => <li key={x}>{/[.?]$/.test(x) ? x : `${x}.`}</li>)}</ul>}
                {!r.skip && !r.sure && need.length === 0 && <button className="button" onClick={() => edit(i, { sure: true })}>The numbers are right</button>}
                <button className="link" onClick={() => edit(i, { skip: !r.skip })}>{r.skip ? 'Use this row' : 'Leave out'}</button>
              </td>
            </tr>
          )
        })}</tbody>
      </table>
      {rows.some((r) => !r.skip && !r.read.currency && r.cost) && <p>Where the file names no currency for the cost, USD is filled in. Please check it.</p>}
      {file.ignored.length > 0 && <details><summary>{file.ignored.length} other {file.ignored.length === 1 ? 'row was' : 'rows were'} not used</summary><ul>{file.ignored.map((x) => <li key={x.row}>Row {x.row}, “{x.text}”: {x.why}.</li>)}</ul></details>}
      {has > 0 && <fieldset>
        <legend>You already have {has} {has === 1 ? 'holding' : 'holdings'}. What should happen to those that are not in the file?</legend>
        <label><input type="radio" name="mode" checked={!replace} onChange={() => setReplace(false)} /> Keep them, and add or update the ones in the file</label>
        <label><input type="radio" name="mode" checked={replace} onChange={() => setReplace(true)} /> Remove them, so that the portfolio is exactly the file</label>
      </fieldset>}
      {status}
      <p className="buttons"><button className="button strong" disabled={open > 0 || used === 0 || busy !== ''} onClick={() => send('plan')}>Next: see what will change</button>
        <button className="button" onClick={() => setFile(null)}>Use another file</button><button className="button" onClick={cancel}>Cancel</button></p>
    </div>
  )
}
