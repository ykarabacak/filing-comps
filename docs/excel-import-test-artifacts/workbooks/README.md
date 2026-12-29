# Synthetic workbook fixture

`portfolio_review_cases.xlsx` is generated locally for black-box import testing. It contains invented company-like rows only. It has multiple sheet layouts, ambiguous values, a blank required field, a formula without a cached result, and unrelated tabs. The fixture is not an answer about how the product currently behaves; see the behavior spec for documented product behavior and undefined expectations.

## Fixture map

| Sheet | Contents | Expected evidence |
|---|---|---|
| Instructions | Unrelated explanatory text | Must not become a holding |
| Holdings Table | Column headers and rows | `A2:C2` is the complete row; `A3:C3` has blank shares; `C4` is `=10*2` with no cached result |
| Positions Form | One holding as label/value pairs | Ticker at `B2`, shares at `B3`, cost at `B4`; layout differs from a table |
| Needs Review | Vague headers, `1.250`, and `1,234` | Both number strings can mean different values by locale and must be unresolved until the user chooses meaning/mapping |
| Quarterly Metrics | Unrelated numeric table | Must not become a holding |

All company names, tickers, figures, and labels are synthetic.
