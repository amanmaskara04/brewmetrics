"""Export compact, pre-aggregated data from the PostgreSQL warehouse for the Streamlit app.

The app is deployed on Streamlit Community Cloud, which cannot reach the local database, so the
dashboard data ships as small parquet files in app/data/. All of it is simulated B2B data; the
dunnhumby validation is included only as summary results (reports/dunnhumby_results.json).
Run after the pipeline:  python -m src.export_app_data
"""
from __future__ import annotations

import json
import shutil

import pandas as pd

from src.common import REPORTS, ROOT, engine

OUT = ROOT / "app" / "data"

QUERIES = {
    # monthly sales cube: month x SKU x channel x region x promo flag
    "sales_monthly": """
        SELECT date_trunc('month', d.date)::date AS month, f.sku_id, o.channel, o.region, o.premise_type,
               f.on_promo, SUM(f.net_revenue) AS net_revenue, SUM(f.gross_revenue) AS gross_revenue,
               SUM(f.discount_amt) AS discount_amt, SUM(f.cogs) AS cogs, SUM(f.volume_hl) AS volume_hl,
               SUM(f.qty_ordered) AS qty_ordered, SUM(f.qty_delivered) AS qty_delivered,
               COUNT(DISTINCT f.order_id) AS orders, COUNT(DISTINCT f.outlet_id) AS outlets
        FROM bi.fact_sales f JOIN bi.dim_date d USING (date_key) JOIN bi.dim_outlet o USING (outlet_id)
        GROUP BY 1, 2, 3, 4, 5, 6""",
    # weekday x month pattern for the heatmap
    "sales_weekday": """
        SELECT d.year, d.month, d.day_of_week, d.day_name, SUM(f.volume_hl) AS volume_hl
        FROM bi.fact_sales f JOIN bi.dim_date d USING (date_key) GROUP BY 1, 2, 3, 4""",
    # per-outlet monthly history for the churn drill-down
    "outlet_monthly": """
        SELECT f.outlet_id, date_trunc('month', d.date)::date AS month, SUM(f.net_revenue) AS net_revenue,
               COUNT(DISTINCT f.order_id) AS orders
        FROM bi.fact_sales f JOIN bi.dim_date d USING (date_key) GROUP BY 1, 2""",
    "dim_sku": "SELECT * FROM bi.dim_sku",
    "dim_outlet": "SELECT * FROM bi.dim_outlet",
    "dim_promo": "SELECT * FROM bi.dim_promo",
    "churn_latest": "SELECT * FROM bi.churn_latest",
    "churn_drivers": "SELECT * FROM bi.churn_drivers",
    "churn_test": "SELECT * FROM ml.churn_scores_test",
    "feature_importance": "SELECT * FROM bi.feature_importance",
    "model_metrics": "SELECT * FROM bi.model_metrics",
    "elasticity": "SELECT * FROM bi.elasticity",
    "elasticity_points": "SELECT * FROM ml.elasticity_points",
    "promo_sim_grid": "SELECT * FROM bi.promo_sim_grid",
    "discount_caps": "SELECT * FROM bi.discount_caps",
    "pvm_sku_year": "SELECT * FROM bi.pvm_sku_year",
    "safety_stock": "SELECT * FROM bi.safety_stock",
    "stockout_latest": "SELECT * FROM bi.stockout_risk_latest",
    "stockout_history": """
        SELECT r.*, s.sku_name, s.tier, w.warehouse_name
        FROM ml.stockout_risk r JOIN bi.dim_sku s USING (sku_id) JOIN bi.dim_warehouse w USING (warehouse_id)""",
    "forecast_weekly": """
        SELECT f.*, s.sku_name, s.tier, w.warehouse_name
        FROM bi.forecast_weekly f JOIN bi.dim_sku s USING (sku_id) JOIN bi.dim_warehouse w USING (warehouse_id)""",
}


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    eng = engine()
    total = 0
    for name, sql in QUERIES.items():
        df = pd.read_sql(sql, eng)
        for c in df.select_dtypes("float64").columns:
            df[c] = df[c].astype("float32")
        path = OUT / f"{name}.parquet"
        df.to_parquet(path, index=False, compression="zstd")
        total += path.stat().st_size
        print(f"{name:20s} {len(df):>8,} rows  {path.stat().st_size / 1024:8.0f} KB")
    results = {k: json.loads((REPORTS / f"{k}.json").read_text()) for k in
               ["churn_results", "elasticity_results", "inventory_results", "dunnhumby_results", "discount_caps"]
               if (REPORTS / f"{k}.json").exists()}
    cal = ROOT / "config" / "calibration.json"
    if cal.exists():
        results["calibration"] = json.loads(cal.read_text())
    (OUT / "results.json").write_text(json.dumps(results, indent=1, default=str))
    print(f"total {total / 1024 / 1024:.1f} MB -> {OUT}")


if __name__ == "__main__":
    main()
