import { useLayoutEffect, useRef, useState } from 'react'
import { type Column, day, full, type Item, type Kind, short } from './data'

/** Round numbers for the axis: 0, 2, 4, 6, 8. */
export function ticks(low: number, high: number, count = 4): number[] {
  const raw = (high - low) / count || Math.abs(high) || 1
  const power = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((x) => x * power).find((x) => x >= raw * 0.999)!
  const out: number[] = []
  for (let i = Math.floor(low / step + 1e-9); i <= Math.ceil(high / step - 1e-9); i++) out.push(i * step)
  return out
}

/** The scale of an axis. The unit goes in the title of the chart, so the ticks stay short. */
export function scaleOf(kind: Kind, size: number, currency: string): { step: number; unit: string } {
  if (kind === 'percent') return { step: 0.01, unit: '%' }
  if (kind === 'times') return { step: 1, unit: 'times' }
  if (kind === 'per_share') return { step: 1, unit: `${currency} per share` }
  const [step, name] = size >= 1e12 ? [1e12, ' trillion'] : size >= 1e9 ? [1e9, ' billion'] : size >= 1e6 ? [1e6, ' million'] : size >= 1e4 ? [1e3, ' thousand'] : [1, '']
  return { step, unit: kind === 'shares' ? `${name.trim()} shares`.trim() : `${currency}${name}` }
}

export function useWidth() {
  const ref = useRef<HTMLDivElement>(null)
  const [width, set] = useState(600)
  useLayoutEffect(() => {
    if (!ref.current) return
    const watch = new ResizeObserver(([e]) => set(e.contentRect.width))
    watch.observe(ref.current)
    return () => watch.disconnect()
  }, [])
  return { ref, width }
}

export const neat = (n: number) => n.toLocaleString('en-US', { maximumFractionDigits: 4 }).replace('-', '−')

/** One figure over the periods in the table, on a scale that starts at zero. */
export function Columns({ columns, item, chosen, currency }: { columns: Column[]; item: Item; chosen: string; currency: string }) {
  const { ref, width } = useWidth()
  const [over, setOver] = useState<string | null>(null)
  const all = [...columns].reverse()
  const values = all.map((c) => c.figures[item.key].value).filter((v): v is number => v !== null)
  if (values.length < 2 || values.every((v) => v === 0)) return null
  const scale = scaleOf(item.kind, Math.max(...values.map(Math.abs)), currency)
  const marks = ticks(Math.min(0, ...values) / scale.step, Math.max(0, ...values) / scale.step)
  const [low, high] = [marks[0], marks[marks.length - 1]]
  const box = { left: 52, right: 8, top: 26, bottom: 26, height: 220 }
  const y = (v: number) => box.top + ((high - v) / (high - low)) * (box.height - box.top - box.bottom)
  const slot = (width - box.left - box.right) / all.length
  const wide = Math.min(24, slot * 0.6)
  const brief = (c: Column) => (c.kind === 'year' ? c.name.replace('year to ', '') : c.name.replace('quarter to ', ''))
  return (
    <figure className="chart">
      <figcaption>{item.label} over time <span>{scale.unit}</span></figcaption>
      <div ref={ref}>
        <svg width={width} height={box.height} role="img" aria-label={all.map((c) => `${c.name}: ${c.figures[item.key].value === null ? 'no figure' : full(c.figures[item.key].value!, item.kind, currency)}`).join('. ')}>
          {marks.map((m) => <g key={m}><line x1={box.left} x2={width - box.right} y1={y(m)} y2={y(m)} className={m === 0 ? 'zero' : 'grid'} /><text x={box.left - 8} y={y(m) + 4} textAnchor="end">{neat(m)}</text></g>)}
          {all.map((c, i) => {
            const v = c.figures[item.key].value
            const middle = box.left + slot * (i + 0.5)
            const h = v === null ? 0 : Math.abs(y(v / scale.step) - y(0))
            const r = Math.min(4, h)
            const x = middle - wide / 2
            const end = v === null ? 0 : y(v / scale.step)
            const d = v === null ? '' : v >= 0 ? `M${x},${y(0)}V${end + r}q0,${-r} ${r},${-r}h${wide - 2 * r}q${r},0 ${r},${r}V${y(0)}Z` : `M${x},${y(0)}V${end - r}q0,${r} ${r},${r}h${wide - 2 * r}q${r},0 ${r},${-r}V${y(0)}Z`
            const label = over === c.id || (over === null && c.id === chosen)
            return (
              <g key={c.id} onMouseEnter={() => setOver(c.id)} onMouseLeave={() => setOver(null)}>
                <rect x={middle - slot / 2} y={0} width={slot} height={box.height} fill="transparent" />
                <path d={d} className={c.id === chosen ? 'bar now' : 'bar'} />
                {label && v !== null && <text x={middle} y={v >= 0 ? end - 7 : end + 15} textAnchor="middle" className="value">{short(v, item.kind, currency)}</text>}
                {v === null && <text x={middle} y={y(0) - 7} textAnchor="middle">no figure</text>}
                {(slot > 52 || (all.length - 1 - i) % Math.ceil(52 / slot) === 0) && <text x={middle} y={box.height - 6} textAnchor="middle">{brief(c)}</text>}
              </g>
            )
          })}
        </svg>
      </div>
    </figure>
  )
}

export type Day = { day: string; value: number; currency: string; holdings: number; changed: boolean; oldest: string }
const DAY = 86_400_000
const time = (iso: string) => new Date(`${iso}T12:00:00`).getTime()

/** The value of the portfolio on the days it was recorded. The dates keep their real distance. */
export function Trend({ days }: { days: Day[] }) {
  const { ref, width } = useWidth()
  const [over, setOver] = useState<number | null>(null)
  const scale = scaleOf('money', Math.max(...days.map((d) => d.value)), days[0].currency)
  const values = days.map((d) => d.value / scale.step)
  const [least, most] = [Math.min(...values), Math.max(...values)]
  const room = (most - least) * 0.1 || most * 0.02 || 1
  const marks = ticks(Math.max(0, least - room), most + room)
  const [low, high] = [marks[0], marks[marks.length - 1]]
  const box = { left: 64, right: 24, top: 14, bottom: 30, height: 270 }
  const first = time(days[0].day)
  const last = Math.max(time(days[days.length - 1].day), first + 7 * DAY) // a week at least, so one day is not stretched
  const x = (iso: string) => box.left + ((time(iso) - first) / (last - first)) * (width - box.left - box.right)
  const y = (v: number) => box.top + ((high - v) / (high - low)) * (box.height - box.top - box.bottom)
  const step = Math.max(1, Math.ceil((last - first) / DAY / Math.max(2, Math.floor(width / 130))))
  const dates: string[] = []
  for (let t = first; t <= last; t += step * DAY) dates.push(new Date(t).toLocaleDateString('sv-SE'))
  const near = (e: React.PointerEvent<SVGSVGElement>) => {
    const at = e.clientX - e.currentTarget.getBoundingClientRect().left
    setOver(days.reduce((best, d, i) => (Math.abs(x(d.day) - at) < Math.abs(x(days[best].day) - at) ? i : best), 0))
  }
  const now = over === null ? null : days[over]
  const amount = (d: Day) => `${d.currency} ${d.value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
  return (
    <figure className="chart trend">
      <figcaption>Portfolio value <span>{scale.unit}</span></figcaption>
      <div ref={ref} className="plot">
        <svg width={width} height={box.height} role="img" aria-label={days.map((d) => `${day(d.day)}: ${amount(d)}`).join('. ')} onPointerMove={near} onPointerLeave={() => setOver(null)}>
          {marks.map((m) => <g key={m}><line x1={box.left} x2={width - box.right} y1={y(m)} y2={y(m)} className="grid" /><text x={box.left - 10} y={y(m) + 4} textAnchor="end">{neat(m)}</text></g>)}
          {dates.map((d, i) => <text key={d} x={x(d) > width - 60 ? width : x(d)} y={box.height - 6} textAnchor={i === 0 ? 'start' : x(d) > width - 60 ? 'end' : 'middle'}>{day(d)}</text>)}
          {now && <line x1={x(now.day)} x2={x(now.day)} y1={box.top} y2={box.height - box.bottom} className="zero" />}
          <polyline points={days.map((d, i) => `${x(d.day)},${y(values[i])}`).join(' ')} />
          {days.map((d, i) => <circle key={d.day} cx={x(d.day)} cy={y(values[i])} r={days.length > 60 && !d.changed ? 0 : over === i ? 6 : 4} className={d.changed ? 'edited' : undefined} />)}
        </svg>
        {now && <div className="tip" style={{ left: Math.min(x(now.day) + 12, width - 250), top: 8 }}><b>{amount(now)}</b><span>{day(now.day)}, {now.holdings} {now.holdings === 1 ? 'holding' : 'holdings'}</span>
          {now.changed && <span>The number of shares changed since the record before</span>}{now.oldest && time(now.day) - time(now.oldest) > 5 * DAY && <span>Oldest price used: {day(now.oldest)}</span>}</div>}
      </div>
      <p>Recorded since <b>{day(days[0].day)}</b>, once a day when you open this page. There is no value for earlier days or for days without a dot. {days.length === 1 && 'A line appears from the second recorded day. '}A hollow dot is a day on which you changed your shares, so the step is not a gain or a loss.</p>
      {days.length > 1 && <details><summary>Show the recorded values</summary>
        <table className="small-table"><tbody>{[...days].reverse().map((d) => <tr key={d.day}><th scope="row">{day(d.day)}{d.changed && ', shares changed'}</th><td>{amount(d)}</td></tr>)}</tbody></table></details>}
    </figure>
  )
}
