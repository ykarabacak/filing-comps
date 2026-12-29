import { useEffect, useState } from 'react'
import { Accuracy } from './Accuracy'
import { AiMark } from './AiMark'
import { Compare } from './Compare'
import { How } from './How'
import { Pdf } from './Pdf'
import type { Pick, Site, Year } from './types'

type Page = 'compare' | 'pdf' | 'accuracy' | 'how'
const PAGES: [Page, string][] = [['compare', 'US filings'], ['pdf', 'PDF reports'], ['accuracy', 'Accuracy'], ['how', 'How it works']]

/** Links look like #/compare/NVDA/revenue/current, so one number can be shared. */
function readHash(): { page: Page; pick: Pick | null } {
  const [, page, ticker, key, year] = location.hash.split('/')
  const known = PAGES.some(([p]) => p === page) ? (page as Page) : 'compare'
  return { page: known, pick: ticker && key ? { ticker, key, year: (year === 'prior' ? 'prior' : 'current') as Year } : null }
}

export function App() {
  const [site, setSite] = useState<Site | null>(null)
  const [failed, setFailed] = useState(false)
  const [route, setRoute] = useState(readHash)

  useEffect(() => {
    fetch('./data/site.json').then((r) => (r.ok ? r.json() : Promise.reject())).then(setSite).catch(() => setFailed(true))
    const update = () => setRoute(readHash())
    addEventListener('hashchange', update)
    return () => removeEventListener('hashchange', update)
  }, [])

  const open = (pick: Pick) => {
    const page = route.page === 'pdf' ? 'pdf' : 'compare'
    history.replaceState(null, '', `#/${page}/${pick.ticker}/${pick.key}/${pick.year}`)
    const next = readHash()
    if (route.page !== page) scrollTo(0, 0)
    setRoute(next)
  }

  return (
    <>
      <header className="top">
        <a className="brand" href="#/compare">filing-comps</a>
        <nav aria-label="Pages">
          {PAGES.map(([id, label]) => (
            <a key={id} href={`#/${id}`} aria-current={route.page === id ? 'page' : undefined}>{label}</a>
          ))}
        </nav>
      </header>
      <p className="ai-strip"><AiMark /> <span>A separate experiment, not part of the main tool. An AI model on this laptop read these numbers from reports, and it makes mistakes. The Accuracy page shows them.</span></p>
      <main>
        {failed && route.page !== 'pdf' && <p className="notice">The data file is missing. Run <code>uv run filing-comps export</code>, then reload.</p>}
        {!site && !failed && route.page !== 'pdf' && <p className="notice">Loading figures</p>}
        {site && route.page === 'compare' && <Compare site={site} pick={route.pick} open={open} />}
        {route.page === 'pdf' && <Pdf pick={route.pick} open={open} />}
        {site && route.page === 'accuracy' && <Accuracy site={site} open={open} />}
        {site && route.page === 'how' && <How site={site} />}
      </main>
      <footer>
        Figures come from public 10-K filings on SEC EDGAR and public reports of Turkish companies. This is a research demo and not investment advice.
      </footer>
    </>
  )
}
