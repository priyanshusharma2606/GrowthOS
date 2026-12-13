"""Monthly Reports: generate / download the PDF and Excel pack for one explicit calendar month."""
from __future__ import annotations

import calendar

import streamlit as st

from growthos import analytics as A
from growthos import reports as R
from growthos.config import OUTPUT_DIR
from growthos.views import common as C


@st.cache_data(show_spinner=False)
def _summary(_dv: str, y: int, m: int) -> list[str]:
    return R.summary_text(R.build_pack(C.conn(), y, m))


def render() -> None:
    C.note("<b>Reports always cover one explicit calendar month and all company data</b> (every brand, category, SKU and channel). "
           "Sidebar filters do not apply here. The inventory appendix is a separate current-risk view at the snapshot date.")
    months = A.complete_months(C.conn())
    labels = {f"{calendar.month_name[m]} {y}": (y, m) for y, m in reversed(months)}
    choice = st.selectbox("Month", list(labels), index=0, key="rep_month")
    y, m = labels[choice]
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
    d1, d2 = st.columns(2)
    if pdf.exists() and xlsx.exists():
        d1.download_button(f"Download PDF report ({pdf.stat().st_size // 1024} KB)", pdf.read_bytes(), pdf.name, "application/pdf",
                           key="dl_pdf", width="stretch")
        d2.download_button(f"Download Excel workbook ({xlsx.stat().st_size // 1024} KB)", xlsx.read_bytes(), xlsx.name,
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="dl_xlsx", width="stretch")
    else:
        st.info("Files for this month have not been generated yet. Click **Generate / refresh**.")
    st.subheader(f"Summary · {choice}")
    for line in _summary(C.dv(), y, m):
        st.markdown(f"- {line}")
    st.caption("Batch command for every complete month: `python -m growthos.reports --all`. "
               "The workbook contains Read Me, Sales Detail, SKU Profit, Channel Profit, Discount Analysis, Inventory and Pricing Lab.")
