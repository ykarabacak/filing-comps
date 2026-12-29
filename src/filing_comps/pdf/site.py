"""Write the data and the page pictures for the "PDF reports" part of the website."""

import json
from pathlib import Path

import pypdfium2

from ..score import CORRECT
from ..sec import ROOT
from . import pages, ratios, reader, study
from .turkish import BY_KEY, FIGURES, currency_of, unit_of

WEB = ROOT / "web" / "public" / "data" / "pdf"
BUILT = ROOT / "web" / "dist" / "data" / "pdf"  # the finished website, so a new report shows without a new build


def _picture_pages(report: pages.PdfReport) -> list[int]:
    return sorted({t.page for f in report.found.values() for t in f.tables})


def draw(path: Path, name: str, report: pages.PdfReport, folder: Path) -> dict[int, float]:
    """Save a picture of each statement page. Returns {page: width / height}."""
    folder.mkdir(parents=True, exist_ok=True)
    pdf, out = pypdfium2.PdfDocument(pages.load_bytes(path)), {}
    for number in _picture_pages(report):
        page = pdf[number - 1]
        width, height = page.get_size()
        target = 2400 if width > height else 1500  # two report pages on one sheet need twice the detail
        picture = page.render(scale=target / width).to_pil().convert("L")  # grey is enough, and smaller
        picture.save(folder / f"{name}-{number}.webp", quality=70)
        out[number] = round(width / height, 4)
    pdf.close()
    return out


def _reading(r: reader.Reading, flags: list[str], mark: str | None = None, truth: study.Truth | None = None) -> dict:
    out = {"v": r.value, "f": flags, "m": mark,
           "s": [{"p": s.printed, "l": s.label, "g": s.page, "a": s.anchor, "ok": s.ok} for s in r.sources]}
    if truth and mark != CORRECT:
        out["k"] = {"v": truth.value, "p": truth.printed, "g": truth.page, "l": truth.line}
    return {k: v for k, v in out.items() if v not in (None, [], "")}


def numbers(values: dict, flags: dict, marks: dict, truth: dict) -> dict:
    plain = {y: {f.key: values[(f.key, y)].value for f in FIGURES} for y in reader.YEARS}
    return {"figures": {y: {f.key: _reading(values[(f.key, y)], flags.get((f.key, y), []), marks.get((f.key, y)),
                                           truth.get((f.key, y))) for f in FIGURES} for y in reader.YEARS},
            "ratios": {"current": ratios.compute(plain["current"], plain["prior"]),
                       "prior": ratios.compute(plain["prior"])}}


def about(report: pages.PdfReport) -> dict:
    heading = " ".join(h for f in report.found.values() for t in f.tables for h in t.heading)
    return {"pages": report.pages, "restated": reader.restated(report), "units": unit_of(heading),
            "currency": currency_of(heading)}


def export(folder: Path = WEB) -> dict:
    companies = []
    for r in study.reports():
        results = {m: study.result(m, r["ticker"]) for m in (study.DEFAULT, reader.RULES)}
        if None in results.values():
            continue
        report, truth = study.parsed(r["ticker"]), study.key()[r["ticker"]]
        companies.append({
            "id": r["ticker"], **{k: r[k] for k in ("name", "group", "split", "document", "url", "kap")},
            **about(report), "shapes": draw(study.PDFS / f"{r['ticker']}.pdf", r["ticker"], report, folder / "pages"),
            "read": {m: numbers(x.values, x.flags, x.marks, truth) for m, x in results.items()}})
    data = {
        "default": study.DEFAULT, "rules": reader.RULES,
        "score": {m: study.measure(m, "test") for m in (study.DEFAULT, reader.RULES)},
        "figures": [{"key": f.key, "label": f.label, "statement": f.statement, "kind": f.kind} for f in FIGURES],
        "ratios": [{"key": r.key, "label": r.label, "kind": r.kind, "formula": r.formula,
                    "needs": [k for k in (*r.needs, *r.optional) if k in BY_KEY]} for r in ratios.RATIOS],
        "companies": companies}
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "site.json").write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False))
    return data


def add(path: Path, name: str, model: str, report: pages.PdfReport, answers: dict) -> tuple[dict, dict]:
    """Put a report of your own on the website of this machine. It has no answer key, so it has no score."""
    values = reader.read_values(answers, report)
    flags = reader.check(values, answers, report)
    ident = "own-" + "".join(c for c in pages.squeeze(name) if c.isascii() and c.isalnum())
    for folder in [WEB, *([BUILT] if BUILT.parent.exists() else [])]:
        entry = {"id": ident, "name": name, "group": "Added by you", "split": "added", "document": path.name,
                 **about(report), "shapes": draw(path, ident, report, folder / "pages"),
                 "read": {model: numbers(values, flags, {}, {})}}
        file = folder / "added.json"
        before = json.loads(file.read_text()) if file.exists() else []
        file.write_text(json.dumps([e for e in before if e["id"] != ident] + [entry], ensure_ascii=False))
    return values, flags
