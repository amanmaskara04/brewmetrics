"""SKU x warehouse safety stock, 4-week rolling demand forecast and pre-weekend stockout flags.

SS = Z * sigma_d * sqrt(LT)              (demand variability)
SS_combined = Z * sqrt(LT*sigma_d^2 + d^2*sigma_LT^2)
ROP = d_bar*LT + SS
Forecast(day) = mean of the same weekday over the previous 4 weeks (keeps the weekend profile).
Thursday flag: on_hand(Thu close) + inbound(Fri) < forecast(Fri..Sun) + SS
Run:  python -m src.models.inventory
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from src.common import REPORTS, engine, safe_mode, write_table

safe_mode()
Z = 1.65            # 95% cycle service level
WINDOW_DAYS = 56    # demand stats window


def main() -> None:
    eng = engine()
    d = pd.read_sql("SELECT date, day_of_week, warehouse_id, sku_id, units_ordered, units_delivered "
                    "FROM feat.daily_sku_demand ORDER BY warehouse_id, sku_id, date", eng, parse_dates=["date"])
    inv = pd.read_sql("SELECT d.date, i.warehouse_id, i.sku_id, i.on_hand_units, i.inbound_units "
                      "FROM dw.fact_inventory_daily i JOIN dw.dim_date d USING (date_key)", eng, parse_dates=["date"])
    sku = pd.read_sql("SELECT sku_id, sku_name, tier, pack_type, lead_time_days_mean, lead_time_days_sd FROM dw.dim_skus", eng)
    wh = pd.read_sql("SELECT * FROM dw.dim_warehouses", eng)

    # ---- forecast: same weekday, previous 4 weeks
    d = d.sort_values(["warehouse_id", "sku_id", "date"])
    g = d.groupby(["warehouse_id", "sku_id", "day_of_week"]).units_ordered
    d["fcst"] = g.transform(lambda s: s.shift(1).rolling(4, min_periods=4).mean())
    d["naive"] = g.shift(1)                                   # seasonal-naive: same weekday last week
    bt = d[d.date >= "2025-01-01"].dropna(subset=["fcst", "naive"])
    wk = bt.assign(week=bt.date.dt.to_period("W-SUN").dt.start_time).groupby(["warehouse_id", "sku_id", "week"])[
        ["units_ordered", "fcst", "naive"]].sum().reset_index()
    wape = lambda a, f: float(np.abs(a - f).sum() / a.sum())
    acc = {"wape_daily_rolling4": wape(bt.units_ordered, bt.fcst), "wape_daily_naive": wape(bt.units_ordered, bt.naive),
           "wape_weekly_rolling4": wape(wk.units_ordered, wk.fcst), "wape_weekly_naive": wape(wk.units_ordered, wk.naive)}

    # ---- safety stock on the last 8 weeks
    last = d[d.date > d.date.max() - pd.Timedelta(days=WINDOW_DAYS)]
    st = last.groupby(["warehouse_id", "sku_id"]).units_ordered.agg(avg_daily_demand="mean", sd_daily_demand="std").reset_index()
    st = st.merge(sku, on="sku_id").merge(wh, on="warehouse_id")
    lt, lts = st.lead_time_days_mean.astype(float), st.lead_time_days_sd.astype(float)
    st["z"] = Z
    st["ss_units"] = np.ceil(Z * st.sd_daily_demand * np.sqrt(lt))
    st["ss_combined_units"] = np.ceil(Z * np.sqrt(lt * st.sd_daily_demand ** 2 + st.avg_daily_demand ** 2 * lts ** 2))
    st["rop_units"] = np.ceil(st.avg_daily_demand * lt + st.ss_units)

    # ---- Thursday pre-weekend stockout flags (all Thursdays in 2025)
    x = d.merge(inv, on=["date", "warehouse_id", "sku_id"], how="left")
    x = x.merge(st[["warehouse_id", "sku_id", "ss_units"]], on=["warehouse_id", "sku_id"])
    x = x.sort_values(["warehouse_id", "sku_id", "date"])
    grp = x.groupby(["warehouse_id", "sku_id"])
    x["wkend_fcst"] = grp.fcst.shift(-1).fillna(0) + grp.fcst.shift(-2).fillna(0) + grp.fcst.shift(-3).fillna(0)
    x["wkend_short"] = sum(((grp.units_ordered.shift(-k) - grp.units_delivered.shift(-k)).fillna(0) > 0).astype(int)
                           for k in (1, 2, 3)) > 0
    thu = x[(x.day_of_week == 4) & (x.date >= "2025-01-01") & x.fcst.notna()].copy()
    thu["projected_on_hand"] = thu.on_hand_units + thu.inbound_units
    thu["gap_units"] = thu.wkend_fcst + thu.ss_units - thu.projected_on_hand
    thu["risk_flag"] = thu.gap_units > 0
    tp = int((thu.risk_flag & thu.wkend_short).sum())
    prec = tp / max(1, int(thu.risk_flag.sum()))
    rec = tp / max(1, int(thu.wkend_short.sum()))
    acc.update({"flag_precision": prec, "flag_recall": rec, "n_thursday_checks": int(len(thu)),
                "n_flags": int(thu.risk_flag.sum()), "n_actual_weekend_shortfalls": int(thu.wkend_short.sum())})
    risk = thu[["date", "warehouse_id", "sku_id", "projected_on_hand", "wkend_fcst", "ss_units", "gap_units",
                "risk_flag", "wkend_short"]].rename(columns={"date": "snapshot_date", "wkend_short": "actual_weekend_short"})

    fc = wk.rename(columns={"units_ordered": "actual_units", "fcst": "forecast_units", "naive": "naive_units"})
    print(json.dumps({k: round(v, 3) for k, v in acc.items()}, indent=2))

    write_table(st, "ml", "safety_stock", eng)
    write_table(risk, "ml", "stockout_risk", eng)
    write_table(fc, "ml", "forecast_weekly", eng)
    write_table(pd.DataFrame([acc]), "ml", "inventory_metrics", eng)
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "inventory_results.json").write_text(json.dumps(acc, indent=2))


if __name__ == "__main__":
    main()
