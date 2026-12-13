"""Bring-your-own-data: templates, validation messages, exact round trip of the demo, and a non-beauty company."""
from __future__ import annotations

import io
import zipfile
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from growthos import analytics as A
from growthos import assistant as AS
from growthos import db, importer as I


def _csv(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode("utf-8")


def snack_company(days: int = 150) -> dict[str, bytes]:
    """A small invented snacks company: other categories, channels and a 15 % discount tier."""
    rng = np.random.default_rng(7)
    products = pd.DataFrame([
        ["CHP-01", "Masala Chips 60g", "Crunchy Co", "Snacks", "40", "18", "5", "30", "", ""],
        ["CHP-02", "Salted Chips 60g", "Crunchy Co", "Snacks", "35", "16.5", "5", "30", "", ""],
        ["JUC-01", "Mango Juice 1L", "Fresh Pour", "Drinks", "120", "61.25", "10", "12", "", ""],
        ["JUC-02", "Guava Juice 1L", "Fresh Pour", "Drinks", "125", "70", "10", "12", "", "2026-03-01"],
    ], columns=[c.name for c in I.TEMPLATES["products"]["columns"]])
    channels = pd.DataFrame([["Flipkart", "15", "30", "20"], ["Own Shop", "0", "8.5", "0"]],
                            columns=[c.name for c in I.TEMPLATES["channels"]["columns"]])
    start = date(2026, 1, 1)
    rows = []
    for d in range(days):
        day = start + timedelta(days=d)
        for sku, base in (("CHP-01", 40), ("CHP-02", 25), ("JUC-01", 12), ("JUC-02", 8)):
            if sku == "JUC-02" and day < date(2026, 3, 1):
                continue
            for ch, share in (("Flipkart", 0.6), ("Own Shop", 0.4)):
                if sku == "CHP-02" and ch == "Own Shop":
                    continue  # not listed there
                disc = "15" if (day.weekday() >= 5 and d % 14 < 7 and ch == "Flipkart") else "0"
                lam = base * share * (1.35 if disc != "0" else 1.0)
                u = int(rng.poisson(lam))
                r = int(rng.binomial(u, 0.03))
                stock = "0" if (sku == "JUC-01" and 60 <= d < 63) else "1"
                if stock == "0":
                    u = r = 0
                rows.append([day.isoformat(), sku, ch, u, r, disc, f"{rng.uniform(20, 60):.2f}",
                             "Weekend 15" if disc != "0" else "", stock])
    sales = pd.DataFrame(rows, columns=[c.name for c in I.TEMPLATES["sales"]["columns"]])
    inventory = pd.DataFrame([["CHP-01", 900, 10], ["CHP-02", 40, 0], ["JUC-01", 300, 0], ["JUC-02", 25, 5]],
                             columns=["sku", "on_hand", "reserved"])
    end = start + timedelta(days=days - 1)
    inbound = pd.DataFrame([["CHP-02", (end + timedelta(days=3)).isoformat(), 600, "PO-9"]],
                           columns=["sku", "eta", "quantity", "shipment_id"])
    return {"products": _csv(products), "channels": _csv(channels), "sales": _csv(sales),
            "inventory": _csv(inventory), "inbound": _csv(inbound)}


@pytest.fixture(scope="module")
def snack_conn():
    conn, rep = I.load(snack_company(), "Crunchy Foods Pvt Ltd")
    assert rep.ok, rep.errors
    yield conn
    conn.close()


# ------------------------------------------------------------ templates ---

def test_templates_zip_has_every_file_and_guide():
    z = zipfile.ZipFile(io.BytesIO(I.templates_zip()))
    names = set(z.namelist())
    assert {f"{n}.csv" for n in I.FILE_ORDER} | {"README.txt"} == names
    for n in I.FILE_ORDER:
        head = z.read(f"{n}.csv").decode().splitlines()[0].split(",")
        assert head == [c.name for c in I.TEMPLATES[n]["columns"]]


def test_blank_templates_with_examples_load():
    files = {n: I.template_csv(n) for n in I.FILE_ORDER}
    _, rep = I.build_tables(files, "Example Co")
    assert not rep.ok and any("at least 28 days" in e for e in rep.errors)  # the examples are one day only


# ---------------------------------------------------------- round trip ---

def test_demo_round_trip_is_exact(conn):
    files = I.export_dataset(conn)
    up, rep = I.load(files, "Round Trip Co")
    assert rep.ok and not rep.warnings, (rep.errors, rep.warnings)
    try:
        for t, cols in (("products", "*"), ("channels", "*"), ("listings", "*"), ("inventory_snapshot", "*"), ("inbound", "*"),
                        ("daily_sales", "day, sku, channel_id, shipped_units, returned_units, discount_bps, gross_paise, "
                                        "discount_paise, refund_paise, cogs_paise, fee_paise, fulfillment_paise, return_cost_paise, "
                                        "ad_paise, available_flag")):
            q = f"SELECT {cols} FROM {t} ORDER BY 1, 2" + (", 3" if t == "daily_sales" else "")
            assert conn.execute(q).fetchall() == up.execute(q).fetchall(), t
        s = db.Scope()
        assert A.period_summary(conn, s)["current"] == A.period_summary(up, s)["current"]
        assert A.discount_analysis(conn, s, 2000)["summary"]["contribution_gap"] == \
            A.discount_analysis(up, s, 2000)["summary"]["contribution_gap"]
        info = db.info(up)
        assert info.uploaded and info.company == "Round Trip Co" and info.snapshot == date(2026, 12, 12)
        assert "Uploaded data" in info.disclaimer and not db.info(conn).uploaded
    finally:
        up.close()


# ---------------------------------------------------------- validation ---

def _broken(**changes) -> dict[str, bytes]:
    files = snack_company(60)
    for name, fn in changes.items():
        df = pd.read_csv(io.BytesIO(files[name]), dtype=str, keep_default_na=False)
        files[name] = _csv(fn(df))
    return files


def test_missing_column_is_named():
    files = _broken(products=lambda d: d.drop(columns=["unit_cost_rupees"]))
    _, rep = I.build_tables(files, "X")
    assert rep.errors == [rep.errors[0]] and "missing required column(s): unit_cost_rupees" in rep.errors[0]


def test_row_level_errors_have_file_and_row_numbers():
    def bad_sales(d):
        d.loc[0, "units_returned"] = "999"
        d.loc[1, "sku"] = "NOPE-1"
        d.loc[2, "units_shipped"] = "ten"
        d.loc[3, "date"] = "31/02/2026"
        d.loc[4, "discount_pct"] = "95"
        return d
    _, rep = I.build_tables(_broken(sales=bad_sales), "X")
    text = "\n".join(rep.errors)
    assert "sales.csv row 2: units_returned (999) is more than units_shipped" in text
    assert "sales.csv row 3: sku 'NOPE-1' is not in products.csv" in text
    assert "sales.csv row 4: units_shipped 'ten' must be a whole number" in text
    assert "sales.csv row 5: date '31/02/2026' is not a date" in text
    assert "sales.csv row 6: discount_pct 95 is outside the allowed range" in text


def test_duplicate_sku_and_bad_money():
    def bad_products(d):
        d.loc[1, "sku"] = d.loc[0, "sku"]
        d.loc[2, "mrp_rupees"] = "abc"
        return d
    _, rep = I.build_tables(_broken(products=bad_products), "X")
    text = "\n".join(rep.errors)
    assert "products.csv row 3: sku 'CHP-01' appears more than once" in text
    assert "products.csv row 4: mrp_rupees 'abc' is not a number" in text


def test_company_name_required_and_missing_file():
    files = snack_company(60)
    files.pop("inventory")
    _, rep = I.build_tables(files, "  ")
    assert "Enter your company name." in rep.errors and "inventory.csv is required and was not uploaded." in rep.errors


def test_mixed_discounts_rejected_and_duplicates_summed():
    files = snack_company(60)
    s = pd.read_csv(io.BytesIO(files["sales"]), dtype=str, keep_default_na=False)
    dup = s.iloc[[0]].copy()
    files["sales"] = _csv(pd.concat([s, dup]))
    tables, rep = I.build_tables(files, "X")
    assert rep.ok and any("added together" in w for w in rep.warnings)
    first = tables["daily_sales"].iloc[0]
    assert first["shipped_units"] == 2 * int(s.iloc[0]["units_shipped"])
    dup["discount_pct"] = "5"
    files["sales"] = _csv(pd.concat([s, dup]))
    _, rep = I.build_tables(files, "X")
    assert not rep.ok and "different discounts" in rep.errors[0]


def test_money_is_rounded_half_up_once():
    files = snack_company(60)
    s = pd.read_csv(io.BytesIO(files["sales"]), dtype=str, keep_default_na=False)
    s.loc[0, "ad_spend_rupees"] = "10.005"
    s.loc[1, "ad_spend_rupees"] = "1,250.10"
    files["sales"] = _csv(s)
    tables, rep = I.build_tables(files, "X")
    assert rep.ok, rep.errors
    assert int(tables["daily_sales"]["ad_paise"].iloc[0]) in (1001,)  # 10.005 → ₹10.01
    assert 125010 in set(tables["daily_sales"]["ad_paise"])


def test_size_limit(monkeypatch):
    monkeypatch.setattr(I, "MAX_GRID_ROWS", 100)
    _, rep = I.build_tables(snack_company(60), "X")
    assert not rep.ok and "limit" in rep.errors[0]


# ------------------------------------------------- analysis on own data ---

def test_snack_company_runs_every_analysis(snack_conn):
    c = snack_conn
    info = db.info(c)
    assert info.company == "Crunchy Foods Pvt Ltd" and info.snapshot == date(2026, 5, 30)
    assert set(db.products(c)["category"]) == {"Snacks", "Drinks"}
    assert A.discount_tiers(c) == [1500]
    s = db.Scope(date(2026, 4, 1), date(2026, 4, 30))
    assert s.validate(info.bounds) is None and db.Scope().validate(info.bounds)  # demo default is outside this data
    summ = A.period_summary(c, s)
    assert summ["has_data"] and summ["prior"] is not None
    da = A.discount_analysis(c, db.Scope(info.history_start, info.snapshot), 1500)
    assert da["summary"]["matched_days"] > 0
    inv, details = A.inventory_plan(c)
    assert set(inv["sku"]) == {"CHP-01", "CHP-02", "JUC-01", "JUC-02"}
    assert A.complete_months(c) == [(2026, 1), (2026, 2), (2026, 3), (2026, 4)]
    A.marketing(c, s)
    A.decision_cards(c, s)
    # pre-launch days are not available; unlisted pairs are zero and unavailable
    pre = c.execute("SELECT MAX(available_flag) FROM daily_sales WHERE sku='JUC-02' AND day < '2026-03-01'").fetchone()[0]
    unl = c.execute("SELECT MAX(available_flag), SUM(shipped_units) FROM daily_sales s JOIN channels USING (channel_id) "
                    "WHERE sku='CHP-02' AND name='Own Shop'").fetchone()
    assert pre == 0 and unl == (0, 0)


def test_assistant_uses_the_uploaded_vocabulary(snack_conn):
    c = snack_conn
    s = db.Scope(date(2026, 4, 1), date(2026, 4, 30))
    ex = AS.examples(c)
    assert any("April 2026 compare with March 2026" in q for q in ex) and any("15%" in q for q in ex)
    for q in ex:
        a = AS.ask(c, q, s)
        assert a.conclusion
    a = AS.ask(c, "Compare Masala Chips across Flipkart and Own Shop", s)
    assert a.supported and "Masala Chips 60g" in a.conclusion
    a = AS.ask(c, "Which snacks sold the most units on flipkart?", s)
    assert a.supported and "Category → Snacks" in a.overrides and "Channel → Flipkart" in a.overrides
    a = AS.ask(c, "Did 20% discounts work?", s)
    assert not a.supported and "15%" in a.conclusion
    a = AS.ask(c, "How is Amazon doing on margin?", s)  # a channel this company does not have
    assert "Simulated" not in (a.caveat or "")


def test_reports_and_exports_carry_the_company_label(snack_conn, tmp_path):
    from openpyxl import load_workbook
    from growthos import reports as R
    from growthos.formatting import csv_bytes
    r = R.generate_month(snack_conn, 2026, 4, tmp_path, force=True)
    wb = load_workbook(r["xlsx"])
    label = db.info(snack_conn).disclaimer
    assert "Crunchy Foods Pvt Ltd" in label
    for ws in wb.worksheets:
        assert label in ws.oddHeader.center.text
    readme = " ".join(str(v) for row in wb["Read Me"].iter_rows(values_only=True) for v in row if v)
    assert "Synthetic" not in readme and "Crunchy Foods Pvt Ltd" in readme
    from pypdf import PdfReader
    text = "".join(p.extract_text() for p in PdfReader(str(r["pdf"])).pages)
    assert "Crunchy Foods" in text and "Synthetic data" not in text
    assert csv_bytes(pd.DataFrame({"a": [1]}), label).decode().splitlines()[1].startswith(label)
