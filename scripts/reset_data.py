"""Safe reset: delete only GrowthOS's generated database and report outputs, then regenerate.

    python scripts/reset_data.py
"""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from growthos.config import DB_PATH, OUTPUT_DIR  # noqa: E402
from growthos.db import ensure_database  # noqa: E402

for p in (DB_PATH, DB_PATH.with_suffix(".tmp.db")):
    if p.exists():
        p.unlink()
        print(f"removed {p.relative_to(ROOT)}")
if OUTPUT_DIR.exists() and OUTPUT_DIR.resolve().parent == ROOT:
    shutil.rmtree(OUTPUT_DIR)
    print(f"removed {OUTPUT_DIR.relative_to(ROOT)}/")
ensure_database(DB_PATH)
print("regenerated database (seed 42). Restart the app so caches start fresh.")
