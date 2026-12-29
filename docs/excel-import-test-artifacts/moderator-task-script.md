# Moderator task script: multi-sheet Excel import

**Purpose:** Observe whether a first-time user can identify, verify, resolve, and review a portfolio import from a workbook with several tabs. This is a script for a future moderated session, not a session to run while authoring the artifacts.

**Estimated time:** 25–35 minutes. **Participant:** Someone comfortable with spreadsheets and portfolio/company data, unfamiliar with the redesigned importer.

## Setup

- Use a test account with an empty portfolio and a copy of `workbooks/portfolio_review_cases.xlsx`.
- Ensure the source workbook can be opened in the app’s source view. Have a desktop spreadsheet app available only if the participant wants to inspect the original file separately.
- Prepare a way to record screen and notes under the study’s usual consent process. Do not use real holdings or personal workbooks.
- Record portfolio contents before the session. Do not preselect sheets or resolve any prompts.

## Opening script

“We’re looking at how this import experience works, not testing you. Please say what you’re thinking: what you expect, what you’re looking for, and what seems unclear. I’ll try not to guide you. You can stop at any time. The file contains invented data. Any questions before we begin?”

## Task 1: Inspect the workbook and decide what belongs in the import

**Say:** “This workbook has information on several tabs. Prepare the holdings you think belong in the portfolio. Please show me how you decide what to include, and where the information came from.”

**Observe:** Which sheets/ranges are noticed, whether the user can see preview and source together, whether selections highlight exact source cells, and whether unrelated tabs cause confusion. Do not tell the participant which tabs are relevant.

**Ask after task:** “How did you decide these were holdings?” “Can you show me where one proposed value came from?” “Was there any value you expected to see but could not verify?”

## Task 2: Resolve uncertainty

**Say:** “Please continue until you reach a result you would be comfortable reviewing. Tell me what you think the unclear row and number mean, and what you would do with them.”

**Observe:** Whether vague headers, `1.250`, the missing share count, and the formula are clearly called out; whether the user interprets a prompt as a choice versus a guessed answer; whether they can leave an item unresolved; and whether edits update the preview and plan. Do not explain locale conventions or intended mappings.

**Ask after task:** “Which answers felt certain, and which were assumptions?” “What does this number mean in the preview?” “How would you change your mind if your interpretation were wrong?”

## Task 3: Review before applying

**Say:** “Imagine you are about to use this portfolio. Review the proposed result and decide whether you would apply it. Please stop before the final action if you are not ready, and explain what you expect that action to do.”

**Observe:** Whether the user can see the complete final plan, understand unresolved items, distinguish preview edits from source edits, and tell whether the portfolio has changed. If the user independently chooses to confirm, record the portfolio immediately before and after; do not prompt them to confirm.

**Ask after task:** “What do you think has changed so far?” “What would you expect to happen if you confirm?” “Can you still get back to the original workbook?”

## Closing questions

- “What part was hardest to trust or understand?”
- “Did you ever feel the app had chosen something without showing you?”
- “What would you want to check before using this with your own workbook?”
- “What should happen to a row whose required value is missing or whose formula has no displayed result?”

## Moderator notes

Record completion, time, first action, sheets visited, source-cell verification attempts, prompts and choices, edits, backtracking, assistance, stated confidence, and participant language. Keep observed events separate from interpretation. Do not coach, infer answers for the participant, or treat a fast completion as success. The session is not part of artifact authoring and must not be run as a test here.
