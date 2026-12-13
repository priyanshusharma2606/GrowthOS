"""Database access: idempotent initialisation, scoped queries with bound parameters."""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Optional, Sequence

import pandas as pd

from .config import (DB_PATH, DEFAULT_END, DEFAULT_START, DISCLAIMER, GROUP_NAME, HISTORY_START, LOG_DIR, SNAPSHOT_DATE,
                     SQL_DIR)

log = logging.getLogger("growthos")
_init_lock = threading.Lock()


def _setup_logging() -> None:
    if log.handlers:
        return
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        h = logging.FileHandler(LOG_DIR / "growthos.log", encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        log.addHandler(h)
        log.setLevel(logging.INFO)
    except OSError:
        pass


def ensure_database(path: Path | str = DB_PATH) -> Path:
    """Create and seed the database if it is missing or incomplete. Safe to call repeatedly."""
    _setup_logging()
    path = Path(path)
    with _init_lock:
        if path.exists():
            try:
                with sqlite3.connect(path) as c:
                    ok = c.execute("SELECT value FROM meta WHERE key='content_hash'").fetchone()
                if ok:
                    return path
            except sqlite3.DatabaseError:
                log.warning("database at %s unreadable; regenerating", path.name)
            path.unlink(missing_ok=True)
        from .seed import write_database
        log.info("seeding database %s", path.name)
        write_database(path)
    return path


def connect(path: Path | str = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(Path(path), check_same_thread=False)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@lru_cache(maxsize=32)
def sql_text(name: str) -> str:
    """Read a named SQL file from growthos/sql (allowlisted file names only)."""
    if not name.replace("_", "").isalnum():
        raise ValueError("invalid SQL name")
    return (SQL_DIR / f"{name}.sql").read_text(encoding="utf-8")


def data_version(conn: sqlite3.Connection) -> str:
    """Cheap content fingerprint used as a cache key (changes whenever the data changes)."""
    row = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(shipped_units),0), COALESCE(SUM(returned_units),0), "
        "COALESCE(SUM(gross_paise),0), COALESCE(SUM(discount_paise),0), COALESCE(SUM(ad_paise),0), "
        "COALESCE(SUM(fee_paise),0), COALESCE(SUM(cogs_paise),0), MAX(day), COALESCE(SUM(available_flag),0), "
        "COALESCE(SUM(refund_paise + fulfillment_paise + return_cost_paise),0), "
        "COALESCE(SUM(shipped_units * (julianday(day) - 2460000)),0), COALESCE(SUM(discount_bps),0) FROM daily_sales").fetchone()
    inv = conn.execute("SELECT COALESCE(SUM(on_hand),0), COALESCE(SUM(reserved),0), COALESCE(MAX(as_of),'') FROM inventory_snapshot").fetchone()
    ib = conn.execute("SELECT COUNT(*), COALESCE(SUM(quantity * (julianday(eta) - 2460000)),0) FROM inbound").fetchone()
    prod = conn.execute("SELECT COALESCE(SUM(mrp_paise + unit_cost_paise + lead_days * 1000 + case_pack * 7),0) FROM products").fetchone()
    ch = conn.execute("SELECT COALESCE(SUM(commission_bps + fulfillment_paise_per_shipped_unit + return_handling_paise),0) FROM channels").fetchone()
    return "-".join(str(x) for x in (*row, *inv, *ib, *prod, *ch))


def meta(conn: sqlite3.Connection) -> dict[str, str]:
    return dict(conn.execute("SELECT key, value FROM meta").fetchall())


@dataclass(frozen=True)
class DatasetInfo:
    """What the open database holds: demo (synthetic) data or a company's uploaded data."""
    history_start: date
    snapshot: date
    company: str
    uploaded: bool          # True for any session-specific dataset (uploaded or modelled), False for the shared demo
    source: str = "demo"    # demo | upload | model
    basis: str = ""         # for models: "public" (listed figures + assumptions) or "assumptions"

    @property
    def modelled(self) -> bool:
        return self.source == "model"

    @property
    def disclaimer(self) -> str:
        if self.source == "model":
            how = "assumptions only" if self.basis == "assumptions" else "public data + assumptions"
            return f"{self.company} · Modelled estimate from {how} · Not actual company data"
        if self.uploaded:
            return f"{self.company} · Uploaded data · Private to this session"
        return DISCLAIMER

    @property
    def bounds(self) -> tuple[date, date]:
        return self.history_start, self.snapshot


def info(conn: sqlite3.Connection) -> DatasetInfo:
    m = meta(conn)
    source = m.get("source", "demo")
    uploaded = source in ("upload", "model")
    return DatasetInfo(
        history_start=date.fromisoformat(m.get("history_start", HISTORY_START.isoformat())),
        snapshot=date.fromisoformat(m.get("snapshot_date", SNAPSHOT_DATE.isoformat())),
        company=m.get("company", GROUP_NAME) if uploaded else GROUP_NAME,
        uploaded=uploaded,
        source=source,
        basis=m.get("model_basis", ""),
    )


# ------------------------------------------------------------------ scope ---

@dataclass(frozen=True)
class Scope:
    """An analysis scope. Empty tuples mean 'all'. Hashable → usable as a cache key."""
    start: date = DEFAULT_START
    end: date = DEFAULT_END
    brands: tuple[str, ...] = ()
    categories: tuple[str, ...] = ()
    skus: tuple[str, ...] = ()
    channels: tuple[str, ...] = ()

    def validate(self, bounds: Optional[tuple[date, date]] = None) -> Optional[str]:
        lo, hi = bounds or (HISTORY_START, SNAPSHOT_DATE)
        if self.start > self.end:
            return "Start date is after end date."
        if self.start < lo or self.end > hi:
            return f"Dates must lie between {lo:%d %b %Y} and {hi:%d %b %Y}."
        return None

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def with_dates(self, start: date, end: date) -> "Scope":
        return replace(self, start=start, end=end)

    @property
    def is_filtered(self) -> bool:
        return bool(self.brands or self.categories or self.skus or self.channels)

    def describe(self) -> str:
        parts = [f"{self.start:%d %b %Y} – {self.end:%d %b %Y} ({self.days} days)"]
        for label, vals in (("Brand", self.brands), ("Category", self.categories),
                            ("SKU", self.skus), ("Channel", self.channels)):
            parts.append(f"{label}: {', '.join(vals) if vals else 'All'}")
        return " · ".join(parts)


def prior_scope(scope: Scope, history_start: date = HISTORY_START) -> tuple[Optional[Scope], str]:
    """Comparison period. Full calendar month → previous calendar month; else preceding equal length."""
    s, e = scope.start, scope.end
    full_month = s.day == 1 and (e + timedelta(days=1)).day == 1 and s.month == e.month and s.year == e.year
    if full_month:
        pe = s - timedelta(days=1)
        ps = pe.replace(day=1)
        label = f"vs {ps:%B %Y} (previous calendar month)"
    else:
        pe = s - timedelta(days=1)
        ps = pe - timedelta(days=scope.days - 1)
        label = f"vs preceding {scope.days} days ({ps:%d %b} – {pe:%d %b %Y})"
    if ps < history_start:
        return None, "No comparison: prior period precedes available history"
    return scope.with_dates(ps, pe), label


def resolve_skus(conn: sqlite3.Connection, scope: Scope) -> Optional[list[str]]:
    """SKUs selected by brand/category/SKU filters, or None if no product filter applies."""
    if not (scope.brands or scope.categories or scope.skus):
        return None
    prods = products(conn)
    m = pd.Series(True, index=prods.index)
    if scope.brands:
        m &= prods["brand"].isin(scope.brands)
    if scope.categories:
        m &= prods["category"].isin(scope.categories)
    if scope.skus:
        m &= prods["sku"].isin(scope.skus)
    return prods.loc[m, "sku"].tolist()


def scope_params(conn: sqlite3.Connection, scope: Scope) -> dict:
    skus = resolve_skus(conn, scope)
    return {
        "start": scope.start.isoformat(),
        "end": scope.end.isoformat(),
        "skus": None if skus is None else json.dumps(skus),
        "channels": json.dumps(list(scope.channels)) if scope.channels else None,
    }


def run_sql(conn: sqlite3.Connection, name: str, params: dict) -> pd.DataFrame:
    """Execute a named SQL file with bound parameters only."""
    return pd.read_sql_query(sql_text(name), conn, params=params)


def load_rows(conn: sqlite3.Connection, scope: Scope) -> pd.DataFrame:
    """All day × SKU × channel rows in scope (including zero-sale and unavailable rows)."""
    return run_sql(conn, "scoped_rows", scope_params(conn, scope))


def products(conn: sqlite3.Connection) -> pd.DataFrame:
    return pd.read_sql_query("SELECT * FROM products ORDER BY sku", conn)


def channels(conn: sqlite3.Connection) -> pd.DataFrame:
    return pd.read_sql_query("SELECT * FROM channels ORDER BY channel_id", conn)


def listings(conn: sqlite3.Connection) -> pd.DataFrame:
    return pd.read_sql_query(
        "SELECT l.sku, c.name AS channel FROM listings l JOIN channels c USING (channel_id)", conn)


def inventory(conn: sqlite3.Connection, as_of: Optional[date] = None) -> pd.DataFrame:
    as_of = as_of or info(conn).snapshot
    return pd.read_sql_query("SELECT * FROM inventory_snapshot WHERE as_of = ?", conn, params=[as_of.isoformat()])


def inbound(conn: sqlite3.Connection) -> pd.DataFrame:
    return pd.read_sql_query("SELECT * FROM inbound ORDER BY eta, shipment_id", conn)


def demand_history(conn: sqlite3.Connection, skus: Optional[Sequence[str]], end: Optional[date] = None) -> pd.DataFrame:
    """Pooled daily shipped units per SKU (all channels) up to `end` with availability."""
    end = end or info(conn).snapshot
    params = {"end": end.isoformat(), "skus": None if skus is None else json.dumps(list(skus))}
    return run_sql(conn, "demand_history", params)
