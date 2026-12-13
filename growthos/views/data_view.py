"""The optional 'Upload actual data' page: templates, upload, validation, switch dataset."""
from __future__ import annotations

import html
from pathlib import Path

import streamlit as st

from growthos import importer as I
from growthos.formatting import inr, num
from growthos.views import common as C

ALIASES = {"products": ("product", "sku", "catalog"), "channels": ("channel",), "sales": ("sale", "order"),
           "inventory": ("inventory", "stock"), "inbound": ("inbound", "purchase", "po_")}


@st.cache_data(show_spinner=False)
def _demo_zip(dv_key: str) -> bytes:
    """The demo dataset written in the upload format (a complete worked example). Demo data only."""
    from growthos import db
    from growthos.config import DB_PATH
    db.ensure_database(DB_PATH)
    conn = db.connect(DB_PATH)
    try:
        return I.dataset_zip(I.export_dataset(conn))
    finally:
        conn.close()


def _match(filename: str) -> str | None:
    stem = Path(filename).stem.lower().replace(" ", "_").replace("-", "_")
    if stem in I.TEMPLATES:
        return stem
    for name, keys in ALIASES.items():
        if any(k in stem for k in keys):
            return name
    return None


def _collect(uploads) -> tuple[dict[str, bytes], list[str]]:
    files, notes = {}, []
    for up in uploads or []:
        data = up.getvalue()
        if up.name.lower().endswith(".zip"):
            try:
                inner = I.files_from_zip(data)
            except Exception:
                notes.append(f"{up.name}: not a readable ZIP file.")
                continue
            files.update(inner)
            notes.append(f"{up.name}: found {', '.join(f'{k}.csv' for k in inner) or 'no matching CSV files'}.")
            continue
        name = _match(up.name)
        if name is None:
            notes.append(f"{up.name}: name not recognised. Name it products.csv, channels.csv, sales.csv, inventory.csv or inbound.csv.")
        else:
            if name in files:
                notes.append(f"{up.name}: a second {name} file; the last one is used.")
            files[name] = data
    return files, notes


# --------------------------------------------------------------- data page ---

def render() -> None:
    di = C.dataset()
    company = st.session_state.get("company", "") or ""
    st.markdown("### Upload actual data (optional)")
    st.caption("Not needed: GrowthOS models any company from public figures and assumptions (see Company model). "
               "If you have the company's real sales, product and stock files, upload them here to replace the estimate.")
    if di.uploaded:
        st.success(f"Now showing **{html.escape(di.company)}**'s uploaded data: {di.history_start:%d %b %Y} to {di.snapshot:%d %b %Y}. "
                   "Every page, report and the assistant use it.")
        c1, c2 = st.columns([1, 3])
        if c1.button("Switch back to demo data", key="to_demo"):
            C.use_dataset(None, company)
            st.rerun()
    else:
        st.info("You are looking at the **demo company** (synthetic data). Upload your files below to analyse your own business.")

    st.markdown("#### 1 · Download the templates")
    st.markdown("Five CSV files. Export them from Shopify, Amazon Seller Central, Unicommerce, Tally or a spreadsheet, and "
                "rename the columns to match. Money is in rupees; percentages are plain numbers like `18`.")
    d1, d2 = st.columns(2)
    d1.download_button("Download blank templates (ZIP)", I.templates_zip(), "growthos_templates.zip", "application/zip",
                       width="stretch", key="dl_templates")
    d2.download_button("Download the demo data in this format (ZIP, ~1 MB)", _demo_zip("demo"), "growthos_demo_dataset.zip",
                       "application/zip", width="stretch", key="dl_demo_ds",
                       help="A complete worked example: upload it unchanged and every number matches the demo.")
    with st.expander("What goes in each file"):
        for name in I.FILE_ORDER:
            t = I.TEMPLATES[name]
            st.markdown(f"**{name}.csv**{'' if t['required'] else ' (optional)'}: {t['help']}")
            st.markdown("\n".join(f"- `{c.name}`{' *(required)*' if c.required else ''}: {c.help}"
                                  + (f". Default {c.default}" if not c.required and c.default else "") for c in t["columns"]))
        st.markdown("Contribution profit = net revenue − COGS − channel fees − fulfilment − return handling − ads. "
                    "It is **not** net profit: salaries, rent, overheads, tax and depreciation are not included.")

    st.markdown("#### 2 · Upload and check")
    name = st.text_input("Company name", value=company if not di.uploaded else di.company, key="data_company", max_chars=80)
    uploads = st.file_uploader("CSV files (or one ZIP holding them)", type=["csv", "zip"], accept_multiple_files=True,
                               key="data_files")
    files, notes = _collect(uploads)
    for n in notes:
        st.caption(n)
    if files:
        st.caption("Recognised: " + ", ".join(f"{k}.csv" for k in I.FILE_ORDER if k in files)
                   + " · missing: " + (", ".join(f"{k}.csv" for k in I.FILE_ORDER if k not in files and I.TEMPLATES[k]["required"]) or "none"))
    if st.button("Check and load my data", type="primary", disabled=not files, key="data_load"):
        with st.spinner("Checking every row…"):
            conn, rep = I.load(files, name)
        if not rep.ok:
            st.error(f"**{len(rep.errors)} problem(s) found. Nothing was loaded.** Fix these and upload again:")
            st.markdown("\n".join(f"- {html.escape(e)}" for e in rep.errors))
        else:
            C.use_dataset(conn, name.strip())
            st.session_state["import_report"] = rep
            st.rerun()
    rep = st.session_state.get("import_report")
    if rep is not None and di.uploaded:
        s = rep.summary
        st.markdown(f"**Loaded:** {num(s['products'])} products in {num(s['brands'])} brand(s) and {num(s['categories'])} "
                    f"categor{'y' if s['categories'] == 1 else 'ies'}, {num(s['channels'])} channel(s), {num(s['days'])} days "
                    f"({s['start']:%d %b %Y} – {s['end']:%d %b %Y}), {num(s['units'])} units, net revenue {inr(s['net_revenue_paise'])}.")
        for w in rep.warnings:
            st.warning(w)
        if st.button("Open the Overview", key="to_overview"):
            C.go_to("Overview")

    st.markdown("#### Privacy")
    st.markdown("- Your data is held **in memory for this browser session only** and is never shown to other visitors or "
                "added to GitHub. While loading (and while building a report) a temporary file is written and deleted straight away.\n"
                "- Clicking *Switch back to demo data*, or closing the tab, discards it.\n"
                "- This is a free portfolio demo on shared hosting. Upload only data you are allowed to share; for confidential "
                "data, run GrowthOS on your own computer (see the README).")
