"""Monthly Reports: generate / download the PDF and Excel pack for one explicit calendar month."""
from __future__ import annotations

import calendar

import streamlit as st

from growthos import analytics as A
from growthos import reports as R
from growthos.views import common as C


@st.cache_data(show_spinner=False)
def _summary(dv_key: str, y: int, m: int) -> list[str]:
    return R.summary_text(R.build_pack(C.conn(), y, m))


def _demo_files(y: int, m: int, choice: str) -> None:
    from growthos.config import OUTPUT_DIR
    status = st.session_state.get("startup_report")
    if status:
        st.caption(f"Startup check: latest complete month {status['month']} is {status['status']} (generated when the app starts "
                   "if missing or if the data changed; this is not a background scheduler).")
    c1, c2 = st.columns([1, 3])
    force = c2.checkbox("Regenerate even if up to date", key="rep_force")
    if c1.button("Generate / refresh", type="primary", key="rep_gen"):
        with st.spinner(f"Generating {choice} report and workbook…"):
            r = R.generate_month(C.conn(), y, m, OUTPUT_DIR, force=force)
        st.success(f"{choice}: {r['status']}.")
    stem = R.file_stem(y, m)
    pdf, xlsx = OUTPUT_DIR / f"{stem}.pdf", OUTPUT_DIR / f"{stem}.xlsx"
    if pdf.exists() and xlsx.exists():
        _downloads(stem, pdf.read_bytes(), xlsx.read_bytes())
    else:
        st.info("Files for this month have not been generated yet. Click **Generate / refresh**.")


def _uploaded_files(y: int, m: int, choice: str) -> None:
    """Uploaded data: files are built in a throw-away folder, kept only in this session's memory."""
    import tempfile
    from pathlib import Path
    store = st.session_state.setdefault("user_reports", {})
    key = (C.dv(), y, m)
    if st.button("Generate report", type="primary", key="rep_gen_user"):
        with st.spinner(f"Generating {choice} report and workbook…"):
            with tempfile.TemporaryDirectory(prefix="growthos_reports_") as d:
                r = R.generate_month(C.conn(), y, m, Path(d), force=True)
                store[key] = (r["pdf"].read_bytes(), r["xlsx"].read_bytes())
        st.success(f"{choice}: generated.")
    if key in store:
        _downloads(R.file_stem(y, m), *store[key])
    else:
        st.info("Click **Generate report** to build the PDF and Excel files for this month from your data. "
                "They are kept in this session's memory only.")


def _downloads(stem: str, pdf: bytes, xlsx: bytes) -> None:
    d1, d2 = st.columns(2)
    d1.download_button(f"Download PDF report ({len(pdf) // 1024} KB)", pdf, f"{stem}.pdf", "application/pdf",
                       key="dl_pdf", width="stretch")
    d2.download_button(f"Download Excel workbook ({len(xlsx) // 1024} KB)", xlsx, f"{stem}.xlsx",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="dl_xlsx", width="stretch")


def render() -> None:
    C.note("<b>Reports always cover one explicit calendar month and all company data</b> (every brand, category, SKU and channel). "
           "Sidebar filters do not apply here. The inventory appendix is a separate current-risk view at the snapshot date.")
    months = A.complete_months(C.conn())
    if not months:
        st.info("Monthly reports need at least one complete calendar month of sales. Upload a longer history to use them.")
        return
    labels = {f"{calendar.month_name[m]} {y}": (y, m) for y, m in reversed(months)}
    choice = st.selectbox("Month", list(labels), index=0, key="rep_month")
    y, m = labels[choice]
    if C.is_uploaded():
        _uploaded_files(y, m, choice)
    else:
        _demo_files(y, m, choice)
    st.subheader(f"Summary · {choice}")
    for line in _summary(C.dv(), y, m):
        st.markdown(f"- {line}")
    st.caption("Batch command for every complete month: `python -m growthos.reports --all`. "
               "The workbook contains Read Me, Sales Detail, SKU Profit, Channel Profit, Discount Analysis, Inventory and Pricing Lab.")
