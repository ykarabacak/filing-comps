"""What you own. Saved encrypted on this computer, see vault.py. Only ticker symbols leave it, to ask for prices."""

from .company import KNOWN, Company

FILE = "portfolio.json"
BEFORE = "portfolio_before.json"  # the portfolio before the last import, for the undo button


def facts(company: Company, column: dict, shares: float, price: float) -> dict:
    """The simple sums for one holding. `column` is the latest full year. Each result shows its formula."""
    about, eps = company.about(), column["figures"]["eps_diluted"]
    out = {"value": {"value": shares * price, "formula": "Shares held x share price"}}
    stop = ""
    if not about["us"] or about["currency"] != "USD":
        stop = (
            f"This company reports in {about['currency']}, and one US-traded share can represent several or part "
            "of its ordinary shares. The share price and earnings per share may not be comparable."
        )
    elif eps["state"] not in KNOWN:
        stop = "Requires diluted earnings per share. " + eps["why"]
    elif moved := _share_count_moved(company, column):
        stop = moved
    if stop:
        for key in ("price_earnings", "your_profit", "eps"):
            out[key] = {"value": None, "why": stop}
        return out
    out["eps"] = {"value": eps["value"], "formula": "Diluted earnings per share, latest fiscal year"}
    out["your_profit"] = {
        "value": shares * eps["value"],
        "formula": "Shares held x diluted earnings per share, latest fiscal year",
    }
    if eps["value"] > 0:
        out["price_earnings"] = {
            "value": price / eps["value"],
            "formula": "Share price / diluted earnings per share, latest fiscal year",
        }
    else:
        out["price_earnings"] = {
            "value": None,
            "why": "The company reported a net loss, so the ratio is not meaningful.",
        }
    return out


def _share_count_moved(company: Company, column: dict) -> str:
    """After a share split the old earnings per share does not fit today's price."""
    year = column["figures"]["shares_diluted"]
    newer = [q for q in company.periods("quarter")[:4] if q.end.isoformat() > column["end"]]
    for q in newer[:1]:
        now = company.column(q, check=False)["figures"]["shares_diluted"]
        if now["state"] in KNOWN and year["state"] in KNOWN and year["value"]:
            times = now["value"] / year["value"]
            if times > 1.4 or times < 0.7:
                return (
                    f"The share count is now {times:.1f} times that of the latest fiscal year, possibly after a share "
                    "split. The share price and earnings per share may not be comparable."
                )
    return ""
