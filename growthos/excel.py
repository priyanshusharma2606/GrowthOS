"""Monthly Excel workbook with live SUMIFS rollups, cached formula results and a Pricing Lab."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import pandas as pd
import xlsxwriter
from xlsxwriter.utility import xl_rowcol_to_cell

from . import analytics as A
from . import db
from .config import APP_NAME, APP_SUBTITLE
from .discounts import discount_scenario, unit_pre_ad_contribution
from .metrics import safe_ratio

INR_FMT = '[<0]-₹#,##0.00;[<100000]₹#,##0.00;₹##\\,##\\,##0.00'  # Indian grouping up to ₹99,99,999.99
DETAIL_COLS = [  # header, source column (paise → ₹ when money), kind
    ("Date", "day", "text"), ("SKU", "sku", "text"), ("Brand", "brand", "text"), ("Category", "category", "text"),
    ("Product", "product_name", "text"), ("Channel", "channel", "text"), ("Discount %", "discount_bps", "pct_bps"),
    ("Available", "available_flag", "int"), ("Shipped units", "shipped_units", "int"), ("Returned units", "returned_units", "int"),
    ("Net units", None, "f_net_units"), ("Gross sales ₹", "gross_paise", "money"), ("Discount ₹", "discount_paise", "money"),
    ("Refunds ₹", "refund_paise", "money"), ("Net revenue ₹", None, "f_net_revenue"), ("COGS ₹", "cogs_paise", "money"),
    ("Channel fees ₹", "fee_paise", "money"), ("Fulfillment ₹", "fulfillment_paise", "money"),
    ("Return handling ₹", "return_cost_paise", "money"), ("Ads ₹", "ad_paise", "money"),
    ("Pre-ad contribution ₹", None, "f_pre_ad"), ("Contribution profit ₹", None, "f_contribution"),
]
COL = {h: i for i, (h, _, _) in enumerate(DETAIL_COLS)}


def _L(header: str) -> str:
    """Column letter for a Sales Detail header."""
    return xl_rowcol_to_cell(0, COL[header])[:-1]


def build_workbook(conn: sqlite3.Connection, year: int, month: int, path: Path) -> Path:
    scope = A.month_scope(year, month)
    rows = db.load_rows(conn, scope)
    if rows.empty:
        raise ValueError(f"No data for {year}-{month:02d}")
    meta = db.meta(conn)
    di = db.info(conn)
    DISCLAIMER = di.disclaimer  # noqa: N806  (dataset-aware: demo or uploaded)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.xlsx")
    wb = xlsxwriter.Workbook(str(tmp), {"strings_to_numbers": False})
    wb.set_properties({"title": f"{APP_NAME} {scope.start:%B %Y}", "subject": DISCLAIMER, "author": APP_NAME,
                       "comments": ("Modelled estimate from public data and assumptions; not actual company data." if di.modelled else
                                    "Data uploaded by the user; not audited by GrowthOS." if di.uploaded else
                                    "Synthetic data. Independent portfolio demo. No affiliation with any real company.")})
    F = {
        "title": wb.add_format({"bold": True, "font_size": 16, "font_color": "#0F5F5C"}),
        "h": wb.add_format({"bold": True, "bg_color": "#0F5F5C", "font_color": "#FFFFFF", "border": 1, "text_wrap": True, "valign": "top"}),
        "bold": wb.add_format({"bold": True}), "wrap": wb.add_format({"text_wrap": True, "valign": "top"}),
        "money": wb.add_format({"num_format": INR_FMT}), "money_b": wb.add_format({"num_format": INR_FMT, "bold": True, "top": 1}),
        "int": wb.add_format({"num_format": "#,##0"}), "int_b": wb.add_format({"num_format": "#,##0", "bold": True, "top": 1}),
        "pct": wb.add_format({"num_format": "0.0%"}), "pct_b": wb.add_format({"num_format": "0.0%", "bold": True, "top": 1}),
        "dec": wb.add_format({"num_format": "0.00"}),
        "input_money": wb.add_format({"num_format": INR_FMT, "bg_color": "#FFF4CC", "border": 1, "border_color": "#B7791F"}),
        "input_pct": wb.add_format({"num_format": "0.0%", "bg_color": "#FFF4CC", "border": 1, "border_color": "#B7791F"}),
        "input_int": wb.add_format({"num_format": "#,##0", "bg_color": "#FFF4CC", "border": 1, "border_color": "#B7791F"}),
        "red": wb.add_format({"font_color": "#B42318", "bg_color": "#FDECEA"}),
        "amber": wb.add_format({"font_color": "#7A4E0F", "bg_color": "#FFF4CC"}),
        "note": wb.add_format({"italic": True, "font_color": "#5B6169", "text_wrap": True}),
    }
    banner = f"{APP_NAME} · {APP_SUBTITLE} · {DISCLAIMER}"

    # ------------------------------------------------------------ Read Me
    ws = wb.add_worksheet("Read Me")
    ws.set_column(0, 0, 28)
    ws.set_column(1, 1, 100)
    ws.write(0, 0, f"{APP_NAME} · {scope.start:%B %Y}", F["title"])
    ws.write(1, 0, banner, F["note"])
    info = [
        ("Company", di.company + (" — modelled estimate, not company data." if di.modelled else
                                  " — data uploaded by the user." if di.uploaded else " — invented group with three invented brands.")),
        ("Period", f"{scope.start:%d %b %Y} – {scope.end:%d %b %Y} ({scope.days} days), all brands, categories, SKUs and channels."),
        ("Data status", ("Modelled estimate: company totals from public FY2025-26 figures where available, everything below company level assumed. Not actual company data. " f"Snapshot {di.snapshot:%d %b %Y}." if di.modelled else
                         f"Uploaded by the user, not audited (content hash {meta.get('content_hash')}). Snapshot {di.snapshot:%d %b %Y}."
                         if di.uploaded else
                         f"Simulated (seed {meta.get('seed')}, generator {meta.get('generator_version')}, content hash {meta.get('content_hash')}). "
                         f"Demo snapshot {di.snapshot:%d %b %Y}.")),
        ("Generated", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")),
        ("Sales Detail", "One row per day × SKU × channel for the month, including zero-sale and unlisted rows. Net units, net revenue, "
                         "pre-ad contribution and contribution are live formulas."),
        ("SKU Profit / Channel Profit", "Live SUMIFS rollups of Sales Detail. Margin = contribution ÷ net revenue (weighted)."),
        ("Discount Analysis", "Values exported from the GrowthOS matching engine (same SKU, channel and weekday; ±28 days; ≥2 controls). Association only."),
        ("Inventory", f"Current-risk appendix at the {di.snapshot:%d %b %Y} snapshot. It is NOT month-end closing stock and is excluded from monthly totals."),
        ("Pricing Lab", "Editable yellow cells (with validation). Same formulas as the app's what-if panel."),
        ("Formulas", "Net revenue = gross − discount − refunds. Pre-ad contribution = net revenue − COGS − fees − fulfillment − return handling. "
                     "Contribution profit = pre-ad contribution − ads. This is not statutory net profit (no overheads, tax, depreciation, financing)."),
        ("Rounding", "Source amounts are integer paise, rounded half-up once per row. The Pricing Lab uses ROUND(…,2) for prices and fees "
                     "(half away from zero = half-up for positive amounts), INT for floor and ROUNDUP for ceiling."),
        ("Currency format", "Indian digit grouping up to ₹99,99,999.99; larger values show standard grouping."),
        ("Cached values", "Formula results are pre-computed and stored so previewers show values; Excel recalculates on open."),
    ]
    for i, (k, v) in enumerate(info, start=3):
        ws.write(i, 0, k, F["bold"])
        ws.write(i, 1, v, F["wrap"])

    # -------------------------------------------------------- Sales Detail
    sd = wb.add_worksheet("Sales Detail")
    n = len(rows)
    for j, (h, _, _) in enumerate(DETAIL_COLS):
        sd.write(0, j, h, F["h"])
    widths = {"Product": 34, "Brand": 16, "Category": 12, "Channel": 14, "Date": 11, "SKU": 10}
    for j, (h, _, _) in enumerate(DETAIL_COLS):
        sd.set_column(j, j, widths.get(h, 13))
    r = rows.reset_index(drop=True)
    for i in range(n):
        x = i + 1
        rr = r.iloc[i]
        excel_row = x + 1
        for j, (h, src, kind) in enumerate(DETAIL_COLS):
            if kind == "text":
                sd.write_string(x, j, str(rr[src]))
            elif kind == "int":
                sd.write_number(x, j, int(rr[src]), F["int"])
            elif kind == "pct_bps":
                sd.write_number(x, j, int(rr[src]) / 10000, F["pct"])
            elif kind == "money":
                sd.write_number(x, j, int(rr[src]) / 100, F["money"])
        sd.write_formula(x, COL["Net units"], f"={_L('Shipped units')}{excel_row}-{_L('Returned units')}{excel_row}", F["int"], int(rr["net_units"]))
        sd.write_formula(x, COL["Net revenue ₹"], f"={_L('Gross sales ₹')}{excel_row}-{_L('Discount ₹')}{excel_row}-{_L('Refunds ₹')}{excel_row}",
                         F["money"], int(rr["net_revenue_paise"]) / 100)
        sd.write_formula(x, COL["Pre-ad contribution ₹"],
                         f"={_L('Net revenue ₹')}{excel_row}-{_L('COGS ₹')}{excel_row}-{_L('Channel fees ₹')}{excel_row}"
                         f"-{_L('Fulfillment ₹')}{excel_row}-{_L('Return handling ₹')}{excel_row}", F["money"], int(rr["pre_ad_paise"]) / 100)
        sd.write_formula(x, COL["Contribution profit ₹"], f"={_L('Pre-ad contribution ₹')}{excel_row}-{_L('Ads ₹')}{excel_row}",
                         F["money"], int(rr["contribution_paise"]) / 100)
    sd.freeze_panes(1, 2)
    sd.autofilter(0, 0, n, len(DETAIL_COLS) - 1)
    last = n + 1

    def rng(h: str) -> str:
        c = _L(h)
        return f"'Sales Detail'!${c}$2:${c}${last}"

    # --------------------------------------------------- rollup sheets
    def rollup(name: str, key_header: str, keys: pd.DataFrame, key_col: str, label_cols: list[tuple[str, str]]) -> None:
        w = wb.add_worksheet(name)
        metrics_ = [("Shipped units", "int", "shipped_units"), ("Returned units", "int", "returned_units"),
                    ("Net units", "int", "net_units"), ("Gross sales ₹", "money", "gross_paise"),
                    ("Discount ₹", "money", "discount_paise"), ("Net revenue ₹", "money", "net_revenue_paise"),
                    ("COGS ₹", "money", "cogs_paise"), ("Channel fees ₹", "money", "fee_paise"),
                    ("Fulfillment ₹", "money", "fulfillment_paise"), ("Return handling ₹", "money", "return_cost_paise"),
                    ("Ads ₹", "money", "ad_paise"), ("Pre-ad contribution ₹", "money", "pre_ad_paise"),
                    ("Contribution profit ₹", "money", "contribution_paise")]
        heads = [h for _, h in label_cols] + [m for m, _, _ in metrics_] + ["Contribution margin", "Contribution / net unit ₹"]
        for j, h in enumerate(heads):
            w.write(0, j, h, F["h"])
        w.set_column(0, 0, 14)
        w.set_column(1, len(label_cols) - 1, 32)
        w.set_column(len(label_cols), len(heads), 15)
        agg = A.aggregate(rows, [key_col]).set_index(key_col)
        k0 = len(label_cols)
        for i, (_, kr) in enumerate(keys.iterrows(), start=1):
            for j, (src, _) in enumerate(label_cols):
                w.write_string(i, j, str(kr[src]))
            key_cell = f"$A{i + 1}"
            a = agg.loc[kr[key_col]]
            for m, (h, kind, src) in enumerate(metrics_):
                col = k0 + m
                val = int(a[src])
                w.write_formula(i, col, f"=SUMIFS({rng(h)},{rng(key_header)},{key_cell})",
                                F["money"] if kind == "money" else F["int"], val / 100 if kind == "money" else val)
            rev = xl_rowcol_to_cell(i, k0 + 5)
            con = xl_rowcol_to_cell(i, k0 + 12)
            nu = xl_rowcol_to_cell(i, k0 + 2)
            mg = safe_ratio(a["contribution_paise"], a["net_revenue_paise"])
            cpu = safe_ratio(a["contribution_paise"], a["net_units"])
            w.write_formula(i, k0 + 13, f'=IF({rev}=0,"N/A",{con}/{rev})', F["pct"], mg if mg is not None else "N/A")
            w.write_formula(i, k0 + 14, f'=IF({nu}=0,"N/A",{con}/{nu})', F["money"], cpu / 100 if cpu is not None else "N/A")
        tr = len(keys) + 1
        w.write(tr, 0, "Total", F["bold"])
        tot = A.aggregate(rows).iloc[0]
        for m, (h, kind, src) in enumerate(metrics_):
            col = k0 + m
            cl = xl_rowcol_to_cell(0, col)[:-1]
            w.write_formula(tr, col, f"=SUM({cl}2:{cl}{tr})", F["money_b"] if kind == "money" else F["int_b"],
                            int(tot[src]) / 100 if kind == "money" else int(tot[src]))
        rev, con, nu = (xl_rowcol_to_cell(tr, k0 + c) for c in (5, 12, 2))
        w.write_formula(tr, k0 + 13, f'=IF({rev}=0,"N/A",{con}/{rev})', F["pct_b"], tot["margin"])
        w.write_formula(tr, k0 + 14, f'=IF({nu}=0,"N/A",{con}/{nu})', F["money_b"], tot["contrib_per_unit_paise"] / 100)
        cc = xl_rowcol_to_cell(1, k0 + 12)[:-1]
        w.conditional_format(f"{cc}2:{cc}{tr}", {"type": "cell", "criteria": "<", "value": 0, "format": F["red"]})
        mc = xl_rowcol_to_cell(1, k0 + 13)[:-1]
        w.conditional_format(f"{mc}2:{mc}{tr}", {"type": "cell", "criteria": "between", "minimum": 0, "maximum": 0.1, "format": F["amber"]})
        w.freeze_panes(1, k0)
        w.autofilter(0, 0, tr - 1, len(heads) - 1)
        w.write(tr + 2, 0, "Red = contribution below zero after ads. Amber = margin between 0% and 10%. Values roll up live from Sales Detail.", F["note"])

    prods = db.products(conn)
    rollup("SKU Profit", "SKU", prods, "sku", [("sku", "SKU"), ("product_name", "Product"), ("brand", "Brand")])
    chans = db.channels(conn).rename(columns={"name": "channel"})
    rollup("Channel Profit", "Channel", chans, "channel", [("channel", "Channel")])

    # ---------------------------------------------------- Discount Analysis
    da_ws = wb.add_worksheet("Discount Analysis")
    da_ws.set_column(0, 0, 34)
    da_ws.set_column(1, 8, 18)
    da_ws.write(0, 0, "Matched comparison: promotion day vs same SKU / channel / weekday full-price days (±28 days, ≥2 controls)", F["bold"])
    heads = ["Tier", "Matched days", "Unique control days", "Unmatched days", "Units/day (promo)", "Units/day (baseline)",
             "Contribution/day promo ₹", "Contribution/day baseline ₹", "Total gap ₹", "Margin promo", "Margin baseline", "Outcome"]
    for j, h in enumerate(heads):
        da_ws.write(2, j, h, F["h"])
    pair20 = None
    tiers3 = A.report_tiers(conn)
    t20 = A.default_tier(tiers3)
    for i, tier in enumerate(tiers3, start=3):
        d = A.discount_analysis(conn, scope, tier)
        s = d["summary"]
        if tier == t20:
            pair20 = d["pairs"]
        da_ws.write(i, 0, f"{tier / 100:g}% off")
        vals = [s["matched_days"], s["unique_control_days"], s["unmatched_days"]]
        for j, v in enumerate(vals, start=1):
            da_ws.write_number(i, j, v, F["int"])
        if s.get("obs"):
            da_ws.write_number(i, 4, s["obs"]["units"], F["dec"])
            da_ws.write_number(i, 5, s["exp"]["units"], F["dec"])
            da_ws.write_number(i, 6, s["obs"]["contribution"] / 100, F["money"])
            da_ws.write_number(i, 7, s["exp"]["contribution"] / 100, F["money"])
            da_ws.write_number(i, 8, s["contribution_gap"] / 100, F["money"])
            da_ws.write_number(i, 9, s["obs"]["margin"] or 0, F["pct"])
            da_ws.write_number(i, 10, s["exp"]["margin"] or 0, F["pct"])
        da_ws.write(i, 11, s["label"])
    da_ws.conditional_format("I4:I6", {"type": "cell", "criteria": "<", "value": 0, "format": F["red"]})
    da_ws.write(7, 0, "Association, not causation. Seasonality, campaign timing, control reuse and higher promo-day ad spend can bias results.", F["note"])
    if pair20 is not None and not pair20.empty:
        da_ws.write(9, 0, f"{t20 / 100:g}% tier by SKU × channel", F["bold"])
        ph = ["SKU", "Channel", "Promo days", "Matched", "Unmatched", "Units vs baseline", "Contribution gap ₹", "Outcome"]
        for j, h in enumerate(ph):
            da_ws.write(10, j, h, F["h"])
        for i, pr in enumerate(pair20.itertuples(), start=11):
            da_ws.write(i, 0, pr.sku)
            da_ws.write(i, 1, pr.channel)
            da_ws.write_number(i, 2, pr.treated_days, F["int"])
            da_ws.write_number(i, 3, pr.matched_days, F["int"])
            da_ws.write_number(i, 4, pr.unmatched_days, F["int"])
            if pr.units_delta is not None and pr.units_delta == pr.units_delta:
                da_ws.write_number(i, 5, pr.units_delta, F["pct"])
            da_ws.write_number(i, 6, pr.contribution_gap_paise / 100, F["money"])
            da_ws.write(i, 7, pr.outcome)
        da_ws.conditional_format(f"G12:G{11 + len(pair20)}", {"type": "cell", "criteria": "<", "value": 0, "format": F["red"]})
        da_ws.autofilter(10, 0, 10 + len(pair20), len(ph) - 1)
    tiers = A.tier_overview(rows)
    base_r = 13 + (len(pair20) if pair20 is not None else 0)
    da_ws.write(base_r, 0, "Observed totals by exact tier (descriptive, unmatched)", F["bold"])
    th = ["Tier", "SKU×channel days", "Shipped units", "Net revenue ₹", "Contribution ₹", "Margin"]
    for j, h in enumerate(th):
        da_ws.write(base_r + 1, j, h, F["h"])
    for i, t in enumerate(tiers.itertuples(), start=base_r + 2):
        da_ws.write(i, 0, f"{t.discount_bps // 100}%")
        da_ws.write_number(i, 1, t.pair_days, F["int"])
        da_ws.write_number(i, 2, t.shipped_units, F["int"])
        da_ws.write_number(i, 3, t.net_revenue_paise / 100, F["money"])
        da_ws.write_number(i, 4, t.contribution_paise / 100, F["money"])
        da_ws.write_number(i, 5, t.margin or 0, F["pct"])
    da_ws.freeze_panes(3, 1)

    # ------------------------------------------------------------ Inventory
    inv_ws = wb.add_worksheet("Inventory")
    inv, _ = A.inventory_plan(conn)
    inv_ws.write(0, 0, f"Current-risk appendix · snapshot {di.snapshot:%d %b %Y} · pooled all channels · NOT {scope.start:%B} closing stock", F["bold"])
    ih = [("SKU", "sku"), ("Product", "product_name"), ("Status", "status"), ("Available", "available"), ("Inbound (30 d)", "inbound_units"),
          ("Forecast/day", "daily_forecast"), ("Days of cover", "days_cover"), ("Runout", "runout_label"), ("Lead days", "lead_days"),
          ("Safety stock", "safety_stock"), ("Suggested order", "suggested_order"), ("Contribution at risk ₹ (est.)", "contribution_at_risk_paise"),
          ("Late receipts", "late_receipts"), ("Method", "method")]
    for j, (h, _) in enumerate(ih):
        inv_ws.write(2, j, h, F["h"])
    inv_ws.set_column(0, 0, 11)
    inv_ws.set_column(1, 1, 36)
    inv_ws.set_column(2, 13, 14)
    for i, rr in enumerate(inv.itertuples(), start=3):
        for j, (h, src) in enumerate(ih):
            v = getattr(rr, src)
            if src == "contribution_at_risk_paise":
                inv_ws.write_number(i, j, round(v / 100, 2), F["money"])
            elif src in ("daily_forecast", "days_cover"):
                if v is None or v != v:
                    inv_ws.write(i, j, "N/A")
                else:
                    inv_ws.write_number(i, j, float(v), F["dec"])
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                inv_ws.write_number(i, j, v, F["int"])
            else:
                inv_ws.write(i, j, str(v) if v is not None else "")
    inv_ws.conditional_format(f"C4:C{3 + len(inv)}", {"type": "text", "criteria": "containing", "value": "Critical", "format": F["red"]})
    inv_ws.conditional_format(f"C4:C{3 + len(inv)}", {"type": "text", "criteria": "containing", "value": "Out now", "format": F["red"]})
    inv_ws.conditional_format(f"C4:C{3 + len(inv)}", {"type": "text", "criteria": "containing", "value": "Watch", "format": F["amber"]})
    inv_ws.freeze_panes(3, 2)
    inv_ws.autofilter(2, 0, 2 + len(inv), len(ih) - 1)

    # ----------------------------------------------------------- Pricing Lab
    _pricing_lab(wb, F, conn, scope)

    # Disclaimer on every sheet: visible banner right of the used range (row 1) plus print header/footer.
    for w in wb.worksheets():
        w.set_header(f"&C{APP_NAME} · {DISCLAIMER}")
        w.set_footer(f"&L{DISCLAIMER}&RPage &P of &N")
        if w.name != "Read Me":
            col = (w.dim_colmax if w.dim_colmax is not None else 0) + 2
            w.write(0, col, DISCLAIMER, F["note"])
            w.set_column(col, col, 44)

    wb.close()
    tmp.replace(path)
    return path


def _default_pair(conn: sqlite3.Connection, scope) -> tuple[str, str]:
    """Demo default (the ₹299 hero face wash on Amazon) or, for other data, the pair with the most full-price units."""
    prods, chans = db.products(conn), db.channels(conn)
    if "AUR-FW-01" in set(prods["sku"]) and "Amazon" in set(chans["name"]):
        return "AUR-FW-01", "Amazon"
    rows = db.load_rows(conn, db.Scope(scope.start, scope.end))
    full = rows[rows["discount_bps"] == 0].groupby(["sku", "channel"])["shipped_units"].sum()
    if len(full) and full.max() > 0:
        sku, ch = full.idxmax()
        return str(sku), str(ch)
    pairs = db.listings(conn)
    return (str(pairs.iloc[0]["sku"]), str(pairs.iloc[0]["channel"])) if len(pairs) else (prods["sku"].iloc[0], chans["name"].iloc[0])


def pricing_defaults(conn: sqlite3.Connection, scope, sku: Optional[str] = None, channel: Optional[str] = None) -> dict:
    if sku is None or channel is None:
        sku, channel = _default_pair(conn, scope)
    p = db.products(conn).set_index("sku").loc[sku]
    ch = db.channels(conn).set_index("name").loc[channel]
    rows = db.load_rows(conn, db.Scope(scope.start, scope.end, skus=(sku,), channels=(channel,)))
    return {"sku": sku, "channel": channel, "product_name": p["product_name"], "list_paise": int(p["mrp_paise"]),
            "commission_bps": int(ch["commission_bps"]), "cogs_paise": int(p["unit_cost_paise"]),
            "fulfillment_paise": int(ch["fulfillment_paise_per_shipped_unit"]),
            "q0": int(rows.loc[rows["discount_bps"] == 0, "shipped_units"].sum()), "ads_paise": int(rows["ad_paise"].sum()),
            "extra_paise": 0, "discount_bps": 2000, "lift_bps": 3000}


def pricing_results(d: dict, discount_bps: Optional[int] = None) -> dict:
    """Python reference for the Pricing Lab (same formulas)."""
    disc = d["discount_bps"] if discount_bps is None else discount_bps
    c0 = unit_pre_ad_contribution(d["list_paise"], 0, d["commission_bps"], d["cogs_paise"], d["fulfillment_paise"])
    c1 = unit_pre_ad_contribution(d["list_paise"], disc, d["commission_bps"], d["cogs_paise"], d["fulfillment_paise"])
    r = discount_scenario(d["q0"], c0, c1, d["ads_paise"], d["extra_paise"], d["lift_bps"])
    return {"c0": c0, "c1": c1, "base": r.base_profit, "units": r.scenario_units, "scenario": r.scenario_profit,
            "delta": r.delta, "needed": r.units_needed, "req_lift": r.required_lift}


def _pricing_lab(wb, F, conn, scope) -> None:
    ws = wb.add_worksheet("Pricing Lab")
    d = pricing_defaults(conn, scope)
    ws.set_column(0, 0, 46)
    ws.set_column(1, 6, 18)
    ws.write(0, 0, f"Pricing Lab · {d['product_name']} on {d['channel']} (editable yellow cells)", F["title"])
    ws.write(1, 0, "Simplified no-returns scenario: fee proportional to the discounted price; COGS and fulfillment per unit; ads fixed for the period.", F["note"])
    inputs = [
        ("List price ₹", d["list_paise"] / 100, "input_money", {"validate": "decimal", "criteria": "between", "minimum": 1, "maximum": 100000}),
        ("Commission %", d["commission_bps"] / 10000, "input_pct", {"validate": "decimal", "criteria": "between", "minimum": 0, "maximum": 0.9}),
        ("Landed unit cost (COGS) ₹", d["cogs_paise"] / 100, "input_money", {"validate": "decimal", "criteria": "between", "minimum": 0, "maximum": 100000}),
        ("Fulfillment per unit ₹", d["fulfillment_paise"] / 100, "input_money", {"validate": "decimal", "criteria": "between", "minimum": 0, "maximum": 10000}),
        ("Baseline units Q0 (full-price units in the period)", d["q0"], "input_int", {"validate": "integer", "criteria": "between", "minimum": 0, "maximum": 10000000}),
        ("Fixed period ads A ₹", d["ads_paise"] / 100, "input_money", {"validate": "decimal", "criteria": ">=", "value": 0}),
        ("Incremental campaign spend E ₹", d["extra_paise"] / 100, "input_money", {"validate": "decimal", "criteria": ">=", "value": 0}),
        ("Proposed discount %", d["discount_bps"] / 10000, "input_pct", {"validate": "decimal", "criteria": "between", "minimum": 0, "maximum": 0.4}),
        ("Expected volume lift %", d["lift_bps"] / 10000, "input_pct", {"validate": "decimal", "criteria": "between", "minimum": 0, "maximum": 5}),
    ]
    for i, (label, val, fmt, dv) in enumerate(inputs, start=3):
        ws.write(i, 0, label)
        ws.write(i, 1, val, F[fmt])
        ws.data_validation(i, 1, i, 1, {**dv, "error_title": "Invalid input", "error_message": "Value outside the allowed range."})
    P, COMM, COGS, FUL, Q0, ADS, E, DISC, LIFT = (f"$B${r}" for r in range(4, 13))
    res = pricing_results(d)
    out = [
        ("c0 = pre-ad contribution per unit at list price ₹",
         f"=ROUND({P},2)-ROUND(ROUND({P},2)*{COMM},2)-{COGS}-{FUL}", res["c0"] / 100, "money"),
        ("c1 = pre-ad contribution per unit at proposed discount ₹",
         f"=ROUND({P}*(1-{DISC}),2)-ROUND(ROUND({P}*(1-{DISC}),2)*{COMM},2)-{COGS}-{FUL}", res["c1"] / 100, "money"),
        ("Base profit = Q0 × c0 − A ₹", f"={Q0}*B15-{ADS}", res["base"] / 100, "money"),
        ("Scenario units = floor(Q0 × (1 + lift))", f"=INT(ROUND({Q0}*(1+{LIFT}),6))", res["units"], "int"),
        ("Scenario profit = units × c1 − A − E ₹", f"=B18*B16-{ADS}-{E}", res["scenario"] / 100, "money"),
        ("Profit delta vs base ₹", "=B19-B17", res["delta"] / 100, "money"),
        ("Units to preserve base profit = ceil((Q0·c0 + E) / c1)",
         f'=IF(B16<=0,IF({Q0}*B15+{E}>0,"No profitable volume solution",0),ROUNDUP(ROUND(({Q0}*B15+{E})/B16,9),0))',
         res["needed"] if res["needed"] is not None else "No profitable volume solution", "int"),
        ("Required lift", f'=IF(OR({Q0}=0,ISTEXT(B21)),"N/A",B21/{Q0}-1)',
         res["req_lift"] if res["req_lift"] is not None else "N/A", "pct"),
    ]
    ws.write(13, 0, "Results", F["h"])
    ws.write(13, 1, "Value", F["h"])
    for i, (label, formula, val, kind) in enumerate(out, start=14):
        ws.write(i, 0, label)
        ws.write_formula(i, 1, formula, F[kind] if kind != "int" else F["int"], val)
    ws.conditional_format("B20", {"type": "cell", "criteria": "<", "value": 0, "format": F["red"]})
    # Scenario table: baseline, 10 %, 20 %, 30 % at the input lift
    ws.write(23, 0, "Discount cases (same Q0, A, E and lift as above)", F["bold"])
    heads = ["Case", "Discount", "Unit price ₹", "Fee ₹", "Pre-ad contribution/unit ₹", "Break-even units", "Scenario profit ₹"]
    for j, h in enumerate(heads):
        ws.write(24, j, h, F["h"])
    for i, disc in enumerate((0, 1000, 2000, 3000), start=25):
        rr = pricing_results(d, disc)
        row = i + 1
        ws.write(i, 0, "Baseline (full price)" if disc == 0 else f"{disc // 100}% off")
        ws.write_number(i, 1, disc / 10000, F["pct"])
        ws.write_formula(i, 2, f"=ROUND({P}*(1-B{row}),2)", F["money"], _price(d["list_paise"], disc) / 100)
        ws.write_formula(i, 3, f"=ROUND(C{row}*{COMM},2)", F["money"], _fee(_price(d["list_paise"], disc), d["commission_bps"]) / 100)
        ws.write_formula(i, 4, f"=C{row}-D{row}-{COGS}-{FUL}", F["money"], rr["c1"] / 100)
        ws.write_formula(i, 5, f'=IF(E{row}<=0,"No profitable volume solution",ROUNDUP(ROUND(({Q0}*$B$15+{E})/E{row},9),0))',
                         F["int"], rr["needed"] if rr["needed"] is not None else "No profitable volume solution")
        ws.write_formula(i, 6, f"=INT(ROUND({Q0}*(1+{LIFT}),6))*E{row}-{ADS}-{E}", F["money"], rr["scenario"] / 100)
    ws.conditional_format("G26:G29", {"type": "cell", "criteria": "<", "value": 0, "format": F["red"]})
    ws.write(30, 0, "Break-even units = units needed at that discount to match the full-price base profit plus E. "
                    "Edit the yellow cells; Excel recalculates every result.", F["note"])


def _price(list_paise: int, bps: int) -> int:
    from .metrics import discounted_unit_price
    return discounted_unit_price(list_paise, bps)


def _fee(price_paise: int, bps: int) -> int:
    from .metrics import apply_bps
    return apply_bps(price_paise, bps)
