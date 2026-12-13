"""Central constants for GrowthOS. All paths resolve relative to the project root."""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
DATA_DIR: Path = Path(os.environ.get("GROWTHOS_DATA_DIR", PROJECT_ROOT / "data"))
DB_PATH: Path = Path(os.environ.get("GROWTHOS_DB", DATA_DIR / "growthos.db"))
OUTPUT_DIR: Path = Path(os.environ.get("GROWTHOS_OUTPUT_DIR", PROJECT_ROOT / "output"))
SAMPLES_DIR: Path = PROJECT_ROOT / "samples"
SQL_DIR: Path = Path(__file__).resolve().parent / "sql"
LOG_DIR: Path = PROJECT_ROOT / "logs"

APP_NAME = "GrowthOS"
APP_SUBTITLE = "Profitability & inventory intelligence"
DISCLAIMER = "Synthetic data · Independent portfolio demo"
GROUP_NAME = "Saffron Lane Consumer Co. (fictional)"

# --- Simulation contract -------------------------------------------------
SEED = 42
GENERATOR_VERSION = "1.0.0"
TIMEZONE = "Asia/Kolkata"
HISTORY_START = date(2025, 1, 1)
SNAPSHOT_DATE = date(2026, 12, 12)  # fixed demo "today"; never use the machine clock
DEFAULT_START = date(2026, 11, 1)
DEFAULT_END = date(2026, 11, 30)

# --- Finance --------------------------------------------------------------
BPS_DENOM = 10_000  # 100 bps = 1 %
PAISE_PER_RUPEE = 100

# --- Analysis thresholds --------------------------------------------------
MIN_SAMPLE_UNITS = 50            # minimum retained units for a reliable per-unit read
MATCH_WINDOW_DAYS = 28           # ± days for full-price controls
MIN_CONTROLS_PER_DAY = 2
MIN_MATCHED_DAYS = 5
NEUTRAL_BAND = 0.02              # |delta| below 2 % counts as "no material change"

# --- Marketing ------------------------------------------------------------
DEFAULT_TEST_BUDGET_PAISE = 10_000 * PAISE_PER_RUPEE
TEST_DAYS = 14
CPIU_MULTIPLIER = 1.5            # assumed cost per incremental retained unit = 1.5 × spend / net unit
CPIU_FLOOR_PAISE = 100           # ₹1
SCENARIO_FACTORS = {"Downside": 1.25, "Base": 1.0, "Upside": 0.75}

# --- Inventory ------------------------------------------------------------
REVIEW_CYCLE_DAYS = 7
SERVICE_Z = 1.65
FORECAST_HORIZON = 30
BACKTEST_FOLDS = 4
BACKTEST_DAYS = 14
TRAILING_DAYS = 28
OVERSTOCK_COVER_DAYS = 60
MIN_HISTORY_DAYS = 14            # below this the forecast is "low confidence"

# --- Visual palette -------------------------------------------------------
INK = "#1F2328"
CANVAS = "#FAF7F2"
TEAL = "#0F5F5C"
TEAL_LIGHT = "#7FB3AE"
AMBER = "#B7791F"
RED = "#B42318"
GREY = "#8A8F98"
BRAND_COLORS = {"Aurelia Naturals": "#0F5F5C", "Kesari Labs": "#B7791F", "Neelam Botanica": "#5B5BA8"}
