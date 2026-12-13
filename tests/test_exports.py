"""Gate 5: Excel and PDF from real functions, verified against the same SQL scope."""
import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from growthos import analytics as A
from growthos import db, excel, reports
from growthos.formatting import inr


@pytest.fixture(scope="module")
def outputs(tmp_path_factory, db_path):
    out = tmp_path_factory.mktemp("out")
    c = db.connect(db_path)
    r = reports.generate_month(c, 2026, 11, out)
    yield c, out, r


def test_files_valid_and_nonempty(outputs):
    _, out, r = outputs
    assert r["status"] == "generated"
    assert r["pdf"].stat().st_size > 5_000 and r["xlsx"].stat().st_size > 50_000
    assert r["pdf"].read_bytes()[:5] == b"%PDF-"


def test_repeat_generation_is_idempotent(outputs):
    c, out, r = outputs
    again = reports.generate_month(c, 2026, 11, out)
    assert again["status"] == "up to date"


def test_workbook_structure_formulas_and_cached_values(outputs):
    c, out, r = outputs
    wf = load_workbook(r["xlsx"])                 # formula mode
    wv = load_workbook(r["xlsx"], data_only=True)  # cached values
    assert wf.sheetnames == ["Read Me", "Sales Detail", "SKU Profit", "Channel Profit", "Discount Analysis", "Inventory", "Pricing Lab"]
    sd = wv["Sales Detail"]
    assert sd.max_row - 1 == 30 * 24 * 5
    days = {sd.cell(i, 1).value for i in range(2, sd.max_row + 1)}
    assert min(days) == "2026-11-01" and max(days) == "2026-11-30"
    sp_f, sp_v = wf["SKU Profit"], wv["SKU Profit"]
    assert str(sp_f["D2"].value).startswith("=SUMIFS(")
    assert "IF(" in str(sp_f["Q2"].value)
    tot = A.period_summary(c, A.month_scope(2026, 11))["current"]
    total_row = 26  # header + 24 SKUs + total
    assert sp_v.cell(total_row, 1).value == "Total"
    assert sp_v.cell(total_row, 16).value == pytest.approx(tot["contribution_paise"] / 100, abs=0.005)
    assert sp_v.cell(total_row, 9).value == pytest.approx(tot["net_revenue_paise"] / 100, abs=0.005)
    ch = wv["Channel Profit"]
    assert ch.cell(7, 1).value == "Total"
    assert ch.cell(7, 14).value == pytest.approx(tot["contribution_paise"] / 100, abs=0.005)
    # detail formulas reconcile with cached values
    s = sum((sd.cell(i, 22).value or 0) for i in range(2, sd.max_row + 1))
    assert s == pytest.approx(tot["contribution_paise"] / 100, abs=0.01)
    assert str(wf["Sales Detail"]["V2"].value).startswith("=U2-T2")


def test_pricing_lab_matches_python(outputs):
    c, out, r = outputs
    wv = load_workbook(r["xlsx"], data_only=True)["Pricing Lab"]
    wf = load_workbook(r["xlsx"])["Pricing Lab"]
    d = excel.pricing_defaults(c, A.month_scope(2026, 11))
    py = excel.pricing_results(d)
    assert wv["B15"].value == pytest.approx(py["c0"] / 100)
    assert wv["B16"].value == pytest.approx(py["c1"] / 100)
    assert wv["B17"].value == pytest.approx(py["base"] / 100)
    assert wv["B19"].value == pytest.approx(py["scenario"] / 100)
    assert wv["B21"].value == py["needed"]
    assert str(wf["B21"].value).startswith("=IF(B16<=0")
    for i, disc in enumerate((0, 1000, 2000, 3000)):
        rr = excel.pricing_results(d, disc)
        assert wv.cell(26 + i, 5).value == pytest.approx(rr["c1"] / 100)
    assert wf.data_validations.dataValidation  # editable inputs are validated


def test_pdf_text_and_figures(outputs):
    c, out, r = outputs
    rd = PdfReader(r["pdf"])
    assert 2 <= len(rd.pages) <= 3
    text = "\n".join(p.extract_text() for p in rd.pages)
    tot = A.period_summary(c, A.month_scope(2026, 11))["current"]
    assert reports.inr(tot["contribution_paise"]) in text and reports.inr(tot["net_revenue_paise"]) in text
    for s in ("Synthetic data", "Executive summary", "Discount findings", "Three prioritised actions", "Page 2",
              "not November closing stock"):
        assert s in text, s


def test_invalid_month_rejected():
    assert reports.main(["--month", "2026-12", "--out", "unused_dir_should_not_be_created"]) == 2


def test_disclaimer_on_every_sheet_and_csv(tmp_path, conn):
    from openpyxl import load_workbook
    from growthos.config import DISCLAIMER
    from growthos.excel import build_workbook
    from growthos.formatting import csv_bytes
    import pandas as pd
    p = build_workbook(conn, 2026, 11, tmp_path / "d.xlsx")
    wb = load_workbook(p)
    for ws in wb.worksheets:
        cells = [c.value for row in ws.iter_rows(max_row=2) for c in row if isinstance(c.value, str)]
        assert any(DISCLAIMER in v for v in cells), ws.title
        assert DISCLAIMER in (ws.oddHeader.center.text or "")
    assert csv_bytes(pd.DataFrame({"a": [1]})).decode().splitlines()[1].startswith(DISCLAIMER)
