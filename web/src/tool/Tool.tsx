import { useEffect, useState } from 'react'
import { AiMark } from '../AiMark'
import { CompanyPage } from './CompanyPage'
import { ComparePage } from './ComparePage'
import { api, day, Problem, type Start, useBasket } from './data'
import { ListPage } from './ListPage'
import { PortfolioPage } from './PortfolioPage'
import { SearchBox } from './SearchBox'

const read = () => location.hash.replace(/^#\/?/, '').split('/')

export function Tool() {
  const [route, setRoute] = useState(read)
  const [start, setStart] = useState<Start | null>(null)
  const [problem, setProblem] = useState('')
  const basket = useBasket()

  useEffect(() => {
    api<Start>('start').then(setStart).catch((e: Problem) => setProblem(e.message))
    const update = () => { setRoute(read()); scrollTo(0, 0) }
    addEventListener('hashchange', update)
    return () => removeEventListener('hashchange', update)
  }, [])

  const [page, cik, kind] = route
  const tabs: [string, string][] = [['', 'Portfolio'], ['search', 'Search'], ['compare', `Compare${basket.basket.length ? ` (${basket.basket.length})` : ''}`],
    ['list', 'Excel list']]

  let body
  if (problem) body = <p className="notice">{problem}</p>
  else if (!start) body = <p className="notice">Opening…</p>
  else if (!start.version) body = <div className="home"><h1>Close the old copy first</h1><p>An older version of the program is still running, so this page cannot show the new one. Close its Terminal window, then double-click “Open filing-comps.command” again.</p></div>
  else if (!start.contact) body = <ContactForm done={() => setStart({ ...start, contact: true })} />
  else if (page === 'c' && /^\d+$/.test(cik ?? '')) body = <CompanyPage key={cik} cik={Number(cik)} kind={kind === 'quarter' ? 'quarter' : 'year'} start={start} basket={basket} />
  else if (page === 'compare') body = <ComparePage start={start} basket={basket} />
  else if (page === 'list') body = <ListPage />
  else if (page === 'search') body = <Home />
  else body = <PortfolioPage basket={basket} />

  return (
    <>
      <header className="top">
        <a className="brand" href="#/">filing-comps</a>
        <nav aria-label="Pages">
          {tabs.map(([id, label]) => (
            <a key={id} href={`#/${id}`} aria-current={(page === 'c' ? 'search' : tabs.some(([t]) => t === page) ? page : '') === id ? 'page' : undefined}>{label}</a>
          ))}
        </nav>
      </header>
      <main>{body}</main>
      <footer className="foot">
        <p>Company data from filings with the SEC. Share prices from Finnhub or entered by you. No estimates and no investment advice. No AI is used on these pages.{start?.version && ` Version ${day(start.version.slice(0, 10))}, ${start.version.slice(11, 16)}.`}</p>
        <p className="experiment"><AiMark /> <a href="./proof.html">Separate experiment: PDF reader</a></p>
      </footer>
    </>
  )
}

function Home() {
  return (
    <div className="home">
      <h1>Company financials from official filings</h1>
      <p>Search by company name or ticker. Every figure is linked to the filing it comes from.</p>
      <SearchBox autoFocus onPick={(c) => { location.hash = `#/c/${c.cik}` }} />
      <p className="hint">Covers companies that file with the US Securities and Exchange Commission (SEC), including foreign issuers.</p>
    </div>
  )
}

function ContactForm({ done }: { done: () => void }) {
  const [email, setEmail] = useState('')
  const [error, setError] = useState('')
  const save = (e: React.FormEvent) => {
    e.preventDefault()
    api('contact', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ email }) })
      .then(done).catch((x: Problem) => setError(x.message))
  }
  return (
    <form className="home" onSubmit={save}>
      <h1>Contact address</h1>
      <p>The SEC asks for a contact address with automatic downloads. It is saved only on this computer and sent only to sec.gov. Do not use a work address.</p>
      <label htmlFor="email">Your email address</label>
      <div className="line"><input id="email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /><button className="button strong">Save</button></div>
      {error && <p className="problem" role="alert">{error}</p>}
    </form>
  )
}
