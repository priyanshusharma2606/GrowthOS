"""Rebuild the committed samples: Nov 2026 PDF + XLSX and a small CSV extract."""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from growthos import analytics as A, db, reports  # noqa: E402
from growthos.config import DB_PATH, OUTPUT_DIR, SAMPLES_DIR  # noqa: E402

db.ensure_database(DB_PATH)
conn = db.connect(DB_PATH)
r = reports.generate_month(conn, 2026, 11, OUTPUT_DIR, force=True)
SAMPLES_DIR.mkdir(exist_ok=True)
for f in (r["pdf"], r["xlsx"]):
    shutil.copy2(f, SAMPLES_DIR / f.name)
rows = db.load_rows(conn, db.Scope())
ext = rows[(rows["sku"] == "AUR-FW-01")][["day", "sku", "product_name", "channel", "discount_bps", "available_flag", "shipped_units",
                                           "returned_units", "net_units", "gross_paise", "discount_paise", "refund_paise",
                                           "net_revenue_paise", "cogs_paise", "fee_paise", "fulfillment_paise", "return_cost_paise",
                                           "ad_paise", "pre_ad_paise", "contribution_paise"]]
from growthos.formatting import csv_bytes
(SAMPLES_DIR / "GrowthOS_Nov_2026_AUR-FW-01_extract.csv").write_bytes(csv_bytes(ext))
(SAMPLES_DIR / "GrowthOS_Nov_2026_sku_summary.csv").write_bytes(csv_bytes(A.sku_table(conn, db.Scope())))
print("samples rebuilt:", sorted(p.name for p in SAMPLES_DIR.iterdir()))
