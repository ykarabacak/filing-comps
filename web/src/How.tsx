import { percent } from './format'
import type { Site } from './types'

export function How({ site }: { site: Site }) {
  const mean = (pick: (c: Site['companies'][number]) => number) =>
    Math.round(site.companies.reduce((sum, c) => sum + pick(c), 0) / site.companies.length)
  const pages = mean((c) => c.pages)
  const kept = mean((c) => new Set(Object.values(c.found).flat()).size)
  const best = site.models.find((m) => m.id === site.default)!
  const steps: [string, string, string][] = [
    ['Download', `${pages} pages`, 'The latest 10-K of each company comes from SEC EDGAR once and is saved. After that, everything works without internet.'],
    ['Find the pages', `${kept} pages`, 'Rules score every table by its title and line names, and keep the income statement, balance sheet and cash flow statement. The hidden XBRL tags are removed here, so the AI cannot see the answers.'],
    ['Read', `${Math.round(best.test.seconds_per_report)} seconds`, `${site.default} runs on the laptop through Ollama. For each figure it names the row and column and copies the text. It may answer “not printed”. It does no arithmetic.`],
    ['Check', '4 checks', 'Does the copied text match the cell? Do the units match the heading? Does the statement add up? Do simple keyword rules agree? Anything that fails is flagged for a person.'],
    ['Calculate', `${site.ratios.length} ratios`, 'Ordinary code turns the figures into ratios. The Excel file holds the same ratios as live formulas.'],
    ['Mark', `${best.test.n.toLocaleString('en-US')} figures`, `The company's XBRL data is the answer key. It is used only after the reading is done. This run: ${percent(best.test.accuracy)} right.`],
  ]
  return (
    <div className="page">
      <h1>A {pages}-page report goes in. The AI sees {kept} pages of it.</h1>
      <p className="lead">A whole report is far longer than the text these models were set to read at once on this laptop. So rules find the three financial statements first, and the AI reads only those.</p>
      <ol className="steps">
        {steps.map(([title, figure, text]) => (
          <li key={title}><h2>{title}</h2><b>{figure}</b><p>{text}</p></li>
        ))}
      </ol>
      <section className="split">
        <div>
          <h2>Why run it locally</h2>
          <p>Deal documents are often confidential. Here the model runs on the machine that holds the file, so nothing is sent to an AI company. There is no fee per page, and the same model file gives the same setup next year.</p>
        </div>
        <div>
          <h2>What it cannot do yet</h2>
          <ul>
            <li>Banks and insurers. Their statements have a different shape.</li>
            <li>Scanned PDFs, which are pictures without text. It refuses them and says so.</li>
            <li>Figures that appear only in the notes, such as Apple's interest expense.</li>
            <li>PDF reports were tested on only a few Turkish companies. That score is on the PDF reports page, not here. Other countries and private company accounts have not been tested.</li>
            <li>Operating leases, minority interests and preferred shares are left out of net debt and enterprise value.</li>
            <li>Company years end in different months and are not aligned.</li>
            <li>Adjusted figures. It copies what the statement prints and does not correct one-off items.</li>
          </ul>
        </div>
      </section>
      <section>
        <h2>What makes the test fair</h2>
        <ul>
          <li>Every model got the same pages, the same prompt, temperature 0 and a fixed seed.</li>
          <li>The prompt was written on 6 other companies. It was frozen before any model read the {site.companies.length} test companies. Its fingerprint, <code>{site.fingerprint}</code>, is stored in every run. The separate answer key was last changed before those runs too, but there is no public record that proves it.</li>
          <li>The page finder and answer key were checked and corrected on all {site.companies.length + 6} companies before any model read the test companies, so errors in the key would not count against a model.</li>
          <li>Saying “not printed” when a line does exist counts as a mistake. So does inventing a line that does not.</li>
          <li>Rules with no AI compete on the same terms, because a model is only worth running if it beats them.</li>
        </ul>
      </section>
    </div>
  )
}
