Feature: Review a multi-sheet portfolio workbook before import
  The cases use workbooks/portfolio_review_cases.xlsx. Each scenario starts
  with a fresh empty test portfolio and a fresh copy of the workbook. Tests
  observe only the user-facing preview, source-workbook view, and portfolio.

  Background:
    Given the portfolio contains no holdings
    And I choose "workbooks/portfolio_review_cases.xlsx" for import

  Scenario: Recognize separate tabular and form-style layouts with provenance
    When the workbook is analyzed
    Then the app identifies the "Holdings Table" data at A1:C3
    And it identifies the "Positions Form" data at A1:B5
    And every proposed ticker, share count, and cost has a sheet and cell source
    And selecting each proposed value highlights its cited source cell
    And the source view identifies the workbook and selected sheet
    And the portfolio remains empty

  Scenario: Ask before interpreting unclear headers and ambiguous numbers
    When the workbook is analyzed
    Then "Needs Review" is not silently accepted as a confirmed mapping
    And the app asks what "Security", "Qty?", and "Basis" mean or leaves them unresolved
    And the values "1.250" at "Needs Review!B2" and "1,234" at "Needs Review!C2" have no silently selected numeric meaning
    And the portfolio remains empty
    When I choose the meaning that gives 1250 shares
    And I choose the meaning that gives 1234 for average cost
    And I map "Security" to ticker, "Qty?" to shares, and "Basis" to average cost
    Then the final preview shows 1250 shares with source "Needs Review!B2"
    And it shows average cost 1234 with source "Needs Review!C2"
    And the proposed plan reflects all three selected mappings
    And the portfolio remains empty

  Scenario: Keep a row with missing required shares unresolved
    When the workbook is analyzed
    Then the row sourced from "Holdings Table!A3:C3" reports that shares are missing
    And it is not silently planned as zero shares or imported as a complete holding
    And the portfolio remains empty

  Scenario: Do not invent a value for a formula without a cached result
    When the workbook is analyzed
    Then the formula at "Holdings Table!C4" is identified as a formula without a usable cached result
    And no numeric average cost is silently shown for that cell
    And the user can leave the cost unresolved or provide a value explicitly
    And the portfolio remains empty

  Scenario: Ignore unrelated tabs unless the user explicitly selects them
    When the workbook is analyzed
    Then "Instructions" and "Quarterly Metrics" are recognizable as unrelated to the holdings preview
    And values from those sheets do not appear as proposed holdings
    And the portfolio remains empty

  Scenario: Apply user edits only to the reviewed plan
    Given I corrected the ambiguous number and header mappings
    And I changed the first holding's ticker in the preview to "MSFT"
    When I review the final preview
    Then the proposed plan shows the edited ticker and resolved values
    And each unchanged value still has its correct source sheet and cell
    And no portfolio change has happened before confirmation
    When I confirm the reviewed plan
    Then the portfolio matches the final preview and plan
    And the original workbook is still available to open and review

  Scenario: Preserve the original workbook during review and after confirmation
    When I open the source-workbook view and navigate between sheets
    Then the workbook's original sheet names, cell contents, and visible layout remain reviewable
    And preview edits do not alter the workbook's original cells
    When I confirm the reviewed plan
    Then the original workbook remains available to review
