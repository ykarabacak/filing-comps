# Excel import test artifacts

These files are a standalone black-box test-authoring package, separate from product code and implementation notes.

- [Black-box behavior spec](black-box-behavior-spec.md): documented current behavior, then observable redesign expectations.
- [Automated cases](automated-cases.feature): isolated Gherkin scenarios intended for binding to the future user-facing app. No product selectors or test adapter are specified by current user-facing documentation.
- [Moderator task script](moderator-task-script.md): future moderated tasks and observation notes.
- [Synthetic workbook](workbooks/portfolio_review_cases.xlsx) and [fixture map](workbooks/README.md).

No tests or participant sessions were run. The scenarios intentionally expose unspecified behavior instead of assuming undocumented import rules.
