import { useEffect, useRef, useState } from 'react'
import { percent, show } from './format'
import type { Kind, Pick, Verdict, Year } from './types'

/** Reports read from a PDF. Data comes from pdf/site.py. Amounts are in full lira. */
interface Line { p: string; l?: string; g?: number; a?: string; ok: boolean }
interface Figure { v?: number; f?: string[]; m?: Verdict; s?: Line[]; k?: { v: number | null; p: string; g: number | null; l: string } }
interface Numbers { figures: Record<Year, Record<string, Figure>>; ratios: Record<Year, Record<string, number | null>> }
interface Report {
  id: string; name: string; group: string; split: 'test' | 'practice' | 'added'; document: string; url?: string; kap?: string
  pages: number; restated: boolean; currency: string; shapes: Record<string, number>; read: Record<string, Numbers>
}
interface Score {
  n: number; correct: number; wrong: number; missed: number; made_up: number; accuracy: number; errors: number
  errors_flagged: number; flagged: number; citation_accuracy: number; seconds_per_report: number
}
interface Data {
  default: string; rules: string; score: Record<string, Score | null>; companies: Report[]
  figures: { key: string; label: string; statement: string; kind: Kind }[]
  ratios: { key: string; label: string; kind: Kind; formula: string; needs: string[] }[]
}

const STATEMENTS = [['income', 'Income statement'], ['balance', 'Balance sheet'], ['cashflow', 'Cash flow']]
const json = (r: Response) => (r.ok ? r.json() : Promise.reject())

/** Small amounts per share need every digit: 0,050293 is a real one. */
const text = (v: number | null | undefined, kind: Kind) =>
  kind === 'per_share' && v ? v.toLocaleString('en-US', { maximumSignificantDigits: 5 }) : show(v, kind)

function numbersOf(data: Data, r: Report, model: string) {
  return r.read[model] ?? r.read[data.default] ?? Object.values(r.read)[0]
}

export function Pdf({ pick, open }: { pick: Pick | null; open: (p: Pick) => void }) {
  const [data, setData] = useState<Data | null>(null)
  const [failed, setFailed] = useState(false)
  const [model, setModel] = useState('')

  useEffect(() => {
    Promise.all([
      fetch('./data/pdf/site.json').then(json) as Promise<Data>,
      fetch('./data/pdf/added.json').then(json).catch(() => []) as Promise<Report[]>,
    ]).then(([site, added]) => {
      setData({ ...site, companies: [...site.companies, ...added] })
      setModel(site.default)
    }).catch(() => setFailed(true))
  }, [])

  if (failed) return <p className="notice">There are no PDF results yet. Run <code>uv run filing-comps pdf export</code>, then reload.</p>
  if (!data) return <p className="notice">Loading figures</p>

  const year: Year = pick?.year ?? 'current'
  const known = data.companies.some((c) => c.id === pick?.ticker) && [...data.figures, ...data.ratios].some((f) => f.key === pick?.key)
  const active: Pick = pick && known ? pick : { ticker: data.companies[0].id, key: 'revenue', year }
  const score = data.score[model]
  const other = data.score[data.rules]
  const split = data.companies.find((c) => c.id === active.ticker)!.split
  const shown = data.companies.filter((c) => c.split === split)
  const own = split === 'added'
  const sets = ([['test', 'Test reports'], ['practice', 'Practice reports'], ['added', 'Added by you']] as const)
    .filter(([id]) => data.companies.some((c) => c.split === id))

  const choose = (next: Pick) => {
    open(next)
    if (matchMedia('(max-width: 1080px)').matches) document.getElementById('source')?.scrollIntoView({ block: 'start' })
  }

  const cell = (c: Report, key: string, kind: Kind) => {
    const numbers = numbersOf(data, c, model)
    const ratio = data.ratios.find((r) => r.key === key)
    const parts = (ratio?.needs ?? [key]).map((k) => numbers.figures[year][k])
    if (key === 'growth' && year === 'current') parts.push(numbers.figures.prior.revenue)
    const value = ratio ? numbers.ratios[year][key] : parts[0].v
    const wrong = parts.some((p) => p.m && p.m !== 'correct')
    const flagged = parts.some((p) => p.f)
    const selected = active.ticker === c.id && active.key === key
    const label = [...data.ratios, ...data.figures].find((x) => x.key === key)!.label
    return (
      <td key={c.id} className={selected ? 'selected' : undefined}>
        <button className={wrong ? 'wrong' : flagged ? 'flagged' : undefined} aria-pressed={selected}
          aria-label={`${c.name}, ${label}: ${text(value, kind)}${wrong ? ', mistake' : flagged ? ', flagged to check' : ''}`}
          onClick={() => choose({ ticker: c.id, key, year })}>{text(value, kind)}</button>
      </td>
    )
  }
  const section = (title: string) => (
    <tr className="section" key={title}><th colSpan={shown.length + 1} scope="colgroup">{title}</th></tr>
  )

  return (
    <>
      <div className="intro">
        <h1>Turkish annual reports, read from the PDF</h1>
        <p>
          Here the tool gets only the PDF file, with no data behind the numbers. Click a number to see its line on the page.{' '}
          {score
            ? <>On {data.companies.filter((c) => c.split === 'test').length} test reports, {model === data.rules ? 'the keyword rules' : model} got <a href="#pdf-score" onClick={(e) => { e.preventDefault(); document.getElementById('pdf-score')?.scrollIntoView() }}>{score.correct} of {score.n} figures right</a>. This score is separate from the US one.</>
            : 'The test has not been run yet, so there is no score.'}
        </p>
      </div>
      <div className="controls">
        <div className="segments" role="group" aria-label="Reports">
          {sets.map(([id, title]) => (
            <button key={id} aria-pressed={id === split}
              onClick={() => open({ ...active, ticker: data.companies.find((c) => c.split === id)!.id })}>{title}</button>
          ))}
        </div>
        <div className="segments" role="group" aria-label="Fiscal year">
          <button aria-pressed={year === 'current'} onClick={() => open({ ...active, year: 'current' })}>Latest year</button>
          <button aria-pressed={year === 'prior'} onClick={() => open({ ...active, year: 'prior' })}>Year before</button>
        </div>
        <label className="field">Read by{' '}
          <select id="pdf-reader" value={model} onChange={(e) => setModel(e.target.value)}>
            <option value={data.default}>{data.default}</option>
            <option value={data.rules}>Keyword rules, no AI</option>
          </select>
        </label>
      </div>
      <div className="workspace">
        <div className="sheet" id="table" tabIndex={0} role="region" aria-label="Comparison table">
          <table className="comps pdf-table">
            <thead><tr><th scope="col">TL millions</th>
              {shown.map((c) => (
                <th key={c.id} scope="col">{c.name}
                  <small>{c.split === 'practice' ? 'Practice, not scored' : c.split === 'added' ? `Read by ${Object.keys(c.read)[0]}` : c.group}</small>
                  <small>{c.currency !== 'TL' ? `In ${c.currency}` : c.restated ? 'Inflation-adjusted' : 'Not adjusted'}</small></th>
              ))}</tr></thead>
            <tbody>
              {section('Ratios')}
              {data.ratios.map((r) => <tr key={r.key}><th scope="row">{r.label}</th>{shown.map((c) => cell(c, r.key, r.kind))}</tr>)}
              {STATEMENTS.map(([id, title]) => [
                section(title),
                ...data.figures.filter((f) => f.statement === id).map((f) => (
                  <tr key={f.key}><th scope="row">{f.label}</th>{shown.map((c) => cell(c, f.key, f.kind))}</tr>
                )),
              ])}
            </tbody>
          </table>
        </div>
        <PdfSource data={data} report={data.companies.find((c) => c.id === active.ticker)!} model={model} pick={active} open={open} />
      </div>
      <ul className="legend">
        <li><span className="key wrong">123</span> Wrong, or a ratio uses a wrong figure</li>
        <li><span className="key flagged">123</span> The automatic checks ask for a look</li>
        <li><span className="key">–</span> The report does not print this line, or the ratio would mislead</li>
        {own && <li>Reports added by you have no answer key, so mistakes in them are not marked.</li>}
      </ul>

      <div className="page pdf-notes">
        <section className="split" id="pdf-score">
          <div>
            <h2>The score</h2>
            {score && other ? (
              <table className="grid">
                <thead><tr><th scope="col">Reader</th><th scope="col">Right</th><th scope="col">Wrong</th><th scope="col">Missed</th><th scope="col">Made up</th><th scope="col">Mistakes flagged</th></tr></thead>
                <tbody>{[data.default, data.rules].map((m) => {
                  const s = data.score[m]
                  return s && (
                    <tr key={m}><th scope="row">{m === data.rules ? 'Rules, no AI' : m}</th><td>{percent(s.accuracy)}</td><td>{s.wrong}</td><td>{s.missed}</td><td>{s.made_up}</td>
                      <td>{s.errors_flagged} of {s.errors}</td></tr>
                  )
                })}</tbody>
              </table>
            ) : <p>Not run yet.</p>}
            {data.score[data.default]?.correct === other?.correct && other && <p>
              The AI did not beat the rules here. But they fail on different lines, so comparing them shows where to look.
            </p>}
            <p className="note">
              30 lines for two years from each test report. The answers were typed from the PDFs and compared with the figures the companies filed on KAP before the model
              read a test report. A person checked 12 lines by hand. The page finder, the prompt and the rules were written after the test reports had been opened, so
              expect less on a new report. Nothing was changed after the model read them.
            </p>
          </div>
          <div>
            <h2>Read this before comparing</h2>
            <ul>
              <li>Inflation-adjusted reports show both years in the money of the latest year end. Last year's column is not what last year's report said, and growth is after inflation.</li>
              <li>A report that is not adjusted, such as Turkish Airlines, shows growth before inflation. Do not compare it with the others.</li>
              <li>Debt includes leases, unlike the US table.</li>
              <li>Scanned PDFs are refused. So are reports that leave out the full statements.</li>
            </ul>
          </div>
        </section>
      </div>
    </>
  )
}

function PdfSource({ data, report, model, pick, open }: { data: Data; report: Report; model: string; pick: Pick; open: (p: Pick) => void }) {
  const numbers = numbersOf(data, report, model)
  const figures = numbers.figures[pick.year]
  const ratio = data.ratios.find((r) => r.key === pick.key)
  const money = `${report.currency === 'TL' ? 'TL' : report.currency} million`
  const back = <button className="back" onClick={() => document.getElementById('table')?.scrollIntoView()}>Back to the table</button>

  if (ratio) {
    const value = numbers.ratios[pick.year][ratio.key]
    const lines: [string, Year][] = ratio.needs.map((k) => [k, pick.year])
    if (ratio.key === 'growth' && pick.year === 'current') lines.push(['revenue', 'prior'])
    return (
      <aside className="source" id="source" aria-live="polite">
        <h2>{report.name}: {ratio.label}</h2>
        <p className="figure">{value === null ? 'Not available' : text(value, ratio.kind)}{value !== null && ratio.kind === 'money' && <small> {money}</small>}</p>
        <p>{ratio.formula}</p>
        {ratio.key === 'growth' && <p className="note">{report.restated ? 'Both years are in the same money, so this is growth after inflation.' : 'This report is not adjusted for inflation, so this is growth before inflation.'}</p>}
        <table className="working"><tbody>
          {lines.map(([key, year]) => {
            const f = data.figures.find((x) => x.key === key)!
            const r = numbers.figures[year][key]
            return (
              <tr key={key + year}><th scope="row">{f.label}{year !== pick.year && ', year before'}</th>
                <td><button className={r.m && r.m !== 'correct' ? 'wrong' : undefined} onClick={() => open({ ...pick, key, year })}>{text(r.v, f.kind)}</button></td></tr>
            )
          })}
        </tbody></table>
        <p className="note">Ordinary code does this sum, not the AI. Click a figure to see it in the report.
          {value === null && ' The ratio is empty because a figure is missing, or because the result would mislead.'}</p>
        {back}
      </aside>
    )
  }

  const figure = data.figures.find((f) => f.key === pick.key)!
  const r = figures[pick.key]
  const lines = r.s ?? []
  const page = lines[0]?.g
  return (
    <aside className="source" id="source" aria-live="polite">
      <h2>{report.name}: {figure.label}</h2>
      <p className="figure">{r.v === undefined ? 'Not printed' : text(r.v, figure.kind)}{r.v !== undefined && <small> {figure.kind === 'money' ? money : `${report.currency} per share`}</small>}</p>
      {r.m === 'correct' && <p className="verdict good">{r.v === undefined ? 'Right: the report does not print this line.' : 'Matches the answer key.'}</p>}
      {r.m && r.m !== 'correct' && <p className="verdict bad">
        {r.k?.v == null ? 'Should be empty. The report does not print this line.' : `${r.m === 'missed' ? 'Missed' : 'Wrong'}. The report says ${r.k.p} on page ${r.k.g}: ${r.k.l}.`}</p>}
      {r.f?.map((f) => <p className="flag" key={f}>{f}.</p>)}
      {lines.length > 0 && (
        <>
          <ul className="lines">
            {lines.map((s, i) => <li key={i}><span>{s.l ?? 'Unknown line'}</span><b>{s.p}</b></li>)}
          </ul>
          {lines.length > 1 && <p className="note">The report has no single line for this. Code added these {lines.length} amounts.</p>}
          {page && <p className="where">Page {page} of {report.pages} in the PDF
            {report.url && <a href={`${report.url}#page=${page}`} target="_blank" rel="noreferrer">Open the report</a>}</p>}
          {page && <Sheet key={report.id + page} src={`./data/pdf/pages/${report.id}-${page}.webp`} shape={report.shapes[page]} page={page}
            marks={lines.filter((s) => s.a && s.g === page).map((s) => s.a!)} />}
        </>
      )}
      {back}
    </aside>
  )
}

/** The page as printed, scrolled to the marked line. */
function Sheet({ src, shape, page, marks }: { src: string; shape: number; page: number; marks: string[] }) {
  const box = useRef<HTMLDivElement>(null)
  const [missing, setMissing] = useState(false)
  const first = marks[0]
  useEffect(() => {
    const holder = box.current
    const mark = holder?.querySelector<HTMLElement>('.band')
    if (!holder || !mark) return
    holder.scrollTop = mark.offsetTop - holder.clientHeight / 2
    holder.scrollLeft = mark.offsetLeft - 16
  }, [first])
  // Zoom so that the whole marked line, from its name to the amount, fits in the box.
  const [, , end, , begin] = (first ?? '0,0,100,0,0').split(',').map(Number)
  const zoom = Math.min(300, Math.max(100, 9200 / (end - begin)))
  if (missing) return <p className="note">The picture of this page is not on this machine. Run <code>uv run filing-comps pdf export</code>.</p>
  return (
    <div className="paper photo" ref={box} tabIndex={0} role="region" aria-label={`Page ${page} of the report`}>
      <div style={{ width: `${zoom}%`, aspectRatio: shape }}>
        <img src={src} alt={`Page ${page} of the report`} onError={() => setMissing(true)} />
        {marks.map((m) => {
          const [left, top, right, bottom, start] = m.split(',').map(Number)
          const at = (from: number) => ({ left: `${from - 0.3}%`, top: `${top - 0.2}%`, width: `${right - from + 0.6}%`, height: `${bottom - top + 0.4}%` })
          return <span key={m}><i className="band" style={at(start)} /><i className="spot" style={at(left)} /></span>
        })}
      </div>
    </div>
  )
}
