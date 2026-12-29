import { useState } from 'react'
import { type About, api, type Basket, brief, type Column, day, type Filing, placesOf, type Start, unitOf, useApi, useNarrow } from './data'
import type { Picked } from './Facts'
import { SearchBox } from './SearchBox'
import { Workspace } from './Workspace'

type Got = { about: About; columns: Column[] }
/** As many periods as fit beside the source, without squeezing. Older ones are one click away. */
const fits = (width = 84) => (innerWidth <= 720 ? 3 : Math.min(6, Math.max(2, Math.floor(((innerWidth > 1080 ? innerWidth * 0.5 : innerWidth) - 290) / width))))
/** Long numbers, such as Taiwan dollars, need wider columns. */
function widest(columns: Column[]): number {
  const unit = unitOf(columns)
  const longest = Math.max(0, ...columns.flatMap((c) => ['revenue', 'total_assets', 'total_liabilities'].map((k) => brief(c.figures[k]?.value, 'money', unit, placesOf(c, unit)).length)))
  return Math.max(84, longest * 9 + 21)
}

export function CompanyPage({ cik, kind, start, basket }: { cik: number; kind: 'year' | 'quarter'; start: Start; basket: Basket }) {
  const [room] = useState(() => fits())
  const [skip, setSkip] = useState(0) // how many of the newest periods are passed over
  const [looked, setLooked] = useState(0)
  const [looking, setLooking] = useState(false)
  const [failed, setFailed] = useState('')
  const [picked, setPicked] = useState<Picked>({ id: '', key: 'revenue' })
  const narrow = useNarrow()
  const path = `company/${cik}?kind=${kind}&count=${skip + room}&n=${looked}`
  // First the numbers, which is fast. Then the check of the filings, which explains the empty places.
  const quick = useApi<Got>(`${path}&check=false`)
  const checked = useApi<Got>(quick.busy || quick.error ? null : `${path}&check=true`)
  const got = !checked.busy && checked.data ? checked.data : quick.data
  const error = quick.error || checked.error || failed
  /** Opening a company already looks for new filings. This tries again after there was no connection. */
  const look = async () => {
    setLooking(true); setFailed('')
    try { await api(`company/${cik}?count=1&check=false&refresh=true`); setLooked(looked + 1) } catch (e) { setFailed((e as Error).message) }
    setLooking(false)
  }

  if (error && !got) return <div className="home"><p className="problem" role="alert">{error}</p><SearchBox onPick={(c) => { location.hash = `#/c/${c.cik}` }} /></div>
  if (!got) return <p className="notice">Loading filings from the SEC…</p>

  const { about } = got
  const size = Math.min(room, fits(widest(got.columns)))
  const columns = got.columns.slice(skip, skip + size).length ? got.columns.slice(skip, skip + size) : got.columns.slice(-size)
  const total = kind === 'year' ? about.years : about.quarters
  // The company, the year or the quarter can change under the choice. Then the newest period is the choice.
  const column = columns.find((c) => c.id === picked.id) ?? columns[0]
  const heads = columns.map((c) => ({
    id: c.id, column: c, currency: about.currency,
    title: <>{narrow ? null : <small>{c.kind === 'quarter' ? `Q${c.number} to` : c.short ? `${c.days} days to` : 'Year to'}</small>}{day(c.end)}</>,
  }))

  return (
    <>
      <div className="title">
        <div>
          <h1>{about.name}</h1>
          <p className="facts-of">{[about.ticker && `${about.ticker}${about.exchange ? `, ${about.exchange}` : ''}`, about.industry, `Reports in ${about.currency}`].filter(Boolean).join('. ')}. <a href={about.home} target="_blank" rel="noreferrer">All filings</a></p>
          <p>{about.last_filing && <>Latest filing: <FilingLink filing={about.last_filing} />. </>}
            {about.newest && about.newest.url !== about.last_filing?.url && <>Latest financial report: <FilingLink filing={about.newest} />. </>}
            {!about.offline && <>Checked for new filings {clock(about.checked)}.</>}</p>
        </div>
        <SearchBox label="Find another company" onPick={(c) => { location.hash = `#/c/${c.cik}` }} />
      </div>
      {about.offline && <p className="warning" role="status">{about.offline} <button className="button" disabled={looking} onClick={look}>{looking ? 'Trying…' : 'Try again'}</button></p>}
      {about.new_report && <p className="warning">New filing since your last visit: <FilingLink filing={about.new_report} />. {about.new_report.added ? 'Its figures are included below.' : 'Its figures are not yet available as structured data.'}</p>}
      {about.outdated ? <p className="warning">{about.outdated}</p> : about.last && old(about.last) && <p className="warning">The latest figures are as of {day(about.last)}. The company may have ceased filing.</p>}
      <div className="controls">
        <div className="segments" role="group" aria-label="Period">
          <a href={`#/c/${cik}`} aria-current={kind === 'year' ? 'true' : undefined}>Annual</a>
          <a href={`#/c/${cik}/quarter`} aria-current={kind === 'quarter' ? 'true' : undefined}>Quarterly</a>
        </div>
        {total > size && <div className="pager" role="group" aria-label="Periods shown">
          <button className="button" disabled={skip + size >= total} onClick={() => setSkip(Math.min(total - size, skip + size))}>← Earlier</button>
          <button className="button" disabled={skip === 0} onClick={() => setSkip(Math.max(0, skip - size))}>Later →</button>
        </div>}
        <button className="button" onClick={() => (basket.has(cik) ? basket.remove(cik) : basket.add(about))}>{basket.has(cik) ? 'Remove from comparison' : 'Add to comparison'}</button>
        {total > 0 && <a className="button strong" href={`/api/compare.xlsx?ciks=${cik}&kind=${kind}&count=${Math.min(Math.max(skip + size, 5), 20)}`}>Download as Excel</a>}
        {(checked.busy || quick.busy) && <span className="working" role="status">Checking the figures against the filings…</span>}
      </div>
      {error && <p className="problem" role="alert">{error}</p>}
      {total === 0 ? <p className="notice">{kind === 'quarter' ? 'No quarterly reports are available as structured data. Foreign issuers often report annually only.' : 'No full fiscal year is available yet. See the quarterly view.'}</p> : (
        column && <Workspace start={start} heads={heads} about={about} column={column} history={columns} picked={{ id: column.id, key: picked.key }} onPick={setPicked} />
      )}
    </>
  )
}

const old = (iso: string) => Date.now() - new Date(iso).getTime() > 550 * 86400e3

function FilingLink({ filing }: { filing: Filing }) {
  return <><a href={filing.url} target="_blank" rel="noreferrer">{filing.form}</a>{filing.name && `, ${filing.name}`}, filed {day(filing.filed)}</>
}

/** `checked` is at most a few minutes old here, but the page can stay open for hours, so show the clock time. */
const clock = (iso: string) => `${iso.slice(0, 10) === new Date().toLocaleDateString('sv') ? 'today' : `on ${day(iso.slice(0, 10))}`} at ${iso.slice(11, 16)}`
