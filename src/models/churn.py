"""30-day outlet churn model: XGBoost + baselines + SHAP drivers.

Out-of-time split on monthly snapshots; writes ml.churn_scores, ml.churn_drivers, ml.model_metrics,
ml.feature_importance and figures. Laptop-safe: <= MAX_THREADS threads, small random search.
Run:  python -m src.models.churn
"""
from __future__ import annotations

import json
import time

import numpy as np
import pandas as pd

from src.common import FIGS, MAX_THREADS, REPORTS, ROOT, SYN, engine, safe_mode, write_table

safe_mode()

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import shap  # noqa: E402
import xgboost as xgb  # noqa: E402
from sklearn.calibration import calibration_curve  # noqa: E402
from sklearn.impute import SimpleImputer  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score  # noqa: E402
from sklearn.model_selection import ParameterSampler  # noqa: E402
from sklearn.pipeline import make_pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402

NUM = ["tenure_days", "recency_days", "orders_30", "orders_60", "orders_90", "orders_prev_90", "freq_trend",
       "nr_30", "nr_90", "hl_90", "nr_trend_30", "avg_gap_365", "sd_gap_365", "avg_gap_90", "last_gap",
       "recency_vs_gap", "last_gap_ratio", "basket_roll3", "basket_365", "basket_ratio", "breadth_ratio",
       "skus_90", "sku_breadth_trend", "promo_dependency", "premium_share", "zero_share", "short_ships_60",
       "fill_rate_90", "r_score", "f_score", "m_score"]
CAT = ["channel", "region", "outlet_size", "premise_type"]
TRAIN_END, VALID_END = "2025-06-30", "2025-09-30"

LABELS = {  # plain-English names for the dashboard
    "recency_days": "Days since last order", "recency_vs_gap": "Silence vs usual order gap",
    "last_gap_ratio": "Last order gap vs usual", "basket_ratio": "Recent basket vs normal",
    "breadth_ratio": "SKUs per order vs normal", "freq_trend": "Order frequency trend",
    "nr_trend_30": "Revenue trend (30d)", "short_ships_60": "Short-shipped orders (60d)",
    "fill_rate_90": "Fill rate (90d)", "promo_dependency": "Promo dependency", "tenure_days": "Account tenure",
    "orders_30": "Orders (30d)", "orders_60": "Orders (60d)", "orders_90": "Orders (90d)",
    "orders_prev_90": "Orders (prior 90d)", "nr_30": "Net revenue (30d)", "nr_90": "Net revenue (90d)",
    "hl_90": "Volume hL (90d)", "avg_gap_365": "Avg order gap (1y)", "sd_gap_365": "Order gap volatility",
    "avg_gap_90": "Avg order gap (90d)", "last_gap": "Last order gap", "basket_roll3": "Basket (last 3 orders)",
    "basket_365": "Basket (1y avg)", "skus_90": "SKUs bought (90d)", "sku_breadth_trend": "SKU range trend",
    "premium_share": "Premium share", "zero_share": "Zero-Alcohol share", "r_score": "RFM recency score",
    "f_score": "RFM frequency score", "m_score": "RFM monetary score",
}


def driver_text(f: str, v: float, row: pd.Series) -> str:
    """Human-readable reason for one SHAP driver."""
    if pd.isna(v):
        return f"{LABELS.get(f, f)}: n/a"
    if f == "recency_vs_gap":
        return f"No order for {int(row.recency_days)} days ({v:.1f}x usual gap)"
    if f == "recency_days":
        return f"No order for {int(v)} days"
    if f == "last_gap_ratio":
        return f"Last order gap {v:.1f}x usual"
    if f == "basket_ratio":
        return f"Basket {abs(1 - v):.0%} {'below' if v < 1 else 'above'} normal"
    if f == "breadth_ratio":
        return f"SKUs per order {abs(1 - v):.0%} {'down' if v < 1 else 'up'}"
    if f in ("freq_trend", "nr_trend_30", "sku_breadth_trend"):
        return f"{LABELS[f]} {'down' if v < 1 else 'up'} {abs(1 - v):.0%}"
    if f == "short_ships_60":
        return f"{int(v)} short-shipped order{'s' if v != 1 else ''} in 60 days"
    if f == "fill_rate_90":
        return f"Fill rate {v:.0%} (90d)"
    if f in ("promo_dependency", "premium_share", "zero_share"):
        return f"{LABELS[f]} {v:.0%}"
    if f == "tenure_days":
        return f"Account age {int(v)} days" + (" (new)" if v < 180 else "")
    if f.startswith(("channel_", "region_", "outlet_size_", "premise_type_")):
        return f.split("_", 1)[1].replace("_", " ") if v else f"Not {f.split('_', 1)[1]}"
    if f in ("r_score", "f_score", "m_score"):
        return f"{LABELS[f]} {int(v)}/5"
    if f in ("orders_30", "orders_60", "orders_90", "orders_prev_90", "skus_90"):
        return f"{LABELS[f]}: {int(v)}"
    if f in ("avg_gap_365", "avg_gap_90", "last_gap", "sd_gap_365"):
        return f"{LABELS[f]}: {v:.0f} days"
    if f.startswith(("nr_", "basket", "hl_")):
        return f"{LABELS.get(f, f)}: {v:,.0f}"
    return f"{LABELS.get(f, f)}: {v:,.1f}" if isinstance(v, float) else f"{LABELS.get(f, f)}: {v}"


def load() -> pd.DataFrame:
    q = """SELECT f.*, r.r_score, r.f_score, r.m_score, l.churn_30d
           FROM feat.outlet_snapshot_features f
           JOIN feat.outlet_rfm r USING (snapshot_date, outlet_id)
           JOIN feat.churn_labels l USING (snapshot_date, outlet_id)"""
    df = pd.read_sql(q, engine(), parse_dates=["snapshot_date"])
    for c in NUM:
        df[c] = pd.to_numeric(df[c], errors="coerce").astype(float)
    return df


def design(df: pd.DataFrame) -> pd.DataFrame:
    X = pd.concat([df[NUM], pd.get_dummies(df[CAT], dtype=float)], axis=1)
    return X


def lift_at(y, p, frac=0.10):
    k = max(1, int(len(p) * frac))
    idx = np.argsort(-p)[:k]
    return float(np.mean(y[idx]) / np.mean(y)), float(np.sum(y[idx]) / np.sum(y))


def metrics(name, y, p) -> dict:
    lift, capture = lift_at(y, p)
    return {"model": name, "roc_auc": round(roc_auc_score(y, p), 4), "pr_auc": round(average_precision_score(y, p), 4),
            "brier": round(brier_score_loss(y, np.clip(p, 0, 1)), 4) if p.max() <= 1 else None,
            "lift_top10": round(lift, 2), "capture_top10": round(capture, 3), "base_rate": round(float(np.mean(y)), 4),
            "n": int(len(y))}


def main() -> None:
    t0 = time.perf_counter()
    df = load()
    X_all = design(df)
    lab = df[df.churn_30d.notna()].copy()
    score_df = df[df.churn_30d.isna()].copy()
    tr = lab.snapshot_date <= TRAIN_END
    va = (lab.snapshot_date > TRAIN_END) & (lab.snapshot_date <= VALID_END)
    te = lab.snapshot_date > VALID_END
    X = X_all.loc[lab.index]
    y = lab.churn_30d.astype(int).to_numpy()
    print(f"rows train {tr.sum():,} | valid {va.sum():,} | test {te.sum():,} | scoring {len(score_df):,}")

    # ---- baselines
    res = [metrics("Rule: days since last order", y[te], lab.loc[te, "recency_days"].to_numpy())]
    lr = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), LogisticRegression(max_iter=2000))
    lr.fit(X[tr], y[tr])
    res.append(metrics("Logistic regression", y[te], lr.predict_proba(X[te])[:, 1]))

    # ---- XGBoost: small random search on train -> pick by valid AUC (out-of-time), early stopping
    space = {"max_depth": [3, 4, 5, 6], "learning_rate": [0.03, 0.05, 0.08], "subsample": [0.7, 0.85, 1.0],
             "colsample_bytree": [0.6, 0.8, 1.0], "min_child_weight": [1, 5, 10, 20], "reg_lambda": [1, 5, 10]}
    best = (-1, None, None)
    for i, params in enumerate(ParameterSampler(space, n_iter=14, random_state=7)):
        m = xgb.XGBClassifier(n_estimators=1500, early_stopping_rounds=60, eval_metric="auc", tree_method="hist",
                              n_jobs=MAX_THREADS, random_state=42, **params)
        m.fit(X[tr], y[tr], eval_set=[(X[va], y[va])], verbose=False)
        auc = roc_auc_score(y[va], m.predict_proba(X[va])[:, 1])
        if auc > best[0]:
            best = (auc, params, m.best_iteration)
        print(f"  search {i + 1:>2}/14 valid AUC {auc:.4f}")
    v_auc, params, n_best = best
    print(f"best valid AUC {v_auc:.4f} with {params}, trees={n_best}")

    model = xgb.XGBClassifier(n_estimators=n_best + 1, tree_method="hist", n_jobs=MAX_THREADS, random_state=42, **params)
    model.fit(X[tr], y[tr])
    p_te = model.predict_proba(X[te])[:, 1]
    res.append(metrics("XGBoost", y[te], p_te))
    mt = pd.DataFrame(res)
    print(mt.to_string(index=False))

    # ---- refit on train+valid for production scoring
    trv = tr | va
    final = xgb.XGBClassifier(n_estimators=n_best + 1, tree_method="hist", n_jobs=MAX_THREADS, random_state=42, **params)
    final.fit(X[trv], y[trv])
    (ROOT / "models").mkdir(exist_ok=True)
    final.save_model(ROOT / "models/churn_xgb.json")

    # ---- figures: calibration + SHAP summary
    FIGS.mkdir(parents=True, exist_ok=True)
    fx, fy = calibration_curve(y[te], p_te, n_bins=10, strategy="quantile")
    plt.figure(figsize=(4.5, 4)); plt.plot([0, 1], [0, 1], "--", color="#bbb"); plt.plot(fy, fx, "o-", color="#2a6fdb")
    plt.xlabel("Predicted"); plt.ylabel("Observed"); plt.title("Calibration (test)"); plt.tight_layout()
    plt.savefig(FIGS / "churn_calibration.png", dpi=150); plt.close()

    explainer = shap.TreeExplainer(final)
    Xs = X_all.loc[score_df.index]
    sv = explainer.shap_values(Xs)
    shap.summary_plot(explainer.shap_values(X[te]), X[te], show=False, max_display=15)
    plt.tight_layout(); plt.savefig(FIGS / "churn_shap_beeswarm.png", dpi=150); plt.close()

    imp = pd.DataFrame({"feature": X.columns, "mean_abs_shap": np.abs(explainer.shap_values(X[te])).mean(0)})
    imp["label"] = imp.feature.map(lambda f: LABELS.get(f, f.replace("_", ": ", 1)))
    imp = imp.sort_values("mean_abs_shap", ascending=False)

    # ---- score: test snapshots (with label) + current snapshot
    p_score = final.predict_proba(Xs)[:, 1]
    cur = score_df[["snapshot_date", "outlet_id", "nr_90", "recency_days", "channel", "region", "outlet_size",
                    "sales_rep_id"]].copy()
    cur["churn_prob"] = p_score
    cur["value_pct"] = cur.nr_90.rank(pct=True)
    cur["value_band"] = np.where(cur.value_pct >= 0.7, "High", np.where(cur.value_pct >= 0.3, "Medium", "Low"))
    # base rate is ~7%: >=10% is already elevated risk, >=40% is "silent already"
    cur["risk_band"] = pd.cut(cur.churn_prob, [-0.01, 0.10, 0.40, 1.0], labels=["Low", "Elevated", "High"]).astype(str)
    cur["priority_flag"] = (cur.churn_prob >= 0.10) & (cur.value_pct >= 0.5)
    cur["nr_at_risk"] = cur.churn_prob * cur.nr_90 * 4          # annualised revenue exposure

    hist = lab.loc[te, ["snapshot_date", "outlet_id"]].copy()
    hist["churn_prob"] = p_te
    hist["actual_churn_30d"] = y[te]

    # ---- top-3 drivers per current outlet (positive SHAP = pushes towards churn)
    family = {"recency_days": "recency", "recency_vs_gap": "recency", "r_score": "recency", "orders_30": "recency",
              "nr_30": "recency", "last_gap": "gap", "last_gap_ratio": "gap", "avg_gap_90": "gap",
              "basket_ratio": "basket", "basket_roll3": "basket", "breadth_ratio": "breadth", "skus_90": "breadth",
              "sku_breadth_trend": "breadth", "freq_trend": "freq", "orders_60": "freq", "orders_90": "freq",
              "f_score": "freq", "nr_trend_30": "revenue", "nr_90": "revenue", "m_score": "revenue",
              "short_ships_60": "service", "fill_rate_90": "service"}
    rows = []
    feat_names = Xs.columns.to_numpy()
    for i, (idx, r) in enumerate(score_df.iterrows()):
        order, seen = [], set()
        for j in np.argsort(-sv[i]):                     # top-3 drivers from distinct feature families
            fam = family.get(feat_names[j], feat_names[j])
            if fam not in seen:
                order.append(j); seen.add(fam)
            if len(order) == 3:
                break
        for rank, j in enumerate(order, 1):
            f = feat_names[j]
            v = Xs.iloc[i, j]
            rows.append({"outlet_id": r.outlet_id, "rank": rank, "feature": f,
                         "feature_label": LABELS.get(f, f), "feature_value": float(v) if pd.notna(v) else None,
                         "shap_value": float(sv[i, j]), "driver_text": driver_text(f, v, r)})
    drivers = pd.DataFrame(rows)

    # ---- ground-truth check: are planted decline-phase outlets ranked high? (test snapshots)
    ev = pd.read_csv(SYN / "gt_churn_events.csv", parse_dates=["event_date"])
    starts = ev[ev.event == "decline_start"].groupby("outlet_id").event_date.apply(list)
    ends = ev[ev.event.isin(["churn_after_decline", "recovered"])].groupby("outlet_id").event_date.apply(list)

    def in_decline(o, t):
        for s in starts.get(o, []):
            e = min([x for x in ends.get(o, []) if x >= s], default=pd.Timestamp.max)
            if s <= t < e:
                return True
        return False
    hist["planted_decline"] = [in_decline(o, t) for o, t in zip(hist.outlet_id, hist.snapshot_date)]
    top = hist.churn_prob >= hist.groupby("snapshot_date").churn_prob.transform(lambda s: s.quantile(0.9))
    gt_capture = float(hist.loc[hist.planted_decline, "churn_prob"].pipe(lambda s: top[s.index].mean())) \
        if hist.planted_decline.any() else None

    # ---- write
    eng = engine()
    write_table(cur, "ml", "churn_scores", eng)
    write_table(hist, "ml", "churn_scores_test", eng)
    write_table(drivers, "ml", "churn_drivers", eng)
    write_table(imp, "ml", "feature_importance", eng)
    write_table(mt, "ml", "model_metrics", eng)

    summary = {"split": {"train_end": TRAIN_END, "valid_end": VALID_END, "test": "2025-10-31..2025-11-30",
                         "n_train": int(tr.sum()), "n_valid": int(va.sum()), "n_test": int(te.sum())},
               "best_params": params, "n_trees": int(n_best + 1), "valid_auc": round(v_auc, 4),
               "test_metrics": res, "planted_decline_outlets_in_top_decile": round(gt_capture, 3) if gt_capture else None,
               "n_current_scored": int(len(cur)), "n_priority": int(cur.priority_flag.sum()),
               "runtime_s": round(time.perf_counter() - t0, 1)}
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "churn_results.json").write_text(json.dumps(summary, indent=2, default=str))
    print(json.dumps({k: summary[k] for k in ["valid_auc", "planted_decline_outlets_in_top_decile", "n_priority",
                                               "runtime_s"]}, indent=2))


if __name__ == "__main__":
    main()
