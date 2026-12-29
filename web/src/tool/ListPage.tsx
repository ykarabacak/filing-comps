import { useState } from 'react'
import { api, type Hit, Problem } from './data'
import { SearchBox } from './SearchBox'

type Row = { row: number; text: string; status: 'one' | 'ask' | 'none'; how?: string; options: Hit[] }
type Got = { id: number; rows: Row[] }

const label = (c: Hit) => `${c.name}${c.ticker ? ` (${c.ticker})` : ''}`

export function ListPage() {
  const [got, setGot] = useState<Got | null>(null)
  const [chosen, setChosen] = useState<Record<number, Hit | null>>({})
  const [file, setFile] = useState<Blob | null>(null)
  const [name, setName] = useState('')
  const [pasted, setPasted] = useState('')
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [done, setDone] = useState(false)

  const send = async (content: Blob, title: string) => {
    setBusy('Reading the list…'); setError(''); setDone(false)
    try {
      const next = await api<Got>('list', { method: 'POST', body: content, headers: { 'x-name': encodeURIComponent(title), 'content-type': 'application/octet-stream' } })
      setFile(content); setName(title); setGot(next)
      setChosen(Object.fromEntries(next.rows.filter((r) => r.status === 'one').map((r) => [r.row, r.options[0]])))
    } catch (e) { setError((e as Problem).message) }
    setBusy('')
  }

  const make = async () => {
    setBusy('Loading filings and preparing the file. A long list can take a few minutes…'); setError('')
    try {
      const rows = Object.fromEntries(got!.rows.map((r) => [r.row, chosen[r.row]?.cik ?? null]))
      const answer = await fetch('/api/list/excel', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ id: got!.id, rows }) })
      if (!answer.ok) throw new Problem((await answer.json().catch(() => ({}))).detail ?? 'The file could not be made.')
      const link = document.createElement('a')
      link.href = URL.createObjectURL(await answer.blob())
      link.download = `${name.replace(/\.\w+$/, '')} filled in.xlsx`
      link.click()
      setTimeout(() => URL.revokeObjectURL(link.href), 10_000)
      setDone(true)
      // The program forgets a list once it is used. Send it again, so another choice can make another file.
      const again = await api<Got>('list', { method: 'POST', body: file!, headers: { 'x-name': encodeURIComponent(name), 'content-type': 'application/octet-stream' } })
      setGot(again)
    } catch (e) { setError((e as Problem).message) }
    setBusy('')
  }

  const open = got?.rows.filter((r) => !(r.row in chosen)).length ?? 0
  return (
    <div className="list-page">
      <h1>Complete an Excel list</h1>
      <p>Upload a file with company names or tickers. The same file is returned with the latest fiscal year added: figures linked to their filings and ratios as live formulas.</p>
      {!got && (
        <div className="choices">
          <label className="drop-file" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) send(f, f.name) }}>
            <b>Choose a file, or drop it here</b><span>.xlsx or .csv, up to 300 companies</span>
            <input type="file" accept=".xlsx,.csv,.txt" onChange={(e) => { const f = e.target.files?.[0]; if (f) send(f, f.name); e.target.value = '' }} />
          </label>
          <form onSubmit={(e) => { e.preventDefault(); send(new Blob([`Company\n${pasted.split('\n').map((x) => `"${x.replaceAll('"', '""')}"`).join('\n')}`]), 'companies.csv') }}>
            <label htmlFor="paste">Or enter one company per line</label>
            <textarea id="paste" rows={5} value={pasted} onChange={(e) => setPasted(e.target.value)} />
            <button className="button strong" disabled={!pasted.trim()}>Find companies</button>
          </form>
        </div>
      )}
      {error && <p className="problem" role="alert">{error}</p>}
      {got && (
        <>
          <p role="status">{open ? `${open} ${open === 1 ? 'entry needs' : 'entries need'} a selection.` : 'All entries are matched.'} Please review the matches before creating the file.</p>
          <ul className="matches">
            {[...got.rows].sort((a, b) => Number(a.status === 'one') - Number(b.status === 'one') || a.row - b.row).map((r) => (
              <li key={r.row} className={r.row in chosen ? undefined : 'asks'}>
                <b>{r.text}</b>
                {r.row in chosen ? (
                  <span>{chosen[r.row] ? label(chosen[r.row]!) : 'Left empty'} <button className="button" onClick={() => setChosen(({ [r.row]: _, ...rest }) => rest)}>Change</button></span>
                ) : (
                  <div>
                    <p>{r.options.length ? 'Select the matching company.' : 'No company found with this name.'}</p>
                    {r.options.map((c) => <button key={c.cik} className="option" onClick={() => setChosen({ ...chosen, [r.row]: c })}>{label(c)}</button>)}
                    <button className="option" onClick={() => setChosen({ ...chosen, [r.row]: null })}>None, leave it empty</button>
                    <SearchBox label="Search for another" onPick={(c) => setChosen((now) => ({ ...now, [r.row]: c }))} />
                  </div>
                )}
              </li>
            ))}
          </ul>
          <div className="controls">
            <button className="button strong" disabled={open > 0 || busy !== ''} onClick={make}>Create Excel file</button>
            <button className="button" onClick={() => { setGot(null); setDone(false) }}>Use another list</button>
          </div>
          {done && !busy && <p className="success" role="status">The file has been downloaded.</p>}
        </>
      )}
      {busy && <p className="working" role="status">{busy}</p>}
    </div>
  )
}
