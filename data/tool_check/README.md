# How the tool was checked

Two random samples of companies that file with the SEC: 46 in all, large and small, with foreign companies, banks, insurers, property companies and empty shells. For each one, 23 lines of its latest full year.

1. The companies were drawn by a random seed.
2. The expected answers were typed from the statements in the filed document, before the tool was run on that company. An AI assistant did this, not a person.
3. The tool was run once and marked by a script (`mark.py`). That is the first try. Then the mistakes were fixed.

| First try | Sample 1 (22 companies) | Sample 2 (24 companies) |
|---|---:|---:|
| Right number | 312 | 342 |
| Right: "not reported" | 113 | 152 |
| **Wrong number** | **11** | **10** |
| **Said "not reported", but it is in the report** | **2** | **1** |
| Missing: said "not confirmed" or "not found" | 10 | 20 |
| Number from the notes, not on the statement | 8 | 7 |
| Said "not confirmed" where there is no line | 6 | 11 |
| The company changed the number in a later report | 1 | 0 |
| Not judged: only in the notes, or one number per share class | 20 | 9 |
| No answer: the SEC could not deliver a page | 23 (one company) | 0 |

The marking script calls one number in sample 1 wrong that is a later correction by the company, and one in sample 2 right that was wrong (Viemed's net profit). Both are corrected in this table, so it differs by one from the raw files.

After the fixes no number was wrong for 45 of the 46 companies. The other one, Boston Properties LP, files together with its parent. The tool has only its old numbers and says so. **The score after the fixes is not a fair test**, because the rules were corrected on these same companies. Expect the first-try score of sample 2 on a new company, or a little better.

**Why numbers were wrong in sample 2:** one company marked its own balance sheet in the wrong unit (6), a part was taken for the total (2), the whole group's loss was shown and not the owners' part (1), and a rounded number from a letter to shareholders replaced the one in the report (1).

**Why numbers are missing:** the company used a name of its own for the line, most often for debt, dividends or capital spending. The tool then shows the lines it saw, without choosing.

**Older years and quarters.** For 68 random older periods of 34 companies, 1,070 filed or calculated-from numbers were searched for in the filed document. 1,061 were there. The other 9 were looked up by hand: 8 are in another part of the filings, and 1 (a dividend of 0.50 at Jackson Financial) was not found. This check is weaker: it shows that the number is in the report, not that it is on the right line.

**After these checks, one rule was added:** if the statement prints a number in parts and all the parts add up exactly to the filed total, the total is accepted. Neither sample changed. At one large airline it confirmed 13 more yearly numbers.

`sample_*_after_fixes.txt` lists what is still open.
