"""Log-log OLS price elasticity + incremental promo lift by tier (statsmodels).

ln(volume_hl) ~ ln(net_price_hl):tier + promo_share:tier + SKU/channel/region FE + tier x month + tier trend
Cluster-robust SEs by SKU. Compares estimates with the planted ground truth.
Run:  python -m src.models.elasticity
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from src.common import FIGS, REPORTS, SYN, engine, safe_mode, write_table

safe_mode()
import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import statsmodels.formula.api as smf  # noqa: E402

TIERS = ["Core", "Premium", "Zero-Alcohol"]


def tier_key(t: str) -> str:
    return t.replace("-", "_")


def main() -> None:
    df = pd.read_sql("""SELECT w.*, a.active_outlets FROM feat.weekly_sku_demand w
                        JOIN feat.weekly_active_outlets a USING (week_start, channel, region)
                        WHERE w.volume_hl > 0""", engine(), parse_dates=["week_start"])
    for c in ["volume_hl", "net_price_hl", "list_price_hl", "promo_share", "active_outlets"]:
        df[c] = df[c].astype(float)
    df["ln_q"] = np.log(df.volume_hl)
    df["ln_p"] = np.log(df.net_price_hl)
    df["ln_n"] = np.log(df.active_outlets)   # customer-base size; NOT the SKU's own buyer count (bad control)
    df["t"] = (df.week_start - df.week_start.min()).dt.days / 365.0
    df["month"] = df.week_start.dt.month
    df["tier_k"] = df.tier.map(tier_key)
    df = df.replace([np.inf, -np.inf], np.nan).dropna(subset=["ln_q", "ln_p", "ln_n", "promo_share"]).reset_index(drop=True)

    # tier-specific seasonality relative to Core (avoids collinearity with SKU fixed effects)
    tm_cols = []
    for t in TIERS[1:]:
        for m in range(2, 13):
            c = f"tm_{tier_key(t)}_{m}"
            df[c] = ((df.tier == t) & (df.month == m)).astype(float)
            tm_cols.append(c)
        c = f"tm_{tier_key(t)}_1"            # January handled vs Core via its own column
        df[c] = ((df.tier == t) & (df.month == 1)).astype(float)
    # drop one month per tier to keep full rank alongside SKU FE: keep Jan..Dec except month 6
    tm_cols = [c for c in df.columns if c.startswith("tm_") and not c.endswith("_6")]
    formula = ("ln_q ~ ln_p:C(tier_k) + promo_share:C(tier_k) + ln_n + C(sku_id) + C(channel) + C(region)"
               " + C(month) + t:C(tier_k) + holiday_flag + " + " + ".join(tm_cols))
    fit = smf.ols(formula, df).fit(cov_type="cluster", cov_kwds={"groups": df.sku_id})
    gt = json.loads((SYN / "ground_truth.json").read_text())

    rows = []
    for t in TIERS:
        k = tier_key(t)
        bp, bg = f"ln_p:C(tier_k)[{k}]", f"promo_share:C(tier_k)[{k}]"
        ci_p, ci_g = fit.conf_int().loc[bp], fit.conf_int().loc[bg]
        rows.append({
            "tier": t, "elasticity": fit.params[bp], "se": fit.bse[bp], "ci_low": ci_p[0], "ci_high": ci_p[1],
            "true_elasticity": gt["elasticity"][t],
            "promo_coef": fit.params[bg], "promo_ci_low": ci_g[0], "promo_ci_high": ci_g[1],
            "promo_lift_pct": np.expm1(fit.params[bg]), "true_promo_lift_pct": gt["promo_lift"][t],
            "abs_error": abs(fit.params[bp] - gt["elasticity"][t]),
            "within_0_2": abs(fit.params[bp] - gt["elasticity"][t]) <= 0.2,
            "truth_in_ci": ci_p[0] <= gt["elasticity"][t] <= ci_p[1],
            "n_obs": int(fit.nobs), "r2": fit.rsquared,
        })
    el = pd.DataFrame(rows)
    print(el[["tier", "elasticity", "ci_low", "ci_high", "true_elasticity", "promo_lift_pct",
              "true_promo_lift_pct", "within_0_2"]].round(3).to_string(index=False))
    print(f"R2 {fit.rsquared:.3f}  n={int(fit.nobs):,}")

    # demand-curve points for charts: partial-residual binned scatter per tier
    pts = []
    for t in TIERS:
        sub = df[df.tier == t].copy()
        sub["p_dev"] = sub.ln_p - sub.groupby("sku_id").ln_p.transform("mean")
        sub["q_dev"] = sub.ln_q - sub.groupby(["sku_id", "channel", "region"]).ln_q.transform("mean")
        sub["bin"] = pd.qcut(sub.p_dev, 20, duplicates="drop")
        b = sub.groupby("bin", observed=True)[["p_dev", "q_dev"]].mean().reset_index(drop=True)
        b["tier"] = t
        pts.append(b)
    pts = pd.concat(pts)

    fig, ax = plt.subplots(1, 3, figsize=(11, 3.4), sharey=True)
    for a, t in zip(ax, TIERS):
        s = pts[pts.tier == t]
        a.scatter(s.p_dev, s.q_dev, s=14, color="#2a6fdb")
        a.set_title(f"{t}: est {el.set_index('tier').loc[t, 'elasticity']:.2f} (true {gt['elasticity'][t]})")
        a.set_xlabel("ln price deviation")
    ax[0].set_ylabel("ln volume deviation")
    plt.tight_layout(); FIGS.mkdir(parents=True, exist_ok=True); plt.savefig(FIGS / "elasticity_bins.png", dpi=150)

    eng = engine()
    write_table(el, "ml", "elasticity", eng)
    write_table(pts, "ml", "elasticity_points", eng)
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "elasticity_results.json").write_text(el.round(4).to_json(orient="records", indent=2))


if __name__ == "__main__":
    main()
