"""Monthly PDF report + workbook generation (idempotent CLI).

    python -m growthos.reports --month 2026-11      # one month (skips if up to date)
    python -m growthos.reports --all                # every complete month
    python -m growthos.reports --latest             # latest complete month (used at app startup)
    add --force to regenerate
"""
from __future__ import annotations

import argparse
import calendar
import json
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from reportlab.graphics.charts.barcharts import HorizontalBarChart
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle)

from . import analytics as A
from . import db
from .config import APP_NAME, APP_SUBTITLE, DB_PATH, OUTPUT_DIR, SAMPLES_DIR
from .formatting import inr as _inr, num, pct, pp

TEAL = colors.HexColor("#0F5F5C")
INK = colors.HexColor("#1F2328")
MUTED = colors.HexColor("#5B6169")
LINE = colors.HexColor("#E4DDD2")
MANIFEST = "manifest.json"


def inr(p, d: int = 0) -> str:
    """PDF uses the 'INR' prefix with Helvetica (no ₹ glyph dependency)."""
    return _inr(p, d, symbol="INR ").replace("−", "-")


_GLYPHS = {"·": "|", "×": "x", "÷": "/", "–": "-", "−": "-", "≥": ">=", "≤": "<=", "₹": "INR ", "→": "->", "≈": "~", "✓": "", "⚠": "!"}


def _t(text: str) -> str:
    """Map glyphs missing from the base-14 Helvetica encoding to ASCII equivalents."""
    for a, b in _GLYPHS.items():
        text = text.replace(a, b)
    return text


def P(text: str, style) -> Paragraph:
    return Paragraph(_t(str(text)), style)


def file_stem(year: int, month: int) -> str:
    return f"GrowthOS_{calendar.month_abbr[month]}_{year}"


# ------------------------------------------------------------------ pack ---

def build_pack(conn: sqlite3.Connection, year: int, month: int) -> dict:
    """All figures for the monthly report from the shared analytics layer (all company data)."""
    scope = A.month_scope(year, month)
    s = A.period_summary(conn, scope)
    skus = A.sku_table(conn, scope, s["rows"])
    L = A.leaders(skus)
    brands = A.brand_table(conn, scope)
    ch = A.channel_table(s["rows"])
    disc = {t: A.discount_analysis(conn, scope, t)["summary"] for t in A.report_tiers(conn)}
    mk = A.marketing(conn, scope)
    cards = A.decision_cards(conn, scope)
    inv, _ = A.inventory_plan(conn)
    return {"scope": scope, "summary": s, "skus": skus, "leaders": L, "brands": brands, "channels": ch,
            "discounts": disc, "marketing": mk, "cards": cards, "inventory": inv, "meta": db.meta(conn),
            "info": db.info(conn)}


# ------------------------------------------------------------------- pdf ---

def _styles():
    ss = getSampleStyleSheet()
    return {
        "h1": ParagraphStyle("h1", parent=ss["Heading1"], fontName="Helvetica-Bold", fontSize=17, textColor=TEAL, spaceAfter=2),
        "h2": ParagraphStyle("h2", parent=ss["Heading2"], fontName="Helvetica-Bold", fontSize=12, textColor=INK, spaceBefore=8, spaceAfter=4),
        "body": ParagraphStyle("body", parent=ss["BodyText"], fontName="Helvetica", fontSize=9, leading=12, textColor=INK, alignment=TA_LEFT),
        "small": ParagraphStyle("small", parent=ss["BodyText"], fontName="Helvetica", fontSize=7.5, leading=9.5, textColor=MUTED),
        "cell": ParagraphStyle("cell", parent=ss["BodyText"], fontName="Helvetica", fontSize=8, leading=10, textColor=INK),
    }


def _table(data, widths, header=True, align_right_from: int = 1) -> Table:
    data = [[_t(c) if isinstance(c, str) else c for c in row] for row in data]
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    style = [("FONT", (0, 0), (-1, -1), "Helvetica", 8), ("TEXTCOLOR", (0, 0), (-1, -1), INK),
             ("LINEBELOW", (0, 0), (-1, -1), 0.25, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("ALIGN", (align_right_from, 1), (-1, -1), "RIGHT"), ("TOPPADDING", (0, 0), (-1, -1), 2.5),
             ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5)]
    if header:
        style += [("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EAF2F1")),
                  ("ALIGN", (align_right_from, 0), (-1, 0), "RIGHT")]
    t.setStyle(TableStyle(style))
    return t


def _bridge_chart(cur: dict) -> Drawing:
    steps = [(s, k, sign) for s, k, sign in A.BRIDGE_STEPS]
    labels = [s for s, _, _ in steps]
    vals = [cur[k] / 100 / 1e5 * (1 if sign >= 0 else -1) for _, k, sign in steps]  # lakh rupees
    d = Drawing(170 * mm, 62 * mm)
    bc = HorizontalBarChart()
    bc.x, bc.y, bc.width, bc.height = 38 * mm, 4 * mm, 125 * mm, 52 * mm
    bc.data = [list(reversed(vals))]
    bc.categoryAxis.categoryNames = list(reversed(labels))
    bc.categoryAxis.labels.fontName = "Helvetica"
    bc.categoryAxis.labels.fontSize = 7
    bc.valueAxis.labels.fontName = "Helvetica"
    bc.valueAxis.labels.fontSize = 7
    bc.valueAxis.valueMin = min(0, min(vals) * 1.1)
    bc.valueAxis.valueMax = max(vals) * 1.1
    bc.bars[0].fillColor = TEAL
    bc.barWidth = 3 * mm
    for i, v in enumerate(reversed(vals)):
        if v < 0:
            bc.bars[(0, i)].fillColor = colors.HexColor("#B7791F")
    d.add(bc)
    d.add(String(38 * mm, 58 * mm, "Revenue-to-contribution bridge (INR lakh; costs shown negative)", fontName="Helvetica-Bold", fontSize=8, fillColor=INK))
    return d


def render_pdf(pack: dict, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.pdf")
    st = _styles()
    scope = pack["scope"]
    s = pack["summary"]
    cur, prior, comp = s["current"], s["prior"], s["comparison"]
    L = pack["leaders"]
    gen = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    period = f"{scope.start:%d %b %Y} to {scope.end:%d %b %Y}"
    di = pack["info"]
    disclaimer = di.disclaimer

    def on_page(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(15 * mm, 10 * mm, _t(f"{APP_NAME} · {disclaimer} · {period} · Generated {gen}"))
        canvas.drawRightString(195 * mm, 10 * mm, f"Page {doc.page}")
        canvas.setStrokeColor(TEAL)
        canvas.setLineWidth(1.2)
        canvas.line(15 * mm, 287 * mm, 195 * mm, 287 * mm)
        canvas.restoreState()

    doc = SimpleDocTemplate(str(tmp), pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm, bottomMargin=16 * mm,
                            title=f"{APP_NAME} monthly report {scope.start:%B %Y}", author=APP_NAME, subject=disclaimer)
    E = []
    E.append(P(f"{APP_NAME} · Monthly report · {scope.start:%B %Y}", st["h1"]))
    status = ("Data status: Modelled estimate: company totals from public FY2025-26 figures where available, everything below company level assumed. Not actual company data." if di.modelled else
              f"Data status: uploaded by the user and not audited by GrowthOS, content hash {pack['meta'].get('content_hash')}."
              if di.uploaded else
              f"Data status: simulated, seed {pack['meta'].get('seed')}, content hash {pack['meta'].get('content_hash')}.")
    E.append(P(f"{APP_SUBTITLE}. {di.company}. <b>{disclaimer}.</b> Period {period} ({scope.days} days), all brands, "
                       f"SKUs and channels. {status}", st["small"]))
    E.append(Spacer(1, 4))

    # executive summary
    E.append(P("Executive summary", st["h2"]))
    best_brand = pack["brands"].iloc[0]
    best_ch = pack["channels"].iloc[0]
    rev_daily = comp["net_revenue_paise"].get("daily_pct")
    con_daily = comp["contribution_paise"].get("daily_pct")
    bullets = [
        f"Net revenue {inr(cur['net_revenue_paise'])} and contribution profit {inr(cur['contribution_paise'])} "
        f"(margin {pct(cur['margin'])}) on {num(cur['net_units'])} net units.",
        (f"Versus {s['prior_scope'].start:%B %Y} ({s['prior_scope'].days} days): revenue per day {pct(rev_daily, signed=True)}, "
         f"contribution per day {pct(con_daily, signed=True)}, margin {pp(comp['margin_pp'])}." if prior else "No prior-period comparison available."),
        f"Best brand by contribution: {best_brand['brand']} ({inr(best_brand['contribution_paise'])}, margin {pct(best_brand['margin'])}). "
        f"Best channel: {best_ch['channel']} ({inr(best_ch['contribution_paise'])}).",
        f"Most net units: {L['units']['product_name']} ({num(L['units']['net_units'])}, margin {pct(L['units']['margin'])}). "
        f"Highest net revenue: {L['revenue']['product_name']} ({inr(L['revenue']['net_revenue_paise'])}). "
        f"Highest contribution: {L['contribution']['product_name']} ({inr(L['contribution']['contribution_paise'])}).",
    ]
    if len(L["losers"]):
        bullets.append("Loss-making after ads: " + ", ".join(f"{r.product_name} ({inr(r.contribution_paise)})" for r in L["losers"].itertuples()) + ".")
    for b in bullets:
        E.append(P("• " + b, st["body"]))

    # comparison table
    E.append(P("Period comparison", st["h2"]))
    rows = [["Metric", f"{scope.start:%b %Y} ({scope.days} d)", (f"{s['prior_scope'].start:%b %Y} ({s['prior_scope'].days} d)" if prior else "Prior"),
             "Change (total)", "Change per day"]]
    for k, label, money in (("net_revenue_paise", "Net revenue", True), ("contribution_paise", "Contribution profit", True),
                            ("net_units", "Net units", False), ("ad_paise", "Ad spend", True)):
        c = comp[k]
        rows.append([label, inr(cur[k]) if money else num(cur[k]), (inr(prior[k]) if money else num(prior[k])) if prior else "N/A",
                     (inr(c["abs"]) if money else num(c["abs"])) if c["abs"] is not None else "N/A",
                     pct(c.get("daily_pct"), signed=True) if c.get("daily_pct") is not None else c["label"]])
    rows.append(["Contribution margin", pct(cur["margin"]), pct(prior["margin"]) if prior else "N/A", pp(comp["margin_pp"]), ""])
    E.append(_table(rows, [42 * mm, 34 * mm, 34 * mm, 34 * mm, 30 * mm]))
    E.append(Spacer(1, 4))
    E.append(P("Revenue-to-contribution bridge", st["h2"]))
    bsteps = list(A.bridge(cur).itertuples())
    half = (len(bsteps) + 1) // 2
    br = [["Step", "Amount", "Step", "Amount"]]
    for i in range(half):
        l, r = bsteps[i], (bsteps[i + half] if i + half < len(bsteps) else None)
        br.append([l.step, inr(l.paise, 2), r.step if r else "", inr(r.paise, 2) if r else ""])
    E.append(_table(br, [42 * mm, 46 * mm, 42 * mm, 46 * mm]))
    E.append(P("Contribution profit is after variable costs and ads, before overheads, tax, depreciation and financing; "
                       "it is not statutory net profit. Prices are simplified and tax-exclusive.", st["small"]))

    # channels
    E.append(P("Channels ranked by contribution", st["h2"]))
    crow = [["#", "Channel", "Net units", "Net revenue", "Ads", "Contribution", "Margin"]]
    for r in pack["channels"].itertuples():
        crow.append([r.rank, r.channel, num(r.net_units), inr(r.net_revenue_paise), inr(r.ad_paise), inr(r.contribution_paise), pct(r.margin)])
    E.append(_table(crow, [8 * mm, 34 * mm, 22 * mm, 32 * mm, 26 * mm, 32 * mm, 20 * mm], align_right_from=2))
    E.append(PageBreak())

    # page 2: discounts, marketing, actions
    E.append(P("Discount findings (matched association)", st["h2"]))
    drow = [["Tier", "Matched", "Unmatched", "Units/day promo | base", "Contribution/day promo | base", "Total gap", "Outcome"]]
    for t, sm in pack["discounts"].items():
        if sm.get("obs"):
            drow.append([f"{t / 100:g}%", num(sm["matched_days"]), num(sm["unmatched_days"]),
                         f"{sm['obs']['units']:.1f} vs {sm['exp']['units']:.1f}",
                         f"{inr(sm['obs']['contribution'])} vs {inr(sm['exp']['contribution'])}", inr(sm["contribution_gap"]), sm["label"]])
        else:
            drow.append([f"{t / 100:g}%", num(sm["matched_days"]), num(sm["unmatched_days"]), "N/A", "N/A", "N/A", sm["label"]])
    E.append(_table(drow, [10 * mm, 16 * mm, 19 * mm, 34 * mm, 44 * mm, 24 * mm, 33 * mm]))
    E.append(P("Each promotion day is compared with full-price days of the same SKU, channel and weekday within ±28 days inside the month "
                       "(≥2 controls; ≥5 matched days for a directional label). Seasonality, timing, control reuse and higher promo-day ads limit "
                       "interpretation: this is an association, not a causal effect.", st["small"]))

    mk = pack["marketing"]
    E.append(P("Marketing experiment (modeled)", st["h2"]))
    b = mk["best"]
    if b is not None:
        E.append(P(
            f"Pilot <b>{inr(mk['budget_paise'])}</b> over 14 days on <b>{b['product_name']} via {b['channel']}</b>. Historical pre-ad contribution "
            f"{inr(b['pre_ad_per_unit_paise'], 2)} per retained unit; assumed cost per incremental retained unit {inr(b['cpiu_paise'], 2)} "
            f"(1.5 × historical spend per net unit). Modeled added contribution {inr(b['added_down_paise'])} / {inr(b['added_base_paise'])} / "
            f"{inr(b['added_up_paise'])} (downside / base / upside). Break-even: {num(b['break_even_units'])} incremental units. "
            f"{len(mk['eligible'])} of {len(mk['candidates'])} pairs passed the screen. Stop rule: {mk['plan']['stop_rule']}", st["body"]))
    else:
        E.append(P("No SKU × channel pair passed the screen: hold the budget.", st["body"]))

    E.append(P("Three prioritised actions", st["h2"]))
    arows = [["#", "Action", "Owner · horizon", "Impact (assumption)", "Risk", "Success metric"]]
    for i, c in enumerate(pack["cards"][:3], start=1):
        extra = f" (current risk at the {pack['info'].snapshot:%d %b %Y} snapshot)" if c["kind"] == "Inventory" else ""
        arows.append([str(i), P(f"<b>{c['title']}</b>{extra}. {c['action']}", st["cell"]),
                      P(f"{c['owner']} · {c['horizon']}", st["cell"]),
                      P(c["impact"].replace("₹", "INR "), st["cell"]), P(c["downside"], st["cell"]),
                      P(c["metric"].replace("₹", "INR "), st["cell"])])
    t = _table(arows, [6 * mm, 50 * mm, 26 * mm, 40 * mm, 30 * mm, 28 * mm], align_right_from=99)
    E.append(t)
    E.append(P("Impacts are separate estimates under different assumptions and overlap; they are not added together.", st["small"]))

    # page 3: inventory appendix (dated, separate)
    E.append(PageBreak())
    E.append(P(f"Appendix · Current inventory risk at the {di.snapshot:%d %b %Y} snapshot", st["h2"]))
    E.append(P(f"This is a separate, dated current-risk view. It is <b>not</b> {scope.start:%B} closing stock and is excluded from the "
                       "historical totals above. Pooled stock across all channels; forecasts are simulations.", st["small"]))
    inv = pack["inventory"]
    inv = inv[inv["status"].isin(["Out now", "Critical", "Watch"]) | inv["overstock"]]
    irow = [["SKU", "Product", "Status", "Avail.", "Fcst/day", "Runout", "Lead", "Order", "At risk (est.)"]]
    for r in inv.itertuples():
        irow.append([r.sku, P(r.product_name, st["cell"]), P(r.status + (" · overstock" if r.overstock else ""), st["cell"]), num(r.available),
                     f"{r.daily_forecast:.1f}", P(r.runout_label, st["cell"]), str(r.lead_days), num(r.suggested_order), inr(r.contribution_at_risk_paise)])
    E.append(_table(irow, [17 * mm, 44 * mm, 28 * mm, 13 * mm, 14 * mm, 22 * mm, 10 * mm, 13 * mm, 19 * mm], align_right_from=3))
    doc.build(E, onFirstPage=on_page, onLaterPages=on_page)
    tmp.replace(path)
    return path


def summary_text(pack: dict) -> list[str]:
    """Accessible plain-text summary shown in the app."""
    s, L = pack["summary"], pack["leaders"]
    cur, comp = s["current"], s["comparison"]
    t20 = A.default_tier(list(pack["discounts"]))
    sm = pack["discounts"][t20]
    out = [f"Net revenue {_inr(cur['net_revenue_paise'])}, contribution profit {_inr(cur['contribution_paise'])}, margin {pct(cur['margin'])}.",
           f"Most units: {L['units']['product_name']}; highest revenue: {L['revenue']['product_name']}; highest contribution: {L['contribution']['product_name']}.",
           f"Best brand: {pack['brands'].iloc[0]['brand']}; best channel: {pack['channels'].iloc[0]['channel']}.",
           f"{t20 / 100:g}% promotions: {sm['label'].lower()} ({sm['matched_days']} matched days)."]
    if s["prior"]:
        out.insert(1, f"Versus {s['prior_scope'].start:%B %Y}: revenue/day {pct(comp['net_revenue_paise'].get('daily_pct'), signed=True)}, "
                      f"contribution/day {pct(comp['contribution_paise'].get('daily_pct'), signed=True)}, margin {pp(comp['margin_pp'])}.")
    if pack["marketing"]["best"] is not None:
        b = pack["marketing"]["best"]
        out.append(f"Marketing pilot: {b['product_name']} on {b['channel']}, modeled base gain {_inr(b['added_base_paise'])} (not observed).")
    return out


# -------------------------------------------------------------- generate ---

def _manifest(out_dir: Path) -> dict:
    p = out_dir / MANIFEST
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def generate_month(conn: sqlite3.Connection, year: int, month: int, out_dir: Path = OUTPUT_DIR, force: bool = False) -> dict:
    """Idempotent: regenerates only if files are missing or the data version changed."""
    from .excel import build_workbook
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = file_stem(year, month)
    pdf, xlsx = out_dir / f"{stem}.pdf", out_dir / f"{stem}.xlsx"
    version = db.data_version(conn)
    man = _manifest(out_dir)
    key = f"{year}-{month:02d}"
    if not force and pdf.exists() and xlsx.exists() and man.get(key, {}).get("data_version") == version:
        return {"month": key, "pdf": pdf, "xlsx": xlsx, "status": "up to date"}
    pack = build_pack(conn, year, month)
    render_pdf(pack, pdf)
    build_workbook(conn, year, month, xlsx)
    man[key] = {"data_version": version, "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "pdf": pdf.name, "xlsx": xlsx.name}
    (out_dir / MANIFEST).write_text(json.dumps(man, indent=2), encoding="utf-8")
    return {"month": key, "pdf": pdf, "xlsx": xlsx, "status": "generated"}


def ensure_latest(conn: sqlite3.Connection, out_dir: Path = OUTPUT_DIR) -> dict:
    """Startup hook: render the latest complete month if missing or stale. Not a background scheduler."""
    y, m = A.latest_complete_month(db.info(conn).snapshot)
    return generate_month(conn, y, m, out_dir)


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Generate GrowthOS monthly PDF + Excel reports.")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--month", help="YYYY-MM")
    g.add_argument("--all", action="store_true", help="all complete months")
    g.add_argument("--latest", action="store_true", help="latest complete month (default)")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--out", default=str(OUTPUT_DIR))
    ap.add_argument("--samples", action="store_true", help="also copy the files into samples/")
    a = ap.parse_args(argv)
    db.ensure_database(DB_PATH)
    conn = db.connect(DB_PATH)
    if a.all:
        months = A.complete_months(conn)
    elif a.month:
        y, m = a.month.split("-")
        months = [(int(y), int(m))]
        if months[0] not in A.complete_months(conn):
            print(f"{a.month} is not a complete month in the data (latest complete: {A.latest_complete_month(db.info(conn).snapshot)})", file=sys.stderr)
            return 2
    else:
        months = [A.latest_complete_month(db.info(conn).snapshot)]
    for y, m in months:
        r = generate_month(conn, y, m, Path(a.out), a.force)
        print(f"{r['month']}: {r['status']} -> {r['pdf'].name}, {r['xlsx'].name}")
        if a.samples:
            SAMPLES_DIR.mkdir(exist_ok=True)
            for f in (r["pdf"], r["xlsx"]):
                shutil.copy2(f, SAMPLES_DIR / f.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
