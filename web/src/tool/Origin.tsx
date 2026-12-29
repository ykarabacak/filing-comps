import { Fragment, useState } from 'react'
import { Columns } from './Chart'
import { type About, type Column, day, EMPTY, type Figure, full, type Item, known, type Kind, type Place, short, type Source, type Start, type Term, type Trace } from './data'

type Props = {
  start: Start; about: About; column: Column; item: string; history?: Column[]
  trace: Trace | null; busy: boolean; error: string; onKey: (key: string) => void
}

const stop = (text: string) => text.replace(/\.$/, '')
/** "Revenue, 2026, $7.55 bn". For a part of a sum or a longer total, its own period and amount. */
const labelOf = (t: Term, currency: string, place: Place) => `${t.label}, ${place.note || t.when}, ${short(place.value, t.kind, currency)}`

/** Everything about one number: its amount, its formula, and its place in the company's own statement. */
export function Origin({ start, about, column, item: key, history, trace, busy, error, onKey }: Props) {
  const item = [...start.lines, ...start.ratios].find((x) => x.key === key)!
  const f = column.figures[key]
  const missing = trace?.terms.flatMap((t) => t.missing.map((m) => ({ ...m, term: t }))) ?? []
  return (
    <div className="origin">
      <header>
        {!history && <p className="whose">{about.name}</p>}
        <h2>{item.label}, {column.name}</h2>
        <p className="amount">{f.value === null ? sentence(EMPTY[f.state]) : full(f.value, item.kind, about.currency)}</p>
        <State f={f} column={column} />
      </header>
      {trace && trace.terms.length > 0 && (trace.pattern || f.state === 'calculated') && <Formula trace={trace} item={item} f={f} currency={about.currency} start={start} onKey={onKey} />}
      {f.closest && <Seen f={f} item={item} currency={about.currency} />}
      {missing.map((m, i) => <p className="notice-line" key={i}><b>{m.term.label}, {m.term.when}: the exact line cannot be shown.</b> {m.why}</p>)}
      {error && <p className="problem" role="alert">{error}</p>}
      {busy && !trace && <p className="working" role="status">Opening the company’s statement…</p>}
      {trace?.sources.map((s) => <Statement key={s.url} source={s} trace={trace} currency={about.currency} alone={trace.sources.length === 1} />)}
      {trace && !trace.sources.length && f.url && <p><a className="button" href={f.url} target="_blank" rel="noreferrer">Open the filing on sec.gov</a></p>}
      {f.changes && f.changes.length > 1 && <Versions f={f} item={item} currency={about.currency} />}
      {history && history.length > 1 && <Columns columns={history} item={item} chosen={column.id} currency={about.currency} />}
      <Definition f={f} item={item} />
    </div>
  )
}

const sentence = (text: string) => text[0].toUpperCase() + text.slice(1)

function State({ f, column }: { f: Figure; column: Column }) {
  const why = f.why ? `${stop(f.why)}.` : ''
  const span = `${column.kind === 'year' ? 'Year' : 'Quarter'} ended ${day(column.end)}.`
  if (f.state === 'reported') return <p>{span} Filed by the company in its {f.form}{f.filed && ` of ${day(f.filed)}`}. {why}</p>
  if (f.state === 'calculated') return <p>{span} Calculated from filed figures. {why}</p>
  return <p>{span} {why}</p>
}

const SIGN: Record<string, string> = { '/': '÷', '-': '−', '+': '+', '*': '×', ',': 'and' }

/** The formula with its numbers. Each number has the colour that marks it in the table and in the statement. */
function Formula({ trace, item, f, currency, start, onKey }: { trace: Trace; item: Item; f: Figure; currency: string; start: Start; onKey: (key: string) => void }) {
  const parts = trace.pattern.replace('AVERAGE(', 'average of (').split(/(\{\w+\}|[/+*,()-])/).filter((x) => x.trim())
  return (
    <section className="formula" aria-label="Formula">
      <p>{item.label} = {item.formula ? (item.formula[0].toLowerCase() + item.formula.slice(1)).replace(' / ', ' ÷ ').replace(' - ', ' − ') : f.formula}</p>
      <p className="sum">
        {parts.map((x, i) => {
          const t = x.startsWith('{') && trace.terms.find((y) => y.id === x.slice(1, -1))
          if (!t) return <span key={i}>{SIGN[x] ?? x}</span>
          const amount = t.state === 'zero' ? '0, no such line' : t.value === null ? EMPTY[t.state] ?? 'no figure' : short(t.value, t.kind, currency)
          const line = item.formula && t.period === trace.period && start.lines.some((l) => l.key === t.line)
          const inner = <><small>{t.label}, {t.when}</small><b>{amount}</b></>
          const look = t.state === 'zero' || t.value === null ? 'chip' : `chip mark-${t.colour}`
          return line ? <button key={i} className={look} title={`Show only ${t.label.toLowerCase()}`} onClick={() => onKey(t.line)}>{inner}</button> : <span key={i} className={look}>{inner}</span>
        })}
        {f.value !== null && <><span>=</span><strong>{item.formula && item.kind !== 'money' ? full(f.value, item.kind, currency) : short(f.value, item.kind, currency)}</strong></>}
      </p>
      {trace.terms.filter((t) => t.parts.length > 0 && t.value !== null).map((t) => (
        <p key={t.id} className="work"><i className={`dot mark-${t.colour}`} /> {t.label}, {t.when} = {t.parts.map((p) => short(p.value, t.kind, currency)).join(t.minus ? ' − ' : ' + ')}</p>
      ))}
    </section>
  )
}

const SIZES: Record<number, string> = { 1e9: 'billions', 1e6: 'millions', 1e3: 'thousands', 1e2: 'hundreds', 1: 'full amounts' }
const LONG = 12 // a marked line further down than this would not be on the screen, so the statement starts folded

/** The company's own statement: its words, its order, its digits. */
function Statement({ source: s, trace, currency, alone }: { source: Source; trace: Trace; currency: string; alone: boolean }) {
  const last = Math.max(-1, ...s.hits.map((h) => h.row))
  const long = s.hits.length > 0 ? last > LONG || !alone : s.rows.length > 30
  const [open, setOpen] = useState(false)
  const folded = long && !open
  // At most four columns fit. Those with a marked number always stay.
  const need = new Set(s.hits.map((h) => h.column))
  const spare = s.columns.map((_, i) => i).filter((i) => !need.has(i)).slice(0, Math.max(0, 4 - need.size))
  const columns = s.columns.map((_, i) => i).filter((i) => need.has(i) || spare.includes(i))
  const around = alone ? 3 : 1 // lines shown beside a marked one while the statement is folded
  const near = (i: number) => (s.hits.length ? s.hits.some((h) => Math.abs(h.row - i) <= around) : i < 14)
  const months = s.columns.some((c) => c.months)
  const byId = (id: string) => trace.terms.find((t) => t.id === id)!
  let skipped = 0
  const gap = (n: number, k: string) => n > 0 && <tr key={k} className="fold"><td colSpan={columns.length + 1}><button onClick={() => setOpen(true)}>{n} more {n === 1 ? 'line' : 'lines'}</button></td></tr>

  return (
    <section className="statement">
      <div className="statement-head">
        <div>
          <h3>{s.title}</h3>
          <p>As filed in the {s.form}{s.filed && ` of ${day(s.filed)}`}</p>
        </div>
        <a className="button" href={s.filing} target="_blank" rel="noreferrer">Original filing on sec.gov</a>
      </div>
      <table>
        <thead>
          <tr>
            <th scope="col"><b>{s.currency}, {SIZES[s.money] ?? s.money}</b>{months && <small>{s.shares !== s.money ? `Shares in ${SIZES[s.shares]}. ` : ''}Per-share amounts in {s.currency}</small>}</th>
            {columns.map((i) => { const c = s.columns[i]; return <th key={i} scope="col" className={need.has(i) ? 'here' : undefined}>{(c.months || c.currency && c.currency !== s.currency) && <small>{c.currency && c.currency !== s.currency && `${c.currency}, `}{c.months && `${c.months} months to`}</small>}{c.end ? day(c.end) : c.text}</th> })}
          </tr>
        </thead>
        <tbody>
          {s.rows.map((r, i) => {
            if (folded && !near(i)) { skipped += 1; return i === s.rows.length - 1 ? gap(skipped, 'end') : null }
            const before = skipped
            skipped = 0
            const hits = s.hits.filter((h) => h.row === i)
            const title = r.cells.every((c) => !c)
            return (
              <Fragment key={i}>
                {gap(before, `gap${i}`)}
                {r.head && <tr className="heading part"><th scope="row" colSpan={columns.length + 1}>{r.head}</th></tr>}
                <tr className={hits.length ? 'hit' : title ? 'heading' : /^total\b/i.test(r.label) ? 'total' : undefined}>
                  <th scope="row">{r.label}{hits.map((h, n) => <span key={n} className={`tag mark-${byId(h.term).colour}`}>{labelOf(byId(h.term), currency, h)}</span>)}</th>
                  {columns.map((c) => { const h = hits.find((x) => x.column === c); return <td key={c} className={h ? `mark-${byId(h.term).colour}` : undefined}>{r.cells[c]}</td> })}
                </tr>
              </Fragment>
            )
          })}
        </tbody>
      </table>
      <p className="after">
        {long && <button className="button" onClick={() => setOpen(!open)}>{open ? 'Show less of this statement' : `Show the whole statement, ${s.rows.length} lines`}</button>}
        {columns.length < s.columns.length && <span>{s.columns.length - columns.length} more columns are in the filing.</span>}
        <a href={s.url} target="_blank" rel="noreferrer">This statement on sec.gov</a>
      </p>
    </section>
  )
}

function Seen({ f, item, currency }: { f: Figure; item: Item; currency: string }) {
  const kind: Kind = item.formula ? 'money' : item.kind
  return (
    <table className="small-table"><caption>What we saw in the filing, not confirmed</caption><tbody>
      {f.closest!.map((c, i) => <tr key={i}><th scope="row">{c.label}</th><td>{full(c.value, kind, currency)}</td></tr>)}
    </tbody></table>
  )
}

function Versions({ f, item, currency }: { f: Figure; item: Item; currency: string }) {
  return (
    <table className="small-table"><caption>The company changed this figure later</caption><tbody>
      {f.changes!.map((v, i) => (
        <tr key={i}><th scope="row"><a href={v.url} target="_blank" rel="noreferrer">{v.form} of {day(v.filed!)}</a>{i === f.changes!.length - 1 && ', used here'}</th><td>{known(f) && full(v.value!, item.kind, currency)}</td></tr>
      ))}
    </tbody></table>
  )
}

/** What it means by the book: the official dictionary for filed numbers, a textbook for ratios. */
function Definition({ f, item }: { f: Figure; item: Item }) {
  const text = item.source ? `${item.explain} ${item.note ?? ''}` : f.definition?.text ?? item.explain
  return (
    <details className="definition">
      <summary>Definition of {item.label.toLowerCase()}</summary>
      <p>{text}</p>
      {item.source && <p>Source: <a href={item.source.url} target="_blank" rel="noreferrer">{item.source.name}</a></p>}
      {!item.source && f.definition && <p>Source: {f.definition.source}, “{f.definition.label}”</p>}
    </details>
  )
}
