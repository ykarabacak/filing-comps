import json

import httpx
import pytest

from filing_comps import answer_key, baseline, checks, extract, finder, pipeline, score, sec, study


@pytest.fixture
def setup(small_report):
    found = finder.find(small_report)
    key = score.key_table(answer_key.build(small_report))
    answers = {n: baseline.answer(n, f) for n, f in found.items()}
    return found, key, answers


def judge(setup, answers):
    found, key, rules = setup
    values = pipeline.read_values(answers, found)
    return values, score.mark(values, key), checks.run(values, pipeline.read_values(rules, found), found, answers)


def test_answer_key(setup):
    key = setup[1]
    assert key[("revenue", "current")].value == 1000e6
    assert key[("shares_diluted", "prior")].value == 100e6
    assert key[("capex", "current")].value == 80e6
    assert key[("inventory", "current")].value is None
    assert key[("short_term_debt", "current")].value == 50e6  # commercial paper + current part of long-term debt
    assert key[("short_term_debt", "prior")].value == 10e6  # a dash is zero


def test_clean_reading_is_right_and_not_flagged(setup):
    values, marks, flags = judge(setup, setup[2])
    assert set(marks.values()) == {"correct"} and flags == {}
    assert values[("revenue", "current")].anchor == "Revenues-2025-12-31"


def test_each_kind_of_mistake(setup):
    a = json.loads(json.dumps(setup[2]))
    a["income"]["revenue"].update(current="1,001")
    a["income"]["net_income"] = {"row": None, "current": None, "prior": None}
    a["balance"]["inventory"] = {"row": "R2", "current": "$300", "prior": "$250"}
    _, marks, flags = judge(setup, a)
    assert marks[("revenue", "current")] == "wrong" and marks[("revenue", "prior")] == "correct"
    assert marks[("net_income", "current")] == "missed" and marks[("inventory", "current")] == "made_up"
    assert ("revenue", "current") in flags and ("net_income", "current") in flags


def test_wrong_units_are_wrong_and_flagged(setup):
    a = json.loads(json.dumps(setup[2]))
    a["income"]["units"] = "thousands"
    _, marks, flags = judge(setup, a)
    assert marks[("revenue", "current")] == "wrong" and ("revenue", "current") in flags


def test_tax_printed_in_brackets_is_still_a_cost(setup):
    a = json.loads(json.dumps(setup[2]))
    a["income"]["income_tax"]["current"] = "(40)"
    values, _, _ = judge(setup, a)
    assert values[("income_tax", "current")].value == 40e6


def test_broken_model_output_counts_as_missed(setup):
    _, marks, _ = judge(setup, {"income": None, "balance": {"cash": "oops"}, "cashflow": {}})
    assert marks[("revenue", "current")] == "missed" and marks[("inventory", "current")] == "correct"


def test_interval_contains_the_mean():
    low, high = score.interval({"A": [True] * 9 + [False], "B": [True] * 8 + [False] * 2}, 500)
    assert low <= 0.85 <= high


def test_scramble_changes_every_number_but_not_the_layout(setup):
    found = setup[0]
    fake = study.scramble(found, "X")
    a, b = found["income"].tables[0], fake["income"].tables[0]
    assert [r.label for r in a.rows] == [r.label for r in b.rows]
    assert len(a.rows[0].cells["A"].text) == len(b.rows[0].cells["A"].text)
    changed = sum(x.cells[c].text != y.cells[c].text for x, y in zip(a.rows, b.rows, strict=True) for c in x.cells)
    assert changed >= 0.9 * sum(len(r.cells) for r in a.rows)


def test_model_call_stays_on_this_machine(setup):
    seen = []

    def handler(request):
        seen.append(request)
        reply = {"message": {"content": json.dumps(setup[2]["income"])}, "eval_count": 5, "eval_duration": 10**9}
        return httpx.Response(200, json=reply)

    out = extract.ask("any", "income", "page text", httpx.Client(transport=httpx.MockTransport(handler)))
    body = json.loads(seen[0].content)
    assert seen[0].url.host == "localhost" and body["options"]["temperature"] == 0
    assert out["answer"]["revenue"]["current"] == "$1,000"


def test_fresh_run_never_replaces_the_saved_one(setup, tmp_path, monkeypatch):
    monkeypatch.setattr(extract, "RUNS", tmp_path)
    monkeypatch.setattr(extract, "ask", lambda *a: {"answer": {}})
    path = tmp_path / "any" / "X.json"
    extract.run("any", "X", setup[0], None)
    before = path.read_text()
    monkeypatch.setattr(extract, "ask", lambda *a: {"answer": {"changed": True}})
    fresh = extract.run("any", "X", setup[0], None, fresh=True)
    assert fresh["statements"]["income"]["answer"] == {"changed": True}
    assert path.read_text() == before


def test_readme_numbers_match_the_published_data():
    """The website data is written from the saved runs, so the README cannot drift from them unseen."""
    site = json.loads((sec.ROOT / "web" / "public" / "data" / "site.json").read_text())
    readme = (sec.ROOT / "README.md").read_text()
    assert site["fingerprint"] == extract.fingerprint()
    for m in site["models"]:
        t = m["test"]
        row = f"{t['accuracy']:.1%}"
        assert row in readme and f"{t['low'] * 100:.1f} to {t['high']:.1%}" in readme
        assert f"| {t['wrong']} | {t['missed']} | {t['made_up']} |" in readme
