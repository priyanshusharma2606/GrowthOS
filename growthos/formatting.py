"""Display formatting: Indian digit grouping, lakh/crore compact labels, N/A handling."""
from __future__ import annotations

from typing import Optional


def _group_indian(int_part: str) -> str:
    if len(int_part) <= 3:
        return int_part
    head, tail = int_part[:-3], int_part[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ",".join(groups) + "," + tail


def inr(paise: Optional[float], decimals: int = 0, symbol: str = "₹") -> str:
    """Format paise as rupees with Indian grouping, e.g. 1234567.89 → ₹12,34,568."""
    if paise is None:
        return "N/A"
    try:
        value = float(paise) / 100.0
    except (TypeError, ValueError):
        return "N/A"
    if value != value:  # NaN
        return "N/A"
    neg = value < 0
    s = f"{abs(value):.{decimals}f}"
    int_part, _, frac = s.partition(".")
    out = _group_indian(int_part) + (("." + frac) if frac else "")
    return ("−" if neg else "") + symbol + out


def inr_full(paise: Optional[float]) -> str:
    return inr(paise, decimals=2)


def inr_compact(paise: Optional[float], symbol: str = "₹") -> str:
    """Compact lakh/crore label for cards (₹12.35 L, ₹1.20 Cr)."""
    if paise is None:
        return "N/A"
    v = float(paise) / 100.0
    neg = v < 0
    a = abs(v)
    if a >= 1e7:
        s = f"{a / 1e7:.2f} Cr"
    elif a >= 1e5:
        s = f"{a / 1e5:.2f} L"
    elif a >= 1e3:
        s = f"{a / 1e3:.1f} K"
    else:
        s = f"{a:.0f}"
    return ("−" if neg else "") + symbol + s


def num(n: Optional[float], decimals: int = 0) -> str:
    if n is None or n != n:
        return "N/A"
    neg = n < 0
    s = f"{abs(n):.{decimals}f}"
    i, _, f = s.partition(".")
    return ("−" if neg else "") + _group_indian(i) + (("." + f) if f else "")


def pct(x: Optional[float], decimals: int = 1, signed: bool = False) -> str:
    if x is None or x != x:
        return "N/A"
    return f"{x * 100:+.{decimals}f}%" if signed else f"{x * 100:.{decimals}f}%"


def pp(x: Optional[float], decimals: int = 1) -> str:
    if x is None or x != x:
        return "N/A"
    return f"{x:+.{decimals}f} pp"


def csv_bytes(df, disclaimer: str | None = None) -> bytes:
    """CSV export with the dataset disclaimer (synthetic demo by default) as the first column on every row."""
    from .config import DISCLAIMER
    out = df.copy()
    out.insert(0, "disclaimer", disclaimer or DISCLAIMER)
    return out.to_csv(index=False).encode("utf-8")
