import { useCallback, useEffect, useRef, useState } from 'react'
import { type Day, Trend } from './Chart'
import { type About, api, type Basket, brief, day, type Filing, type Hit, Problem } from './data'
import { Import } from './Import'
import { post, Protection, SetUp, Unlock } from './Protect'
import { SearchBox } from './SearchBox'

type Sum = { value: number | null; formula?: string; why?: string }
type Row = {
  cik: number; ticker: string; shares: number; cost: number; cost_currency: string; price: number; priced: string
  name: string; problem: string; about: About | null; sums: Record<string, Sum> | null
}
type Quote = { price: number; previous: number | null; open: number | null; high: number | null; low: number | null; at: number; saved: boolean }
type Prices = { connected: boolean; message: string; record: string; quotes: Record<string, Quote> }
/** One holding with everything the screen shows. Null means there is no such number, and the screen shows a dash. */
type Line = {
  row: Row; key: string; quote?: Quote; price: number | null; value: number | null; move: number | null
  movePart: number | null; session: number | null; gain: number | null; gainPart: number | null; pe: number | null
}

const local = (d: Date) => d.toLocaleDateString('sv-SE') // gives 2026-12-28, in local time
const typed = (text: string) => { const n = Number(text.replace(',', '.')); return Number.isFinite(n) && n >= 0 ? n : 0 }
const keyOf = (r: { cik: number; ticker: string }) => `${r.cik} ${r.ticker}`
const amount = (n: number | null, places = 2) => (n === null ? '–' : Math.abs(n).toLocaleString('en-US', { minimumFractionDigits: places, maximumFractionDigits: places }))
/** Always with its sign, so that the colour is never the only signal. */
const signed = (n: number | null, end = '') => (n === null ? '–' : `${n > 0 ? '+' : n < 0 ? '−' : ''}${amount(n)}${end}`)
const tone = (n: number | null) => (n === null || Math.abs(n) < 0.005 ? '' : n > 0 ? 'up' : 'down')
const sum = (all: (number | null)[]) => all.reduce<number>((a, b) => a + (b ?? 0), 0)
const moment = (seconds: number) => new Date(seconds * 1000).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

function lineOf(row: Row, prices: Prices | null): Line {
  const quote = prices?.quotes[row.ticker]
  const price = quote?.price ?? (row.price || null)
  const move = quote?.previous ? quote.price - quote.previous : null
  const has = price !== null && row.shares > 0
  const eps = row.sums?.eps?.value
  // Prices are in US dollars. A cost in another currency is shown, but never set against them.
  const compared = has && row.cost > 0 && row.cost_currency === 'USD'
  return {
    row, key: keyOf(row), quote, price, move,
    value: has ? price * row.shares : null,
    movePart: move !== null ? (move / quote!.previous!) * 100 : null,
    session: has && move !== null ? move * row.shares : null,
    gain: compared ? (price - row.cost) * row.shares : null,
    gainPart: compared ? (price / row.cost - 1) * 100 : null,
    pe: price !== null && eps != null && eps > 0 ? price / eps : null,
  }
}

export function PortfolioPage({ basket }: { basket: Basket }) {
  const [safe, setSafe] = useState<{ state: 'none' | 'locked' | 'open'; old: boolean } | null>(null)
  const [error, setError] = useState('')
  const [turn, setTurn] = useState(0)
  useEffect(() => { api<{ state: 'none' | 'locked' | 'open'; old: boolean }>('protection').then(setSafe).catch((e: Problem) => setError(e.message)) }, [turn])
  const again = () => setTurn(turn + 1)
  if (!safe) return <p className="notice">{error || 'Opening your portfolio…'}</p>
  if (safe.state === 'none') return <SetUp old={safe.old} done={again} />
  if (safe.state === 'locked') return <Unlock done={again} />
  return <Portfolio key={turn} basket={basket} reopen={again} />
}

function Portfolio({ basket, reopen }: { basket: Basket; reopen: () => void }) {
  const [rows, setRows] = useState<Row[] | null>(null)
  const [undo, setUndo] = useState<string | null>(null)
  const [days, setDays] = useState<Day[]>([])
  const [prices, setPrices] = useState<Prices | null>(null)
  const [error, setError] = useState('')
  const [lost, setLost] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(true)
  const [importing, setImporting] = useState(false)
  const wait = useRef<ReturnType<typeof setTimeout>>(undefined)
  const edits = useRef(0)

  const load = useCallback(async () => {
    const before = edits.current
    try {
      const got = await api<{ holdings: Row[]; undo: string | null }>('portfolio')
      if (edits.current === before) setRows(got.holdings) // do not undo what was typed meanwhile
      setUndo(got.undo)
      setError('')
    } catch (e) { setError((e as Problem).message) }
    setBusy(false)
  }, [])

  const symbols = [...new Set((rows ?? []).map((r) => r.ticker).filter(Boolean))].join(',')
  /** New prices. With them the program also records the value of today. */
  const ask = useCallback(async () => {
    if (document.hidden) return
    try {
      if (symbols) { setPrices(await api<Prices>(`prices?tickers=${symbols}`)); setLost('') }
      setDays(await api<Day[]>('history'))
    } catch (e) { setLost((e as Problem).message) }
  }, [symbols])
  // eslint-disable-next-line react/set-state-in-effect
  useEffect(() => { load() }, [load])
  useEffect(() => {
    ask()
    const every = setInterval(ask, 60_000)
    document.addEventListener('visibilitychange', ask)
    return () => { clearInterval(every); document.removeEventListener('visibilitychange', ask) }
  }, [ask])

  const save = (next: Row[], soon = 0) => {
    edits.current += 1
    setRows(next)
    clearTimeout(wait.current)
    wait.current = setTimeout(async () => {
      setBusy(true)
      try {
        const body = JSON.stringify(next.map(({ cik, ticker, shares, cost, cost_currency, price, priced }) => ({ cik, ticker, shares, cost, cost_currency, price, priced })))
        await api('portfolio', { method: 'PUT', headers: { 'content-type': 'application/json' }, body })
        await load()
        await ask()
      } catch (e) { setError((e as Problem).message); setBusy(false) }
    }, soon)
  }
  const add = (c: Hit) => {
    if (!rows || rows.some((r) => r.cik === c.cik && r.ticker === c.ticker)) { setMessage(`${c.name} is already in your portfolio.`); return }
    setMessage(`${c.name} added. Enter the number of shares in the table.`)
    save([...rows, { cik: c.cik, ticker: c.ticker, shares: 0, cost: 0, cost_currency: 'USD', price: 0, priced: '', name: c.name, problem: '', about: null, sums: null }])
  }
  const change = (key: string, part: Partial<Row>) => save(rows!.map((r) => (keyOf(r) === key ? { ...r, ...part } : r)), 700)
  const back = async () => {
    if (!confirm('Go back to the portfolio as it was before the last import? Changes you made after the import are lost too.')) return
    try { await post('portfolio/undo', {}); setRows(null); setMessage('The import was undone.'); await load(); await ask() } catch (e) { setError((e as Problem).message) }
  }

  if (!rows) return error ? <p className="problem" role="alert">{error}</p> : <p className="notice"><span className="working">Loading your portfolio…</span></p>
  if (importing) return <Import has={rows.length} cancel={() => setImporting(false)} done={(text) => { setImporting(false); setMessage(text); setRows(null); load().then(ask); scrollTo(0, 0) }} />

  const notes = <>
    {message && <p className="success" role="status">{message}</p>}
    {error && <p className="problem" role="alert">{error}</p>}
  </>
  if (rows.length === 0) return (
    <>
      <div className="home">
        <h1>Start your portfolio</h1>
        <p>Upload an Excel file with your holdings, or add them one by one. They are stored encrypted, only on this Mac.</p>
        {notes}
        <p className="buttons"><button className="button strong" onClick={() => setImporting(true)}>Upload Excel file</button><a className="button" href="/api/sample/sample">Get the sample file</a>{undo && <button className="button" onClick={back}>Undo the last import</button>}</p>
        <SearchBox label="Or add one company" onPick={add} />
      </div>
      <Protection done={reopen} />
    </>
  )

  const lines = rows.map((r) => lineOf(r, prices))
  const total = sum(lines.map((l) => l.value))
  const live = lines.filter((l) => l.session !== null)
  const session = live.length ? sum(live.map((l) => l.session)) : null
  const before = sum(live.map((l) => l.value)) - (session ?? 0)
  const bought = lines.filter((l) => l.gain !== null)
  const gain = bought.length ? sum(bought.map((l) => l.gain)) : null
  const paid = sum(bought.map((l) => l.row.cost * l.row.shares))
  const missing = lines.filter((l) => l.value === null).length
  const foreign = lines.filter((l) => l.row.cost > 0 && l.row.cost_currency !== 'USD').length
  const newest = Math.max(0, ...lines.map((l) => l.quote?.at ?? 0))
  const stale = lines.some((l) => l.quote?.saved)
  const some = (n: number) => (n < lines.length ? `, ${n} of ${lines.length} holdings` : '')

  return (
    <>
      <div className="title">
        <div><h1>Portfolio</h1><p role="status">{lost || prices?.message || (stale ? 'Some prices could not be refreshed and are saved ones.' : prices?.connected ? `Share prices from Finnhub, refreshed every minute. Last trade ${newest ? moment(newest) : 'not known'}.` : 'Share prices are typed by you.')}</p></div>
        <SearchBox label="Add one holding" onPick={add} />
      </div>
      <div className="controls">
        <button className="button strong" onClick={() => { setMessage(''); setImporting(true) }}>Upload Excel file</button>
        <button className="button" onClick={() => { basket.addAll(rows.filter((r) => r.about).map((r) => ({ cik: r.cik, name: r.about!.name, ticker: r.about!.ticker, exchange: r.about!.exchange }))); location.hash = '#/compare' }}>Compare the companies</button>
        {undo && <button className="button" onClick={back}>Undo the import of {day(undo.slice(0, 10))}, {undo.slice(11)}</button>}
        {busy && <span className="working" role="status">Updating…</span>}
      </div>
      {notes}
      <dl className="stats">
        <div><dt>Market value</dt><dd><small>USD</small> {amount(total)}</dd><dd className="sub">{missing ? `Without ${missing} ${missing === 1 ? 'holding' : 'holdings'} that ${missing === 1 ? 'has' : 'have'} no price or no shares` : `${lines.length} ${lines.length === 1 ? 'holding' : 'holdings'}`}</dd></div>
        <div><dt>Change since the previous close</dt><dd className={tone(session)}><small>USD</small> {signed(session)}</dd><dd className="sub">{session !== null && before ? `${signed((session / before) * 100, '%')}${some(live.length)}` : 'Needs share prices from Finnhub'}</dd></div>
        <div><dt>Gain since purchase</dt><dd className={tone(gain)}><small>USD</small> {signed(gain)}</dd><dd className="sub">{gain !== null && paid ? `${signed((gain / paid) * 100, '%')}${some(bought.length)}` : 'Enter your average cost'}{foreign > 0 && `. ${foreign} paid in another currency, not converted`}</dd></div>
      </dl>
      {prices && !prices.connected && <Connect done={ask} />}

      <section className="block">
        {days.length > 0 ? <Trend days={days} /> : <><h2>Portfolio value over time</h2><p>There is no record yet. It starts on the first day that all holdings have a price and a number of shares.</p></>}
        {prices?.record && <p className="notice-line" role="status">{prices.record}</p>}
      </section>

      <section className="block">
        <h2>Holdings</h2>
        <table className="book">
          <thead><tr>
            <th scope="col">Company</th><th scope="col">Price<small>USD per share</small></th><th scope="col">Today’s range<small>USD, low and high</small></th>
            <th scope="col">Shares<small>number</small></th><th scope="col">Average cost<small>per share</small></th><th scope="col">Market value<small>USD, share of total</small></th>
            <th scope="col">Change today<small>USD</small></th><th scope="col">Gain<small>USD</small></th><th scope="col">P/E<small>times</small></th><td />
          </tr></thead>
          <tbody>
            {lines.map((l) => <Holding key={l.key} line={l} total={total} waiting={!prices && !lost && l.row.ticker !== ''} change={(p) => change(l.key, p)} remove={() => save(rows.filter((r) => keyOf(r) !== l.key))} />)}
          </tbody>
        </table>
      </section>

      <div className="two block">
        <Filings lines={lines} />
        <Industries lines={lines} total={total} />
      </div>
      <Protection done={reopen} />
    </>
  )
}

function Holding({ line: l, total, waiting, change, remove }: { line: Line; total: number; waiting: boolean; change: (p: Partial<Row>) => void; remove: () => void }) {
  const { row, quote: q } = l
  const box = (key: 'shares' | 'cost' | 'price', label: string) => (
    <Field label={`${label}, ${row.name}`} value={row[key]} onChange={(n) => change(key === 'price' ? { price: n, priced: local(new Date()) } : { [key]: n })} />
  )
  const spread = q?.high && q.low && q.high > q.low ? Math.min(100, Math.max(0, ((q.price - q.low) / (q.high - q.low)) * 100)) : null
  const old = q && local(new Date(q.at * 1000)) !== local(new Date()) // before the market opens, this is still the last session
  const classes = row.about?.tickers ?? []
  return (
    <tr>
      <th scope="row">{row.about ? <a href={`#/c/${row.cik}`}>{row.name}</a> : row.name || 'Loading…'}
        <small>{classes.length > 1 ? <select aria-label={`Share class, ${row.name}`} value={row.ticker} onChange={(e) => change({ ticker: e.target.value })}>{[...new Set([row.ticker, ...classes])].map((t) => <option key={t}>{t}</option>)}</select> : row.ticker || 'no ticker'}{row.problem && `. ${row.problem}`}</small></th>
      <td>{q ? <>{amount(q.price)}<small className={tone(l.movePart)}>{signed(l.movePart, '%')}{q.saved && ', saved'}</small></> : waiting ? 'loading…' : <>{box('price', 'Share price')}{row.priced && row.price > 0 && <small>typed {day(row.priced)}</small>}</>}</td>
      <td className="range">{spread !== null ? <><span>{amount(q!.low)} – {amount(q!.high)}</span><i className="track" aria-hidden="true"><i style={{ left: `${spread}%` }} /></i>{old && <small>session of {moment(q!.at).split(',')[0]}</small>}</> : '–'}</td>
      <td>{box('shares', 'Shares')}</td>
      <td className="cost"><span>{row.cost_currency}</span>{box('cost', 'Average cost')}</td>
      <td>{amount(l.value)}<small>{l.value !== null && total ? brief(l.value / total, 'percent') : ''}</small></td>
      <td className={tone(l.session)}>{signed(l.session)}</td>
      <td className={tone(l.gain)}>{l.gain === null && row.cost > 0 && row.cost_currency !== 'USD' ? <small className="plain">cost in {row.cost_currency}, not converted</small> : <>{signed(l.gain)}<small>{l.gainPart !== null && signed(l.gainPart, '%')}</small></>}</td>
      <td title={l.pe === null ? row.sums?.price_earnings?.why : 'Share price / diluted earnings per share, latest fiscal year'}>{l.pe === null ? '–' : brief(l.pe, 'times')}</td>
      <td><button className="link" aria-label={`Remove ${row.name}`} onClick={() => { if (confirm(`Remove ${row.name} from the portfolio?`)) remove() }}>Remove</button></td>
    </tr>
  )
}

function Field({ label, value, onChange }: { label: string; value: number; onChange: (n: number) => void }) {
  const [text, setText] = useState(value ? String(value) : '')
  // After an import or an undo the saved number differs from the text in the box. Then the saved number wins.
  const shown = typed(text) === value ? text : value ? String(value) : ''
  return <input inputMode="decimal" aria-label={label} placeholder="–" value={shown} onChange={(e) => { setText(e.target.value); onChange(typed(e.target.value)) }} />
}

function Filings({ lines }: { lines: Line[] }) {
  const all: (Filing & { symbol: string })[] = lines.flatMap((l) => (l.row.about?.filings ?? []).map((f) => ({ ...f, symbol: l.row.ticker })))
  all.sort((a, b) => b.filed.localeCompare(a.filed))
  // Two for each company, because a bank can file ten documents a day.
  const seen = all.filter((f, i) => all.findIndex((x) => x.url === f.url) === i).filter((f, i, list) => list.slice(0, i).filter((x) => x.symbol === f.symbol).length < 2)
  return (
    <section>
      <h2>Latest filings with the SEC</h2>
      <table className="small-table"><tbody>{seen.slice(0, 8).map((f) => (
        <tr key={f.url}><td className="date">{day(f.filed)}</td><th scope="row"><b>{f.symbol}</b> <a href={f.url} target="_blank" rel="noreferrer">{f.form}{f.name && `, ${f.name}`}</a></th></tr>
      ))}</tbody></table>
    </section>
  )
}

function Industries({ lines, total }: { lines: Line[]; total: number }) {
  const parts = new Map<string, number>()
  for (const l of lines) if (l.value !== null) parts.set(l.row.about?.industry || 'Not stated', (parts.get(l.row.about?.industry || 'Not stated') ?? 0) + l.value)
  const list = [...parts].sort((a, b) => b[1] - a[1])
  return (
    <section>
      <h2>Weight by industry</h2>
      {list.length === 0 ? <p>Enter the number of shares to see the weights.</p> : <table className="small-table weights"><tbody>{list.map(([name, value]) => (
        <tr key={name}><th scope="row">{name}<i style={{ width: `${(value / total) * 100}%` }} /></th><td>{brief(value / total, 'percent')}</td></tr>
      ))}</tbody></table>}
      <p className="sub">Share of the market value. Industries as classified by the SEC.</p>
    </section>
  )
}

function Connect({ done }: { done: () => void }) {
  const [key, setKey] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const send = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true); setError('')
    try {
      await api('prices/key', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ key: key.trim() }) })
      done()
    } catch (x) { setError((x as Problem).message) }
    setBusy(false)
  }
  return (
    <form className="block connect" onSubmit={send}>
      <div>
        <h2>Connect share prices</h2>
        <p>Get a free personal key at <a href="https://finnhub.io/register" target="_blank" rel="noreferrer">finnhub.io</a> and paste it here. The key is stored encrypted on this Mac. Only ticker symbols are sent to Finnhub, not your number of shares. Until then, type prices in the Price column.</p>
        {error && <p className="problem" role="alert">{error}</p>}
      </div>
      <label htmlFor="key">Finnhub API key</label>
      <input id="key" type="password" autoComplete="off" required minLength={8} value={key} onChange={(e) => setKey(e.target.value)} />
      <button className="button strong" disabled={busy}>{busy ? 'Checking…' : 'Connect'}</button>
    </form>
  )
}
