"""Public company facts from Wikipedia, turned into a modelled-company profile.

Only the public MediaWiki API is used: a text search for the typed name, then the infobox of a matching company
article. No keys, no scraping of other sites, no free-form queries: the name is URL-encoded as a search term.
Wikipedia gives revenue, profit, products, brands and listing for many Indian companies; it never gives gross
margin or advertising spend, so those stay sector assumptions. Every value says where it came from, and the
article revision is linked so the figure can be checked.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Optional

API = "https://en.wikipedia.org/w/api.php"
UA = {"User-Agent": "GrowthOS/1.0 (open-source portfolio demo; +https://github.com/priyanshusharma2606/GrowthOS) python-urllib"}
USD_INR = 85.0  # assumed exchange rate for figures Wikipedia gives in US dollars
STOP = {"ltd", "limited", "pvt", "private", "inc", "co", "company", "corporation", "corp", "the", "india", "indian",
        "industries", "group", "and", "plc", "llp", "enterprises", "consumer", "products", "brands"}
GENERIC = {"foods", "food", "international", "labs", "laboratories", "healthcare", "health", "cosmetics", "lifestyle",
           "technologies", "technology", "retail", "ventures", "ayurved", "ayurveda", "beverages", "wellness", "care",
           "fashion", "commerce", "global", "holdings", "agro", "dairy", "naturals", "personal"}
INFOBOXES = ("infobox company", "infobox dot-com company", "infobox conglomerate", "infobox brand", "infobox business")


@dataclass
class WebFacts:
    title: str
    url: str                       # permanent link to the revision that was read
    revenue_cr: Optional[float] = None
    revenue_year: str = ""
    revenue_raw: str = ""
    net_income_cr: Optional[float] = None
    operating_income_cr: Optional[float] = None
    employees: str = ""
    industry: str = ""
    products: list[str] = field(default_factory=list)
    brands: list[str] = field(default_factory=list)
    exchange: str = ""
    company_type: str = ""
    usd_converted: bool = False


# ------------------------------------------------------------------ network ---

def _api(params: dict) -> dict:
    url = API + "?" + urllib.parse.urlencode({**params, "format": "json", "formatversion": 2})
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=12) as r:
        return json.load(r)


def _candidates(query: str) -> list[dict]:
    """Top search hits with their current wikitext, in one request."""
    pages = _api({"action": "query", "generator": "search", "gsrsearch": query, "gsrlimit": 5, "prop": "revisions",
                  "rvprop": "content|ids", "rvslots": "main", "redirects": 1}).get("query", {}).get("pages", [])
    return sorted((p for p in pages if "revisions" in p), key=lambda p: p.get("index", 99))


def lookup(name: str) -> tuple[Optional[WebFacts], str]:
    """(facts, "") for the matching Wikipedia company article, else (None, reason)."""
    name = (name or "").strip()
    if os.environ.get("GROWTHOS_OFFLINE"):
        return None, "online lookup is switched off"
    if len(name) < 2:
        return None, "name too short"
    try:
        for query in (name, f"{name} company India"):
            found = _pick(name, _candidates(query))
            if found:
                return found, ""
    except Exception as e:  # network down, rate-limited, API change: fall back to assumptions
        return None, f"Wikipedia could not be reached ({type(e).__name__})"
    return None, "no matching Indian company article on Wikipedia"


def _pick(name: str, pages: list[dict]) -> Optional[WebFacts]:
    for p in pages:
        rev = p["revisions"][0]
        text = rev["slots"]["main"]["content"]
        if text.lower().startswith("#redirect"):
            continue
        box = infobox(text)
        if box is None or not names_match(name, p["title"], _clean(box.get("name", ""))):
            continue
        if not re.search(r"\bIndia", text[:20000]):
            continue
        url = f"https://en.wikipedia.org/w/index.php?title={urllib.parse.quote(p['title'].replace(' ', '_'))}&oldid={rev['revid']}"
        return facts_from_infobox(p["title"], url, box)
    return None


# ------------------------------------------------------------------ parsing ---

def _norm_tokens(s: str) -> set[str]:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"\(.*?\)", " ", s.lower()).replace("'", "")
    return {t for t in re.sub(r"[^a-z0-9]+", " ", s).split() if t not in STOP}


def names_match(query: str, title: str, box_name: str = "") -> bool:
    q = _norm_tokens(query)
    if not q:
        return False
    for cand in (title, box_name):
        t = _norm_tokens(cand)
        if not t:
            continue
        if q == t or (q <= t and t - q <= GENERIC) or (t <= q and q - t <= GENERIC):
            return True
        if SequenceMatcher(None, " ".join(sorted(q)), " ".join(sorted(t))).ratio() >= 0.85:
            return True
    return False


def infobox(text: str) -> Optional[dict[str, str]]:
    low = text.lower()
    start = min((i for i in (low.find("{{" + b) for b in INFOBOXES) if i >= 0), default=-1)
    if start < 0:
        return None
    depth, i = 0, start
    while i < len(text) - 1:  # find the matching closing braces of the infobox template
        if text[i:i + 2] == "{{":
            depth += 1
            i += 2
            continue
        if text[i:i + 2] == "}}":
            depth -= 1
            i += 2
            if depth == 0:
                break
            continue
        i += 1
    body = text[start:i]
    fields: dict[str, str] = {}
    depth, cur, j = 0, [], 0
    while j < len(body):  # split on top-level pipes only; consume brace pairs whole so "}}}}" counts as two
        two = body[j:j + 2]
        if two in ("{{", "[["):
            depth += 1
            cur.append(two)
            j += 2
            continue
        if two in ("}}", "]]"):
            depth -= 1
            cur.append(two)
            j += 2
            continue
        if body[j] == "|" and depth == 1:
            _store(fields, "".join(cur))
            cur = []
        else:
            cur.append(body[j])
        j += 1
    _store(fields, "".join(cur))
    return fields


def _store(fields: dict, part: str) -> None:
    if "=" in part:
        k, v = part.split("=", 1)
        k = k.strip().lower().replace(" ", "_")
        if k and v.strip():
            fields[k] = v.strip()


def _strip_refs(s: str) -> str:
    s = re.sub(r"<ref[^>]*/>", "", s, flags=re.S)
    s = re.sub(r"<ref[^>]*>.*?</ref>", "", s, flags=re.S)
    return re.sub(r"<!--.*?-->", "", s, flags=re.S)


def _clean(s: str) -> str:
    s = _strip_refs(s)
    s = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s)
    s = re.sub(r"\{\{(?:increase|decrease|up|down|steady|gain|loss|nowrap|small)\}\}", "", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", s).strip()


INR_UNITS = {"k": 1e3, "l": 1e5, "lakh": 1e5, "m": 1e6, "million": 1e6, "c": 1e7, "cr": 1e7, "crore": 1e7, "b": 1e9,
             "billion": 1e9, "lc": 1e12, "lakh crore": 1e12, "t": 1e12, "trillion": 1e12}


def parse_money(raw: str) -> tuple[Optional[float], str, bool]:
    """(₹ crore, year, converted_from_usd) from an infobox money field, else (None, '', False)."""
    s = _strip_refs(raw)
    year = ""
    m = re.search(r"\((?:FY\s?'?)?(\d{4}|\d{2})(?:[-–/]\d{2,4})?\)", s)
    if m:
        y = m.group(1)
        year = y if len(y) == 4 else "20" + y
    neg = bool(re.search(r"(?:−|-|\{\{\s*(?:loss)\s*\}\})\s*(?:₹|\{\{INR|Rs|US\$|\$)", s))
    m = re.search(r"\{\{\s*INRConvert\s*\|\s*([-−]?[\d.,]+)\s*(?:\|\s*([a-z]+))?", s, re.I)
    if m:
        v = float(m.group(1).replace(",", "").replace("−", "-"))
        unit = (m.group(2) or "").lower()
        return v * INR_UNITS.get(unit, 1) / 1e7 * (-1 if neg and v > 0 else 1), year, False
    s2 = re.sub(r"\{\{\s*(?:INR|₹)\s*\}\}", "₹", s, flags=re.I)
    s2 = re.sub(r"\{\{\s*INR\s*\|\s*([^}]*)\}\}", r"₹\1", s2, flags=re.I)
    s2 = re.sub(r"\{\{\s*US\$\s*\|\s*([^}|]*)[^}]*\}\}", r"US$\1", s2, flags=re.I)
    s2 = _clean(s2)
    m = re.search(r"(₹|Rs\.?|INR|US\$|USD|\$)\s*([-−]?[\d.,]+)\s*(lakh crore|crore|cr|billion|million|trillion|lakh|bn|mn)?", s2, re.I)
    if not m:
        return None, year, False
    cur, num, unit = m.group(1).upper(), m.group(2), (m.group(3) or "").lower()
    try:
        v = float(num.replace(",", "").replace("−", "-").rstrip("."))
    except ValueError:
        return None, year, False
    unit = {"bn": "billion", "mn": "million"}.get(unit, unit)
    rupees = v * INR_UNITS.get(unit, 1)
    usd = cur in ("US$", "USD", "$")
    if usd:
        rupees *= USD_INR
    return rupees / 1e7 * (-1 if neg and v > 0 else 1), year, usd


def parse_list(raw: str, limit: int = 10) -> list[str]:
    s = _strip_refs(raw)
    s = re.sub(r"\{\{\s*(?:hlist|flatlist|plainlist|ubl|unbulleted list|bulleted list|plain list)\s*\|?", "|", s, flags=re.I)
    s = s.replace("}}", "")
    s = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s)
    parts = re.split(r"\||\n\s*\*|<br\s*/?>|,|;|•|·", s)
    out = []
    for x in parts:
        x = re.sub(r"<[^>]+>|\{\{[^}]*|'''?|\*", "", x).strip(" .-–:\n\t")
        if 2 <= len(x) <= 40 and re.search(r"[A-Za-z]", x) and not re.search(r"(?i)\bsee\b|\bmore\b|\bincluding\b|\betc\b|=", x):
            if x.lower() not in (o.lower() for o in out):
                out.append(x)
        if len(out) >= limit:
            break
    return out


def facts_from_infobox(title: str, url: str, box: dict[str, str]) -> WebFacts:
    f = WebFacts(title=title, url=url)
    if "revenue" in box:
        f.revenue_cr, f.revenue_year, f.usd_converted = parse_money(box["revenue"])
        if f.revenue_cr is not None:
            f.revenue_raw = (f"US$ figure ≈ ₹{f.revenue_cr:,.0f} crore" if f.usd_converted else f"₹{f.revenue_cr:,.0f} crore") \
                + (f" ({f.revenue_year})" if f.revenue_year else "")
    if "net_income" in box:
        f.net_income_cr = parse_money(box["net_income"])[0]
    if "operating_income" in box:
        f.operating_income_cr = parse_money(box["operating_income"])[0]
    f.employees = _clean(box.get("num_employees", ""))[:60]
    f.industry = _clean(box.get("industry", ""))[:120]
    f.products = parse_list(box.get("products", ""))
    f.brands = parse_list(box.get("brands", ""), limit=8)
    f.company_type = _clean(box.get("type", ""))[:40]
    m = re.search(r"\{\{\s*NSE\s*\|\s*([A-Z0-9&-]+)", box.get("traded_as", ""))
    b = re.search(r"\{\{\s*BSE\s*\|\s*(\d+)", box.get("traded_as", ""))
    f.exchange = f"NSE: {m.group(1)}" if m else (f"BSE: {b.group(1)}" if b else "")
    if f.revenue_cr is not None and f.revenue_cr <= 0:
        f.revenue_cr = None
    return f
