"""Real-data validation on dunnhumby "The Complete Journey" (grocery households - NOT B2B).

1. Household 30-day churn: same feature families (RFM, LAG gaps, rolling basket, promo dependency) built
   with SQL window functions in DuckDB, out-of-time split, XGBoost vs baselines, SHAP importance.
2. Soft-drink (and beer) log-log price elasticity with display/mailer controls, national vs private label.
3. Real PVM bridge for soft drinks (first 51 weeks vs last 51 weeks).
Writes dh.* tables in Postgres and reports/dunnhumby_results.json.  Laptop-safe: DuckDB 4 threads / 1 GB.
Run:  python -m src.dunnhumby.validate
"""
from __future__ import annotations

import json
import time

import numpy as np
import pandas as pd

from src.common import MAX_THREADS, REPORTS, RAW, engine, safe_mode, write_table

safe_mode()
import duckdb  # noqa: E402
import shap  # noqa: E402
import statsmodels.formula.api as smf  # noqa: E402
import xgboost as xgb  # noqa: E402
from sklearn.impute import SimpleImputer  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.metrics import average_precision_score, roc_auc_score  # noqa: E402
from sklearn.model_selection import ParameterSampler  # noqa: E402
from sklearn.pipeline import make_pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402

DIR = RAW / "dunnhumby/extracted/dunnhumby_The-Complete-Journey/dunnhumby_The-Complete-Journey CSV"


def con() -> duckdb.DuckDBPyConnection:
    c = duckdb.connect()
    c.execute(f"SET threads={MAX_THREADS}; SET memory_limit='1GB'; SET preserve_insertion_order=false;")
    c.execute(f"CREATE VIEW tx AS SELECT * FROM read_csv_auto('{(DIR / 'transaction_data.csv').as_posix()}')")
    c.execute(f"CREATE VIEW pr AS SELECT * FROM read_csv_auto('{(DIR / 'product.csv').as_posix()}')")
    return c


# ----------------------------------------------------------------------------- 1. churn
CHURN_SQL = """
WITH visits AS (               -- one row per household basket (trip)
    SELECT household_key AS hh, BASKET_ID AS basket, MIN(DAY) AS day,
           SUM(SALES_VALUE) AS spend, SUM(QUANTITY) AS items, COUNT(DISTINCT PRODUCT_ID) AS n_products,
           SUM(CASE WHEN RETAIL_DISC < 0 OR COUPON_DISC < 0 THEN SALES_VALUE ELSE 0 END) AS promo_spend,
           MAX(CASE WHEN COUPON_DISC < 0 THEN 1 ELSE 0 END) AS used_coupon
    FROM tx WHERE QUANTITY > 0 GROUP BY 1, 2
),
seq AS (                       -- LAG gaps + rolling basket (window functions)
    SELECT v.*,
           day - LAG(day) OVER w                                             AS gap,
           AVG(spend) OVER (w ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)        AS spend_roll3,
           AVG(spend) OVER (w ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS spend_life,
           AVG(n_products) OVER (w ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)   AS breadth_roll3,
           AVG(n_products) OVER (w ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS breadth_life,
           MIN(day) OVER (PARTITION BY hh)                                     AS first_day
    FROM visits v WINDOW w AS (PARTITION BY hh ORDER BY day, basket)
),
snaps AS (SELECT range AS t FROM range(120, 682, 30)),
hist AS (SELECT s.t, q.* FROM snaps s JOIN seq q ON q.day <= s.t AND q.day > s.t - 365),
agg AS (
    SELECT t, hh,
           t - MAX(day)                                              AS recency_days,
           COUNT(*) FILTER (WHERE day > t - 30)                      AS visits_30,
           COUNT(*) FILTER (WHERE day > t - 90)                      AS visits_90,
           COUNT(*) FILTER (WHERE day > t - 180 AND day <= t - 90)   AS visits_prev_90,
           COALESCE(SUM(spend) FILTER (WHERE day > t - 30), 0)       AS spend_30,
           COALESCE(SUM(spend) FILTER (WHERE day > t - 60 AND day <= t - 30), 0) AS spend_prev_30,
           COALESCE(SUM(spend) FILTER (WHERE day > t - 90), 0)       AS spend_90,
           COALESCE(SUM(promo_spend) FILTER (WHERE day > t - 90), 0) AS promo_spend_90,
           COALESCE(SUM(used_coupon) FILTER (WHERE day > t - 90), 0) AS coupon_trips_90,
           AVG(gap)                                                  AS avg_gap,
           STDDEV_SAMP(gap)                                          AS sd_gap,
           MIN(first_day)                                            AS first_day,
           ARG_MAX(spend_roll3, day)   AS spend_roll3,   ARG_MAX(spend_life, day)   AS spend_life,
           ARG_MAX(breadth_roll3, day) AS breadth_roll3, ARG_MAX(breadth_life, day) AS breadth_life,
           ARG_MAX(gap, day)           AS last_gap
    FROM hist GROUP BY t, hh
),
label AS (
    SELECT a.t, a.hh,
           CASE WHEN EXISTS (SELECT 1 FROM visits v WHERE v.hh = a.hh AND v.day > a.t AND v.day <= a.t + 30)
                THEN 0 ELSE 1 END AS churn_30d
    FROM agg a
)
SELECT a.*, t - first_day AS tenure_days,
       visits_90::DOUBLE / NULLIF(visits_prev_90, 0)  AS freq_trend,
       spend_30 / NULLIF(spend_prev_30, 0)            AS spend_trend_30,
       recency_days / NULLIF(avg_gap, 0)              AS recency_vs_gap,
       last_gap / NULLIF(avg_gap, 0)                  AS last_gap_ratio,
       spend_roll3 / NULLIF(spend_life, 0)            AS basket_ratio,
       breadth_roll3 / NULLIF(breadth_life, 0)        AS breadth_ratio,
       promo_spend_90 / NULLIF(spend_90, 0)           AS promo_dependency,
       NTILE(5) OVER (PARTITION BY a.t ORDER BY recency_days DESC) AS r_score,
       NTILE(5) OVER (PARTITION BY a.t ORDER BY visits_90)        AS f_score,
       NTILE(5) OVER (PARTITION BY a.t ORDER BY spend_90)         AS m_score,
       l.churn_30d
FROM agg a JOIN label l USING (t, hh)
WHERE a.visits_90 > 0
"""


def churn(c) -> dict:
    df = c.execute(CHURN_SQL).df()
    feats = [x for x in df.columns if x not in ("t", "hh", "churn_30d", "first_day")]
    X, y = df[feats].astype(float), df.churn_30d.to_numpy()
    tr, va, te = df.t <= 480, (df.t > 480) & (df.t <= 570), df.t > 570
    out = {"rows": int(len(df)), "households": int(df.hh.nunique()), "snapshots": int(df.t.nunique()),
           "base_rate": round(float(y.mean()), 4), "split": "train t<=480, valid 510-570, test 600-660 (day numbers)"}
    res = [{"model": "Rule: days since last visit", "roc_auc": roc_auc_score(y[te], df.recency_days[te])}]
    lr = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), LogisticRegression(max_iter=2000)).fit(X[tr], y[tr])
    res.append({"model": "Logistic regression", "roc_auc": roc_auc_score(y[te], lr.predict_proba(X[te])[:, 1])})
    best = (-1, None, None)
    space = {"max_depth": [3, 4, 5], "learning_rate": [0.03, 0.06], "subsample": [0.8, 1.0],
             "colsample_bytree": [0.6, 0.8], "min_child_weight": [5, 20]}
    for p in ParameterSampler(space, n_iter=8, random_state=3):
        m = xgb.XGBClassifier(n_estimators=1200, early_stopping_rounds=50, eval_metric="auc", n_jobs=MAX_THREADS,
                              tree_method="hist", random_state=1, **p).fit(X[tr], y[tr], eval_set=[(X[va], y[va])], verbose=False)
        a = roc_auc_score(y[va], m.predict_proba(X[va])[:, 1])
        if a > best[0]:
            best = (a, p, m.best_iteration)
    model = xgb.XGBClassifier(n_estimators=best[2] + 1, n_jobs=MAX_THREADS, tree_method="hist", random_state=1,
                              **best[1]).fit(X[tr], y[tr])
    p = model.predict_proba(X[te])[:, 1]
    k = int(len(p) * 0.1)
    top = np.argsort(-p)[:k]
    res.append({"model": "XGBoost", "roc_auc": roc_auc_score(y[te], p), "pr_auc": average_precision_score(y[te], p),
                "lift_top10": float(y[te][top].mean() / y[te].mean())})
    sv = shap.TreeExplainer(model).shap_values(X[te])
    imp = pd.DataFrame({"feature": feats, "mean_abs_shap": np.abs(sv).mean(0)}).sort_values("mean_abs_shap", ascending=False)
    out["test_metrics"] = [{k2: (round(v, 4) if isinstance(v, float) else v) for k2, v in r.items()} for r in res]
    out["top_features"] = imp.head(10).round(4).to_dict("records")
    return out, imp


# ----------------------------------------------------------------------------- 2. elasticity
def weekly_category(c, commodity: str) -> pd.DataFrame:
    causal = (DIR / "causal_data.csv").as_posix()
    return c.execute(f"""
        WITH p AS (SELECT PRODUCT_ID, BRAND FROM pr WHERE COMMODITY_DESC = '{commodity}'),
        w AS (
            SELECT t.PRODUCT_ID, t.WEEK_NO, SUM(t.QUANTITY) AS units,
                   SUM(t.SALES_VALUE - t.COUPON_MATCH_DISC) / SUM(t.QUANTITY)                 AS paid_price,
                   SUM(t.SALES_VALUE - t.RETAIL_DISC - t.COUPON_MATCH_DISC) / SUM(t.QUANTITY) AS shelf_price,
                   COUNT(DISTINCT t.STORE_ID) AS n_stores
            FROM tx t JOIN p USING (PRODUCT_ID) WHERE t.QUANTITY > 0 AND t.SALES_VALUE > 0
            GROUP BY 1, 2
        ),
        cz AS (   -- stream the 696 MB causal file, keep only this category's products
            SELECT c.PRODUCT_ID, c.WEEK_NO,
                   AVG(CASE WHEN c.display::VARCHAR <> '0' THEN 1.0 ELSE 0 END) AS display_share,
                   AVG(CASE WHEN c.mailer::VARCHAR  <> '0' THEN 1.0 ELSE 0 END) AS mailer_share
            FROM read_csv_auto('{causal}') c JOIN p USING (PRODUCT_ID) GROUP BY 1, 2
        ),
        act AS (SELECT WEEK_NO, COUNT(DISTINCT household_key) AS active_hh FROM tx GROUP BY 1)
        SELECT w.*, p.BRAND AS brand, COALESCE(cz.display_share, 0) AS display_share,
               COALESCE(cz.mailer_share, 0) AS mailer_share, act.active_hh
        FROM w JOIN p USING (PRODUCT_ID) LEFT JOIN cz USING (PRODUCT_ID, WEEK_NO) JOIN act USING (WEEK_NO)
    """).df()


def elasticity(c, commodity: str, label: str) -> tuple[list, pd.DataFrame]:
    w = weekly_category(c, commodity)
    keep = w.groupby("PRODUCT_ID").WEEK_NO.transform("count") >= 30           # regularly sold items
    w = w[keep & (w.paid_price > 0)].copy()
    w["ln_q"], w["ln_p"], w["ln_hh"] = np.log(w.units), np.log(w.paid_price), np.log(w.active_hh)
    w["promo_disc"] = 1 - w.paid_price / w.shelf_price
    rows = []
    for brand in ["National", "Private"]:
        s = w[w.brand == brand].reset_index(drop=True)
        if s.PRODUCT_ID.nunique() < 5:
            continue
        f = smf.ols("ln_q ~ ln_p + display_share + mailer_share + C(PRODUCT_ID) + C(WEEK_NO)", s).fit(
            cov_type="cluster", cov_kwds={"groups": s.PRODUCT_ID})
        ci = f.conf_int().loc["ln_p"]
        rows.append({"category": label, "segment": f"{brand} brands", "elasticity": round(f.params["ln_p"], 3),
                     "ci_low": round(ci[0], 3), "ci_high": round(ci[1], 3),
                     "display_lift_pct": round(float(np.expm1(f.params["display_share"])), 3),
                     "mailer_lift_pct": round(float(np.expm1(f.params["mailer_share"])), 3),
                     "n_products": int(s.PRODUCT_ID.nunique()), "n_obs": int(f.nobs), "r2": round(f.rsquared, 3),
                     "share_weeks_discounted": round(float((s.promo_disc > 0.01).mean()), 3)})
    return rows, w


def pvm(w: pd.DataFrame) -> dict:
    w = w.assign(period=np.where(w.WEEK_NO <= 51, "P0", np.where(w.WEEK_NO >= 52, "P1", None)))
    w["rev"] = w.units * w.paid_price
    g = w.groupby(["PRODUCT_ID", "period"]).agg(v=("units", "sum"), r=("rev", "sum")).unstack("period").dropna()
    v0, v1, r0, r1 = g[("v", "P0")], g[("v", "P1")], g[("r", "P0")], g[("r", "P1")]
    p0, p1 = r0 / v0, r1 / v1
    pbar0 = r0.sum() / v0.sum()
    vol = (v1.sum() - v0.sum()) * pbar0
    mix = (v1 * p0).sum() - v1.sum() * pbar0
    price = (v1 * (p1 - p0)).sum()
    return {"products_in_both_periods": int(len(g)), "revenue_p0": round(float(r0.sum()), 2),
            "revenue_p1": round(float(r1.sum()), 2), "volume_effect": round(float(vol), 2),
            "mix_effect": round(float(mix), 2), "price_effect": round(float(price), 2),
            "check_sum_equals_delta": bool(abs(vol + mix + price - (r1.sum() - r0.sum())) < 1e-6 * max(1, r0.sum()))}


def main() -> None:
    t0 = time.perf_counter()
    c = con()
    ch, imp = churn(c)
    print("churn:", json.dumps(ch["test_metrics"]))
    sd_rows, sd = elasticity(c, "SOFT DRINKS", "Soft drinks")
    beer_rows, _ = elasticity(c, "BEERS/ALES", "Beer")
    el = pd.DataFrame(sd_rows + beer_rows)
    print(el[["category", "segment", "elasticity", "ci_low", "ci_high", "display_lift_pct", "mailer_lift_pct",
              "n_products"]].to_string(index=False))
    bridge = pvm(sd)
    print("PVM:", bridge)
    out = {"dataset": "dunnhumby - The Complete Journey (real grocery households; NOT B2B outlets)",
           "churn": ch, "elasticity": el.to_dict("records"), "soft_drink_pvm": bridge,
           "runtime_s": round(time.perf_counter() - t0, 1)}
    eng = engine()
    write_table(imp, "dh", "churn_feature_importance", eng)
    write_table(el, "dh", "elasticity", eng)
    write_table(pd.DataFrame(ch["test_metrics"]), "dh", "churn_metrics", eng)
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "dunnhumby_results.json").write_text(json.dumps(out, indent=2, default=str))
    print(f"done in {out['runtime_s']}s")


if __name__ == "__main__":
    main()
