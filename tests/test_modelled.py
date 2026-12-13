"""Modelled companies: public figures are reproduced exactly; assumptions are labelled; every analysis runs."""
from __future__ import annotations

import pytest

from growthos import analytics as A
from growthos import assistant as AS
from growthos import db, modelled as M


@pytest.mark.parametrize("key", list(M.LISTED))
def test_listed_profile_totals_match_public_figures(key):
    p = M.LISTED[key]
    c = M.build(p)
    try:
        rec = M.reconcile(c, p).set_index("Measure")
        assert rec.loc["Revenue (₹ cr)", "Model"] == pytest.approx(p.revenue_cr, rel=0.002)
        assert rec.loc["Gross margin (%)", "Model"] == pytest.approx(p.gross_margin, abs=0.05)
        assert rec.loc["Advertising & promotion (% of revenue)", "Model"] == pytest.approx(p.ap_pct, abs=0.05)
        assert rec.loc["Implied overheads (% of revenue)", "Model"] > 0  # contribution covers reported EBITDA
        info = db.info(c)
        assert info.modelled and "Not actual company data" in info.disclaimer and info.snapshot == M.FY_END
        assert all(n.endswith("(modelled)") for n in db.products(c)["product_name"])
        assert M.profile_of(c).company == p.company
    finally:
        c.close()


def test_every_figure_has_status_and_listed_reported_ones_have_sources():
    for p in M.LISTED.values():
        for f in p.figures:
            assert f.status in ("reported", "calculated", "uncertain", "assumed")
            if f.status in ("reported", "uncertain"):
                assert f.source.startswith("https://"), (p.key, f.label)
            if f.status == "uncertain":
                assert f.note, (p.key, f.label)


@pytest.mark.parametrize("name,key", [("Mamaearth", "honasa"), ("dabur india ltd", "dabur"), ("PARACHUTE oil", "marico"),
                                      ("Emami Limited", "emami"), ("Jyothy Labs", "jyothy"), ("Bajaj Consumer Care", "bajaj")])
def test_find_listed_by_name_or_brand(name, key):
    assert M.find_listed(name).key == key


def test_unknown_company_is_fully_assumed_and_deterministic():
    assert M.find_listed("Crunchy Bites Pvt Ltd") is None
    p = M.assumed_profile("Crunchy Bites Pvt Ltd", "Food & beverages", revenue_cr=40, gross_margin=35, ap_pct=10)
    assert not p.listed and all(f.status == "assumed" for f in p.figures)
    assert M.generate_files(p) == M.generate_files(p)
    c = M.build(p)
    try:
        rec = M.reconcile(c, p).set_index("Measure")
        assert rec.loc["Revenue (₹ cr)", "Model"] == pytest.approx(40, rel=0.005)
        assert set(db.products(c)["category"]) == {c for c, *_ in M.GENERIC_SKUS["Food & beverages"]}
        s = db.Scope(db.info(c).history_start, db.info(c).snapshot)
        assert A.discount_tiers(c) == [1000, 2000, 3000]
        assert A.discount_analysis(c, s, 2000)["summary"]["matched_days"] > 0
        A.inventory_plan(c)
        A.decision_cards(c, A.month_scope(2026, 3))
        a = AS.ask(c, "Which product generated the highest contribution profit?", A.month_scope(2026, 3))
        assert a.supported and "Modelled estimate" in a.caveat
    finally:
        c.close()


def test_model_reports_say_modelled(tmp_path):
    from openpyxl import load_workbook
    from pypdf import PdfReader
    from growthos import reports as R
    c = M.build(M.LISTED["bajaj"])
    try:
        r = R.generate_month(c, 2026, 3, tmp_path, force=True)
        text = "".join(pg.extract_text() for pg in PdfReader(str(r["pdf"])).pages)
        assert "Modelled estimate" in text and "Synthetic data" not in text
        wb = load_workbook(r["xlsx"])
        assert all("Modelled estimate" in ws.oddHeader.center.text for ws in wb.worksheets)
    finally:
        c.close()
