# Excel portfolio import: black-box behavior spec

## Product behavior documented today

The user-facing documentation says that portfolio import accepts `.xlsx` and `.csv` files containing a ticker or company name, share count, and optional average cost. The user sees how each row was understood, can correct it, and confirms before anything changes. Ambiguous numbers such as `1.250` are presented as questions instead of being guessed. Documentation does not define workbook sheet selection, source-cell display, formulas, missing required values, or source-file retention.

## Redesign behavior to verify

1. After selecting a workbook, the user can identify which sheets and ranges were considered. A built-in interpretation preview is shown beside a recognizable view of the original workbook.
2. Every interpreted value links to its source sheet and cell. Selecting a value highlights the corresponding source cell; the highlighted cell contains the value used by the preview.
3. Unclear headers, ambiguous numeric formats, missing required fields, and formulas without cached results are raised as explicit questions or unresolved items. The app does not silently choose a sheet, header, locale, value, or formula result when the evidence is insufficient.
4. The user can correct a mapping/value or select an answer to each question. The preview and proposed import plan immediately reflect those choices, while keeping the source location visible.
5. Before the user confirms, the proposed import can be reviewed and no portfolio change has occurred. Confirmation applies only the reviewed plan.
6. The original workbook remains available to reopen or review after import preparation and after confirmation.

## Observable checks

Use UI state and portfolio state as evidence. A preview row must expose an exact workbook source (sheet plus cell/range); a screenshot or visual assertion can verify the selection highlight. Compare portfolio contents before import, while questions remain, after edits, and after confirmation. Verify that the selected source workbook can still be opened after each stage.

## Limits and undecided behavior

The README and existing user-facing test script do not define the redesign behaviors above. In particular, policy for combining sheets, duplicate holdings, blank cells, formula recalculation, formula errors, hidden sheets, merged cells, date/currency formats, and whether the app copies or retains the uploaded original is unspecified. Scenarios below assert only the named synthetic workbook facts and the redesign requirements; they do not establish those wider rules.
