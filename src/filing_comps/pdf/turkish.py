"""Everything that is Turkish: letters, numbers, units, line names and the questions for the model.

Words used here: TFRS is the Turkish name for IFRS, the international accounting rules. TMS 29 is the
inflation rule. Under it, both years are printed in the money of the latest year end, so last year's
column does not match last year's report.
"""

import re
from dataclasses import dataclass

# ---------- Letters ----------

_FOLD = str.maketrans("çğıöşüâîûİ", "cgiosuaiui")


def fold(text: str) -> str:
    """'KÂR İTİBARIYLA' -> 'kar itibariyla'. Python alone turns İ and I into the wrong small letters."""
    return " ".join(text.replace("İ", "i").replace("I", "i").lower().replace("\u0307", "").translate(_FOLD).split())


def squeeze(text: str) -> str:
    """Folded text without spaces, for headings where the PDF breaks or drops them."""
    return fold(text).replace(" ", "")


# ---------- Numbers ----------

DASH = re.compile(r"^[-–—]+$")
TURKISH = re.compile(r"^\d{1,3}(\.\d{3})+(,\d+)?$")  # 1.234.567,89
ENGLISH = re.compile(r"^\d{1,3}(,\d{3})+(\.\d+)?$")  # 1,234,567.89
AMOUNT = re.compile(r"^\(?-?\d[\d.,]*\)?$")


def parse_number(text: str | None) -> float | None:
    """'(1.234,5)' -> -1234.5, a dash -> 0, anything that is not a number -> None.

    A dot followed by exactly three digits separates thousands. A comma starts the decimals."""
    if text is None:
        return None
    t = re.sub(r"\s+|kr\.?$|tl$", "", str(text).strip(), flags=re.I)
    if DASH.match(t):
        return 0.0
    negative = t.startswith(("(", "-", "−"))
    digits = t.strip("()-−")
    if TURKISH.match(digits) or re.fullmatch(r"\d+(,\d+)?", digits):
        value = digits.replace(".", "").replace(",", ".")
    elif ENGLISH.match(digits) or re.fullmatch(r"\d+\.\d+", digits):
        value = digits.replace(",", "")
    else:
        return None
    return -float(value) if negative else float(value)


# ---------- Units and inflation ----------

SCALE = {"ones": 1, "thousands": 1e3, "millions": 1e6}
_MONEY = r"(turklira|tl|try|abddolar|usd|avro|euro|eur)"


def unit_of(heading: str) -> str | None:
    """'(Tutarlar ... bin Türk Lirası olarak ifade edilmiştir.)' -> 'thousands'."""
    text = squeeze(heading)
    for word, unit in (("milyon", "millions"), ("bin", "thousands")):
        if re.search(word + r"\W*" + _MONEY, text):
            return unit
    return "ones" if re.search(r"(turklira|tl\W)[^.]*(olarak|ifade|gosteril)", text) else None


def currency_of(heading: str) -> str:
    found = re.search(r"(?:bin|milyon)\W*" + _MONEY, squeeze(heading))
    word = found.group(1) if found else "tl"
    return "USD" if word in ("abddolar", "usd") else "EUR" if word in ("avro", "euro", "eur") else "TL"


def is_restated(heading: str) -> bool:
    """True when the heading says the amounts are in the purchasing power of the year end (TMS 29)."""
    return bool(re.search(r"satinalmagucu|alimgucu", squeeze(heading)))


# ---------- The figures ----------

@dataclass(frozen=True)
class Figure:
    key: str
    label: str
    statement: str
    ask: str  # what the model reads
    rule: str  # what the keyword rules look for, in folded letters
    fallback: str = ""  # what they look for if the first is not there
    kind: str = "money"  # money or per_share
    sign: str = "signed"  # abs: a cost or payment. flip: printed (1.234) means a cost of 1.234
    parts: bool = False  # may be printed as several lines, which code adds up
    before: str = ""  # the line must come before the first line that matches this
    after: str = ""  # the line must come after the first line that matches this


FIGURES = [
    Figure("revenue", "Revenue", "income",
           "revenue (Hasılat). If a total revenue line (Toplam hasılat) is printed, use the total",
           r"^toplam hasilat|^hasilat"),
    Figure("cost_of_revenue", "Cost of sales", "income",
           "cost of sales (Satışların maliyeti). If a total cost line (Toplam maliyet) is printed, use the total",
           r"^toplam maliyet|^satislarin maliyeti", sign="abs"),
    Figure("gross_profit", "Gross profit", "income", "total gross profit (Brüt kâr)", r"^brut kar"),
    Figure("marketing_expenses", "Marketing expenses", "income",
           "marketing and selling expenses (Pazarlama giderleri)", r"^pazarlama", sign="abs"),
    Figure("admin_expenses", "Administrative expenses", "income",
           "general administrative expenses (Genel yönetim giderleri)", r"^genel yonetim", sign="abs"),
    Figure("rnd_expenses", "Research and development", "income",
           "research and development expenses (Araştırma ve geliştirme giderleri)", r"^arastirma ve gel", sign="abs"),
    Figure("operating_income", "Operating profit", "income",
           "operating profit or loss (Esas faaliyet kârı/zararı), the line before income from investing activities",
           r"^(esas )?faaliyet (kar|zarar)"),
    Figure("finance_costs", "Finance costs", "income", "finance costs (Finansman giderleri)",
           r"^finansman gider(ler)?i\b(?!.*oncesi)", sign="abs"),
    Figure("monetary_gain", "Inflation gain or loss", "income",
           "net monetary position gain or loss (Net parasal pozisyon kazancı/kaybı, Parasal kazanç/kayıp)",
           r"parasal.*(kazanc|kayip|kayb)"),
    Figure("pretax_income", "Profit before tax", "income",
           "profit or loss before tax (Vergi öncesi kâr/zarar)", r"vergi oncesi"),
    Figure("income_tax", "Income tax", "income",
           "income tax for the year (Vergi gideri/geliri). Give every tax line that stands between the profit before "
           "tax and the net profit, such as Dönem vergi gideri and Ertelenmiş vergi gideri. Several lines can have "
           "the same name",
           r"vergi.*(gider|gelir)", sign="flip", parts=True, after=r"vergi oncesi", before=r"donem (net )?(kar|zarar)"),
    Figure("net_income", "Net profit", "income",
           "net profit or loss of the parent's shareholders (Ana ortaklık payları) in the split of the year's profit, "
           "not in the split of comprehensive income. If there is no split, the net profit of the year",
           r"^\W*ana ortaklik", r"^(net )?donem (net )?(kar|zarar)"),
    Figure("eps", "Earnings per share", "income",
           "earnings per share (Pay başına kazanç). If a total line is printed, use the total. If not, use the line "
           "for continuing operations", r"pay basina (kazanc|kar)", kind="per_share"),

    Figure("cash", "Cash and equivalents", "balance", "cash and cash equivalents (Nakit ve nakit benzerleri)",
           r"^nakit ve nakit benzer"),
    Figure("short_term_investments", "Short-term investments", "balance",
           "financial investments (Finansal yatırımlar) listed under current assets (Dönen varlıklar) only, "
           "not the ones under non-current assets (Duran varlıklar)",
           r"^finansal yatirimlar", before=r"^duran varliklar"),
    Figure("inventory", "Inventory", "balance", "inventories (Stoklar)", r"^stoklar"),
    Figure("current_assets", "Current assets", "balance",
           "total current assets (Dönen varlıklar). The amount can stand beside the heading or on a total line",
           r"^(toplam )?donen varliklar"),
    Figure("total_assets", "Total assets", "balance", "total assets (Toplam varlıklar)", r"^toplam varliklar"),
    Figure("short_term_debt", "Debt due within a year", "balance",
           "all financial debt under short-term liabilities: Kısa vadeli borçlanmalar, Uzun vadeli borçlanmaların kısa "
           "vadeli kısımları, and lease liabilities (Kiralama) if they have their own line. If one of these lines has "
           "amounts, give it and not its sub-lines. If a line has no amounts, give every sub-line below it. "
           "Trade payables and other payables are not financial debt",
           r"^kisa vadeli borclanma|borclanmalarin kisa vadeli|^kiralama.*yukumluluk", sign="abs", parts=True,
           before=r"^uzun vadeli yukumluluk"),
    Figure("current_liabilities", "Current liabilities", "balance",
           "total short-term liabilities (Kısa vadeli yükümlülükler)", r"^(toplam )?kisa vadeli yukumluluk"),
    Figure("long_term_debt", "Long-term debt", "balance",
           "all financial debt under long-term liabilities: Uzun vadeli borçlanmalar, and lease liabilities (Kiralama) "
           "if they have their own line. Use the same rule for sub-lines",
           r"^uzun vadeli borclanmalar\b|^kiralama.*yukumluluk", sign="abs", parts=True,
           after=r"^uzun vadeli yukumluluk"),
    Figure("noncurrent_liabilities", "Non-current liabilities", "balance",
           "total long-term liabilities (Uzun vadeli yükümlülükler)", r"^(toplam )?uzun vadeli yukumluluk"),
    Figure("total_liabilities", "Total liabilities", "balance",
           "a printed line for total liabilities (Toplam yükümlülükler), short-term and long-term together, "
           "without equity. Many reports do not print it", r"^toplam yukumlulukler$"),
    Figure("equity", "Shareholders' equity", "balance",
           "total equity of the parent's shareholders (Ana ortaklığa ait özkaynaklar). If that line is not printed, "
           "total equity (Özkaynaklar)", r"^ana ortakliga ait ozkaynak",
           r"^(toplam )?ozkaynaklar"),

    Figure("operating_cash_flow", "Operating cash flow", "cashflow",
           "final net cash from operating activities (İşletme faaliyetlerinden nakit akışları). It stands on the "
           "heading marked A, or at the end of the operating section. Never use the subtotal before tax and other "
           "payments, which has no word İşletme (Faaliyetlerden elde edilen nakit akışları)",
           r"^(a\W+)?isletme faaliyetlerinden.*(nakit)"),
    Figure("capex", "Capital expenditure", "cashflow",
           "cash paid to buy tangible and intangible fixed assets (Maddi ve maddi olmayan duran varlık alımından "
           "kaynaklanan nakit çıkışları). If one line covers both, give only that line. If not, give the tangible line "
           "and the intangible line", r"maddi.*duran varlik\w* al[ii]m", sign="abs", parts=True),
    Figure("depreciation_amortization", "Depreciation and amortization", "cashflow",
           "depreciation and amortization (Amortisman ve itfa gideri)", r"amortisman", sign="abs"),
    Figure("dividends_paid", "Dividends paid", "cashflow",
           "dividends paid to shareholders (Ödenen temettüler), not dividends received",
           r"odenen (temettu|kar pay)", sign="abs"),
    Figure("lease_payments", "Lease payments", "cashflow",
           "cash paid on lease contracts (Kira sözleşmelerinden kaynaklanan borç ödemeleri)",
           r"^\W*kira.*odeme", sign="abs"),
    Figure("buybacks", "Share buybacks", "cashflow",
           "cash paid to buy the company's own shares (İşletmenin kendi paylarını alması)",
           r"kendi pay", sign="abs"),
]
BY_KEY = {f.key: f for f in FIGURES}


def of(statement: str) -> list[Figure]:
    return [f for f in FIGURES if f.statement == statement]
