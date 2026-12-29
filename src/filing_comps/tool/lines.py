"""The numbers we show, in plain words, and the official tags that count as each number.

Companies label every number they file with a tag from a public dictionary (us-gaap in the US, ifrs-full
for most foreign companies). `tags` lists the ones that mean this line, best first. If a tag means almost
the same but not exactly, it carries a note, and the note is always shown next to the number.
`look` finds a line by its printed name. It is never used to pick a number, only to say "this may be it".
"""

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Line:
    key: str
    label: str
    group: str  # which section it belongs to, see GROUPS
    statement: str  # income, balance, cashflow
    explain: str
    tags: dict[str, str]
    look: str
    kind: str = "money"  # money, per_share, shares
    skip: str = "$^"
    total: str = "$^"  # a printed total that must win over a partial line
    on_statement: bool = False  # always printed, so a number found only in the notes is probably a part of it
    cost: bool = False  # money going out. The tag counts it as a plus, statements often print it in brackets
    adds_up: bool = True  # quarters can be added and subtracted. Not true for per-share numbers
    looks: re.Pattern = field(init=False)
    skips: re.Pattern = field(init=False)
    totals: re.Pattern = field(init=False)

    def __post_init__(self):
        for name, pattern in (("looks", self.look), ("skips", self.skip), ("totals", self.total)):
            object.__setattr__(self, name, re.compile(pattern, re.I))


GROUPS = {
    "profit": "Income statement and profitability",
    "cash": "Cash flow statement",
    "owns": "Balance sheet, liquidity and leverage",
    "share": "Per-share data",
}


def _tags(text: str) -> dict[str, str]:
    """One tag per line, with an optional note after a colon."""
    out = {}
    for row in text.strip().splitlines():
        tag, _, note = row.strip().partition(":")
        out[tag.strip()] = note.strip()
    return out


LINES: list[Line] = [
    Line(
        "revenue",
        "Revenue",
        "profit",
        "income",
        "Total income from the sale of goods and services in the period, before expenses.",
        _tags("""
            Revenues
            RevenueFromContractWithCustomerExcludingAssessedTax
            RevenueFromContractWithCustomerIncludingAssessedTax
            SalesRevenueNet
            RegulatedAndUnregulatedOperatingRevenue
            SalesRevenueGoodsNet: Filed as sales of goods
            SalesRevenueServicesNet: Filed as sales of services
            RevenuesNetOfInterestExpense: Bank or broker: revenue net of interest expense
            Revenue
            RevenueFromContractsWithCustomers: Only sales under customer contracts
            GrossInvestmentIncomeOperating: Investment fund: gross investment income
         """),
        r"\b(revenues?|net sales|sales|turnover)\b|^total investment income$",
        skip=r"cost|expense|deferred|marketing|gain|tax|loss|proceeds|percent|unearned|general|other revenue",
        total=r"^(total |net )+(operating )?(revenues?|sales)\b(?![^(]*(cost|expense|other|related))",
        on_statement=True,
    ),
    Line(
        "cost_of_revenue",
        "Cost of revenue",
        "profit",
        "income",
        "Direct costs of the goods and services sold in the period.",
        cost=True,
        tags=_tags("""
            CostOfRevenue
            CostOfGoodsAndServicesSold
            CostOfGoodsSold
            CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization: Excludes depreciation and amortization
            CostOfSales
         """),
        look=r"\bcosts? (of|and expenses applicable to) .*(revenues?|sales|sold|products?|services?|goods)",
        total=r"^total costs? of (revenues?|sales|goods)",
        on_statement=True,
    ),
    Line(
        "gross_profit",
        "Gross profit",
        "profit",
        "income",
        "Revenue less cost of revenue.",
        _tags("GrossProfit"),
        r"\bgross (profit|margin|loss)",
        on_statement=True,
    ),
    Line(
        "operating_income",
        "Operating income",
        "profit",
        "income",
        "Income from operations, before interest and income tax.",
        _tags("""
            OperatingIncomeLoss
            ProfitLossFromOperatingActivities
         """),
        r"operating (income|profit|loss|\(loss|earnings|result)|(income|profit|loss|\(loss\)|earnings) from operations",
        skip=r"other|non-?operating|before|discontinued|per share|total operating (income|revenue)$",
        on_statement=True,
    ),
    Line(
        "interest_expense",
        "Interest expense",
        "profit",
        "income",
        "Cost of borrowed funds recognised as an expense in the period.",
        cost=True,
        tags=_tags("""
            InterestExpense
            InterestExpenseNonoperating
            InterestExpenseDebt
            InterestAndDebtExpense
            InterestExpenseOperating
            FinancingInterestExpense
            FinanceCosts: Finance costs, which can include items other than interest
         """),
        look=r"\binterest (expense|and debt|costs?|\(?(income|expense))|^interest\b|financ(e|ing|ial) (costs?|expenses?)",
        skip=r"non-?controlling|minority|interest income$|after|before",
    ),
    Line(
        "pretax_income",
        "Income before tax",
        "profit",
        "income",
        "Income from continuing operations before income tax.",
        _tags("""
            IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest
            IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments
            IncomeLossFromContinuingOperationsBeforeIncomeTaxes
            ProfitLossBeforeTax
         """),
        r"before .*(tax|provision)",
    ),
    Line(
        "income_tax",
        "Income tax",
        "profit",
        "income",
        "Income tax expense for the period. A negative amount is a tax benefit.",
        _tags("""
            IncomeTaxExpenseBenefit
            IncomeTaxExpenseContinuingOperations
         """),
        r"(income|corporate) tax|provision for|benefit (from|for) .*tax|taxation|tax expense",
        skip=r"before|after|net of|deferred|payable|other than|credit loss|net income|loan loss",
    ),
    Line(
        "net_income",
        "Net income",
        "profit",
        "income",
        "Income after all expenses and tax, attributable to the shareholders of the parent company.",
        _tags("""
            NetIncomeLoss
            ProfitLossAttributableToOwnersOfParent
            NetIncomeLossAvailableToCommonStockholdersBasic: After preferred dividends
            ProfitLoss: Includes noncontrolling interests
         """),
        r"net (income|earnings|profit|loss|\(loss)|(profit|loss|income) (for the|attributable)",
        skip=r"per |before|adjust|reconcile|discontinued|other comprehensive",
        on_statement=True,
    ),
    Line(
        "operating_cash_flow",
        "Operating cash flow",
        "cash",
        "cashflow",
        "Net cash generated by operating activities.",
        _tags("""
            NetCashProvidedByUsedInOperatingActivities
            CashFlowsFromUsedInOperatingActivities
            NetCashProvidedByUsedInOperatingActivitiesContinuingOperations: Continuing operations only
         """),
        r"cash.*operati(ng|ons)",
        skip=r"adjust|reconcile|changes in|paid|before|discontinued",
        on_statement=True,
    ),
    Line(
        "capex",
        "Capital expenditure",
        "cash",
        "cashflow",
        "Cash paid for property, plant and equipment.",
        cost=True,
        tags=_tags("""
            PaymentsToAcquirePropertyPlantAndEquipment
            PaymentsToAcquireProductiveAssets
            PaymentsToAcquireOtherPropertyPlantAndEquipment: Filed as other property and equipment
            PaymentsForProceedsFromPropertyPlantAndEquipment: Net of proceeds from disposals
            PaymentsForProceedsFromProductiveAssets: Net of proceeds from disposals
            PaymentsForCapitalImprovements: Capital improvements only
            PaymentsToAcquireMachineryAndEquipment: Machinery and equipment only
            PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities
            PurchaseOfPropertyPlantAndEquipmentIntangibleAssetsOtherThanGoodwillInvestmentPropertyAndOtherNoncurrentAssets: Includes intangible assets such as software
         """),
        look=r"capital expenditures?|propert|equipment|fixed assets|premises|real estate|oil and gas|vehicles|vessels|aircraft"
        r"|improvements|construction|mineral",
        skip=r"proceeds|sales? of|accrued|payable|non-?cash|unpaid|included in|financed|exchange for|loss|gain|impairment"
        r"|depreciation|dispos|deposit|lease|write|obtained|capitalized|transfer|reclass|amortization",
        on_statement=True,
    ),
    Line(
        "dividends_paid",
        "Dividends paid",
        "cash",
        "cashflow",
        "Cash dividends paid to shareholders.",
        cost=True,
        tags=_tags("""
            PaymentsOfDividends
            PaymentsOfDividendsCommonStock
            PaymentsOfOrdinaryDividends
            DividendsPaidToEquityHoldersOfParentClassifiedAsFinancingActivities
            DividendsPaidClassifiedAsFinancingActivities
         """),
        look=r"dividends?|distributions?.*(share|stock|unit|partner|member|paid)",
        skip=r"received|declared|payable|accrued|income|from (equity|affiliates|associates)|reinvest|unpaid",
        on_statement=True,
    ),
    Line(
        "buybacks",
        "Share repurchases",
        "cash",
        "cashflow",
        "Cash paid to repurchase the company's own shares.",
        cost=True,
        tags=_tags("""
            PaymentsForRepurchaseOfCommonStock
            PaymentsForRepurchaseOfEquity
            PaymentsToAcquireOrRedeemEntitysShares
         """),
        look=r"(re-?purchase|buy-?back|redemption|retirement|purchase|acquisition)s? of .*(common|ordinary|treasury|own|class [a-c]|equity|company).*(stock|shares?|equity)|"
        r"treasury (stock|shares)|(share|stock) (re-?purchase|buy-?back)",
        skip=r"proceeds|issu|payable|accrued|excise|unsettled|not yet|tax|employee|preferred|sale of|investment|subsidiar",
        on_statement=True,
    ),
    Line(
        "cash",
        "Cash and cash equivalents",
        "owns",
        "balance",
        "Cash, demand deposits and highly liquid short-term investments.",
        _tags("""
            CashAndCashEquivalentsAtCarryingValue
            CashAndCashEquivalents
            CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents: Includes restricted cash
            Cash: Cash only, excluding cash equivalents
            CashAndDueFromBanks: Bank: cash and balances due from other banks
         """),
        r"\bcash\b",
        skip=r"restricted cash$|collateral|surrender|settlement|segregated|held in trust|flow",
        on_statement=True,
    ),
    Line(
        "short_term_investments",
        "Short-term investments",
        "owns",
        "balance",
        "Securities and deposits classified as current assets, excluding cash equivalents.",
        _tags("""
            ShortTermInvestments
            MarketableSecuritiesCurrent
            AvailableForSaleSecuritiesDebtSecuritiesCurrent
            AvailableForSaleSecuritiesCurrent
            DebtSecuritiesHeldToMaturityAmortizedCostAfterAllowanceForCreditLossCurrent
            HeldToMaturitySecuritiesCurrent
            OtherShortTermInvestments
            CurrentInvestments
         """),
        r"(short-?term|temporary|current).*(investments?|securities|deposits)|marketable securities|^investments?\b.*current|"
        r"securities available|time deposits|treasury bills|certificates? of deposit",
        skip=r"long-?term|non-?current|restricted|loans|deposits:$|liabilit|cash|payable|^time deposits|total",
    ),
    Line(
        "current_assets",
        "Current assets",
        "owns",
        "balance",
        "Assets expected to be converted to cash, sold or used within one year or the operating cycle.",
        _tags("""
            AssetsCurrent
            CurrentAssets
         """),
        r"^total current assets",
        skip="other",
    ),
    Line(
        "current_liabilities",
        "Current liabilities",
        "owns",
        "balance",
        "Obligations due within one year or the operating cycle.",
        _tags("""
            LiabilitiesCurrent
            CurrentLiabilities
         """),
        r"^total current liabilities",
        skip="other",
    ),
    Line(
        "total_assets",
        "Total assets",
        "owns",
        "balance",
        "Sum of all assets recognised on the balance sheet.",
        _tags("Assets"),
        r"^total assets",
    ),
    Line(
        "total_liabilities",
        "Total liabilities",
        "owns",
        "balance",
        "Sum of all liabilities. Not every company presents this total.",
        _tags("Liabilities"),
        r"^total liabilities$",
    ),
    Line(
        "equity",
        "Shareholders' equity",
        "owns",
        "balance",
        "Equity attributable to the shareholders of the parent company.",
        _tags("""
            StockholdersEquity
            EquityAttributableToOwnersOfParent
            StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest: Includes noncontrolling interests
            Equity: Includes noncontrolling interests
            PartnersCapitalIncludingPortionAttributableToNoncontrollingInterest: Partnership, including noncontrolling interests
            PartnersCapital: Partnership: partners' capital
            MembersEquity: Limited liability company: members' equity
         """),
        r"total.*(equity|deficit|deficiency|capital)|(equity|deficit) attributable|net assets$",
        skip=r"liabilities and|and equity$|liabilities,",
        on_statement=True,
    ),
    Line(
        "eps_diluted",
        "Diluted earnings per share",
        "share",
        "income",
        "Net income per share, including the effect of all dilutive securities.",
        _tags("""
            EarningsPerShareDiluted
            DilutedEarningsLossPerShare
            EarningsPerShareBasicAndDiluted: Basic and diluted are the same
            BasicAndDilutedEarningsLossPerShare: Basic and diluted are the same
         """),
        r"\bper (.*(share|unit|ads)|average)|dilut",
        kind="per_share",
        adds_up=False,
        skip=r"weighted|number of|outstanding|dividend|distribution|par value|shares used|discontinued|^basic",
    ),
    Line(
        "shares_diluted",
        "Diluted weighted average shares",
        "share",
        "income",
        "Weighted average number of shares outstanding, including dilutive securities.",
        _tags("""
            WeightedAverageNumberOfDilutedSharesOutstanding
            AdjustedWeightedAverageShares
            WeightedAverageNumberOfShareOutstandingBasicAndDiluted: Basic and diluted are the same
         """),
        r"(weighted|average|number of).*(share|unit|stock|dilut)|shares used",
        kind="shares",
        adds_up=False,
        skip=r"^basic|loss per|income per|earnings per|dilutive effect",
    ),
    Line(
        "dividend_per_share",
        "Dividends per share",
        "share",
        "income",
        "Dividends declared per share in the period.",
        _tags("""
            CommonStockDividendsPerShareDeclared
            CommonStockDividendsPerShareCashPaid: Paid, not declared, in the period
         """),
        r"(dividend|distribution)s?.*per",
        kind="per_share",
        adds_up=False,
    ),
]

# Debt has no single line. It is the sum of the debt lines printed on the balance sheet, see company.debt().
DEBT = Line(
    "debt",
    "Total debt",
    "owns",
    "balance",
    "Sum of loans, bonds and notes presented on the balance sheet, current and non-current. Excludes lease liabilities.",
    {},
    r"\b(debts?|notes? payable|loans?|borrowings?|bonds?|debentures?|credit (facility|line|agreement)|"
    r"lines? of credit|commercial paper|term loan|senior notes?|convertible notes?|mortgages?|"
    r"promissory|overdrafts?|revolver|revolving)\b",
    skip=r"lease|receivable|interest payable|accrued|premium on|liabilit(y|ies) and|loans held|warrant"
    r"|total (current )?liabilities|issuance costs|discount|deposits|servicing",
)
DEBT_TAG = re.compile(
    r"Debt|NotesPayable|LineOfCredit|LinesOfCredit|LoansPayable|Borrowings|CommercialPaper|SeniorNotes"
    r"|Debenture|AdvancesFromFederalHomeLoan|FederalHomeLoanBankAdvances|BondsIssued|BankOverdrafts|NotesAndLoansPayable|NotesAndBondsIssued"
)
NOT_DEBT_TAG = re.compile(
    r"Receivable|DebtSecurities|IssuanceCost|Discount|Interest|LeaseLiabilit|Warrant|Derivative|Forgiv"
    r"|OtherThan|MaturitiesRepay|LoansAndLeases|HeldForSale"
)

# A name so plain that the line is debt, even when the company uses its own tag for it.
_KIND = r"(loans?|notes?|bonds?|debentures?|borrowings?|debt)"
PLAIN_DEBT = re.compile(
    rf"^{_KIND} and {_KIND}( payable)?$|^(?!.*\b(and|other than|feature|affiliate|related|embedded|at fair value)\b)",
    re.I,
)

LINES.insert(next(i for i, x in enumerate(LINES) if x.key == "total_assets"), DEBT)
BY_KEY = {x.key: x for x in LINES}

# Shown first. The rest appears after "Show all lines", so a beginner sees few numbers at a time.
FIRST = {
    "revenue",
    "growth",
    "operating_income",
    "net_income",
    "net_margin",
    "operating_cash_flow",
    "capex",
    "free_cash_flow",
    "cash",
    "debt",
    "net_debt",
    "equity",
    "current_ratio",
    "eps_diluted",
    "dividend_per_share",
}
