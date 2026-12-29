"""What we extract, how it is defined, and which XBRL tags count as the right answer.

`ask` is the definition the model reads. `concepts` are tags in order of preference, used only by the
answer key, and matched without their prefix because some companies use their own. `sign` "abs" means
the direction is fixed by the definition (a cost, a payment), so
"(9,041)" and "9,041" are the same answer.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Metric:
    key: str
    label: str
    statement: str
    ask: str
    concepts: tuple[str, ...]
    kind: str = "money"  # money, per_share, shares
    sign: str = "signed"
    baseline: str = ""  # label pattern used by the no-AI baseline



def _m(key, label, statement, ask, concepts, baseline, **kw):
    return Metric(key, label, statement, ask, tuple(concepts.split()), baseline=baseline, **kw)


METRICS: list[Metric] = [
    _m("revenue", "Revenue", "income", "total revenue or total net sales, the total line",
       "Revenues RevenueFromContractWithCustomerExcludingAssessedTax "
       "RevenueFromContractWithCustomerIncludingAssessedTax SalesRevenueNet",
       r"^(total )?(net )?(operating )?(revenues?|sales)\b"),
    _m("cost_of_revenue", "Cost of revenue", "income", "total cost of revenue, cost of sales or cost of goods sold",
       "CostOfRevenue CostOfGoodsAndServicesSold CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization",
       r"^(total )?cost of", sign="abs"),
    _m("gross_profit", "Gross profit", "income", "gross profit or gross margin in money, not a percentage",
       "GrossProfit", r"^gross (profit|margin)"),
    _m("operating_income", "Operating income", "income", "operating income, operating profit or income from operations",
       "OperatingIncomeLoss", r"^(total )?(operating (income|profit)|income from operations)"),
    _m("interest_expense", "Interest expense", "income",
       "interest expense, or interest net if that is the only interest line",
       "InterestExpense InterestExpenseNonoperating InterestExpenseDebt InterestAndDebtExpense "
       "InterestIncomeExpenseNonoperatingNet "
       "InterestIncomeExpenseNet InterestExpenseNet InterestRevenueExpenseNet",
       r"^interest", sign="abs"),
    _m("pretax_income", "Income before tax", "income", "income before income taxes",
       "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest "
       "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments "
       "IncomeLossFromContinuingOperationsBeforeIncomeTaxes IncomeLossAttributableToParent "
       "IncomeLossFromContinuingOperationsIncludingNoncontrollingInterestBeforeIncomeTaxesExtraordinaryItems",
       r"before.*(tax|provision)"),
    _m("income_tax", "Income tax", "income", "income tax expense or provision for income taxes",
       "IncomeTaxExpenseBenefit", r"^(\(?(provision|benefit) (from|for)|(provision|\(?benefit).*tax|income tax)"),
    _m("net_income", "Net income", "income",
       "net income attributable to the company's own shareholders, after non-controlling interests",
       "NetIncomeLoss NetIncomeLossAvailableToCommonStockholdersBasic ProfitLoss",
       r"^(consolidated )?net (income|earnings|\(?loss)"),
    _m("eps_diluted", "Diluted EPS", "income", "diluted earnings per share",
       "EarningsPerShareDiluted IncomeLossFromContinuingOperationsPerDilutedShare", r"dilut", kind="per_share"),
    _m("shares_diluted", "Diluted shares", "income", "weighted average diluted shares outstanding, a number of shares",
       "WeightedAverageNumberOfDilutedSharesOutstanding", r"dilut", kind="shares"),
    _m("cash", "Cash and equivalents", "balance", "cash and cash equivalents, without short-term investments",
       "CashAndCashEquivalentsAtCarryingValue CashCashEquivalentsAndShortTermInvestments "
       "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
       r"^cash and"),
    _m("inventory", "Inventory", "balance", "total inventories",
       "InventoryNet InventoryFinishedGoodsNetOfReserves", r"inventor"),
    _m("current_assets", "Current assets", "balance", "total current assets", "AssetsCurrent",
       r"^total current assets"),
    _m("total_assets", "Total assets", "balance", "total assets", "Assets", r"^total assets"),
    _m("short_term_borrowings", "Short-term borrowings", "balance",
       "commercial paper, notes payable or short-term debt due within a year, "
       "not the current portion of long-term debt",
       "ShortTermBorrowings CommercialPaper DebtCurrent OtherLoansPayableCurrent NotesPayableCurrent "
       "ShortTermBankLoansAndNotesPayable LoansAndNotesPayableCurrent NotesAndLoansPayable",
       r"short-term (debt|borrowings)|commercial paper|notes payable", sign="abs"),
    _m("current_long_term_debt", "Current long-term debt", "balance",
       "the current portion of long-term debt, without operating leases",
       "LongTermDebtCurrent LongTermDebtAndCapitalLeaseObligationsCurrent ConvertibleDebtCurrent",
       r"(current (portion|maturities|installments).*(debt|obligations))|debt.*due within", sign="abs"),
    _m("current_liabilities", "Current liabilities", "balance", "total current liabilities",
       "LiabilitiesCurrent", r"^total current liabilities"),
    _m("long_term_debt", "Long-term debt", "balance",
       "long-term debt that is not current, without operating leases",
       "LongTermDebtNoncurrent LongTermDebtAndCapitalLeaseObligations LongTermDebt LongTermNotesPayable "
       "LongTermNotesAndLoans ConvertibleLongTermNotesPayable",
       r"^long-term (debt|obligations|notes)", sign="abs"),
    _m("total_liabilities", "Total liabilities", "balance",
       "the printed total liabilities line, not total liabilities and equity",
       "Liabilities", r"^total liabilities$"),
    _m("equity", "Shareholders' equity", "balance",
       "total equity attributable to the company's own shareholders, before non-controlling interests",
       "StockholdersEquity StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
       r"^total.*(equity|deficit)$"),
    _m("operating_cash_flow", "Operating cash flow", "cashflow", "net cash from operating activities",
       "NetCashProvidedByUsedInOperatingActivities "
       "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
       r"(net )?cash.*operating activities$|^net cash.*operat"),
    _m("capex", "Capital expenditure", "cashflow",
       "cash paid for property, plant and equipment",
       "PaymentsToAcquirePropertyPlantAndEquipment PaymentsToAcquireProductiveAssets "
       "PaymentsToAcquireOtherPropertyPlantAndEquipment",
       r"capital expenditures|(purchases?|additions?|payments?|acquisition).*property", sign="abs"),
    _m("depreciation_amortization", "Depreciation and amortization", "cashflow",
       "depreciation and amortization, the main line that starts with depreciation",
       "DepreciationDepletionAndAmortization DepreciationAmortizationAndAccretionNet "
       "DepreciationAndAmortization DepreciationAmortizationAndOther OtherDepreciationAndAmortization Depreciation",
       r"^depreciation", sign="abs"),
    _m("stock_compensation", "Stock compensation", "cashflow", "stock-based or share-based compensation expense",
       "ShareBasedCompensation", r"(stock|share)-based comp", sign="abs"),
    _m("dividends_paid", "Dividends paid", "cashflow", "cash dividends paid to shareholders",
       "PaymentsOfDividends PaymentsOfDividendsCommonStock PaymentsOfOrdinaryDividends", r"dividends", sign="abs"),
    _m("buybacks", "Share buybacks", "cashflow",
       "cash paid to repurchase the company's own shares, not tax withholding on employee awards",
       "PaymentsForRepurchaseOfCommonStock PaymentsForRepurchaseOfEquity",
       r"(repurchase|purchase|buyback).*(stock|shares)", sign="abs"),
]

# Companies split debt due within a year in different ways, and the same tag appears under different names.
# We extract the two lines separately but score and use only their sum.
SHORT_TERM_DEBT = Metric("short_term_debt", "Debt due within a year", "balance", "", (), sign="abs")
PARTS = ("short_term_borrowings", "current_long_term_debt")


def add_parts(values: dict) -> float | None:
    parts = [values.get(p) for p in PARTS]
    return None if all(p is None for p in parts) else sum(p or 0 for p in parts)


def scored() -> list[Metric]:
    out = []
    for m in METRICS:
        if m.key == PARTS[0]:
            out.append(SHORT_TERM_DEBT)
        elif m.key not in PARTS:
            out.append(m)
    return out


BY_KEY = {m.key: m for m in [*METRICS, SHORT_TERM_DEBT]}
STATEMENT_ORDER = ("income", "balance", "cashflow")


def of(statement: str) -> list[Metric]:
    return [m for m in METRICS if m.statement == statement]
