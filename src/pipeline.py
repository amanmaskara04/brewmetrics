"""End-to-end rebuild: calibrate -> generate -> load -> SQL features -> models -> BI views.

Run:  python -m src.pipeline            (full rebuild, ~5 min, laptop-safe)
      python -m src.pipeline --skip-dh  (skip dunnhumby steps if the raw files are not downloaded)
"""
from __future__ import annotations

import argparse
import importlib
import time

from src.common import RAW, ROOT, run_sql_file, safe_mode

STEPS = [
    ("dunnhumby calibration", "src.dunnhumby.calibrate", True),
    ("synthetic data generator", "src.generate.generator", False),
    ("load star schema", "src.load.load_dw", False),
    ("SQL feature views", "sql/20_feat_views.sql", False),
    ("churn model (XGBoost + SHAP)", "src.models.churn", False),
    ("price elasticity (log-log OLS)", "src.models.elasticity", False),
    ("discount simulation", "src.models.promo_sim", False),
    ("safety stock & forecast", "src.models.inventory", False),
    ("dunnhumby real-data validation", "src.dunnhumby.validate", True),
    ("Power BI views", "sql/40_bi_views.sql", False),
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-dh", action="store_true")
    args = ap.parse_args()
    safe_mode()
    have_dh = (RAW / "dunnhumby").exists()
    t_all = time.perf_counter()
    for name, target, needs_dh in STEPS:
        if needs_dh and (args.skip_dh or not have_dh):
            print(f"-- skip {name}")
            continue
        t0 = time.perf_counter()
        print(f"\n== {name}")
        if target.endswith(".sql"):
            run_sql_file(ROOT / target)
        else:
            importlib.import_module(target).main()
        print(f"   ({time.perf_counter() - t0:.0f}s)")
    print(f"\npipeline finished in {time.perf_counter() - t_all:.0f}s")


if __name__ == "__main__":
    main()
