import { useState } from 'react'
import { exact, percent } from './format'
import type { Pick, Site, Year } from './types'

export function Accuracy({ site, open }: { site: Site; open: (p: Pick) => void }) {
  const [model, setModel] = useState(site.default)
  const name = (id: string) => (id === site.baseline ? 'Keyword rules, no AI' : id)
  const chosen = site.models.find((m) => m.id === model)!.test
  const main = site.models.find((m) => m.id === site.default)!.test
  const rules = site.models.find((m) => m.id === site.baseline)!.test
  const versus = site.versus_baseline.find((v) => v.a === site.default)!
  const low = Math.floor(Math.min(...site.models.map((m) => m.test.low)) * 20) / 20
  const at = (x: number) => `${((x - low) / (1 - low)) * 100}%`
  const ticks = Array.from({ length: Math.round((1 - low) / 0.05) + 1 }, (_, i) => low + i * 0.05)
  const clear = versus.low > 0 ? 'The gap is larger than chance would explain.' : versus.high < 0
    ? 'The rules are ahead by more than chance would explain.'
    : 'With 20 companies, that gap could still be chance.'

  const mistakes = site.companies.flatMap((c) =>
    (['current', 'prior'] as Year[]).flatMap((year) =>
      site.metrics.filter((m) => site.readings[model][c.ticker][year][m.key].m !== 'correct')
        .map((m) => ({ c, year, m, r: site.readings[model][c.ticker][year][m.key] }))))

  return (
    <div className="page">
      <h1>{site.default} got {percent(main.accuracy)} right. Simple rules without AI got {percent(rules.accuracy)}.</h1>
      <p className="lead">
        Every reader got the same pages from the same {site.companies.length} companies, {main.n.toLocaleString('en-US')} figures
        in total: {site.metrics.length} lines for two years. The answer key is the XBRL data each company files with the SEC. The prompt was
        written on six other companies.
      </p>

      <section>
        <h2>Share of figures right</h2>
        <div className="plot">
          <div className="axis" aria-hidden="true">
            <span /><div>{ticks.map((t) => <i key={t} style={{ left: at(t) }}>{Math.round(t * 100)}%</i>)}</div><span />
          </div>
          {site.models.map(({ id, test }) => (
            <div className="lane" key={id} title={`${test.correct} of ${test.n} right. Wrong ${test.wrong}, missed ${test.missed}, made up ${test.made_up}.`}>
              <span className={id === site.default ? 'name strong' : 'name'}>{name(id)}</span>
              <div className="track">
                <b className="range" style={{ left: at(test.low), right: `calc(100% - ${at(test.high)})` }} />
                <b className={id === site.baseline ? 'dot hollow' : 'dot'} style={{ left: at(test.accuracy) }} />
              </div>
              <span className="score">{percent(test.accuracy)}</span>
            </div>
          ))}
        </div>
        <p className="note">
          The line is a 95% range, found by resampling companies. {site.default} is {Math.abs(versus.difference * 100).toFixed(1)} points{' '}
          {versus.difference >= 0 ? 'ahead of' : 'behind'} the rules (range {(versus.low * 100).toFixed(1)} to {(versus.high * 100).toFixed(1)}). {clear}
        </p>
      </section>

      <section className="split">
        <div>
          <h2>The checks find most mistakes without the answer key</h2>
          <p className="big">{main.errors_flagged} of {main.errors}</p>
          <p>
            mistakes by {site.default} were flagged for a person to look at. The checks test whether the copied text matches its
            cell, whether the statement adds up, and whether the keyword rules agree. They flagged {main.flagged} of {main.n.toLocaleString('en-US')} figures.
            Among the rest, {percent(main.unflagged_accuracy)} were right.
          </p>
        </div>
        <div>
          <h2>What was not tested</h2>
          <p>
            Three more models were planned. The laptop ran hot, so the test was stopped. granite4.2:8b had read 10 of the 20
            companies, all in technology, so it gets no score here. ministral-3:8b and qwen3.5:4b read none of them.
          </p>
          <p>
            {site.memory
              ? `With every digit replaced by a random one, ${site.memory.model} still copied ${percent(site.memory.read_the_page)} correctly, and gave the real figure from memory ${site.memory.recited} times in ${site.memory.n}.`
              : 'A test for memorised answers, which replaces every digit with a random one, is written but has not been run. These are famous companies, so a model may have seen some of their figures in training. One sign that it reads: Costco and Qualcomm filed in October and November 2026, after the date in the model file\'s name (27 September 2026), and gemma4:12b read both without a mistake.'}
          </p>
        </div>
      </section>

      <section>
        <h2>What went wrong, and how fast each one is</h2>
        <div className="scroll">
          <table className="grid">
            <thead>
              <tr><th scope="col">Reader</th><th scope="col">Wrong number</th><th scope="col">Missed a line</th><th scope="col">Made up a line</th>
                <th scope="col">Cited the right cell</th><th scope="col">Seconds per report</th><th scope="col">Download</th></tr>
            </thead>
            <tbody>
              {site.models.map(({ id, test, size_gb }) => (
                <tr key={id}><th scope="row">{name(id)}</th><td>{test.wrong}</td><td>{test.missed}</td><td>{test.made_up}</td>
                  <td>{percent(test.citation_accuracy)}</td><td>{test.seconds_per_report < 1 ? 'under 1' : Math.round(test.seconds_per_report)}</td>
                  <td>{size_gb ? `${size_gb} GB` : 'none'}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="note">Measured on a MacBook with an M3 Pro and 18 GB of memory. “Cited the right cell” counts only figures that were right.</p>
      </section>

      <section>
        <h2>Which figures are hard</h2>
        <div className="scroll">
          <table className="grid heat">
            <thead><tr><th scope="col">Figure</th>{site.models.map((m) => <th key={m.id} scope="col">{m.id === site.baseline ? 'Rules' : m.id}</th>)}</tr></thead>
            <tbody>
              {site.metrics.map((m) => (
                <tr key={m.key}><th scope="row">{m.label}</th>
                  {site.models.map(({ id, test }) => {
                    const x = test.by_metric[m.key]
                    return <td key={id} style={{ '--miss': `${Math.min(1, (1 - x) * 2) * 100}%` } as React.CSSProperties}>{Math.round(x * 100)}%</td>
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section>
        <h2>Every mistake, open to inspection</h2>
        <label className="field">Reader{' '}
          <select id="mistakes" value={model} onChange={(e) => setModel(e.target.value)}>
            {site.models.map((m) => <option key={m.id} value={m.id}>{name(m.id)}</option>)}
          </select>
        </label>
        <p>{name(model)} made {chosen.errors} mistakes in {chosen.n.toLocaleString('en-US')} figures.</p>
        <div className="scroll">
          <table className="grid mistakes">
            <thead><tr><th scope="col">Company</th><th scope="col">Figure</th><th scope="col">Reader said</th><th scope="col">Filing says</th><th scope="col">Flagged</th></tr></thead>
            <tbody>
              {mistakes.map(({ c, year, m, r }) => (
                <tr key={c.ticker + m.key + year}>
                  <th scope="row">{model === site.default
                    ? <button onClick={() => open({ ticker: c.ticker, key: m.key, year })}>{c.name}</button> : c.name}</th>
                  <td>{m.label}{year === 'prior' && ', year before'}</td><td>{exact(r.v, m.kind)}</td><td>{exact(r.k, m.kind)}</td>
                  <td>{r.f?.length ? 'Yes' : 'No'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}
