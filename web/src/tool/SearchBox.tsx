import { useEffect, useId, useState } from 'react'
import { api, type Hit } from './data'

/** Type, see the companies, choose one with the mouse, a finger, or the arrow keys and Enter. */
export function SearchBox({ onPick, label = 'Company name or ticker', autoFocus = false }: { onPick: (c: Hit) => void; label?: string; autoFocus?: boolean }) {
  const [text, setText] = useState('')
  const [found, setFound] = useState<{ text: string; hits: Hit[]; error: string }>({ text: '', hits: [], error: '' })
  const [at, setAt] = useState(0)
  const id = useId()
  const asked = text.trim()

  useEffect(() => {
    if (!asked) return
    const stop = new AbortController()
    const wait = setTimeout(() => {
      api<Hit[]>(`search?q=${encodeURIComponent(asked)}`, { signal: stop.signal })
        .then((hits) => { setFound({ text: asked, hits, error: '' }); setAt(0) })
        .catch((e) => { if (e.name !== 'AbortError') setFound({ text: asked, hits: [], error: e.message }) })
    }, 150)
    return () => { clearTimeout(wait); stop.abort() }
  }, [asked])

  const hits = asked ? found.hits : []
  const pick = (c: Hit) => { setText(''); onPick(c) }
  const keys = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setAt((n) => Math.min(n + 1, hits.length - 1)) }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setAt((n) => Math.max(n - 1, 0)) }
    else if (e.key === 'Enter') { e.preventDefault(); if (found.text === asked && hits[at]) pick(hits[at]) }
    else if (e.key === 'Escape') setText('')
  }

  return (
    <div className="search">
      <label htmlFor={id}>{label}</label>
      <input id={id} type="text" value={text} autoFocus={autoFocus} autoComplete="off" spellCheck={false} placeholder="Coca-Cola, or KO"
        role="combobox" aria-expanded={hits.length > 0} aria-controls={`${id}-list`} aria-activedescendant={hits[at] ? `${id}-${at}` : undefined}
        onChange={(e) => setText(e.target.value)} onKeyDown={keys} />
      {asked && (
        <ul id={`${id}-list`} role="listbox" aria-label="Companies found">
          {hits.map((c, i) => (
            <li key={c.cik} id={`${id}-${i}`} role="option" aria-selected={i === at} onClick={() => pick(c)} onMouseMove={() => setAt(i)}>
              <span>{c.name}</span><small>{c.ticker ? `${c.ticker}${c.exchange ? `, ${c.exchange}` : ''}` : 'no ticker now'}</small>
            </li>
          ))}
          {found.text !== asked && !hits.length && <li className="quiet">Searching… The first search takes about 15 seconds.</li>}
          {found.text === asked && !hits.length && <li className="quiet">{found.error || 'No company with this name files accounts with the SEC. Check the spelling, or try the ticker.'}</li>}
        </ul>
      )}
    </div>
  )
}
