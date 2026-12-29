import { useEffect, useRef, useState } from 'react'
import { type About, type Column, type Start, type Trace, useApi, useNarrow } from './data'
import { Facts, type Head, type Picked } from './Facts'
import { Origin } from './Origin'

type Props = {
  start: Start; heads: Head[]; picked: Picked; onPick: (p: Picked) => void
  about: About; column: Column | null; history?: Column[]
  below?: boolean // the table needs the whole width, so the source stands under it
  children?: React.ReactNode
}

/** The table, and beside it the source of the chosen number. Nothing in here scrolls by itself: the source moves
 * to where you are looking, and the page keeps its place. */
export function Workspace({ start, heads, picked, onPick, about, column, history, below, children }: Props) {
  const stacked = useNarrow(1080) || !!below
  const query = column ? `trace?cik=${about.cik}&period=${column.id}&key=${picked.key}` : null
  const { data, error, busy } = useApi<Trace>(query)
  const trace = data && column && data.period === column.id && data.key === picked.key ? data : null
  const box = useRef<HTMLDivElement>(null)
  const side = useRef<HTMLElement>(null)
  const clicked = useRef(false)
  const moved = useRef(false)
  const [top, setTop] = useState(0)

  const place = () => {
    if (!box.current) return
    const bar = 64 // the height of the heading that stays in view
    setTop(Math.max(0, bar - box.current.getBoundingClientRect().top))
  }
  const pick = (p: Picked) => { clicked.current = true; moved.current = true; if (!stacked) place(); onPick(p) }
  useEffect(() => {
    if (stacked && clicked.current) side.current?.scrollIntoView({ block: 'start', behavior: 'smooth' })
    clicked.current = false
  }, [picked, stacked])

  // When a marked line lies below the screen, move the page just enough, but keep the clicked number in view.
  useEffect(() => {
    if (!trace || !moved.current) return
    moved.current = false
    if (stacked) { side.current?.scrollIntoView({ block: 'start', behavior: 'smooth' }); return } // now it has its full height
    const marks = box.current?.querySelectorAll('.statement .hit') ?? []
    const cell = box.current?.querySelector('.numbers td.selected')?.getBoundingClientRect()
    const under = Math.max(0, ...[...marks].map((m) => m.getBoundingClientRect().bottom)) + 16 - innerHeight
    if (cell && under > 0) scrollBy({ top: Math.min(under, Math.max(0, cell.top - 90)), behavior: 'smooth' })
  }, [trace, stacked])

  return (
    <div className={stacked ? 'workspace stacked' : 'workspace'} ref={box}>
      <div><Facts start={start} heads={heads} picked={picked} trace={trace} onPick={pick} />{children}</div>
      <aside ref={side} style={{ marginTop: stacked ? 0 : top }} aria-live="polite" aria-label="Source of the selected number">
        {stacked && <button className="button back" onClick={() => box.current?.scrollIntoView({ behavior: 'smooth' })}>Back to the table</button>}
        {column ? <Origin start={start} about={about} column={column} item={picked.key} history={history} trace={trace} busy={busy} error={error}
          onKey={(key) => pick({ ...picked, key })} /> : <p>No figures for this selection.</p>}
      </aside>
    </div>
  )
}
