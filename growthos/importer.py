"""Import a company's own data from CSV files into a private, in-memory GrowthOS database.

The user supplies five plain CSV files (rupees and percentages, not paise or basis points). This module
validates them, reports every problem with a file name and row number, derives the same money columns
the demo generator uses (gross, discount, refunds, COGS, fees, fulfillment, return handling) and returns a
SQLite connection that the rest of GrowthOS reads exactly like the demo database.

Nothing here executes user text: values are parsed as numbers, dates or labels and written with bound
parameters. The database lives in memory for one browser session and is never written to the shared
data folder.
"""
from __future__ import annotations

import io
import os
import re
import sqlite3
import tempfile
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

MAX_GRID_ROWS = 600_000          # days × SKUs × channels kept in memory for one session
MAX_FILE_ROWS = 600_000
MIN_HISTORY_DAYS = 28
RECOMMENDED_HISTORY_DAYS = 120
MAX_ERRORS_PER_FILE = 12
DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y")


@dataclass(frozen=True)
class Col:
    name: str
    required: bool
    kind: str            # text | money | pct | int | date | flag
    help: str
    default: str = ""


TEMPLATES: dict[str, dict] = {
    "products": {
        "required": True,
        "help": "One row per product (SKU).",
        "columns": [
            Col("sku", True, "text", "Your product code, unique. Example: FW-100"),
            Col("product_name", True, "text", "Product name, unique"),
            Col("brand", True, "text", "Brand name"),
            Col("category", True, "text", "Any category, e.g. Face Wash, Snacks, T-shirts"),
            Col("mrp_rupees", True, "money", "List price (MRP) per unit in ₹"),
            Col("unit_cost_rupees", True, "money", "Landed cost per unit in ₹ (COGS)"),
            Col("lead_time_days", True, "int", "Days from placing a purchase order to stock arriving (1–180)"),
            Col("case_pack", False, "int", "Units per carton; orders are rounded up to this", "1"),
            Col("pack_size", False, "text", "e.g. 100 ml", ""),
            Col("launch_date", False, "date", "First day the product could sell (YYYY-MM-DD); blank = from the start", ""),
        ],
        "example": [
            ["FW-100", "Neem Face Wash", "Brand A", "Face Wash", "299", "78", "7", "48", "100 ml", ""],
            ["SH-250", "Onion Shampoo", "Brand A", "Shampoo", "449", "126", "9", "24", "250 ml", ""],
        ],
    },
    "channels": {
        "required": True,
        "help": "One row per sales channel, with your actual fee terms.",
        "columns": [
            Col("channel", True, "text", "Channel name, e.g. Amazon, Website, Retail"),
            Col("commission_pct", True, "pct", "Commission as % of net selling price (0–90)"),
            Col("fulfillment_rupees_per_unit", False, "money", "Shipping/fulfilment cost per shipped unit in ₹", "0"),
            Col("return_handling_rupees_per_return", False, "money", "Cost per returned unit in ₹", "0"),
        ],
        "example": [
            ["Amazon", "18", "52", "40"],
            ["Website", "2.5", "72", "60"],
        ],
    },
    "sales": {
        "required": True,
        "help": ("One row per day × SKU × channel with sales. Days that are missing count as zero sales "
                 "(in stock). Several rows for the same day, SKU, channel and discount are added together."),
        "columns": [
            Col("date", True, "date", "YYYY-MM-DD (also accepts DD-MM-YYYY or DD/MM/YYYY)"),
            Col("sku", True, "text", "Must exist in products.csv"),
            Col("channel", True, "text", "Must exist in channels.csv"),
            Col("units_shipped", True, "int", "Units shipped (sold) that day"),
            Col("units_returned", False, "int", "Units returned, booked on the day of sale (≤ units shipped)", "0"),
            Col("discount_pct", False, "pct", "Discount off MRP that day (0–90). The selling price is MRP × (1 − discount)", "0"),
            Col("ad_spend_rupees", False, "money", "Ad spend for this SKU on this channel that day in ₹", "0"),
            Col("promotion", False, "text", "Promotion name, optional", ""),
            Col("in_stock", False, "flag", "1 = in stock, 0 = out of stock (demand not observed that day)", "1"),
        ],
        "example": [
            ["2026-11-01", "FW-100", "Amazon", "42", "2", "0", "1250", "", "1"],
            ["2026-11-01", "FW-100", "Website", "11", "0", "20", "600", "Weekend sale", "1"],
        ],
    },
    "inventory": {
        "required": True,
        "help": "Stock on hand per SKU at the close of the last date in sales.csv (all warehouses pooled).",
        "columns": [
            Col("sku", True, "text", "Must exist in products.csv"),
            Col("on_hand", True, "int", "Units physically in stock, including reserved units"),
            Col("reserved", False, "int", "Units already promised to orders (≤ on_hand)", "0"),
        ],
        "example": [["FW-100", "1800", "40"], ["SH-250", "650", "0"]],
    },
    "inbound": {
        "required": False,
        "help": "Optional. Purchase orders not yet received.",
        "columns": [
            Col("sku", True, "text", "Must exist in products.csv"),
            Col("eta", True, "date", "Expected arrival date"),
            Col("quantity", True, "int", "Units on order (> 0)"),
            Col("shipment_id", False, "text", "Your PO or shipment number", ""),
        ],
        "example": [["FW-100", "2026-12-20", "960", "PO-1042"]],
    },
}
FILE_ORDER = list(TEMPLATES)


@dataclass
class ImportReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    summary: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors


class _Fail(Exception):
    pass


# ----------------------------------------------------------- templates ---

def template_csv(name: str, with_example: bool = True) -> bytes:
    t = TEMPLATES[name]
    df = pd.DataFrame(t["example"] if with_example else [], columns=[c.name for c in t["columns"]])
    return df.to_csv(index=False).encode("utf-8")


def templates_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name in FILE_ORDER:
            z.writestr(f"{name}.csv", template_csv(name))
        z.writestr("README.txt", guide_text())
    return buf.getvalue()


def guide_text() -> str:
    lines = ["GrowthOS data templates", "=======================", "",
             "Fill in the CSV files and upload them on the 'Use your data' page. Columns marked * are required.",
             "Money is in rupees, percentages are numbers like 18 or 2.5. Delete the example rows first.", ""]
    for name in FILE_ORDER:
        t = TEMPLATES[name]
        lines.append(f"{name}.csv{'' if t['required'] else ' (optional)'}: {t['help']}")
        for c in t["columns"]:
            dflt = f" Default: {c.default}." if (not c.required and c.default) else ""
            lines.append(f"  {c.name}{' *' if c.required else ''}: {c.help}.{dflt}")
        lines.append("")
    lines += ["Contribution profit = net revenue - COGS - channel fees - fulfilment - return handling - ads.",
              "It is not net profit: overheads, salaries, rent, tax and depreciation are not included."]
    return "\n".join(lines)


def export_dataset(conn: sqlite3.Connection) -> dict[str, bytes]:
    """Write any GrowthOS database back out in the upload format (used for the demo sample and round-trip tests)."""
    q = lambda sql: pd.read_sql_query(sql, conn)  # noqa: E731
    products = q("SELECT sku, product_name, brand, category, mrp_paise, unit_cost_paise, lead_days, case_pack, pack_size, "
                 "launch_date FROM products ORDER BY sku")
    first_day = conn.execute("SELECT MIN(day) FROM daily_sales").fetchone()[0]
    out_p = pd.DataFrame({
        "sku": products["sku"], "product_name": products["product_name"], "brand": products["brand"],
        "category": products["category"], "mrp_rupees": products["mrp_paise"].map(_rupees_str),
        "unit_cost_rupees": products["unit_cost_paise"].map(_rupees_str), "lead_time_days": products["lead_days"],
        "case_pack": products["case_pack"], "pack_size": products["pack_size"],
        "launch_date": [("" if d == first_day else d) for d in products["launch_date"]],
    })
    ch = q("SELECT name, commission_bps, fulfillment_paise_per_shipped_unit, return_handling_paise FROM channels ORDER BY channel_id")
    out_c = pd.DataFrame({"channel": ch["name"], "commission_pct": ch["commission_bps"].map(_pct_str),
                          "fulfillment_rupees_per_unit": ch["fulfillment_paise_per_shipped_unit"].map(_rupees_str),
                          "return_handling_rupees_per_return": ch["return_handling_paise"].map(_rupees_str)})
    s = q("""SELECT s.day, s.sku, c.name AS channel, s.shipped_units, s.returned_units, s.discount_bps, s.ad_paise,
                    COALESCE(p.name, '') AS promotion, s.available_flag
             FROM daily_sales s JOIN channels c USING (channel_id)
             JOIN listings l ON l.sku = s.sku AND l.channel_id = s.channel_id
             LEFT JOIN promotions p ON p.promo_id = s.promo_id
             WHERE s.shipped_units > 0 OR s.returned_units > 0 OR s.ad_paise > 0 OR s.discount_bps > 0
                   OR s.available_flag = 0
             ORDER BY s.day, s.sku, s.channel_id""")
    # keep each listed pair visible even if it never had an active row
    out_s = pd.DataFrame({"date": s["day"], "sku": s["sku"], "channel": s["channel"], "units_shipped": s["shipped_units"],
                          "units_returned": s["returned_units"], "discount_pct": s["discount_bps"].map(_pct_str),
                          "ad_spend_rupees": s["ad_paise"].map(_rupees_str), "promotion": s["promotion"],
                          "in_stock": s["available_flag"]})
    snap = conn.execute("SELECT MAX(as_of) FROM inventory_snapshot").fetchone()[0]
    inv = pd.read_sql_query("SELECT sku, on_hand, reserved FROM inventory_snapshot WHERE as_of = ? ORDER BY sku", conn, params=[snap])
    ib = q("SELECT sku, eta, quantity, shipment_id FROM inbound ORDER BY eta, shipment_id")
    frames = {"products": out_p, "channels": out_c, "sales": out_s, "inventory": inv, "inbound": ib}
    return {k: v.to_csv(index=False).encode("utf-8") for k, v in frames.items()}


def dataset_zip(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(f"{name}.csv", data)
        z.writestr("README.txt", guide_text())
    return buf.getvalue()


def _rupees_str(paise) -> str:
    p = int(paise)
    return f"{p // 100}" if p % 100 == 0 else f"{p // 100}.{p % 100:02d}"


def _pct_str(bps) -> str:
    b = int(bps)
    return f"{b // 100}" if b % 100 == 0 else f"{b / 100:g}"


# ------------------------------------------------------------- parsing ---

def _read(name: str, data: bytes, rep: ImportReport) -> pd.DataFrame:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = data.decode("cp1252")
        except UnicodeDecodeError:
            rep.errors.append(f"{name}.csv: could not read the file as text. Save it as 'CSV UTF-8' and upload again.")
            raise _Fail
    try:
        df = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False, skip_blank_lines=True)
    except Exception as exc:  # pandas raises several parser error types
        rep.errors.append(f"{name}.csv: not a valid CSV file ({type(exc).__name__}).")
        raise _Fail
    df.columns = [re.sub(r"\s+", "_", str(c).strip().lower()) for c in df.columns]
    cols = TEMPLATES[name]["columns"]
    missing = [c.name for c in cols if c.required and c.name not in df.columns]
    if missing:
        rep.errors.append(f"{name}.csv: missing required column(s): {', '.join(missing)}. "
                          f"Expected columns: {', '.join(c.name for c in cols)}.")
        raise _Fail
    if len(df) > MAX_FILE_ROWS:
        rep.errors.append(f"{name}.csv has {len(df):,} rows; the limit is {MAX_FILE_ROWS:,}.")
        raise _Fail
    for c in cols:
        if c.name not in df.columns:
            df[c.name] = c.default
        df[c.name] = df[c.name].astype(str).str.strip()
        if not c.required:
            df.loc[df[c.name] == "", c.name] = c.default
    df = df[[c.name for c in cols]]
    df = df[~(df == "").all(axis=1)].reset_index(drop=True)
    df.index = df.index + 2  # spreadsheet row numbers (header is row 1)
    return df


class _Errs:
    def __init__(self, name: str, rep: ImportReport):
        self.name, self.rep, self.n = name, rep, 0

    def add(self, row, msg: str) -> None:
        self.n += 1
        if self.n <= MAX_ERRORS_PER_FILE:
            where = f"row {row}" if row is not None else "file"
            self.rep.errors.append(f"{self.name}.csv {where}: {msg}")
        elif self.n == MAX_ERRORS_PER_FILE + 1:
            self.rep.errors.append(f"{self.name}.csv: more problems not shown; fix the ones above and upload again.")


def _decimal(series: pd.Series, col: str, E: _Errs, lo: Decimal, hi: Optional[Decimal]) -> pd.Series:
    """Exact decimal parse (commas and ₹ allowed); invalid or out-of-range values are reported."""
    out = []
    for row, raw in series.items():
        txt = raw.replace(",", "").replace("₹", "").replace("%", "").strip()
        try:
            v = Decimal(txt)
            if not v.is_finite():
                raise InvalidOperation
        except InvalidOperation:
            E.add(row, f"{col} '{raw}' is not a number.")
            out.append(Decimal(0))
            continue
        if v < lo or (hi is not None and v > hi):
            E.add(row, f"{col} {raw} is outside the allowed range ({lo}{'' if hi is None else f'–{hi}'}).")
        out.append(v)
    return pd.Series(out, index=series.index, dtype=object)


def _scaled(series: pd.Series, col: str, E: _Errs, scale: int, lo: Decimal, hi: Optional[Decimal]) -> pd.Series:
    """Decimal value × scale, rounded half-up once to an integer (₹ → paise, % → basis points)."""
    out = pd.Series(0, index=series.index, dtype="int64")
    fast = series.str.fullmatch(r"\d{1,9}").fillna(False).astype(bool)
    if fast.any():
        v = series[fast].astype("int64")
        out[fast] = v * scale
        bad = (v < float(lo)) | ((v > float(hi)) if hi is not None else False)
        for row in v.index[bad]:
            E.add(row, f"{col} {series[row]} is outside the allowed range ({lo}{'' if hi is None else f'–{hi}'}).")
    if (~fast).any():
        slow = _decimal(series[~fast], col, E, lo, hi)
        out[~fast] = [int((x * scale).quantize(Decimal(1), rounding=ROUND_HALF_UP)) for x in slow]
    return out


def _ints(series: pd.Series, col: str, E: _Errs, lo: int, hi: Optional[int] = None) -> pd.Series:
    clean = series.str.replace(",", "", regex=False)
    ok = clean.str.fullmatch(r"-?\d{1,12}")
    for row in series.index[~ok]:
        E.add(row, f"{col} '{series[row]}' must be a whole number.")
    vals = pd.to_numeric(clean.where(ok, "0")).astype("int64")
    bad = (vals < lo) | ((vals > hi) if hi is not None else False)
    for row in vals.index[bad]:
        E.add(row, f"{col} {series[row]} is outside the allowed range ({lo}{'' if hi is None else f'–{hi}'}).")
    return vals


def _dates(series: pd.Series, col: str, E: _Errs, allow_blank: bool = False) -> pd.Series:
    uniq = {}
    for v in series.unique():
        if v == "" and allow_blank:
            uniq[v] = None
            continue
        d = None
        for fmt in DATE_FORMATS:
            try:
                d = datetime.strptime(v, fmt).date()
                break
            except ValueError:
                pass
        uniq[v] = d
    out = series.map(uniq)
    for row in series.index[out.isna() & ~((series == "") & allow_blank)]:
        E.add(row, f"{col} '{series[row]}' is not a date (use YYYY-MM-DD).")
    return out


def _unique(df: pd.DataFrame, col: str, E: _Errs) -> None:
    dup = df[col].duplicated(keep="first") & (df[col] != "")
    for row in df.index[dup]:
        E.add(row, f"{col} '{df.at[row, col]}' appears more than once; it must be unique.")
    for row in df.index[df[col] == ""]:
        E.add(row, f"{col} is empty.")


# -------------------------------------------------------------- build ---

def _half_up(num: np.ndarray, den: int) -> np.ndarray:
    return (2 * num + den) // (2 * den)


def build_tables(files: dict[str, bytes], company: str) -> tuple[Optional[dict], ImportReport]:
    """Validate the uploaded CSV files and derive GrowthOS tables. Returns (tables or None, report)."""
    rep = ImportReport()
    company = (company or "").strip()
    if not company:
        rep.errors.append("Enter your company name.")
    if len(company) > 80:
        rep.errors.append("Company name is too long (80 characters at most).")
    for name in FILE_ORDER:
        if TEMPLATES[name]["required"] and not files.get(name):
            rep.errors.append(f"{name}.csv is required and was not uploaded.")
    if rep.errors:
        return None, rep
    raw = {}
    for name in FILE_ORDER:
        if files.get(name):
            try:
                raw[name] = _read(name, files[name], rep)
            except _Fail:
                pass
    if rep.errors:
        return None, rep
    for name in ("products", "channels", "sales", "inventory"):
        if raw[name].empty:
            rep.errors.append(f"{name}.csv has no data rows.")
    if rep.errors:
        return None, rep

    # products
    p = raw["products"]
    E = _Errs("products", rep)
    _unique(p, "sku", E)
    _unique(p, "product_name", E)
    for col in ("brand", "category"):
        for row in p.index[p[col] == ""]:
            E.add(row, f"{col} is empty.")
    mrp = _scaled(p["mrp_rupees"], "mrp_rupees", E, 100, Decimal("0.01"), Decimal("10000000"))
    cost = _scaled(p["unit_cost_rupees"], "unit_cost_rupees", E, 100, Decimal(0), Decimal("10000000"))
    lead = _ints(p["lead_time_days"], "lead_time_days", E, 1, 180)
    case = _ints(p["case_pack"], "case_pack", E, 1, 100000)
    launch = _dates(p["launch_date"], "launch_date", E, allow_blank=True)
    for row in p.index[(cost > mrp) & (mrp > 0)]:
        rep.warnings.append(f"products.csv row {row}: unit cost is higher than MRP for {p.at[row, 'sku']}; every sale loses money.")

    # channels
    c = raw["channels"]
    E = _Errs("channels", rep)
    _unique(c, "channel", E)
    comm = _scaled(c["commission_pct"], "commission_pct", E, 100, Decimal(0), Decimal(90))
    fulf = _scaled(c["fulfillment_rupees_per_unit"], "fulfillment_rupees_per_unit", E, 100, Decimal(0), Decimal("100000"))
    rhand = _scaled(c["return_handling_rupees_per_return"], "return_handling_rupees_per_return", E, 100, Decimal(0), Decimal("100000"))
    if len(c) > 20:
        E.add(None, f"{len(c)} channels; the limit is 20.")
    if rep.errors:
        return None, rep

    # sales
    s = raw["sales"]
    E = _Errs("sales", rep)
    days = _dates(s["date"], "date", E)
    skus = set(p["sku"])
    chans = set(c["channel"])
    for row in s.index[~s["sku"].isin(skus)][:MAX_ERRORS_PER_FILE + 1]:
        E.add(row, f"sku '{s.at[row, 'sku']}' is not in products.csv.")
    for row in s.index[~s["channel"].isin(chans)][:MAX_ERRORS_PER_FILE + 1]:
        E.add(row, f"channel '{s.at[row, 'channel']}' is not in channels.csv.")
    shipped = _ints(s["units_shipped"], "units_shipped", E, 0, 1_000_000_000)
    returned = _ints(s["units_returned"], "units_returned", E, 0, 1_000_000_000)
    disc = _scaled(s["discount_pct"], "discount_pct", E, 100, Decimal(0), Decimal(90))
    ad = _scaled(s["ad_spend_rupees"], "ad_spend_rupees", E, 100, Decimal(0), Decimal("10000000000"))  # up to ₹1,000 cr a day
    instock = _ints(s["in_stock"], "in_stock", E, 0, 1)
    for row in s.index[returned > shipped][:MAX_ERRORS_PER_FILE + 1]:
        E.add(row, f"units_returned ({returned[row]}) is more than units_shipped ({shipped[row]}).")
    if rep.errors:
        return None, rep

    sales = pd.DataFrame({"day": pd.to_datetime(days).astype("datetime64[ns]"), "sku": s["sku"], "channel": s["channel"], "shipped": shipped,
                          "returned": returned, "disc": disc, "ad": ad, "promo": s["promotion"], "avail": instock})
    key = ["day", "sku", "channel"]
    mixed = sales.groupby(key)["disc"].nunique()
    if (mixed > 1).any():
        d, k, ch = mixed[mixed > 1].index[0]
        rep.errors.append(f"sales.csv: {k} on {ch} has different discounts on {d:%Y-%m-%d}. Use one discount per day, SKU and "
                          f"channel ({int((mixed > 1).sum())} such day(s)).")
        return None, rep
    if sales.duplicated(key).any():
        n = int(sales.duplicated(key).sum())
        rep.warnings.append(f"sales.csv: {n:,} extra row(s) for the same day, SKU and channel were added together.")
        sales = sales.groupby(key, as_index=False).agg(shipped=("shipped", "sum"), returned=("returned", "sum"),
                                                       disc=("disc", "first"), ad=("ad", "sum"),
                                                       promo=("promo", lambda x: next((v for v in x if v), "")),
                                                       avail=("avail", "min"))

    start, end = sales["day"].min().date(), sales["day"].max().date()
    n_days = (end - start).days + 1
    if n_days < MIN_HISTORY_DAYS:
        rep.errors.append(f"sales.csv covers {n_days} day(s) ({start} to {end}); at least {MIN_HISTORY_DAYS} days are needed.")
        return None, rep
    if n_days < RECOMMENDED_HISTORY_DAYS:
        rep.warnings.append(f"Only {n_days} days of sales history. Forecast backtests and month comparisons work best with "
                            f"{RECOMMENDED_HISTORY_DAYS}+ days.")
    grid = n_days * len(p) * len(c)
    if grid > MAX_GRID_ROWS:
        rep.errors.append(f"{n_days} days × {len(p)} products × {len(c)} channels = {grid:,} rows, above the {MAX_GRID_ROWS:,} "
                          "limit for this free demo. Upload a shorter period or fewer products.")
        return None, rep

    # inventory and inbound
    inv = raw["inventory"]
    E = _Errs("inventory", rep)
    _unique(inv, "sku", E)
    for row in inv.index[~inv["sku"].isin(skus)]:
        E.add(row, f"sku '{inv.at[row, 'sku']}' is not in products.csv.")
    on_hand = _ints(inv["on_hand"], "on_hand", E, 0)
    reserved = _ints(inv["reserved"], "reserved", E, 0)
    for row in inv.index[reserved > on_hand]:
        E.add(row, f"reserved ({reserved[row]}) is more than on_hand ({on_hand[row]}).")
    ib = raw.get("inbound")
    ib_out = pd.DataFrame(columns=["shipment_id", "sku", "eta", "quantity"])
    if ib is not None and not ib.empty:
        E = _Errs("inbound", rep)
        for row in ib.index[~ib["sku"].isin(skus)]:
            E.add(row, f"sku '{ib.at[row, 'sku']}' is not in products.csv.")
        eta = _dates(ib["eta"], "eta", E)
        qty = _ints(ib["quantity"], "quantity", E, 1)
        ids = [sid or f"IB-{i:04d}" for i, sid in enumerate(ib["shipment_id"], start=1)]
        if len(set(ids)) != len(ids):
            E.add(None, "shipment_id values must be unique.")
        if not rep.errors:
            ib_out = pd.DataFrame({"shipment_id": ids, "sku": ib["sku"].tolist(),
                                   "eta": [d.isoformat() for d in eta], "quantity": qty.tolist()})
            late = int((pd.to_datetime(ib_out["eta"]) <= pd.Timestamp(end)).sum())
            if late:
                rep.warnings.append(f"inbound.csv: {late} shipment(s) have an ETA on or before {end}; they are treated as "
                                    "already inside on-hand stock.")
    if rep.errors:
        return None, rep
    missing_inv = sorted(skus - set(inv["sku"]))
    if missing_inv:
        rep.warnings.append(f"{len(missing_inv)} product(s) are not in inventory.csv and are treated as zero stock: "
                            + ", ".join(missing_inv[:8]) + ("…" if len(missing_inv) > 8 else ""))
    no_sales = sorted(skus - set(sales["sku"]))
    if no_sales:
        rep.warnings.append(f"{len(no_sales)} product(s) have no rows in sales.csv and are treated as not listed on any channel.")

    # ---- derive GrowthOS tables (same arithmetic as the demo generator)
    pid = {k: i for i, k in enumerate(p["sku"])}
    products = pd.DataFrame({
        "sku": p["sku"].values, "brand": p["brand"].values, "category": p["category"].values,
        "product_name": p["product_name"].values, "pack_size": p["pack_size"].values,
        "mrp_paise": mrp.values, "unit_cost_paise": cost.values, "lead_days": lead.values, "case_pack": case.values,
        "launch_date": [max(d, start).isoformat() if d else start.isoformat() for d in launch.values],
    })
    channels = pd.DataFrame({"channel_id": np.arange(1, len(c) + 1), "name": c["channel"].values,
                             "commission_bps": comm.values, "fulfillment_paise_per_shipped_unit": fulf.values,
                             "return_handling_paise": rhand.values})
    cid = dict(zip(channels["name"], channels["channel_id"]))
    listings = sales[["sku", "channel"]].drop_duplicates()
    listings = pd.DataFrame({"sku": listings["sku"].values, "channel_id": listings["channel"].map(cid).values})

    promos = sales[sales["disc"] > 0][["promo", "disc", "day"]].copy()
    promos["promo"] = [n if n else f"Unlabelled {b / 100:g}% discount" for n, b in zip(promos["promo"], promos["disc"])]
    pt = promos.groupby(["promo", "disc"]).agg(start=("day", "min"), end=("day", "max")).reset_index()
    pt["promo_id"] = [f"U{i:04d}" for i in range(1, len(pt) + 1)]
    promotions = pd.DataFrame({"promo_id": pt["promo_id"], "name": pt["promo"], "discount_bps": pt["disc"].astype("int64"),
                               "start_day": pt["start"].dt.strftime("%Y-%m-%d"), "end_day": pt["end"].dt.strftime("%Y-%m-%d")})
    promo_key = {(n, int(b)): i for n, b, i in zip(pt["promo"], pt["disc"], pt["promo_id"])}

    all_days = pd.date_range(start, end, freq="D").astype("datetime64[ns]")
    grid_df = pd.MultiIndex.from_product([all_days, products["sku"], channels["name"]], names=key).to_frame(index=False)
    m = grid_df.merge(sales.assign(listed=1), on=key, how="left")
    lst = set(zip(listings["sku"], listings["channel_id"].map(dict(zip(channels["channel_id"], channels["name"])))))
    listed = np.array([(k, ch) in lst for k, ch in zip(m["sku"], m["channel"])])
    launch_ts = m["sku"].map(dict(zip(products["sku"], pd.to_datetime(products["launch_date"]))))
    has_row = m["shipped"].notna().to_numpy()
    for col in ("shipped", "returned", "disc", "ad"):
        m[col] = m[col].fillna(0).astype("int64")
    avail = np.where(has_row, m["avail"].fillna(1).to_numpy(), 1).astype("int64")
    avail = np.where(listed & (m["day"] >= launch_ts).to_numpy(), avail, 0)
    sold_early = (~listed | (m["day"] < launch_ts).to_numpy()) & has_row & (m["shipped"].to_numpy() > 0)
    if sold_early.any():
        rep.warnings.append(f"{int(sold_early.sum()):,} sales row(s) fall before the product's launch_date; launch_date was moved earlier.")
        early = m.loc[sold_early].groupby("sku")["day"].min()
        for k, d in early.items():
            products.loc[products["sku"] == k, "launch_date"] = min(pd.Timestamp(products.loc[products["sku"] == k, "launch_date"].iloc[0]), d).strftime("%Y-%m-%d")
        launch_ts = m["sku"].map(dict(zip(products["sku"], pd.to_datetime(products["launch_date"]))))
        avail = np.where(has_row, m["avail"].fillna(1).to_numpy(), 1).astype("int64")
        avail = np.where(listed & (m["day"] >= launch_ts).to_numpy(), avail, 0)

    prod_ix = products.set_index("sku")
    ch_ix = channels.set_index("name")
    mrp_p = m["sku"].map(prod_ix["mrp_paise"]).to_numpy(dtype="int64")
    cost_p = m["sku"].map(prod_ix["unit_cost_paise"]).to_numpy(dtype="int64")
    comm_b = m["channel"].map(ch_ix["commission_bps"]).to_numpy(dtype="int64")
    fulf_p = m["channel"].map(ch_ix["fulfillment_paise_per_shipped_unit"]).to_numpy(dtype="int64")
    rh_p = m["channel"].map(ch_ix["return_handling_paise"]).to_numpy(dtype="int64")
    shipped_a, returned_a, disc_a = m["shipped"].to_numpy(), m["returned"].to_numpy(), m["disc"].to_numpy()
    unit = _half_up(mrp_p * (10_000 - disc_a), 10_000)
    gross = mrp_p * shipped_a
    billed = unit * shipped_a
    refund = unit * returned_a
    net_rev = billed - refund
    promo_ids = [promo_key.get((n if n else f"Unlabelled {b / 100:g}% discount", int(b))) if b > 0 else None
                 for n, b in zip(m["promo"].fillna(""), disc_a)]
    daily = pd.DataFrame({
        "day": m["day"].dt.strftime("%Y-%m-%d"), "sku": m["sku"], "channel_id": m["channel"].map(cid).astype("int64"),
        "shipped_units": shipped_a, "returned_units": returned_a, "discount_bps": disc_a,
        "gross_paise": gross, "discount_paise": gross - billed, "refund_paise": refund,
        "cogs_paise": cost_p * (shipped_a - returned_a), "fee_paise": _half_up(net_rev * comm_b, 10_000),
        "fulfillment_paise": fulf_p * shipped_a, "return_cost_paise": rh_p * returned_a,
        "ad_paise": m["ad"].to_numpy(), "promo_id": promo_ids, "available_flag": avail,
    })
    inv_map = dict(zip(inv["sku"], zip(on_hand, reserved)))
    snapshot = pd.DataFrame([{"as_of": end.isoformat(), "sku": k, "on_hand": int(inv_map.get(k, (0, 0))[0]),
                              "reserved": int(inv_map.get(k, (0, 0))[1])} for k in products["sku"]])
    tables = dict(products=products, channels=channels, listings=listings, promotions=promotions, daily_sales=daily,
                  inventory_snapshot=snapshot, inbound=ib_out)
    rep.summary = {"company": company, "start": start, "end": end, "days": n_days, "products": len(products),
                   "brands": int(products["brand"].nunique()), "categories": int(products["category"].nunique()),
                   "channels": len(channels), "sales_rows": int(len(s)), "grid_rows": int(len(daily)),
                   "units": int(shipped_a.sum()), "net_revenue_paise": int(net_rev.sum())}
    return tables, rep


def open_dataset(tables: dict, company: str, source: str = "upload", extra_meta: Optional[dict] = None) -> sqlite3.Connection:
    """Write the tables through the normal (validated, foreign-key-checked) writer, then move them into memory."""
    from .seed import write_database
    start = tables["daily_sales"]["day"].min()
    end = tables["daily_sales"]["day"].max()
    meta = {"source": source, "company": company.strip(), "seed": "n/a", "generator_version": source,
            "history_start": start, "snapshot_date": end, **(extra_meta or {})}
    fd, tmp_name = tempfile.mkstemp(prefix="growthos_upload_", suffix=".db")
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        tmp.unlink(missing_ok=True)
        write_database(tmp, tables, meta_override=meta)
        mem = sqlite3.connect(":memory:", check_same_thread=False)
        with sqlite3.connect(tmp) as disk:
            disk.backup(mem)
        disk.close()
        mem.execute("PRAGMA foreign_keys = ON")
        return mem
    finally:
        for f in (tmp, tmp.with_suffix(".tmp.db")):
            try:
                f.unlink(missing_ok=True)
            except OSError:
                pass


def load(files: dict[str, bytes], company: str) -> tuple[Optional[sqlite3.Connection], ImportReport]:
    tables, rep = build_tables(files, company)
    if tables is None:
        return None, rep
    try:
        return open_dataset(tables, company), rep
    except (sqlite3.DatabaseError, RuntimeError) as exc:
        rep.errors.append(f"The data could not be stored ({type(exc).__name__}: {str(exc)[:200]}).")
        return None, rep


def files_from_zip(data: bytes) -> dict[str, bytes]:
    """Accept one ZIP holding the CSV files (names like sales.csv, any folder)."""
    out = {}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for info in z.infolist():
            base = Path(info.filename).name.lower()
            stem = base[:-4] if base.endswith(".csv") else None
            if stem in TEMPLATES and info.file_size <= 200 * 1024 * 1024:
                out[stem] = z.read(info)
    return out
