"""Deterministic synthetic data generator (seed 42).

Everything here is simulated. Brands, products, channel fees and demand are invented
for an independent portfolio demo and say nothing about any real company.

Intentional patterns (documented in docs/DATA_DICTIONARY.md):
* Sunscreen peaks in May, moisturiser peaks around new year; mild festive bump Oct/Nov.
* Brand trends: Neelam growing fast, Aurelia growing, Kesari slowly declining.
* Repeated 10 / 20 / 30 % promotions; elastic premium SKUs can profit from discounts,
  low-margin mass SKUs usually do not. Ads are lifted 50 % on promotion days (a confounder).
* High-volume low-margin SKU (KES-FW-01), lower-volume high-contribution SKU (NEE-MO-01),
  structurally loss-making combinations (KES-MO-02 on Blinkit / D2C after ads).
* KES-SS-02 demand fades to zero from Sep 2026 (genuine zero-demand history, overstocked).
* NEE-SH-02 launches 24 Nov 2026 (sparse history).
* SKU-wide stock-outs are marked available_flag = 0 and treated as censored.
* The inventory snapshot is generated separately from sales, using trailing demand
  and a designed days-of-cover per SKU (urgent, late inbound, overstock, out-of-stock).
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from .config import (GENERATOR_VERSION, HISTORY_START, SEED, SNAPSHOT_DATE, SQL_DIR)

# --------------------------------------------------------------- catalogue ---
# sku, brand, category, name, pack, mrp ₹, cost ₹, lead days, case pack, base units/day, elasticity
PRODUCTS = [
    ("AUR-FW-01", "Aurelia Naturals", "Face Wash", "Aurelia Neem & Tulsi Face Wash", "100 ml", 299, 78, 7, 48, 115, 2.0),
    ("AUR-FW-02", "Aurelia Naturals", "Face Wash", "Aurelia Vitamin C Glow Face Wash", "150 ml", 399, 104, 8, 36, 34, 2.3),
    ("AUR-SH-01", "Aurelia Naturals", "Shampoo", "Aurelia Onion & Bhringraj Shampoo", "250 ml", 449, 126, 9, 24, 44, 2.0),
    ("AUR-SH-02", "Aurelia Naturals", "Shampoo", "Aurelia Rice Water Shampoo", "400 ml", 599, 174, 9, 24, 24, 1.9),
    ("AUR-SS-01", "Aurelia Naturals", "Sunscreen", "Aurelia Mineral Sunscreen SPF 50", "50 g", 499, 135, 12, 48, 30, 2.1),
    ("AUR-SS-02", "Aurelia Naturals", "Sunscreen", "Aurelia Aloe Gel Sunscreen SPF 30", "80 g", 349, 98, 10, 48, 28, 2.0),
    ("AUR-MO-01", "Aurelia Naturals", "Moisturiser", "Aurelia Shea & Saffron Night Cream", "50 g", 649, 156, 11, 36, 13, 2.4),
    ("AUR-MO-02", "Aurelia Naturals", "Moisturiser", "Aurelia Oat Milk Daily Moisturiser", "200 ml", 399, 112, 8, 24, 22, 2.1),
    ("KES-FW-01", "Kesari Labs", "Face Wash", "Kesari Ubtan Face Wash", "150 ml", 199, 76, 10, 72, 150, 1.6),
    ("KES-FW-02", "Kesari Labs", "Face Wash", "Kesari Charcoal Oil-Control Face Wash", "100 ml", 249, 88, 6, 72, 58, 1.7),
    ("KES-SH-01", "Kesari Labs", "Shampoo", "Kesari Amla Shikakai Shampoo", "650 ml", 349, 128, 7, 24, 66, 1.5),
    ("KES-SH-02", "Kesari Labs", "Shampoo", "Kesari Tea Tree Anti-Dandruff Shampoo", "340 ml", 299, 104, 7, 36, 52, 1.6),
    ("KES-SS-01", "Kesari Labs", "Sunscreen", "Kesari Matte Sunscreen SPF 50", "50 g", 299, 102, 9, 60, 38, 1.7),
    ("KES-SS-02", "Kesari Labs", "Sunscreen", "Kesari Kids Sunscreen SPF 30", "100 ml", 399, 140, 12, 48, 11, 1.5),
    ("KES-MO-01", "Kesari Labs", "Moisturiser", "Kesari Cocoa Body Lotion", "400 ml", 299, 112, 6, 24, 48, 1.6),
    ("KES-MO-02", "Kesari Labs", "Moisturiser", "Kesari Kesar Cold Cream", "100 g", 179, 70, 5, 96, 62, 1.5),
    ("NEE-FW-01", "Neelam Botanica", "Face Wash", "Neelam Salicylic Clarifying Cleanser", "120 ml", 549, 112, 12, 36, 29, 2.7),
    ("NEE-FW-02", "Neelam Botanica", "Face Wash", "Neelam Ceramide Gentle Cleanser", "200 ml", 699, 138, 13, 24, 17, 2.8),
    ("NEE-SH-01", "Neelam Botanica", "Shampoo", "Neelam Biotin Strength Shampoo", "300 ml", 699, 150, 13, 24, 19, 2.6),
    ("NEE-SH-02", "Neelam Botanica", "Shampoo", "Neelam Scalp Repair Shampoo", "200 ml", 849, 176, 14, 24, 12, 2.6),
    ("NEE-SS-01", "Neelam Botanica", "Sunscreen", "Neelam Invisible Fluid Sunscreen SPF 50+", "50 ml", 799, 160, 14, 48, 25, 2.9),
    ("NEE-SS-02", "Neelam Botanica", "Sunscreen", "Neelam Tinted Sunscreen SPF 40", "30 ml", 649, 142, 12, 48, 14, 2.7),
    ("NEE-MO-01", "Neelam Botanica", "Moisturiser", "Neelam Barrier Repair Cream", "50 g", 899, 172, 14, 24, 11, 3.0),
    ("NEE-MO-02", "Neelam Botanica", "Moisturiser", "Neelam Hyaluronic Water Gel", "100 g", 749, 158, 12, 24, 15, 2.8),
]

# channel_id, name, commission bps, fulfillment ₹/shipped unit, return handling ₹/return,
# return-rate bps, ad intensity bps of expected revenue, elasticity multiplier
CHANNELS = [
    (1, "Amazon", 1800, 52, 40, 600, 800, 1.10),
    (2, "Nykaa", 2200, 38, 35, 400, 650, 1.00),
    (3, "Blinkit", 2600, 48, 25, 200, 600, 1.20),
    (4, "D2C Website", 250, 72, 60, 500, 1300, 0.90),
    (5, "Offline Retail", 2800, 14, 10, 100, 0, 0.80),
]
CHANNEL_SHARE = {1: 0.36, 2: 0.20, 3: 0.14, 4: 0.12, 5: 0.18}
ONLINE = [1, 2, 3, 4]

BRAND_TREND = {"Aurelia Naturals": 0.15, "Kesari Labs": -0.08, "Neelam Botanica": 0.28}  # log growth / year

# SKU-specific ad multipliers (simulate over-spending pockets)
AD_MULT = {("KES-MO-02", 3): 4.0, ("KES-MO-02", 4): 2.2, ("KES-FW-01", 4): 1.8,
           ("AUR-MO-02", 4): 2.0, ("NEE-MO-01", 2): 0.6}

LAUNCH = {"NEE-SH-02": date(2026, 11, 24)}
PHASE_OUT = {"KES-SS-02": date(2026, 9, 1)}
STOCKOUTS = [  # SKU-wide (all channels) stock-outs → censored demand
    ("NEE-SS-02", date(2026, 7, 10), date(2026, 7, 24)),
    ("AUR-SH-02", date(2025, 9, 3), date(2025, 9, 12)),
    ("KES-SH-01", date(2026, 11, 24), date(2026, 11, 26)),
    ("KES-FW-02", date(2026, 12, 10), date(2026, 12, 12)),  # out of stock at snapshot
]


def listed(sku: str, brand: str, category: str, channel_id: int) -> bool:
    if sku == "AUR-FW-01":
        return True  # the ₹299 hero face wash is on all five channels
    if channel_id in (1, 2, 4):
        return True
    if channel_id == 3:  # quick commerce: fast movers only
        return category in ("Face Wash", "Shampoo") or sku in ("KES-MO-02", "KES-SS-01", "AUR-SS-02")
    if channel_id == 5:  # offline: Kesari + a few Aurelia
        return brand == "Kesari Labs" or sku in ("AUR-SH-01", "AUR-MO-02")
    return False


# -------------------------------------------------------------- promotions ---

def _weekends(year: int, month: int) -> list[date]:
    d = date(year, month, 1)
    fridays = []
    while d.month == month:
        if d.weekday() == 4 and (d + timedelta(days=2)).month == month:
            fridays.append(d)
        d += timedelta(days=1)
    return fridays


def build_promotions(rng: np.random.Generator, skus: list[str]) -> list[dict]:
    """Return promotions with participating SKUs and channels. Earlier entries win overlaps."""
    by_cat = {c: [p[0] for p in PRODUCTS if p[2] == c] for c in ("Face Wash", "Shampoo", "Sunscreen", "Moisturiser")}
    kes = [p[0] for p in PRODUCTS if p[1] == "Kesari Labs"]
    nee = [p[0] for p in PRODUCTS if p[1] == "Neelam Botanica"]
    aur_kes_fw_mo = [p[0] for p in PRODUCTS if p[1] != "Neelam Botanica" and p[2] in ("Face Wash", "Moisturiser")]
    promos: list[dict] = []

    def add(pid, name, bps, start, end, p_skus, chans):
        promos.append(dict(promo_id=pid, name=name, discount_bps=bps, start=start, end=end,
                           skus=list(p_skus), channels=list(chans)))

    # --- designed events in the demo months ---
    add("P2026-11-PAY10", "Payday Ten", 1000, date(2026, 11, 1), date(2026, 11, 3), nee, [2, 4])
    add("P2026-11-GLOW20A", "Glow Weekend (1)", 2000, date(2026, 11, 13), date(2026, 11, 15), aur_kes_fw_mo + nee[:2], [1, 2, 3])
    add("P2026-11-GLOW20B", "Glow Weekend (2)", 2000, date(2026, 11, 20), date(2026, 11, 22), aur_kes_fw_mo + nee[:2], [1, 2, 3])
    add("P2026-11-HERO20", "Hero Face Wash Days", 2000, date(2026, 11, 13), date(2026, 11, 22), ["AUR-FW-01"], [4])
    add("P2026-11-BF30", "Black Friday", 3000, date(2026, 11, 27), date(2026, 11, 29),
        [s for s in kes if s in by_cat["Shampoo"] + by_cat["Sunscreen"]], [1, 2, 3, 4])
    add("P2026-12-WIN10", "Winter Care", 1000, date(2026, 12, 4), date(2026, 12, 6), by_cat["Moisturiser"], ONLINE)
    add("P2026-10-FEST", "Festive Sale", 2000, date(2026, 10, 2), date(2026, 10, 6), skus, ONLINE)
    add("P2026-10-FLASH30", "October Flash", 3000, date(2026, 10, 16), date(2026, 10, 18), kes, [1, 3])
    add("P2026-10-NEE10", "Neelam Week", 1000, date(2026, 10, 23), date(2026, 10, 25), nee, [2, 4])
    # --- recurring annual events ---
    for y in (2025, 2026):
        add(f"P{y}-01-RD10", "Republic Day Sale", 1000, date(y, 1, 24), date(y, 1, 26), skus, ONLINE)
        add(f"P{y}-07-MEGA30", "Mid-Year Mega Sale", 3000, date(y, 7, 10 if y == 2026 else 11),
            date(y, 7, 12 if y == 2026 else 13), skus, [1, 2])
    add("P2025-10-FEST", "Festive Sale", 2000, date(2025, 10, 2), date(2025, 10, 6), skus, ONLINE)
    add("P2025-11-GLOW20", "Glow Weekend", 2000, date(2025, 11, 14), date(2025, 11, 16), aur_kes_fw_mo, [1, 2, 3])
    add("P2025-11-BF30", "Black Friday", 3000, date(2025, 11, 28), date(2025, 11, 30), kes, [1, 2, 3, 4])
    add("P2025-12-WIN10", "Winter Care", 1000, date(2025, 12, 5), date(2025, 12, 7), by_cat["Moisturiser"], ONLINE)
    add("P2025-12-YE20", "Year-End Sale", 2000, date(2025, 12, 26), date(2025, 12, 28), skus, [1, 2])
    # --- recurring weekend flash sales (2nd and 4th weekend), Jan 2025 – Sep 2026 ---
    tiers = [1000, 2000, 3000]
    m_index = 0
    y, m = 2025, 1
    while (y, m) <= (2026, 9):
        fridays = _weekends(y, m)
        for k, fri in enumerate(fridays[1:4:2]):
            bps = tiers[(m_index + k) % 3]
            chosen = sorted(rng.choice(skus, size=6, replace=False).tolist())
            chans = [1, 2, 3] + ([4] if (m_index + k) % 2 == 0 else [])
            add(f"P{y}-{m:02d}-FL{k + 1}", f"Weekend Flash {bps // 100}%", bps, fri, fri + timedelta(days=2), chosen, chans)
        m_index += 1
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return promos


# ----------------------------------------------------------------- demand ---

def _season(category: str, doy: np.ndarray) -> np.ndarray:
    ang = 2 * np.pi * doy / 365.25
    if category == "Sunscreen":
        return 1 + 0.62 * np.cos(ang - 2 * np.pi * 135 / 365.25)
    if category == "Moisturiser":
        return 1 + 0.55 * np.cos(ang - 2 * np.pi * 0 / 365.25)
    if category == "Shampoo":
        return 1 + 0.10 * np.cos(ang - 2 * np.pi * 200 / 365.25)
    return 1 + 0.15 * np.cos(ang - 2 * np.pi * 150 / 365.25)


def _weekday_factor(channel_id: int, wd: np.ndarray) -> np.ndarray:
    if channel_id == 3:
        table = np.array([0.95, 0.92, 0.92, 0.95, 1.05, 1.30, 1.30])
    elif channel_id == 5:
        table = np.array([0.90, 0.90, 0.92, 0.95, 1.05, 1.25, 1.20])
    else:
        table = np.array([1.05, 0.96, 0.95, 0.95, 0.98, 1.12, 1.15])
    return table[wd]


def _festive(days: pd.DatetimeIndex) -> np.ndarray:
    f = np.ones(len(days))
    for start, end in ((date(2025, 10, 1), date(2025, 10, 25)), (date(2026, 10, 20), date(2026, 11, 10))):
        mask = (days >= pd.Timestamp(start)) & (days <= pd.Timestamp(end))
        f[mask] = 1.10
    return f


def _half_up(num: np.ndarray, den: int) -> np.ndarray:
    """Vectorised half-up rounding of non-negative integer numerators."""
    return (2 * num + den) // (2 * den)


def generate(seed: int = SEED, start: date = HISTORY_START, end: date = SNAPSHOT_DATE) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    days = pd.date_range(start, end, freq="D")
    n = len(days)
    doy = days.day_of_year.to_numpy()
    wd = days.day_of_week.to_numpy()
    t_years = (days - pd.Timestamp(start)).days.to_numpy() / 365.25
    festive = _festive(days)
    day_str = days.strftime("%Y-%m-%d").to_numpy()

    products = pd.DataFrame(
        [dict(sku=p[0], brand=p[1], category=p[2], product_name=p[3], pack_size=p[4],
              mrp_paise=p[5] * 100, unit_cost_paise=p[6] * 100, lead_days=p[7], case_pack=p[8],
              launch_date=LAUNCH.get(p[0], start).isoformat()) for p in PRODUCTS])
    channels = pd.DataFrame(
        [dict(channel_id=c[0], name=c[1], commission_bps=c[2], fulfillment_paise_per_shipped_unit=c[3] * 100,
              return_handling_paise=c[4] * 100) for c in CHANNELS])
    skus = [p[0] for p in PRODUCTS]
    promos = build_promotions(rng, skus)

    frames = []
    listings = []
    for p in PRODUCTS:
        sku, brand, cat, _, _, mrp, cost, _, _, base, elast = p
        shock = np.clip(rng.lognormal(0.0, 0.12, n), 0.75, 1.30)  # bounded common daily shock
        level = base * _season(cat, doy) * np.exp(BRAND_TREND[brand] * (t_years - 1.9)) * festive * shock
        alive = np.ones(n, dtype=bool)
        if sku in LAUNCH:
            alive &= days >= pd.Timestamp(LAUNCH[sku])
        fade = np.ones(n)
        if sku in PHASE_OUT:
            fade[days >= pd.Timestamp(PHASE_OUT[sku])] = 0.0
        avail_sku = alive.copy()
        for s_sku, s0, s1 in STOCKOUTS:
            if s_sku == sku:
                avail_sku &= ~((days >= pd.Timestamp(s0)) & (days <= pd.Timestamp(s1)))
        is_listed = {c[0]: listed(sku, brand, cat, c[0]) for c in CHANNELS}
        share_total = sum(CHANNEL_SHARE[c] for c, ok in is_listed.items() if ok)
        for c in CHANNELS:
            cid, _, comm, fulf, rhand, rr_bps, ad_bps, e_mult = c
            disc = np.zeros(n, dtype=np.int64)
            promo_ids = np.full(n, None, dtype=object)
            if is_listed[cid]:
                listings.append((sku, cid))
                for pr in promos:
                    if sku in pr["skus"] and cid in pr["channels"]:
                        mask = (days >= pd.Timestamp(pr["start"])) & (days <= pd.Timestamp(pr["end"])) & (disc == 0)
                        disc[mask] = pr["discount_bps"]
                        promo_ids[mask] = pr["promo_id"]
                share = CHANNEL_SHARE[cid] / share_total
                lift = (1 - disc / 10_000) ** (-(elast * e_mult))
                lam = level * share * _weekday_factor(cid, wd) * fade * lift
                available = avail_sku
            else:
                lam = np.zeros(n)
                available = np.zeros(n, dtype=bool)
            lam = np.where(available, lam, 0.0)
            shipped = rng.poisson(lam).astype(np.int64)
            rr = min(0.9, rr_bps / 10_000 * (1.25 if cat == "Sunscreen" else 1.0))
            returned = rng.binomial(shipped, rr).astype(np.int64)
            # ads: planned on expected (not realised) revenue → spend exists even on zero-sale days
            ad_rate = ad_bps / 10_000 * AD_MULT.get((sku, cid), 1.0)
            ad_rupees = lam * mrp * ad_rate * np.where(disc > 0, 1.5, 1.0) * rng.uniform(0.8, 1.2, n)
            ad_paise = (np.round(ad_rupees) * 100).astype(np.int64)
            ad_paise = np.where(available & (fade > 0), ad_paise, 0)

            mrp_p, cost_p = mrp * 100, cost * 100
            unit = _half_up(mrp_p * (10_000 - disc), 10_000)
            gross = mrp_p * shipped
            billed = unit * shipped
            refund = unit * returned
            net_rev = billed - refund
            frames.append(pd.DataFrame({
                "day": day_str, "sku": sku, "channel_id": cid,
                "shipped_units": shipped, "returned_units": returned, "discount_bps": disc,
                "gross_paise": gross, "discount_paise": gross - billed, "refund_paise": refund,
                "cogs_paise": cost_p * (shipped - returned),
                "fee_paise": _half_up(net_rev * comm, 10_000),
                "fulfillment_paise": fulf * 100 * shipped,
                "return_cost_paise": rhand * 100 * returned,
                "ad_paise": ad_paise, "promo_id": promo_ids,
                "available_flag": available.astype(np.int64),
            }))
    sales = pd.concat(frames, ignore_index=True)
    promotions = pd.DataFrame([dict(promo_id=p["promo_id"], name=p["name"], discount_bps=p["discount_bps"],
                                    start_day=p["start"].isoformat(), end_day=p["end"].isoformat()) for p in promos])
    used = set(sales["promo_id"].dropna().unique())
    promotions = promotions[promotions["promo_id"].isin(used)].reset_index(drop=True)
    snapshot, inbound = build_inventory(sales, products, end)
    return dict(products=products, channels=channels, listings=pd.DataFrame(listings, columns=["sku", "channel_id"]),
                promotions=promotions, daily_sales=sales, inventory_snapshot=snapshot, inbound=inbound)


# -------------------------------------------------------------- inventory ---
# Designed days of cover (on trailing 28 available-day demand) and inbound shipments
COVER_DAYS = {
    "AUR-FW-01": 3.5,   # receipt arrives before shortage
    "KES-FW-01": 6.0,   # urgent replenishment, no inbound
    "KES-FW-02": 0.0,   # out of stock now; inbound arrives too late
    "NEE-MO-01": 8.0,   # inbound arrives after runout → expedite
    "KES-MO-02": 11.0,  # watch
    "AUR-SS-01": 140.0,  # overstock in winter
    "NEE-SS-01": 75.0,  # overstock
    "KES-SS-02": None,  # phased out: fixed large stock, no demand
}
INBOUND_PLAN = [  # sku, days after snapshot, cover-days of quantity
    ("AUR-FW-01", 2, 9.0),
    ("KES-FW-02", 4, 21.0),
    ("NEE-MO-01", 12, 30.0),
    ("AUR-SH-01", 9, 20.0),
    ("KES-SH-02", 6, 18.0),
    ("NEE-FW-01", 20, 25.0),
]


def build_inventory(sales: pd.DataFrame, products: pd.DataFrame, snapshot: date) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(SEED + 1)
    lo = (pd.Timestamp(snapshot) - pd.Timedelta(days=27)).strftime("%Y-%m-%d")
    recent = sales[sales["day"] >= lo]
    daily = recent.groupby(["sku", "day"]).agg(shipped=("shipped_units", "sum"), avail=("available_flag", "max"))
    rate = daily[daily["avail"] == 1].groupby("sku")["shipped"].mean()
    rows, inbound = [], []
    for sku in products["sku"]:
        r = float(rate.get(sku, 0.0))
        cover = COVER_DAYS.get(sku, float(rng.uniform(24, 52)))
        on_hand = 2400 if cover is None else int(round(r * cover))
        reserved = int(round(on_hand * 0.03)) if on_hand else 0
        rows.append(dict(as_of=snapshot.isoformat(), sku=sku, on_hand=on_hand + reserved, reserved=reserved))
    for i, (sku, offset, cover) in enumerate(INBOUND_PLAN, start=1):
        qty = max(1, int(round(float(rate.get(sku, 1.0)) * cover)))
        inbound.append(dict(shipment_id=f"IB-{snapshot:%Y%m}-{i:03d}", sku=sku,
                            eta=(snapshot + timedelta(days=offset)).isoformat(), quantity=qty))
    return pd.DataFrame(rows), pd.DataFrame(inbound)


# ------------------------------------------------------------------ write ---

def content_hash(tables: dict[str, pd.DataFrame]) -> str:
    h = hashlib.sha256()
    for name in sorted(tables):
        df = tables[name]
        h.update(name.encode())
        h.update(pd.util.hash_pandas_object(df.astype(str), index=False).values.tobytes())
    return h.hexdigest()[:16]


def write_database(path: Path, tables: dict[str, pd.DataFrame] | None = None, seed: int = SEED,
                   meta_override: dict[str, str] | None = None) -> Path:
    """Generate (if needed) and write a fresh database atomically (temp file + rename).
    meta_override replaces meta keys (used by the importer for uploaded company data)."""
    tables = tables or generate(seed)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.db")
    if tmp.exists():
        tmp.unlink()
    conn = sqlite3.connect(tmp)
    try:
        conn.executescript((SQL_DIR / "schema.sql").read_text(encoding="utf-8"))
        for name in ("products", "channels", "listings", "promotions", "daily_sales", "inventory_snapshot", "inbound"):
            df = tables[name]
            cols = list(df.columns)
            conn.executemany(
                f"INSERT INTO {name} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                [tuple(None if (v is None or (isinstance(v, float) and np.isnan(v))) else
                       (int(v) if isinstance(v, (np.integer,)) else v) for v in row)
                 for row in df.itertuples(index=False, name=None)])
        meta = {
            "seed": str(seed), "generator_version": GENERATOR_VERSION,
            "history_start": HISTORY_START.isoformat(), "snapshot_date": SNAPSHOT_DATE.isoformat(),
            "content_hash": content_hash(tables),
            "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "row_counts": json.dumps({k: len(v) for k, v in tables.items()}),
        }
        meta.update(meta_override or {})
        conn.executemany("INSERT INTO meta (key, value) VALUES (?, ?)", list(meta.items()))
        conn.commit()
        fk = conn.execute("PRAGMA foreign_key_check").fetchall()
        if fk:
            raise RuntimeError(f"foreign key violations: {fk[:3]}")
    finally:
        conn.close()
    tmp.replace(path)
    return path


if __name__ == "__main__":  # pragma: no cover
    from .config import DB_PATH
    p = write_database(DB_PATH)
    print(f"wrote {p}")
