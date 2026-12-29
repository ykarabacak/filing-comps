import { Fragment, type ReactNode, useState } from 'react'
import { brief, type Column, EMPTY, type Item, placesOf, type Start, type Trace, unitOf, unitText, useNarrow } from './data'

const NAMES: Record<string, string> = { profit: 'Income', cash: 'Cash flow', owns: 'Balance sheet', share: 'Per share' }
export type Picked = { id: string; key: string }
export type Head = { id: string; title: ReactNode; column: Column | null; currency: string }

type Props = { start: Start; heads: Head[]; picked: Picked | null; trace: Trace | null; onPick: (p: Picked) => void }

/** The table used on every page. Columns are periods of one company, or companies side by side. */
export function Facts({ start, heads, picked, trace, onPick }: Props) {
  const narrow = useNarrow()
  const [group, setGroup] = useState('profit')
  const [all, setAll] = useState(!narrow)
  // A wide screen shows every section in one table. A phone shows one section at a time.
  const groups = narrow ? [group] : Object.keys(start.groups)
  const shown = (g: string): Item[] => [...start.lines, ...start.ratios].filter((x) => x.group === g && (all || start.first.includes(x.key)))
  const unit = unitOf(heads.map((h) => h.column))
  const currencies = new Set(heads.filter((h) => h.column).map((h) => h.currency))
  const mixed = currencies.size > 1
  const currency = mixed ? '' : [...currencies][0] ?? ''

  /** The colour of a cell: the same one as in the formula and in the filed statement. */
  const oneCompany = heads.every((h) => !h.column || h.id === h.column.id)
  const colour = (h: Head, key: string) => {
    if (!picked || trace?.key !== picked.key || (!oneCompany && h.id !== picked.id)) return ''
    const hit = trace.terms.find((t) => t.line === key && t.period === h.column?.id && t.value !== null && t.state !== 'zero')
    return hit ? `mark-${hit.colour}` : ''
  }

  const cell = (item: Item, h: Head) => {
    const f = h.column?.figures[item.key]
    if (!f) return <td key={h.id} />
    const selected = picked?.id === h.id && picked.key === item.key
    const money = item.kind === 'money' || item.kind === 'per_share'
    return (
      <td key={h.id} className={[selected && 'selected', colour(h, item.key)].filter(Boolean).join(' ') || undefined}>
        <button aria-pressed={selected} onClick={() => onPick({ id: h.id, key: item.key })}
          className={f.value === null ? 'empty' : f.changes ? 'changed' : undefined}>
          {f.value === null ? EMPTY[f.state] : <>{mixed && money && <small>{h.currency} </small>}{brief(f.value, item.kind, unit, placesOf(h.column, unit))}</>}
        </button>
      </td>
    )
  }
  const small = (item: Item) => unitText(item.kind, unit, currency)

  return (
    <div className="facts">
      {narrow && <div className="segments" role="group" aria-label="Section">
        {Object.keys(start.groups).map((g) => <button key={g} aria-pressed={g === group} onClick={() => setGroup(g)}>{NAMES[g]}</button>)}
      </div>}
      <table className={narrow ? 'numbers narrow' : 'numbers'}>
        <thead>
          <tr>{!narrow && <><td className="corner">Select any number to see its source</td><th scope="col" className="unit">Unit</th></>}{heads.map((h) => <th key={h.id} scope="col">{h.title}</th>)}</tr>
        </thead>
        {groups.map((g) => (
          <tbody key={g}>
            <tr className="section"><th colSpan={heads.length + (narrow ? 0 : 2)} scope="rowgroup">{start.groups[g]}</th></tr>
            {shown(g).map((item) => (
              <Fragment key={item.key}>
                {narrow && <tr className={item.formula ? 'what ratio' : 'what'}><th colSpan={heads.length} scope="colgroup">{item.label} <small>{small(item)}</small></th></tr>}
                <tr className={item.formula ? 'ratio' : undefined}>
                  {!narrow && <><th scope="row">{item.label}</th><td className="unit">{small(item)}</td></>}
                  {heads.map((h) => cell(item, h))}
                </tr>
              </Fragment>
            ))}
          </tbody>
        ))}
      </table>
      <div className="under">
        <button className="button" onClick={() => setAll(!all)}>{all ? 'Show key items only' : 'Show all lines'}</button>
        <details>
          <summary>What the words and marks mean</summary>
          <dl className="legend">
            <div><dt className="ratio-key">Shaded line</dt><dd>A ratio, calculated from filed figures</dd></div>
            <div><dt>(123)</dt><dd>A negative amount</dd></div>
            <div><dt className="changed">123</dt><dd>The company changed this figure in a later filing</dd></div>
            <div><dt>not reported</dt><dd>The statement has no such line</dd></div>
            <div><dt>not confirmed</dt><dd>Something may be it, but it is not certain</dd></div>
            <div><dt>not found</dt><dd>The filing could not be checked</dd></div>
            <div><dt>not shown</dt><dd>The ratio would mislead here</dd></div>
          </dl>
        </details>
      </div>
    </div>
  )
}
