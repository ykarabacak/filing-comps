# filing-comps

**Search a company, choose a few, and get a comparison table and an Excel file. Click a number to see it highlighted in the company's own statement.**

![Agilent's figures over five years. Operating margin is selected, and its two numbers are highlighted in the table and in the company's own statement beside it](docs/images/tool.png)

It has two parts:

1. **The tool.** Official numbers of the companies that file accounts with the US regulator, the SEC. No AI. It runs on your laptop.
2. **A separate experiment: the PDF reader.** <img src="docs/images/read-by-ai.svg" alt="" height="16"> **Read by AI.** How well a local AI model reads annual reports that carry no data. It is not used in the tool, and its scores are unchanged. [Jump to it](#test-of-the-pdf-reader).

## Open it

On a Mac, double-click **`Open filing-comps.command`**. The first time, it asks for a contact address, because the SEC wants one with automatic downloads. It is saved only on your computer, in `~/.filing-comps`.

In a terminal: `uv run filing-comps open`. You need [uv](https://docs.astral.sh/uv/) and [Node.js](https://nodejs.org) 22 or newer.

## What it does

| Page | What you get |
|---|---|
| Search | About 18,000 companies, by name or ticker. About 7,900 have a ticker today |
| Company | 23 lines and 9 ratios, by year and by quarter, back to about 2009. Click one to see its place in the statement, its formula and its definition |
| Compare | Up to 12 companies side by side for an exact fiscal year or quarter, with a warning when a comparison is unfair |
| Excel list | Give a file with names or tickers. Get the same file back, filled in, with links and live formulas. If a name is unclear, it asks |
| Portfolio | The first page. Holdings typed in or read from Excel, with price, today's range, gain, P/E and value over time |

## Where a number comes from

Click a figure, and the statement the company filed appears beside the table, with the same number highlighted and labelled. Click a ratio, and every number in its formula is highlighted, in the same colours everywhere. A button opens the original filing.

A place is shown only when the official name of the line, the period and the amount all agree. If they do not, the page says that the exact line cannot be shown, and why. This happens mostly with numbers from the notes, such as dividends per share.

## Portfolio

![The portfolio page with invented holdings, prices and history](docs/images/portfolio.png)

Prices are not in filings. They come from [Finnhub](https://finnhub.io), with your own free personal key, and refresh once a minute while the page is open. The page shows the time of the last trade. Only ticker symbols are sent, never your number of shares. Without a key you can type prices yourself.

**From Excel.** Upload an .xlsx or .csv file with a ticker or name, the number of shares and, if you have it, the average cost. You see how each row was understood, correct it, and confirm before anything changes. Unclear numbers such as 1.250 are asked, not guessed. Two files to try are in [samples](samples), with invented holdings.

**Value over time.** One value a day, recorded when the page is open and all prices are current. The past is not filled in. Amounts in different currencies are never added together.

**Encryption.** Your holdings, their history, the saved prices and the price key are encrypted in `~/.filing-comps` with the [cryptography](https://cryptography.io) library. The key is in the macOS Keychain. A recovery password, shown once, opens a backup on another Mac.

- It protects a copied folder, a lost backup and a stolen disk.
- It does not protect against someone who uses your Mac while you are logged in, programs under your account, or whoever manages the Mac. The companies you looked up and your SEC contact address are not encrypted.
- Without the Keychain and without the recovery password, nobody can open the data.

## Definitions and digits

- **Reported figures** use the official text of the US GAAP taxonomy (FASB) or the IFRS taxonomy, for the exact label the company filed. A few labels have no official text. Then the tool shows its own short explanation.
- **Ratios** use published definitions, each with a link: OpenStax *Principles of Finance* and *Principles of Financial Accounting*, Aswath Damodaran (NYU Stern), the SEC staff on free cash flow, and the Corporate Finance Institute on net debt.
- **Return on equity** divides by the average of opening and closing equity, as the textbook does. Some websites use closing equity only, so their figure differs.
- **Amounts** keep the digits of the filing, for example 47,941 in millions. Ratios have two decimals.

## Always the newest filing

When you open a company, the tool asks the SEC if there is something new. If there is a new report, it adds the numbers and tells you. The page shows the name and date of the last filing, and of the last report with numbers. It asks at most once in five minutes for each company.

Without internet you see the saved numbers, with the day they were saved and how old they are. The Excel file says it too. A company you never opened needs internet the first time.

## Official numbers only

A number is filed by the company, or it is calculated from filed numbers and shows its formula. If there is no number, the tool says which kind of nothing it is:

| It says | It means |
|---|---|
| not reported | We read the statement, and it has no such line |
| not confirmed | Something may be it, but we are not sure. We show what we saw |
| not found | We could not check |
| not shown | The ratio would mislead here, for example interest cover of a bank |

If the company changed a number later, you see every version. There is no fourth quarter report in the US, so the tool subtracts the first nine months from the year and marks it. It refuses when the company has changed the earlier part.

## How often is it right?

Checked against the filed documents of 46 random companies, including small and unusual ones. This is the second sample, on the first try, before any of its mistakes were fixed (24 companies, 23 lines each):

| | |
|---|---:|
| Right number | 342 |
| Right: "not reported" | 152 |
| **Wrong number** | **10** |
| **Said "not reported", but it is in the report** | **1** |
| Missing: "not confirmed" or "not found" | 20 |
| Other: from the notes, too careful, or not judged | 27 |

So 97% of the numbers it showed for these lines were right (342 of 352). Six of the ten wrong ones came from one company that marked its own balance sheet in the wrong unit. All were then fixed, but a score after fixing is not a fair test. [Method, both samples and the causes](data/tool_check/README.md).

## What it cannot do

- Only companies that file with the SEC. That includes many foreign ones, but not most of Europe or Türkiye.
- Debt, dividends and capital spending are often "not confirmed" at smaller and foreign companies, because they use their own names for these lines.
- Banks, insurers and funds have fewer lines, because their statements look different.
- Some companies file together with their parent. Then the numbers can be old, and the page says so.
- There is no price history of a share. The portfolio value is recorded from the first day you open the page, and only on days you open it.
- Currencies are not converted.
- Funds and ETFs have no figures here, because they file no company accounts.
- Mistakes that a company makes in its own data can still get through.

---

# Test of the PDF reader

<img src="docs/images/read-by-ai.svg" alt="" height="16"> **Read by AI.** A separate experiment, not part of the tool above. Open it with `uv run filing-comps site`.

**A local AI model reads companies' annual reports and builds a comparison table. Click any number to see the cell it was copied from.**

![Comparison table with one figure selected and its source shown beside it](docs/images/compare.png)

It runs on a laptop with [Ollama](https://ollama.com). No document is sent to an AI company, and there is no fee per page.

## Results on US filings

Two models and one set of keyword rules read the latest 10-K of 20 companies: 1,000 figures each (25 lines, two years). The answer key is the XBRL data that each company files with the SEC.

| Reader | Right | 95% range | Wrong number | Missed a line | Made up a line | Seconds per report |
|---|---:|---:|---:|---:|---:|---:|
| **gemma4:12b** | **98.9%** | 97.9 to 99.7% | 3 | 6 | 2 | 108 |
| qwen3.5:9b | 91.6% | 86.8 to 95.4% | 40 | 42 | 2 | 76 |
| Keyword rules, no AI | 91.4% | 89.1 to 93.6% | 38 | 42 | 6 | under 1 |

- **gemma4:12b beats the rules** by 7.5 points (95% range 5.0 to 9.8).
- **qwen3.5:9b does not.** Its lead is 0.2 points (range -4.5 to 4.1). It scored 96.7% on the practice companies, so the small practice set made it look better than it is.
- **"Not printed" is not an easy win.** On the 938 figures that are printed, gemma scored 99.0%. On the 62 that are not, 96.8%.
- **The automatic checks caught 7 of gemma's 11 mistakes** without seeing the answers. They flagged 49 figures in total, so 42 flags were false alarms. Of the 951 figures they did not flag, 99.6% were right.

### Models that are not in the table

Five models were planned. The laptop ran hot, so the test was stopped before it finished.

- **granite4.2:8b was stopped halfway**, after 10 of the 20 companies. Those 10 are all semiconductor and software companies, so a score would not be comparable. None is given.
- **ministral-3:8b and qwen3.5:4b were not tested** on the 20 companies. They read only the 6 practice companies.

The unfinished runs are still in `data/runs`.

### What the best model got wrong

| Company | Mistake | Flagged |
|---|---|---|
| Keurig Dr Pepper | Missed short-term and long-term debt, both years | Yes |
| PepsiCo | Missed inventory, both years. The report prints the total with no label | No |
| Intel | Took "Interest and other, net" as interest expense, both years | No |
| Walmart | Took net interest instead of interest on debt, both years | Yes |
| Oracle | Took net income after preferred dividends | Yes |

The Walmart and Oracle answers are real lines in the report, and an analyst could argue for them. They still count as mistakes, because the answer key was fixed before the test.

qwen3.5:9b had two main problems. It read "millions" of shares as thousands for 10 companies, and the checks flagged every case. It also returned nothing for Walmart's income statement and Microsoft's cash flow statement.

## PDF reports: Turkish companies

US filings carry their numbers as data. Most documents do not, so the tool also reads PDFs. You add a file and get the same kind of table, with ratios. A click shows a picture of the page with the line marked on it.

This is a separate test with a separate score. gemma4:12b and the keyword rules read the 2025 reports of BİM, Migros, Ford Otosan, Turkcell and Turkish Airlines: 300 figures (30 lines, two years, five companies).

| Reader | Right | 95% range | Wrong number | Missed a line | Made up a line | Mistakes flagged | Seconds per report |
|---|---:|---:|---:|---:|---:|---:|---:|
| gemma4:12b | 95.3% (286) | 93.3 to 98.0% | 12 | 0 | 2 | 14 of 14 | 190 |
| Keyword rules, no AI | 95.3% (286) | 92.0 to 98.0% | 6 | 8 | 0 | 0 of 14 | under 1 |

- **The model did not beat the rules here.** They got the same number right, on different lines. The rules were written with these reports open, which helps them.
- **Together they are more useful than either one.** The checks compare the two. They flagged all 14 of the model's mistakes and 32 right figures. The 254 figures without a flag were all right. That is five reports, so do not expect it every time.
- **Every right figure pointed to the right page.**

What the model got wrong, each for both years:

| Company | Mistake |
|---|---|
| BİM | Operating cash flow: took an earlier subtotal with almost the same name |
| Ford Otosan | Operating cash flow: took the subtotal before tax |
| Ford Otosan | Short-term investments: took the long-term ones. The report has no short-term line |
| Migros | Short-term debt and long-term debt: added the leases to a line that already contains them |
| Turkcell | Operating profit: took the profit after investment income |
| Turkcell | Earnings per share: took continuing operations and not the total |

### What was adjusted after seeing the test reports

| Part | Adjusted after the test reports were seen? |
|---|---|
| Page finder and table reader | **Yes.** They were written and corrected on the five test reports and the two practice reports, until every answer could be found |
| Prompt | **Yes, before the test.** The questions were written after the test reports had been opened to prepare the answers. Two questions were then improved because of mistakes on a practice report |
| Keyword rules | **Yes, before the test.** They were written after the reports had been opened, then corrected on the practice reports. Their test score was seen before the final version, but no rule was changed because of it |
| Any of these, or the answer key, after the model had read a test report | **No.** Each saved run stores a fingerprint of what the model received and of the answer key |

So the score shows how well the reading step works on layouts the code already knows. Expect less on a new report. As a check on the page finder, eight more reports were tried. On the first try, three were read in full. Four stopped with a message, apparently because they leave out the full statements. **One, Coca-Cola İçecek, lost half its rows without a warning.** That is now fixed, and a statement that looks incomplete is flagged. The other figures in these eight reports were not marked.

### Where the answers come from

The answers were typed from the PDFs, by the AI coding assistant that helped build this, before any model read the reports. They were compared with the figures the companies filed on KAP, the Turkish disclosure site. All matched except two earnings-per-share lines, which were checked against the PDF again. **A person checked 12 of the answers by hand** before the test: 12 lines, each for two years, chosen because they are easy to get wrong. All 12 were right.

### What works and what does not

| Works | Does not work |
|---|---|
| Turkish number formats such as 1.234,5 and (1.234) | Scanned PDFs. They are refused with a message, not guessed at |
| Lira, thousands and millions, read from the heading | Annual reports that leave out the full statements. Use the separate financial report. For BİM, the test used that one |
| Inflation-adjusted accounts (TMS 29). Both years come from the same report, so growth is after inflation | Comparing an adjusted company with one that is not adjusted, such as Turkish Airlines. The table marks which is which |
| Two report pages printed side by side on one sheet | Banks and insurers, figures in the notes, and other languages |

Two more things to know. For listed Turkish companies, KAP already has these numbers as data, and that is the better source. The PDF reader is for companies that are not there, and those have not been tested. Also, debt includes leases here, unlike in the US table, so do not compare the two.

## How it works

1. **Download** the 10-K from SEC EDGAR, once.
2. **Find the pages.** Rules pick the three financial statements: about 3 pages out of 102. The XBRL tags are removed, so the model cannot see the answers.
3. **Read.** The model names a row and column for each figure and copies the text. It can answer "not printed". It does no arithmetic.
4. **Check.** Does the text match the cell? Do the units match? Does the statement add up? Do the keyword rules agree?
5. **Calculate** 16 ratios in ordinary code. Two extra lines, separate amortization and short-term investments, are read by a rule and shown as such. They are not part of the score.
6. **Mark** every figure against the XBRL data.

For US filings, the XBRL data is already the better source. It is used here as an exam paper: test where the answers are known, to learn how far to trust the method on documents that have no tags.

## Is the test fair?

- The prompt and settings were written on 6 practice companies and frozen before any model read the 20 test companies. A fingerprint of them is stored in every run. The fingerprint does not cover the answer key, and there is no public record of the order of work.
- The displayed model was chosen on the practice companies, before the test results were seen.
- The page finder and answer key were checked and corrected on all 26 companies before the test. So the result measures the reading step. It does not show how well the page finder works on a new company.
- The keyword rules are simple on purpose. A longer list of patterns would score higher, so 7.5 points is the lead over simple rules, not over the best possible rules.
- Both models got the same pages, prompt, temperature (0) and seed.
- The range comes from resampling whole companies, because mistakes come in groups.

## Limits

- Twenty large US companies, one report each. No banks or insurers.
- The results at the top are for HTML 10-K filings only. PDFs have their own score and limits, above. Private company accounts are untested.
- It reads the three statements and not the notes, so figures found only in the notes are missing. One example is amortization at Constellation Brands.
- These are famous companies, and a model may remember some figures from training. `filing-comps memory` tests this by replacing every digit with a random one. **It has not been run yet.** One sign that gemma reads: Costco and Qualcomm filed in October and November 2026, after the date in the model file's name (27 September 2026), and it got all 50 of their latest-year figures right.
- The rules for the two extra lines were written on these companies. They may miss a line at a new one.
- Net debt leaves out operating leases and long-term investments. Enterprise value also leaves out minority interests and preferred shares, which matters for Intel, Walmart, Coca-Cola and Oracle.
- Some companies print only net interest, so interest cover is not fully comparable. Nothing is adjusted for one-off items, and fiscal years end in different months.
- Return on invested capital is left empty when the tax rate is below 0% or above 50%, as at AMD, Intel and Qualcomm.

## Run it

You need [uv](https://docs.astral.sh/uv/) and [Node.js](https://nodejs.org) 22 or newer. This opens the saved results, with no AI and no reports to download:

```bash
cd web && npm install && npm run build && cd ..
uv run filing-comps site
```

To read a report yourself, you need Ollama and about 8 GB for the model. The SEC asks for a contact address with each download:

```bash
ollama pull gemma4:12b
export SEC_CONTACT=you@example.com
uv run filing-comps read KO --fresh
```

Put `uv run` before each command. The last three need the reports, so run `fetch` first.

| Command | What it does |
|---|---|
| `filing-comps fetch` | Download the 26 reports used in the study, about 180 MB. Later reports are not mixed in |
| `filing-comps read KO` | Show one company with sources. `--fresh` asks the model again and leaves the saved run alone |
| `filing-comps run` | Read any test report that has no saved run. All of them take about an hour, and the laptop gets hot |
| `filing-comps results` | Print the accuracy table |
| `filing-comps export` | Rebuild the website data and Excel file |

For PDF reports. The first command needs no download, only your file:

| Command | What it does |
|---|---|
| `filing-comps pdf add report.pdf --name "Company"` | Read your own PDF, about 3 minutes. Shows the table and adds it to the website on your machine. `--model rules` skips the AI. `--pages 130-135` says where the statements are |
| `filing-comps pdf fetch` | Download the seven Turkish reports, about 42 MB |
| `filing-comps pdf run` | Read any of them that has no saved run |
| `filing-comps pdf results` | Print the Turkish score |
| `filing-comps pdf export` | Rebuild the page pictures and data for the PDF reports page |

Tests: `uv run pytest`. The tests on real filings are skipped until the reports are downloaded.

## What is in the box

- `src/filing_comps/tool`: the tool. It has its own small server, only for your computer
- `web/src/tool`: the pages of the tool
- `samples`: two example portfolio files
- `data/tool_check`: how the tool was checked, with every expected answer
- `src/filing_comps`: the rest is the pipeline of the PDF reader test
- `web/proof.html`: the website of that test, which is static and needs no server
- `web/public/filing-comps.xlsx`: the Excel file, with live ratio formulas and a link behind every figure
- `data/runs`: every answer the models gave, unedited
- `src/filing_comps/pdf`: the part for Turkish PDFs
- `data/pdf`: the Turkish answer key, the list of reports and every answer the model gave

Built with an AI coding assistant. Data from public SEC filings and public reports of Turkish companies. This is a research demo and not investment advice. MIT license.
