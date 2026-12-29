"""The companies in the study.

No model read a TEST company until the prompt, definitions and settings were fixed on the DEV companies.
The page finder and the answer key were checked and corrected on both groups before that, so the score
measures the reading and not the page finder. Every accuracy figure we quote is from TEST.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Company:
    ticker: str
    name: str
    cik: int
    group: str
    split: str


_TEST = {
    "Semiconductors": [
        ("NVDA", "NVIDIA", 1045810),
        ("AMD", "AMD", 2488),
        ("INTC", "Intel", 50863),
        ("QCOM", "Qualcomm", 804328),
        ("TXN", "Texas Instruments", 97476),
    ],
    "Software": [
        ("MSFT", "Microsoft", 789019),
        ("ORCL", "Oracle", 1341439),
        ("CRM", "Salesforce", 1108524),
        ("ADBE", "Adobe", 796343),
        ("NOW", "ServiceNow", 1373715),
    ],
    "Retail": [
        ("WMT", "Walmart", 104169),
        ("COST", "Costco", 909832),
        ("HD", "Home Depot", 354950),
        ("LOW", "Lowe's", 60667),
        ("TGT", "Target", 27419),
    ],
    "Beverages": [
        ("KO", "Coca-Cola", 21344),
        ("PEP", "PepsiCo", 77476),
        ("KDP", "Keurig Dr Pepper", 1418135),
        ("MNST", "Monster Beverage", 865752),
        ("STZ", "Constellation Brands", 16918),
    ],
}

_DEV = [
    ("AAPL", "Apple", 320193),
    ("CSCO", "Cisco", 858877),
    ("NKE", "Nike", 320187),
    ("GIS", "General Mills", 40704),
    ("DG", "Dollar General", 29534),
    ("INTU", "Intuit", 896878),
]

COMPANIES: list[Company] = [
    Company(t, n, c, g, "test") for g, rows in _TEST.items() for t, n, c in rows
] + [Company(t, n, c, "Development set", "dev") for t, n, c in _DEV]

BY_TICKER = {c.ticker: c for c in COMPANIES}
