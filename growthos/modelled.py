"""Modelled company datasets: public annual figures + stated assumptions → a full GrowthOS dataset.

For a listed company, the company-level totals come from its public FY2025-26 results (revenue, gross margin,
advertising & promotion spend, growth, EBITDA margin), each with a source. Everything below company level is an
ASSUMPTION: the product list and price points, the channel mix and fees, seasonality, promotions, discount response,
returns and stock levels. The generator then calibrates the assumed products so the model's totals reproduce the
public figures exactly (realised revenue, gross margin, A&P share).

For any other company only assumptions are used (editable defaults).

Nothing here is actual company data. Product-, channel- and day-level numbers are illustrations of what the public
totals could imply under the stated assumptions, and every page says so.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, dataclass, field, replace
from datetime import date, timedelta
from typing import Optional

import numpy as np
import pandas as pd

FY_START = date(2025, 4, 1)
FY_END = date(2026, 3, 31)          # FY2025-26; the model's snapshot date
ONLINE_SPLIT = {"Marketplaces (Amazon, Flipkart, Nykaa)": 0.50, "Quick commerce": 0.28, "Own website (D2C)": 0.22}
OFFLINE_SPLIT = {"General trade (distributors)": 0.72, "Modern trade": 0.28}
# Assumed channel economics: fee % of the consumer price (commission or trade margin), fulfilment as % of the average
# MRP, return handling as % of the average MRP, return rate, ad weight and discount response multiplier.
CHANNEL_ASSUMPTIONS = {
    "Marketplaces (Amazon, Flipkart, Nykaa)": dict(fee=20.0, fulfil=9.0, ret_cost=5.0, ret_rate=0.06, ad=1.4, elastic=1.15),
    "Quick commerce": dict(fee=24.0, fulfil=6.0, ret_cost=3.0, ret_rate=0.02, ad=1.1, elastic=1.20),
    "Own website (D2C)": dict(fee=2.5, fulfil=13.0, ret_cost=7.0, ret_rate=0.05, ad=1.8, elastic=0.90),
    "General trade (distributors)": dict(fee=14.0, fulfil=1.5, ret_cost=1.0, ret_rate=0.01, ad=0.7, elastic=0.75),
    "Modern trade": dict(fee=18.0, fulfil=2.5, ret_cost=1.5, ret_rate=0.015, ad=0.8, elastic=0.85),
}
SEASON = {  # category keyword → month weights (Jan..Dec), assumed
    "sunscreen": [0.8, 0.95, 1.2, 1.4, 1.5, 1.3, 1.0, 0.9, 0.9, 0.85, 0.75, 0.7],
    "cooling": [0.6, 0.7, 1.1, 1.5, 1.7, 1.5, 1.1, 0.9, 0.8, 0.7, 0.6, 0.6],
    "talc": [0.7, 0.8, 1.1, 1.4, 1.5, 1.4, 1.1, 0.9, 0.8, 0.8, 0.7, 0.7],
    "antiseptic cream": [1.5, 1.2, 0.9, 0.7, 0.6, 0.6, 0.7, 0.8, 0.9, 1.2, 1.5, 1.6],
    "body lotion": [1.4, 1.2, 0.9, 0.7, 0.6, 0.6, 0.7, 0.8, 0.9, 1.1, 1.4, 1.5],
    "moisturiser": [1.3, 1.1, 0.9, 0.8, 0.8, 0.8, 0.8, 0.9, 0.9, 1.1, 1.3, 1.4],
    "health supplement": [1.4, 1.2, 0.9, 0.7, 0.7, 0.8, 0.9, 0.9, 1.0, 1.2, 1.3, 1.4],
    "juice": [0.8, 0.9, 1.2, 1.4, 1.5, 1.3, 1.0, 0.9, 0.9, 0.9, 0.8, 0.8],
    "mosquito": [0.6, 0.6, 0.7, 0.9, 1.1, 1.4, 1.6, 1.5, 1.3, 1.0, 0.8, 0.7],
}


@dataclass
class Figure:
    label: str
    value: float
    unit: str          # "₹ cr" | "%"
    status: str        # reported | calculated | uncertain | assumed
    note: str = ""
    source: str = ""   # URL


@dataclass
class Sku:
    brand: str
    category: str
    mrp: int           # assumed price point, ₹
    pack: str
    tier: str          # mass | premium
    weight: float      # assumed share of the company's unit volume (relative)


@dataclass
class Profile:
    key: str
    company: str
    listed: bool
    revenue_cr: float          # realised revenue for the year (company revenue from operations)
    gross_margin: float        # % of revenue
    ap_pct: float              # advertising & promotion, % of revenue
    growth_pct: float          # year-on-year revenue growth, used as the within-year trend
    ebitda_margin: Optional[float]
    online_share: float        # % of revenue from online channels (assumed unless stated)
    skus: list[Sku]
    figures: list[Figure] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    aliases: tuple[str, ...] = ()
    exchange: str = ""
    margin_label: str = "EBITDA margin"   # what ebitda_margin is: EBITDA margin, or operating margin from Wikipedia
    source_name: str = ""                 # "Wikipedia" for web profiles

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @staticmethod
    def from_json(s: str) -> "Profile":
        d = json.loads(s)
        d["skus"] = [Sku(**x) for x in d["skus"]]
        d["figures"] = [Figure(**x) for x in d["figures"]]
        d["aliases"] = tuple(d.get("aliases", ()))
        return Profile(**d)


def _s(brand, category, mrp, pack, tier, weight) -> Sku:
    return Sku(brand, category, mrp, pack, tier, weight)


# ------------------------------------------------------------- listed companies ---
# Public figures: FY2025-26 (year ended 31 Mar 2026), consolidated, as reported in results coverage in Apr–May 2026.
# Status "calculated" = derived by GrowthOS from two reported numbers; "uncertain" = sources disagree (range in note).

LISTED: dict[str, Profile] = {
    "honasa": Profile(
        key="honasa", company="Honasa Consumer Ltd (Mamaearth)", listed=True, exchange="NSE: HONASA",
        revenue_cr=2479.0, gross_margin=70.0, ap_pct=33.6, growth_pct=20.0, ebitda_margin=9.3, online_share=68.0,
        aliases=("honasa", "mamaearth", "derma co", "aqualogica"),
        skus=[_s("Mamaearth", "Face Wash", 349, "100 ml", "mass", 1.6), _s("Mamaearth", "Shampoo", 399, "250 ml", "mass", 1.4),
              _s("Mamaearth", "Hair Oil", 449, "150 ml", "mass", 1.1), _s("Mamaearth", "Body Lotion", 399, "400 ml", "mass", 0.8),
              _s("The Derma Co", "Face Serum", 599, "30 ml", "premium", 0.9), _s("The Derma Co", "Sunscreen", 499, "50 g", "premium", 1.0),
              _s("Aqualogica", "Moisturiser", 399, "50 ml", "premium", 0.7), _s("Aqualogica", "Sunscreen", 399, "50 g", "premium", 0.8),
              _s("Dr. Sheth's", "Face Serum", 649, "30 ml", "premium", 0.4), _s("BBlunt", "Hair Colour", 399, "100 g", "mass", 0.4)],
        figures=[
            Figure("Revenue from operations, FY26", 2479.0, "₹ cr", "reported", "About 20% growth; one summary also quotes ₹2,392 cr.",
                   "https://quartr.com/events/honasa-consumer-limited-honasa-q4-25-26_FPkerI9f"),
            Figure("EBITDA, FY26", 231.0, "₹ cr", "reported", "Up from ₹69 cr in FY25.", "https://www.indmoney.com/blog/stocks/Why-mamaearth-share-price-is-rising"),
            Figure("EBITDA margin, FY26", 9.3, "%", "uncertain", "9.3% (annual report, like-for-like basis); 9.6% cited on the earnings call.",
                   "https://nsearchives.nseindia.com/annual_reports/AR_31317_HONASA_2025_2026_A_15554218_03092026205359.pdf"),
            Figure("Gross margin, FY26", 70.0, "%", "uncertain", "Brokerage table 69.8%; annual-report summary 71.2%; Q4 FY26 71.4%. 70% used.",
                   "https://bsmedia.business-standard.com/_media/bs/data/market-reports/equity-brokertips/2026-05/17794279400.79541000.pdf"),
            Figure("Advertising & promotion, % of revenue, FY26", 33.6, "%", "uncertain", "32.9% (Trade Brains) to 34.4% (brokerage table). Midpoint used.",
                   "https://tradebrains.in/premium/honasa-spends-33-on-ads-for-every-100-in-revenue-can-it-still-achieve-15-profit-margins-12882426"),
            Figure("Net profit, FY26", 200.2, "₹ cr", "reported", "", "https://inc42.com/buzz/honasa-q4-profit-surges-178-to-%e2%82%b969-cr-declares-%e2%82%b93-share-dividend"),
            Figure("Online share of revenue", 68.0, "%", "uncertain", "68% online / 32% offline from an annual-report summary; period and basis not stated.",
                   "https://nsearchives.nseindia.com/annual_reports/AR_31317_HONASA_2025_2026_A_15554218_03092026205359.pdf"),
        ]),
    "emami": Profile(
        key="emami", company="Emami Ltd", listed=True, exchange="NSE: EMAMILTD",
        revenue_cr=3779.5, gross_margin=69.9, ap_pct=19.6, growth_pct=-0.8, ebitda_margin=25.5, online_share=14.0,
        aliases=("emami", "navratna", "boroplus", "kesh king", "zandu"),
        skus=[_s("Navratna", "Cooling Oil", 199, "200 ml", "mass", 1.6), _s("Navratna", "Cooling Talc", 155, "100 g", "mass", 1.0),
              _s("BoroPlus", "Antiseptic Cream", 135, "80 ml", "mass", 1.5), _s("BoroPlus", "Body Lotion", 249, "300 ml", "mass", 0.6),
              _s("Kesh King", "Hair Oil", 349, "300 ml", "premium", 0.9), _s("Kesh King", "Shampoo", 299, "340 ml", "premium", 0.5),
              _s("Zandu", "Pain Balm", 135, "25 ml", "mass", 1.4), _s("Zandu", "Health Supplement", 399, "900 g", "premium", 0.5),
              _s("The Man Company", "Men's Grooming", 549, "100 ml", "premium", 0.3)],
        figures=[
            Figure("Revenue from operations, FY26", 3779.5, "₹ cr", "reported", "Down 0.8% from ₹3,809.2 cr.",
                   "https://tradebrains.in/emami-limited-revenue-flat-at-3780-cr-declares-total-10-dividend-amid-d2c-pivot/"),
            Figure("EBITDA margin, FY26", 25.5, "%", "reported", "EBITDA ₹963.6 cr (26.9% in FY25).",
                   "https://tradebrains.in/emami-limited-revenue-flat-at-3780-cr-declares-total-10-dividend-amid-d2c-pivot/"),
            Figure("Gross margin, FY26", 69.9, "%", "reported", "Up 120–130 bps.", "https://quartr.com/events/emami-limited-531162-q4-25-26_FVCTN5Oj"),
            Figure("Advertising & sales promotion, FY26", 739.2, "₹ cr", "reported", "19.6% of revenue.",
                   "https://bestmediainfo.com/mediainfo/mediainfo-marketing/emami-q4-ad-spends-rise-12-yoy-full-year-spends-up-65-11858791"),
            Figure("Advertising & promotion, % of revenue, FY26", 19.6, "%", "reported", "", "https://tradebrains.in/emami-limited-revenue-flat-at-3780-cr-declares-total-10-dividend-amid-d2c-pivot/"),
            Figure("E-commerce share of domestic revenue", 14.0, "%", "reported", "About 14%, per management; used as the online share.",
                   "https://www.socialsamosa.com/industry-updates/emamis-digital-spend-jumps-to-55-of-atl-investments-as-fmcg-major-diversifies-growth-strategy-12435838"),
        ]),
    "dabur": Profile(
        key="dabur", company="Dabur India Ltd", listed=True, exchange="NSE: DABUR",
        revenue_cr=13192.6, gross_margin=48.3, ap_pct=6.7, growth_pct=5.0, ebitda_margin=18.6, online_share=10.0,
        aliases=("dabur", "vatika", "real juice", "hajmola", "odonil"),
        skus=[_s("Dabur Red", "Toothpaste", 112, "200 g", "mass", 2.2), _s("Dabur Amla", "Hair Oil", 199, "275 ml", "mass", 1.8),
              _s("Vatika", "Shampoo", 289, "340 ml", "mass", 0.9), _s("Dabur", "Chyawanprash (Health Supplement)", 399, "1 kg", "premium", 0.8),
              _s("Real", "Fruit Juice", 125, "1 L", "mass", 2.0), _s("Hajmola", "Digestive", 60, "120 tablets", "mass", 1.5),
              _s("Dabur", "Honey", 245, "500 g", "premium", 0.9), _s("Odonil", "Air Freshener", 99, "75 g", "mass", 0.9)],
        figures=[
            Figure("Revenue from operations, FY26", 13192.6, "₹ cr", "reported", "Up 5.0% from ₹12,563.1 cr.",
                   "https://upstox.com/news/market-news/earnings/dabur-q4-fy-26-result-net-profit-rises-15-to-369-crore-yo-y-board-recommends-final-dividend-for-fy-26/article-193334/"),
            Figure("Gross margin, FY26", 48.3, "%", "reported", "Up 30 bps; a data provider computes 47.3% on another basis.",
                   "https://scanx.trade/stock-market-news/companies/dabur-india-files-business-responsibility-and-sustainability-report-for-fy-2025-26/44895366"),
            Figure("EBITDA margin, FY26", 18.6, "%", "uncertain", "18.5–18.6% consolidated; a 21% figure in one summary appears to be segment profit.",
                   "https://stockanalysis.com/quote/nse/DABUR/financials/income-statement/"),
            Figure("Advertising & publicity, FY26", 888.1, "₹ cr", "reported", "", "https://www.exchange4media.com/tags/dabur-financials.html"),
            Figure("Advertising & publicity, % of revenue, FY26", 6.7, "%", "calculated", "₹888.1 cr ÷ ₹13,192.6 cr.", ""),
            Figure("Online share of revenue", 10.0, "%", "assumed", "Not found in the sources checked; assumed.", ""),
        ]),
    "marico": Profile(
        key="marico", company="Marico Ltd", listed=True, exchange="NSE: MARICO",
        revenue_cr=13611.0, gross_margin=43.6, ap_pct=9.6, growth_pct=26.0, ebitda_margin=17.1, online_share=12.0,
        aliases=("marico", "parachute", "saffola", "nihar", "set wet", "beardo"),
        skus=[_s("Parachute", "Coconut Oil", 220, "500 ml", "mass", 2.4), _s("Saffola", "Edible Oil", 240, "1 L", "mass", 2.0),
              _s("Saffola", "Oats", 199, "1 kg", "mass", 0.9), _s("Nihar Naturals", "Hair Oil", 110, "300 ml", "mass", 1.4),
              _s("Parachute Advansed", "Body Lotion", 299, "400 ml", "mass", 0.6), _s("Set Wet", "Hair Gel", 199, "100 ml", "mass", 0.5),
              _s("Beardo", "Men's Grooming", 449, "100 ml", "premium", 0.3), _s("Plix", "Nutrition Supplement", 599, "20 tablets", "premium", 0.3)],
        figures=[
            Figure("Revenue from operations, FY26", 13611.0, "₹ cr", "reported", "Up about 26%.", "https://quartr.com/events/marico-limited-marico-q4-25-26_F9kenTof"),
            Figure("EBITDA, FY26", 2328.0, "₹ cr", "reported", "17.1% margin.", "https://quartr.com/events/marico-limited-marico-q4-25-26_F9kenTof"),
            Figure("EBITDA margin, FY26", 17.1, "%", "calculated", "₹2,328 cr ÷ ₹13,611 cr.", ""),
            Figure("Gross margin, FY26", 43.6, "%", "uncertain", "Only a data-provider figure (43.6%) was found; a materials-only calculation gives ~54%. "
                   "Copra inflation lowered margins.", "https://stockanalysis.com/quote/bom/531642/financials/income-statement/"),
            Figure("A&P, FY26", 1300.0, "₹ cr", "reported", "Up 15% from ₹1,128 cr.",
                   "https://www.afaqs.com/news/advertising/maricos-ad-spends-rise-5-yoy-in-q4fy26-as-revenue-grows-22-11804407"),
            Figure("A&P, % of revenue, FY26", 9.6, "%", "calculated", "₹1,300 cr ÷ ₹13,611 cr.", ""),
            Figure("Online share of revenue", 12.0, "%", "assumed", "Not found in the sources checked; assumed.", ""),
        ]),
    "bajaj": Profile(
        key="bajaj", company="Bajaj Consumer Care Ltd", listed=True, exchange="NSE: BAJAJCON",
        revenue_cr=1153.4, gross_margin=60.1, ap_pct=14.6, growth_pct=21.4, ebitda_margin=19.5, online_share=8.0,
        aliases=("bajaj consumer", "bajajcon", "almond drops", "nomarks"),
        skus=[_s("Bajaj Almond Drops", "Hair Oil", 205, "190 ml", "mass", 3.0), _s("Bajaj Amla Aloe", "Hair Oil", 99, "175 ml", "mass", 1.2),
              _s("Bajaj Almond Drops", "Shampoo", 249, "340 ml", "mass", 0.4), _s("Nomarks", "Face Cream", 175, "25 g", "mass", 0.6),
              _s("Bajaj Jasmine", "Hair Oil", 115, "200 ml", "mass", 0.5)],
        figures=[
            Figure("Revenue from operations, FY26", 1153.4, "₹ cr", "uncertain", "₹1,153.4 cr (+21.4%) most cited; ₹1,164.7 cr in another release.",
                   "https://www.freepressjournal.in/business/bajaj-consumer-care-reports-11534-crore-fy26-revenue-1902-crore-profit-amid-margin-expansion"),
            Figure("EBITDA, FY26", 224.4, "₹ cr", "reported", "19.5% margin.", "https://quartr.com/events/bajaj-consumer-care-limited-bajajcon-q4-25-26_3YlhZ16Q"),
            Figure("Gross margin, FY26", 60.1, "%", "reported", "", "https://quartr.com/events/bajaj-consumer-care-limited-bajajcon-q4-25-26_3YlhZ16Q"),
            Figure("Advertising & sales promotion, FY26", 168.3, "₹ cr", "uncertain", "Read from the Q4 investor presentation table.",
                   "https://bajajconsumercare.com/pdf/investors/investors_presentation/Investors_Presentation_Q4.pdf"),
            Figure("A&P, % of revenue, FY26", 14.6, "%", "calculated", "₹168.3 cr ÷ ₹1,153.4 cr.", ""),
            Figure("Online share of revenue", 8.0, "%", "assumed", "Not found in the sources checked; assumed.", ""),
        ]),
    "jyothy": Profile(
        key="jyothy", company="Jyothy Labs Ltd", listed=True, exchange="NSE: JYOTHYLAB",
        revenue_cr=2944.0, gross_margin=47.0, ap_pct=7.7, growth_pct=3.5, ebitda_margin=15.3, online_share=6.0,
        aliases=("jyothy", "ujala", "henko", "exo", "pril", "margo"),
        skus=[_s("Ujala", "Fabric Whitener", 40, "75 ml", "mass", 3.0), _s("Henko", "Detergent Powder", 160, "1 kg", "mass", 1.4),
              _s("Exo", "Dishwash Bar", 35, "250 g", "mass", 3.2), _s("Pril", "Dishwash Liquid", 105, "425 ml", "mass", 1.2),
              _s("Margo", "Soap", 45, "100 g", "mass", 2.0), _s("Maxo", "Mosquito Repellent", 89, "45 ml", "mass", 1.0)],
        figures=[
            Figure("Revenue from operations, FY26", 2944.0, "₹ cr", "reported", "Up 3.5% in value, 6% in volume.",
                   "https://www.whalesbook.com/corporate-news/English/consumer-products/Jyothy-Labs-FY26-Revenue-Up-35percent-To-indian-rupee2944-Cr-Faces-Margin-Pressure/6a3504cfb6609c8f9dd3cd69"),
            Figure("Operating EBITDA margin, FY26", 15.3, "%", "reported", "EBITDA ₹449.9 cr.", "https://quartr.com/events/jyothy-labs-limited-532926-q4-25-26_F49WSsJV"),
            Figure("Gross margin, FY26", 47.0, "%", "reported", "Down 320 bps.", "https://quartr.com/events/jyothy-labs-limited-532926-q4-25-26_F49WSsJV"),
            Figure("A&P, % of net sales, FY26", 7.7, "%", "reported", "₹227 cr; 8.4% in FY25.", "https://quartr.com/events/jyothy-labs-limited-532926-q4-25-26_F49WSsJV"),
            Figure("Online share of revenue", 6.0, "%", "assumed", "Not found in the sources checked; assumed.", ""),
        ]),
}
COMMON_NOTES = [
    "Company totals (revenue, gross margin, A&P, growth, EBITDA margin) are public FY2025-26 figures; sources are listed. "
    "Where sources disagree, the value used and the range are shown.",
    "Everything below company level is assumed: product list, price points, unit volumes, channel mix and fees, "
    "discount response, promotions, seasonality, returns and stock. Brand and category names are public; the numbers attached to them are not.",
    "Revenue in the model = consumer price after discounts and returns − channel fees and trade margins, so it is comparable "
    "with reported revenue from operations. COGS is calibrated to the reported gross margin and ads to the reported A&P share.",
]

GENERIC_SKUS = {
    "Personal care": [("Face Wash", 249, "100 ml", "mass", 1.5), ("Shampoo", 299, "250 ml", "mass", 1.3), ("Hair Oil", 199, "200 ml", "mass", 1.4),
                      ("Sunscreen", 399, "50 g", "premium", 0.8), ("Moisturiser", 349, "100 ml", "premium", 0.8), ("Face Serum", 549, "30 ml", "premium", 0.5)],
    "Food & beverages": [("Snacks", 40, "60 g", "mass", 3.0), ("Biscuits", 30, "100 g", "mass", 3.0), ("Fruit Juice", 120, "1 L", "mass", 1.2),
                         ("Breakfast Cereal", 199, "500 g", "premium", 0.6), ("Ready to Cook", 99, "200 g", "mass", 0.9)],
    "Home care": [("Detergent Powder", 150, "1 kg", "mass", 1.6), ("Dishwash Liquid", 110, "500 ml", "mass", 1.3),
                  ("Floor Cleaner", 99, "500 ml", "mass", 1.1), ("Mosquito Repellent", 89, "45 ml", "mass", 0.8)],
    "Consumer electronics": [("Wireless Earbuds", 1499, "1 pc", "mass", 2.0), ("Neckband Earphones", 999, "1 pc", "mass", 1.5),
                             ("Smartwatch", 2499, "1 pc", "premium", 1.0), ("Bluetooth Speaker", 1999, "1 pc", "mass", 0.8),
                             ("Fast Charger", 799, "1 pc", "mass", 1.0)],
    "Fashion & apparel": [("T-shirts", 599, "1 pc", "mass", 2.0), ("Jeans", 1499, "1 pc", "mass", 1.0), ("Kurtas", 999, "1 pc", "mass", 1.2),
                          ("Sneakers", 2499, "1 pair", "premium", 0.5), ("Bags", 1299, "1 pc", "premium", 0.5)],
}


SECTOR_DEFAULTS = {  # assumed typical economics: gross margin %, A&P % of revenue, online share %
    "Personal care": (60.0, 20.0, 50.0), "Food & beverages": (38.0, 9.0, 20.0),
    "Home care": (45.0, 10.0, 15.0), "Fashion & apparel": (55.0, 12.0, 60.0), "Consumer electronics": (32.0, 9.0, 70.0),
}
SECTOR_KEYWORDS = {
    "Food & beverages": ("snack", "food", "bakery", "biscuit", "beverage", "drinks", "juice", "dairy", "namkeen", "sweets", "tea", "coffee"),
    "Home care": ("detergent", "cleaning", "home care", "homecare", "hygiene", "chemicals"),
    "Fashion & apparel": ("fashion", "apparel", "clothing", "garments", "textile", "wear", "shoes", "footwear"),
    "Consumer electronics": ("electronics", "audio", "earphone", "headphone", "earbud", "wearable", "smartwatch", "speaker", "gadget"),
    "Personal care": ("cosmetic", "beauty", "skin", "hair", "personal care", "naturals", "herbal", "ayurved"),
}


def guess_sector(name: str) -> Optional[str]:
    t = (name or "").lower()
    score = {sec: sum(len(re.findall(rf"\b{re.escape(w)}", t)) for w in words) for sec, words in SECTOR_KEYWORDS.items()}
    best = max(score, key=score.get)
    return best if score[best] > 0 else None


# Assumed shelf price points by product keyword (first match wins; more specific phrases first).
PRICE_HINTS = [
    ("hair oil", 199, "200 ml", "mass"), ("edible oil", 180, "1 L", "mass"), ("cooking oil", 180, "1 L", "mass"),
    ("ice cream", 60, "100 ml", "mass"), ("frozen", 199, "400 g", "mass"), ("ready to eat", 99, "300 g", "mass"),
    ("potato chips", 20, "50 g", "mass"), ("chips", 20, "50 g", "mass"), ("namkeen", 50, "200 g", "mass"),
    ("bhujia", 55, "200 g", "mass"), ("snack", 40, "60 g", "mass"), ("biscuit", 30, "100 g", "mass"),
    ("cookie", 40, "100 g", "mass"), ("rusk", 45, "200 g", "mass"), ("cake", 25, "50 g", "mass"), ("bread", 45, "400 g", "mass"),
    ("sweet", 250, "500 g", "mass"), ("chocolate", 50, "40 g", "mass"), ("confection", 10, "20 g", "mass"),
    ("noodle", 15, "70 g", "mass"), ("pasta", 60, "200 g", "mass"), ("ketchup", 120, "500 g", "mass"), ("sauce", 120, "500 g", "mass"),
    ("spice", 80, "100 g", "mass"), ("masala", 80, "100 g", "mass"), ("tea", 280, "500 g", "mass"), ("coffee", 350, "200 g", "premium"),
    ("juice", 120, "1 L", "mass"), ("beverage", 40, "250 ml", "mass"), ("drink", 40, "250 ml", "mass"), ("water", 20, "1 L", "mass"),
    ("milk", 60, "1 L", "mass"), ("dairy", 60, "1 L", "mass"), ("butter", 58, "100 g", "mass"), ("cheese", 140, "200 g", "mass"),
    ("ghee", 330, "500 ml", "mass"), ("dahi", 35, "400 g", "mass"), ("curd", 35, "400 g", "mass"), ("paneer", 90, "200 g", "mass"),
    ("cereal", 199, "500 g", "premium"), ("oats", 199, "1 kg", "mass"), ("atta", 320, "5 kg", "mass"), ("flour", 320, "5 kg", "mass"),
    ("rice", 450, "5 kg", "mass"), ("salt", 28, "1 kg", "mass"), ("sugar", 50, "1 kg", "mass"), ("pulses", 150, "1 kg", "mass"),
    ("baby food", 299, "300 g", "premium"), ("infant", 299, "300 g", "premium"), ("protein", 1499, "1 kg", "premium"),
    ("supplement", 599, "60 tabs", "premium"), ("nutrition", 399, "500 g", "premium"), ("health drink", 299, "500 g", "mass"),
    ("toothpaste", 110, "150 g", "mass"), ("oral", 110, "150 g", "mass"), ("toothbrush", 40, "1 pc", "mass"),
    ("soap", 45, "100 g", "mass"), ("body wash", 249, "250 ml", "mass"), ("shampoo", 299, "250 ml", "mass"),
    ("conditioner", 299, "180 ml", "mass"), ("hair colour", 199, "1 kit", "mass"), ("hair color", 199, "1 kit", "mass"),
    ("hair", 199, "200 ml", "mass"), ("face wash", 249, "100 ml", "mass"), ("sunscreen", 399, "50 g", "premium"),
    ("serum", 549, "30 ml", "premium"), ("moisturi", 349, "100 ml", "premium"), ("lotion", 299, "200 ml", "mass"),
    ("cream", 199, "50 g", "mass"), ("skin", 299, "100 ml", "mass"), ("lipstick", 499, "4 g", "premium"),
    ("makeup", 499, "1 pc", "premium"), ("cosmetic", 449, "1 pc", "premium"), ("beauty", 449, "1 pc", "premium"),
    ("fragrance", 399, "150 ml", "premium"), ("perfume", 499, "100 ml", "premium"), ("deodorant", 249, "150 ml", "mass"),
    ("talc", 150, "300 g", "mass"), ("baby", 299, "200 ml", "premium"), ("personal care", 249, "1 pc", "mass"),
    ("razor", 150, "1 pc", "mass"), ("shaving", 150, "1 pc", "mass"), ("sanitary", 99, "8 pads", "mass"), ("diaper", 699, "50 pcs", "mass"),
    ("detergent", 150, "1 kg", "mass"), ("laundry", 150, "1 kg", "mass"), ("fabric", 150, "1 kg", "mass"),
    ("dishwash", 110, "500 ml", "mass"), ("cleaning", 99, "500 ml", "mass"), ("cleaner", 99, "500 ml", "mass"),
    ("insecticide", 199, "400 ml", "mass"), ("mosquito", 89, "45 ml", "mass"), ("air freshener", 199, "240 ml", "mass"),
    ("ayurved", 199, "1 pc", "mass"), ("medicine", 120, "1 pack", "mass"), ("pharma", 120, "1 pack", "mass"),
    ("earbud", 1499, "1 pc", "mass"), ("earphone", 999, "1 pc", "mass"), ("headphone", 1999, "1 pc", "mass"),
    ("speaker", 1999, "1 pc", "mass"), ("smartwatch", 2499, "1 pc", "premium"), ("wearable", 2499, "1 pc", "premium"),
    ("charger", 799, "1 pc", "mass"), ("power bank", 1299, "1 pc", "mass"), ("audio", 1499, "1 pc", "mass"),
    ("footwear", 1999, "1 pair", "mass"), ("shoe", 1999, "1 pair", "mass"), ("apparel", 899, "1 pc", "mass"),
    ("clothing", 899, "1 pc", "mass"), ("jewel", 2999, "1 pc", "premium"), ("watch", 2999, "1 pc", "premium"),
    ("bag", 1299, "1 pc", "mass"), ("eyewear", 1499, "1 pc", "premium"), ("mattress", 9999, "1 pc", "premium"),
    ("paint", 1200, "4 L", "mass"), ("food", 99, "200 g", "mass"),
]


def price_for(product: str) -> Optional[tuple[int, str, str]]:
    t = product.lower()
    for kw, mrp, pack, tier in PRICE_HINTS:
        if kw in t:
            return mrp, pack, tier
    return None


def _web_skus(company: str, products: list[str], brands: list[str], sector: str) -> list[Sku]:
    """SKUs from the public product categories and brands, with assumed price points.

    No recognisable category → the sector's typical products. One or two → each also gets an assumed small pack and
    premium variant, rather than borrowing unrelated sector products."""
    cats = []
    for prod in products:
        hit = price_for(prod)
        name = prod.strip()[:1].upper() + prod.strip()[1:30]
        if hit and name.lower() not in (c[0].lower() for c in cats):
            cats.append((name, *hit))
    if not cats:
        cats = [(c, mrp, pack, tier) for c, mrp, pack, tier, _w in GENERIC_SKUS[sector]]
    elif len(cats) < 3:
        extra = []
        for c, mrp, pack, tier in cats:
            extra.append((f"{c} (small pack)", max(5, int(round(mrp * 0.3))), f"small · {pack}", "mass"))
            extra.append((f"{c} (premium)", int(round(mrp * 2)), pack, "premium"))
        cats += extra
    cats = cats[:7]
    short = re.sub(r"(?i)\b(limited|ltd\.?|pvt\.?|private|india)\b", "", company).strip(" ,.") or company
    brand = short[:24] or "Brand"  # which public brand sits in which category is not known, so no pairing is invented
    med = float(np.median([c[1] for c in cats]))
    return [Sku(brand, c, mrp, pack, tier, round(max(0.3, min(3.0, (med / mrp) ** 0.5)), 2)) for c, mrp, pack, tier in cats]


def web_profile(facts, sector: Optional[str] = None) -> Profile:
    """A profile from Wikipedia facts: public revenue, profit, products and brands; margins and mix are sector assumptions."""
    from growthos.webdata import USD_INR
    text = " ".join([facts.industry, " ".join(facts.products), " ".join(facts.brands), facts.title])
    sector = sector if sector in GENERIC_SKUS else (guess_sector(text) or "Personal care")
    d_gm, d_ap, d_on = SECTOR_DEFAULTS[sector]
    src, yr = facts.url, (f"FY{facts.revenue_year}" if facts.revenue_year else "year not stated")
    figs = [Figure("Sector (product list)", 0, "text", "assumed", sector)]
    if facts.revenue_cr:
        figs.append(Figure(f"Revenue ({yr})", round(facts.revenue_cr, 1), "₹ cr", "reported",
                           f"Wikipedia infobox: {facts.revenue_raw}" + (f"; converted at an assumed ₹{USD_INR:g}/US$" if facts.usd_converted else "")
                           + ". Check the annual report.", src))
        revenue = facts.revenue_cr
    else:
        revenue = 100.0
        figs.append(Figure("Annual revenue", revenue, "₹ cr", "assumed", "Wikipedia lists no revenue for this company. Edit below.", ""))
    op_margin = None
    if facts.revenue_cr and facts.operating_income_cr is not None:
        op_margin = round(facts.operating_income_cr / facts.revenue_cr * 100, 1)
        figs.append(Figure("Operating margin", op_margin, "%", "calculated",
                           f"Operating income ₹{facts.operating_income_cr:,.0f} cr ÷ revenue (Wikipedia).", src))
    if facts.revenue_cr and facts.net_income_cr is not None:
        figs.append(Figure("Net profit margin", round(facts.net_income_cr / facts.revenue_cr * 100, 1), "%", "calculated",
                           f"Net income ₹{facts.net_income_cr:,.0f} cr ÷ revenue (Wikipedia).", src))
    if facts.products:
        figs.append(Figure("Products (public)", 0, "text", "reported", ", ".join(facts.products[:8]), src))
    if facts.brands:
        figs.append(Figure("Brands (public)", 0, "text", "reported", ", ".join(facts.brands[:8])
                           + " (not mapped to model products)", src))
    gm = d_gm
    if op_margin is not None and op_margin + d_ap + 8 > gm:  # keep the assumptions consistent with the reported profit
        gm = min(90.0, round(op_margin + d_ap + 15, 1))
    figs += [Figure("Gross margin", gm, "%", "assumed", f"Not on Wikipedia; typical for {sector.lower()}"
                    + (", raised to fit the reported operating margin" if gm != d_gm else "") + "."),
             Figure("Advertising & promotion, % of revenue", d_ap, "%", "assumed", f"Not on Wikipedia; typical for {sector.lower()}."),
             Figure("Revenue growth", 10.0, "%", "assumed", "Not on Wikipedia."),
             Figure("Online share of revenue", d_on, "%", "assumed", f"Typical for {sector.lower()}.")]
    notes = [f"Public facts from the Wikipedia article “{facts.title}” (revision linked). Wikipedia can lag or be wrong; "
             "check the company's annual report before relying on a figure.",
             "Product categories " + ("come from the article; their price points are assumed." if any(price_for(x) for x in facts.products) else
                                      "are typical for the sector and their price points are assumed.")]
    if facts.company_type and "private" in facts.company_type.lower():
        notes.append("Privately held: figures on Wikipedia usually come from press reports, not audited filings.")
    return Profile(key="web", company=facts.title, listed=bool(facts.revenue_cr), revenue_cr=round(revenue, 1),
                   gross_margin=gm, ap_pct=d_ap, growth_pct=10.0, ebitda_margin=op_margin, online_share=d_on,
                   skus=_web_skus(facts.title, facts.products, facts.brands, sector), figures=figs, notes=notes,
                   exchange=facts.exchange, margin_label="Operating margin", source_name="Wikipedia")



def find_listed(name: str) -> Optional[Profile]:
    t = re.sub(r"[^a-z0-9 ]", " ", (name or "").lower())
    for p in LISTED.values():
        if any(re.search(rf"\b{re.escape(a)}\b", t) for a in p.aliases):
            return p
    return None


def assumed_profile(company: str, sector: str = "Personal care", revenue_cr: float = 100.0, gross_margin: Optional[float] = None,
                    ap_pct: Optional[float] = None, growth_pct: float = 15.0, online_share: Optional[float] = None,
                    ebitda_margin: Optional[float] = None) -> Profile:
    """A company without public data: every figure is an editable assumption (sector defaults where not given)."""
    sector = sector if sector in GENERIC_SKUS else "Personal care"
    d_gm, d_ap, d_on = SECTOR_DEFAULTS[sector]
    gross_margin = d_gm if gross_margin is None else gross_margin
    ap_pct = d_ap if ap_pct is None else ap_pct
    online_share = d_on if online_share is None else online_share
    brand = (company or "Your company").strip().split(" ")[0][:24] or "Brand"
    skus = [Sku(brand, c, mrp, pack, tier, w) for c, mrp, pack, tier, w in GENERIC_SKUS.get(sector, GENERIC_SKUS["Personal care"])]
    figs = [Figure("Annual revenue", revenue_cr, "₹ cr", "assumed", "Edit on the Company model page."),
            Figure("Gross margin", gross_margin, "%", "assumed", "Typical: personal care 55–70%, food 30–45%, home care 40–50%, apparel 50–60%."),
            Figure("Advertising & promotion, % of revenue", ap_pct, "%", "assumed", "Typical: D2C brands 25–40%, established FMCG 7–20%."),
            Figure("Revenue growth", growth_pct, "%", "assumed", ""),
            Figure("Online share of revenue", online_share, "%", "assumed", "")]
    figs.insert(0, Figure("Sector (product list)", 0, "text", "assumed", sector))
    return Profile(key="assumed", company=(company or "Your company").strip(), listed=False, revenue_cr=revenue_cr,
                   gross_margin=gross_margin, ap_pct=ap_pct, growth_pct=growth_pct, ebitda_margin=ebitda_margin,
                   online_share=online_share, skus=skus, figures=figs,
                   notes=["No public financial data was found for this company, so every number is an assumption. "
                          "Edit the assumptions on the Company model page to match what you know."])


# --------------------------------------------------------------------- generator ---

def _season(category: str, months: np.ndarray) -> np.ndarray:
    c = category.lower()
    for k, w in SEASON.items():
        if k in c:
            return np.array(w)[months - 1]
    return np.ones(len(months))


def generate_files(p: Profile, seed: int = 7) -> dict[str, bytes]:
    """Build upload-format CSVs whose totals reproduce the profile (realised revenue, gross margin, A&P share)."""
    rng = np.random.default_rng(seed)
    days = pd.date_range(FY_START, FY_END, freq="D")
    n = len(days)
    months = days.month.to_numpy()
    wd = days.day_of_week.to_numpy()
    t = (days - days[0]).days.to_numpy() / 365.0
    g = math.log(max(0.05, 1 + p.growth_pct / 100))
    trend = np.exp(g * (t - 0.5))
    festive = np.where((months == 10) | (months == 11), 1.12, 1.0)

    online = max(0.0, min(100.0, p.online_share)) / 100
    shares = {**{k: v * online for k, v in ONLINE_SPLIT.items()}, **{k: v * (1 - online) for k, v in OFFLINE_SPLIT.items()}}
    channels = [c for c, s in shares.items() if s > 0.001]
    avg_mrp = float(np.average([s.mrp for s in p.skus], weights=[s.weight for s in p.skus]))

    # products: assumed codes, names, cost ratios (premium cheaper to make relative to price); scaled later
    prods = []
    for i, s in enumerate(p.skus, start=1):
        code = re.sub(r"[^A-Z]", "", s.brand.upper())[:3].ljust(3, "X") + f"-{i:02d}"
        base_ratio = 0.85 if s.tier == "mass" else 0.6
        prods.append(dict(sku=code, name=f"{s.brand} {s.category} {s.pack} (modelled)", s=s, ratio=base_ratio,
                          elastic=1.5 if s.tier == "mass" else 2.3))

    # promotions (assumed): online channels run 10/20/30 % weekend events; offline a monthly 10 % scheme
    disc = {}
    for c in channels:
        d = np.zeros(n, dtype=int)
        if c in ONLINE_SPLIT:
            for k, start in enumerate(range(10, n - 3, 28)):
                tier = (10, 20, 30)[k % 3]
                fri = start + (4 - wd[start]) % 7
                d[fri:fri + 3] = tier
        else:
            for start in range(14, n - 3, 30):
                d[start:start + 3] = 10
        disc[c] = d

    rows = []
    exp_rev = 0.0
    lam_store = []
    for pr in prods:
        s = pr["s"]
        base = s.weight * _season(s.category, months) * trend * festive
        for c in channels:
            a = CHANNEL_ASSUMPTIONS[c]
            dd = disc[c]
            listed = not (c == "Quick commerce" and s.mrp > 700)
            if not listed:
                continue
            wk = np.where(wd >= 5, 1.12 if c in ONLINE_SPLIT else 1.05, 1.0)
            lift = (1 - dd / 100) ** (-(pr["elastic"] * a["elastic"]))
            lam = base * shares[c] * wk * lift * rng.uniform(0.9, 1.1, n)
            price = s.mrp * (1 - dd / 100)
            realised = price * (1 - a["ret_rate"]) * (1 - a["fee"] / 100)
            exp_rev += float((lam * realised).sum())
            lam_store.append((pr, c, lam, dd))
    scale = p.revenue_cr * 1e7 / exp_rev
    for pr, c, lam, dd in lam_store:
        a = CHANNEL_ASSUMPTIONS[c]
        shipped = rng.poisson(lam * scale)
        returned = rng.binomial(shipped, a["ret_rate"])
        rows.append((pr, c, shipped, returned, dd, lam * scale))

    # realised revenue with the exact app arithmetic (half-up paise), then calibrate COGS and ads
    def unit_paise(mrp, dd):
        return (2 * (mrp * 100) * (100 - dd) + 100) // 200  # half-up of mrp_paise × (1 − d)
    realised_total = 0
    cogs_units = {}
    for pr, c, sh, rt, dd, _ in rows:
        a = CHANNEL_ASSUMPTIONS[c]
        u = unit_paise(pr["s"].mrp, dd)
        net = u * (sh - rt)
        fee_bps = int(round(a["fee"] * 100))
        fee = (2 * net * fee_bps + 10_000) // 20_000
        realised_total += int((net - fee).sum())
        cogs_units[pr["sku"]] = cogs_units.get(pr["sku"], 0) + int((sh - rt).sum())
    target_cogs = realised_total * (1 - p.gross_margin / 100)
    raw = sum(pr["s"].mrp * pr["ratio"] * cogs_units.get(pr["sku"], 0) for pr in prods)
    k = target_cogs / 100 / raw if raw else 0
    for pr in prods:
        pr["cost"] = round(pr["s"].mrp * pr["ratio"] * k, 2)

    ad_target = realised_total * p.ap_pct / 100
    ad_w = []
    for pr, c, sh, rt, dd, lam in rows:
        a = CHANNEL_ASSUMPTIONS[c]
        ad_w.append(lam * pr["s"].mrp * a["ad"] * np.where(dd > 0, 1.5, 1.0) * rng.uniform(0.8, 1.2, n))
    ad_scale = ad_target / sum(float(w.sum()) for w in ad_w)

    sales = []
    day_s = days.strftime("%Y-%m-%d").to_numpy()
    for (pr, c, sh, rt, dd, _), w in zip(rows, ad_w):
        ad = np.round(w * ad_scale) / 100  # rupees with paise
        promo = np.where(dd > 0, np.char.add(np.char.add("Event ", dd.astype(str)), "%"), "")
        sales.append(pd.DataFrame({"date": day_s, "sku": pr["sku"], "channel": c, "units_shipped": sh, "units_returned": rt,
                                   "discount_pct": dd, "ad_spend_rupees": [f"{x:.2f}" for x in ad], "promotion": promo, "in_stock": 1}))
    sales = pd.concat(sales, ignore_index=True)
    sales = sales[(sales["units_shipped"] > 0) | (sales["discount_pct"] > 0) | (sales["ad_spend_rupees"] != "0.00")]

    products = pd.DataFrame([{"sku": pr["sku"], "product_name": pr["name"], "brand": pr["s"].brand, "category": pr["s"].category,
                              "mrp_rupees": pr["s"].mrp, "unit_cost_rupees": f"{max(pr['cost'], 0.01):.2f}",
                              "lead_time_days": 14 if pr["s"].tier == "mass" else 21, "case_pack": 24 if pr["s"].mrp < 300 else 12,
                              "pack_size": pr["s"].pack, "launch_date": ""} for pr in prods])
    chan = pd.DataFrame([{"channel": c, "commission_pct": CHANNEL_ASSUMPTIONS[c]["fee"],
                          "fulfillment_rupees_per_unit": f"{avg_mrp * CHANNEL_ASSUMPTIONS[c]['fulfil'] / 100:.2f}",
                          "return_handling_rupees_per_return": f"{avg_mrp * CHANNEL_ASSUMPTIONS[c]['ret_cost'] / 100:.2f}"} for c in channels])
    # stock at the snapshot: assumed days of cover per SKU (a few short, a few long)
    last = sales[sales["date"] >= (FY_END - timedelta(days=27)).isoformat()].groupby("sku")["units_shipped"].sum() / 28
    covers = [6, 9, 25, 40, 55, 70, 18, 33, 12, 90]
    inv = pd.DataFrame([{"sku": pr["sku"], "on_hand": int(last.get(pr["sku"], 0) * covers[i % len(covers)]), "reserved": 0}
                        for i, pr in enumerate(prods)])
    inbound = pd.DataFrame([{"sku": prods[i]["sku"], "eta": (FY_END + timedelta(days=d)).isoformat(),
                             "quantity": max(1, int(last.get(prods[i]["sku"], 1) * q)), "shipment_id": f"PO-M{i + 1:02d}"}
                            for i, d, q in ((0, 4, 20), (1, 18, 30), (min(3, len(prods) - 1), 9, 25))])
    enc = lambda df: df.to_csv(index=False).encode("utf-8")  # noqa: E731
    return {"products": enc(products), "channels": enc(chan), "sales": enc(sales), "inventory": enc(inv), "inbound": enc(inbound)}


def build(p: Profile, seed: int = 7):
    """Generate, validate through the normal importer and open as an in-memory dataset."""
    from . import importer as I
    tables, rep = I.build_tables(generate_files(p, seed), p.company)
    if tables is None:
        raise RuntimeError("model generation failed validation: " + "; ".join(rep.errors[:3]))
    return I.open_dataset(tables, p.company, source="model", extra_meta={"profile": p.to_json(), "model_basis": "public" if p.listed else "assumptions"})


def profile_of(conn) -> Optional[Profile]:
    row = conn.execute("SELECT value FROM meta WHERE key = 'profile'").fetchone()
    return Profile.from_json(row[0]) if row else None


def reconcile(conn, p: Profile) -> pd.DataFrame:
    """Model totals for the year next to the public (or assumed) targets."""
    r = conn.execute("""SELECT SUM(net_revenue_paise), SUM(fee_paise), SUM(cogs_paise), SUM(ad_paise),
                               SUM(fulfillment_paise + return_cost_paise), SUM(contribution_paise)
                        FROM v_sales""").fetchone()
    net, fee, cogs, ad, logi, contrib = (int(x or 0) for x in r)
    realised = net - fee
    gm = (realised - cogs) / realised * 100 if realised else float("nan")
    cm = contrib / realised * 100 if realised else float("nan")   # contribution = realised − COGS − logistics − ads
    rows = [
        ("Revenue (₹ cr)", p.revenue_cr, realised / 1e9, "Consumer price after discounts and returns − channel fees and trade margins."),
        ("Gross margin (%)", p.gross_margin, gm, "COGS calibrated to the target."),
        ("Advertising & promotion (% of revenue)", p.ap_pct, ad / realised * 100 if realised else float("nan"), "Ads calibrated to the target."),
        ("Logistics and returns (% of revenue)", None, logi / realised * 100 if realised else float("nan"), "Assumed channel costs."),
        ("Contribution after ads (% of revenue)", None, cm, "Before salaries, rent, other overheads, depreciation, interest and tax."),
    ]
    if p.ebitda_margin is not None:
        lbl = p.margin_label or "EBITDA margin"
        short = "EBITDA" if lbl.startswith("EBITDA") else "operating profit"
        rows.append((f"{lbl} (%)", p.ebitda_margin, None, "Public figure; the model stops at contribution."))
        rows.append(("Implied overheads (% of revenue)", None, cm - p.ebitda_margin,
                     f"Contribution − {short}: what salaries and other overheads"
                     + (" (and depreciation)" if short != "EBITDA" else "") + " must absorb if the assumptions hold."))
    return pd.DataFrame(rows, columns=["Measure", "Public / target", "Model", "Note"])
