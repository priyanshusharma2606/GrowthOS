"""Wikipedia lookup: infobox parsing, name matching, profile building and the app flow, all on recorded wikitext."""
from __future__ import annotations

import pytest

from growthos import modelled as M
from growthos import webdata as W

SNACKS = """{{Short description|Indian snack company}}
{{Infobox company
| name = Kurkuri Foods
| logo = Kurkuri.svg
| type = [[Privately held company|Private]]
| industry = [[Food industry|Food]]
| website = {{ubl|{{URL|kurkuri.example}}}}
| products = {{hlist|[[Snack]]s |[[Candy|sweets]] |[[Drink|beverages]] |[[potato chips]]}}
| revenue = {{up}} {{INRConvert|1280|c}} (FY24)<ref name="rev">{{cite news |title=Big snack |url=https://news.example/x}}</ref>
| operating_income = {{up}} {{INRConvert|192|c}} (FY24)<ref name="rev"/>
| net_income = {{up}} {{INRconvert|128|c}} (FY24)
| num_employees = 2,000+ (2024)
| brands = Kurkuri, Crunchy Bites
}}
'''Kurkuri Foods''' is an Indian snack maker based in [[Nagpur]], India.
"""

LISTED = """{{Infobox company
| name = Glowmark Consumer Limited
| traded_as = {{ubl|{{BSE|599999}}|{{NSE|GLOWMARK}}}}
| type = Public
| industry = Personal care
| products = {{plainlist|
* [[Shampoo]]
* Face wash
* [[Sunscreen]]
}}
| revenue = {{increase}} US$1.2 billion (2025)
| operating_income = {{increase}} US$0.18 billion (2025)
}}
Glowmark is an Indian company."""


def _page(title, text, revid=111):
    return {"title": title, "index": 1, "revisions": [{"revid": revid, "slots": {"main": {"content": text}}}]}


def test_infobox_nested_templates_and_money():
    box = W.infobox(SNACKS)
    assert box["revenue"].startswith("{{up}} {{INRConvert|1280|c}}") and "website" in box and "operating_income" in box
    assert W.parse_money(box["revenue"])[:2] == (1280.0, "2024")
    assert W.parse_money("{{INRConvert|694|b}} (2026)")[:2] == (69400.0, "2026")
    assert W.parse_money("{{INRConvert|2.5|lc}}")[0] == 250000.0
    assert W.parse_money("₹12,800 crore (FY2025)")[:2] == (12800.0, "2025")
    cr, _, usd = W.parse_money("US$1.2 billion (2025)")
    assert usd and cr == pytest.approx(1.2e9 * W.USD_INR / 1e7)
    assert W.parse_money("−₹45 crore")[0] == -45.0
    assert W.parse_money("not disclosed") == (None, "", False)
    assert W.parse_list(box["products"]) == ["Snacks", "sweets", "beverages", "potato chips"]


@pytest.mark.parametrize("q,title,ok", [("boAt", "Paper Boat", False), ("Britannia", "Britannia Industries", True),
                                         ("Nestle India", "Nestlé India", True), ("Bikaji", "Bikaji Foods International", True),
                                         ("ITC", "ITC Limited", True), ("Sharma Snacks", "Bingo (snack)", False),
                                         ("Tata Motors", "Tata Consumer Products", False)])
def test_names_match_is_strict(q, title, ok):
    assert W.names_match(q, title) is ok


def test_lookup_picks_matching_indian_company(monkeypatch):
    monkeypatch.delenv("GROWTHOS_OFFLINE", raising=False)
    pages = [_page("Kurkure", "{{Infobox brand|name=Kurkure}} snack"), _page("Kurkuri Foods", SNACKS)]
    monkeypatch.setattr(W, "_candidates", lambda q: pages)
    f, why = W.lookup("Kurkuri Foods Pvt Ltd")
    assert why == "" and f.title == "Kurkuri Foods" and f.revenue_cr == 1280 and f.operating_income_cr == 192
    assert "oldid=111" in f.url and f.company_type == "Private" and f.brands == ["Kurkuri", "Crunchy Bites"]
    monkeypatch.setattr(W, "_candidates", lambda q: [_page("Kurkuri Foods", SNACKS.replace("India", "Nepal"))])
    assert W.lookup("Kurkuri Foods")[0] is None  # not an Indian company


def test_lookup_failures_fall_back(monkeypatch):
    assert W.lookup("Anything")[1] == "online lookup is switched off"
    monkeypatch.delenv("GROWTHOS_OFFLINE", raising=False)

    def boom(q):
        raise OSError("no network")
    monkeypatch.setattr(W, "_candidates", boom)
    f, why = W.lookup("Anything")
    assert f is None and why.startswith("Wikipedia could not be reached")


def test_web_profile_calibrates_and_labels_sources():
    box = W.infobox(SNACKS)
    f = W.facts_from_infobox("Kurkuri Foods", "https://en.wikipedia.org/w/index.php?title=Kurkuri_Foods&oldid=111", box)
    p = M.web_profile(f)
    assert p.key == "web" and p.listed and p.source_name == "Wikipedia" and p.margin_label == "Operating margin"
    assert [s.category for s in p.skus] == ["Snacks", "Sweets", "Beverages", "Potato chips"]
    assert {s.brand for s in p.skus} == {"Kurkuri Foods"}  # public brands are listed, never paired with assumed products
    assert p.skus[3].mrp == 20 and p.ebitda_margin == 15.0
    rev = next(x for x in p.figures if x.label.startswith("Revenue"))
    assert rev.status == "reported" and rev.value == 1280 and "oldid=111" in rev.source
    assert next(x for x in p.figures if x.label == "Gross margin").status == "assumed"
    c = M.build(p)
    try:
        rec = M.reconcile(c, p).set_index("Measure")
        assert rec.loc["Revenue (₹ cr)", "Model"] == pytest.approx(1280, rel=0.002)
        assert "Operating margin (%)" in rec.index
    finally:
        c.close()


def test_web_profile_usd_and_few_categories():
    f = W.facts_from_infobox("Glowmark Consumer Limited", "https://en.wikipedia.org/w/index.php?oldid=5", W.infobox(LISTED))
    assert f.exchange == "NSE: GLOWMARK" and f.usd_converted
    p = M.web_profile(f)
    assert p.revenue_cr == pytest.approx(10200.0) and "US$" in p.figures[1].note
    assert [s.category for s in p.skus] == ["Shampoo", "Face wash", "Sunscreen"]
    one = W.WebFacts(title="Colourco Paints", url="u", revenue_cr=500.0, products=["Decorative paints", "Industrial goods"])
    q = M.web_profile(one, "Home care")
    assert [s.category for s in q.skus] == ["Decorative paints", "Decorative paints (small pack)", "Decorative paints (premium)"]
    none = W.WebFacts(title="Smokeco", url="u", revenue_cr=500.0, products=["Cigarettes"], brands=["Puff"])
    r = M.web_profile(none, "Food & beverages")
    assert [s.category for s in r.skus] == [c for c, *_ in M.GENERIC_SKUS["Food & beverages"]]
    assert {s.brand for s in r.skus} == {"Smokeco"}


def test_very_large_company_fits_importer_limits():
    big = W.WebFacts(title="Megacorp", url="u", revenue_cr=90000.0, products=["Biscuits", "Soap", "Detergent"])
    p = M.web_profile(big)
    c = M.build(p)
    try:
        assert M.reconcile(c, p).set_index("Measure").loc["Revenue (₹ cr)", "Model"] == pytest.approx(90000, rel=0.002)
    finally:
        c.close()


def test_welcome_uses_wikipedia_then_assumptions(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(W, "lookup", lambda name: (W.facts_from_infobox("Kurkuri Foods", "https://en.wikipedia.org/w/index.php?oldid=9",
                                                                          W.infobox(SNACKS)), "") if "kurkuri" in name else (None, "no matching Indian company article on Wikipedia"))
    at = AppTest.from_file("../app.py", default_timeout=180).run()
    at.text_input(key="welcome_company").set_value("Kurkuri")
    [b for b in at.button if b.label == "Analyse this company"][0].click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("Public data found on Wikipedia" in s.value for s in at.success)
    md = "".join(m.value for m in at.markdown)
    assert "Kurkuri Foods" in md and "1,280.0" in md and "Wikipedia" in md
    at.text_input(key="sw_name_main").set_value("Zzyzx Widgets")
    [b for b in at.button if b.label == "Analyse"][0].click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("No public data used" in w.value and "no matching Indian company" in w.value for w in at.warning)
