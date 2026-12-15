"""Measure real behavioural distributions from dunnhumby "The Complete Journey".

The output (config/calibration.json) feeds the *shapes* of the synthetic B2B generator:
cadence noise, discount depth/frequency, off-promo price wobble, basket dispersion,
pre-churn decline curve, abrupt-churn share and reactivation rate.

Usage:  python -m src.dunnhumby.calibrate [--data-dir PATH]
"""
from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DIR = ROOT / "data/raw/dunnhumby/extracted/dunnhumby_The-Complete-Journey/dunnhumby_The-Complete-Journey CSV"
OUT = ROOT / "config/calibration.json"

SILENCE_DAYS = 30          # a gap this long = "went silent" (matches the 30-day churn label)
LAST_DAY = 711


def q(s: pd.Series, ps=(0.1, 0.25, 0.5, 0.75, 0.9)) -> dict:
    s = s.dropna()
    return {f"p{int(p*100)}": round(float(s.quantile(p)), 4) for p in ps}


def load(data_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    tx = pd.read_csv(data_dir / "transaction_data.csv",
                     usecols=["household_key", "BASKET_ID", "DAY", "PRODUCT_ID", "QUANTITY",
                              "SALES_VALUE", "RETAIL_DISC", "COUPON_MATCH_DISC"])
    pr = pd.read_csv(data_dir / "product.csv", usecols=["PRODUCT_ID", "COMMODITY_DESC", "BRAND"])
    tx = tx[(tx.QUANTITY > 0) & (tx.SALES_VALUE > 0)]
    return tx, pr


def cadence(visits: pd.DataFrame) -> dict:
    v = visits.sort_values(["household_key", "DAY"])
    v["gap"] = v.groupby("household_key").DAY.diff()
    per_hh = v.groupby("household_key").gap.agg(["mean", "std", "median"])
    per_hh["cv"] = per_hh["std"] / per_hh["mean"]
    return {
        "gap_days_all": q(v.gap),
        "household_median_gap_days": q(per_hh["median"]),
        "household_gap_cv": q(per_hh.cv),
        "note": "CV of inter-visit gaps within a household -> per-outlet order-cadence noise (shape only).",
    }


def basket(tx: pd.DataFrame) -> dict:
    b = tx.groupby(["household_key", "BASKET_ID"]).agg(spend=("SALES_VALUE", "sum"), items=("QUANTITY", "sum")).reset_index()
    b["log_spend"] = np.log(b.spend)
    within_sd = b.groupby("household_key").log_spend.std()
    between_sd = b.groupby("household_key").log_spend.mean().std()
    return {
        "basket_spend_usd": q(b.spend),
        "basket_items": q(b["items"]),
        "log_basket_sd_within_household": q(within_sd),
        "log_basket_sd_between_households": round(float(between_sd), 4),
        "note": "Lognormal sigmas -> outlet-level (between) and order-level (within) basket noise.",
    }


def pricing(tx: pd.DataFrame, pr: pd.DataFrame, commodity: str) -> dict:
    t = tx.merge(pr[pr.COMMODITY_DESC == commodity], on="PRODUCT_ID")
    # Discounts are stored as negatives. User-guide example: shelf = ($2 + $1.34)/2, loyalty price = $2/2.
    t["shelf"] = (t.SALES_VALUE - t.RETAIL_DISC - t.COUPON_MATCH_DISC) / t.QUANTITY   # regular shelf price
    t["paid"] = (t.SALES_VALUE - t.COUPON_MATCH_DISC) / t.QUANTITY                   # after loyalty discount
    t["on_promo"] = t.RETAIL_DISC < 0
    t["depth"] = np.where(t.on_promo, 1 - t.paid / t.shelf, 0.0)
    promo = t[t.on_promo & t.depth.between(0.01, 0.9)]
    top = t.groupby("PRODUCT_ID").size().nlargest(30).index
    off = t[t.PRODUCT_ID.isin(top) & ~t.on_promo]
    off_cv = off.groupby("PRODUCT_ID").shelf.agg(lambda s: s.std() / s.mean())
    return {
        "rows": int(len(t)),
        "share_rows_on_promo": round(float(t.on_promo.mean()), 4),
        "promo_depth": q(promo.depth),
        "off_promo_shelf_price_cv_top30": q(off_cv),
        "national_brand_share_rows": round(float((t.BRAND == "National").mean()), 4),
    }


def churn_dynamics(tx: pd.DataFrame) -> dict:
    """Pre-silence decline curve, abrupt-stop share and reactivation share."""
    vb = tx.groupby(["household_key", "BASKET_ID"]).agg(DAY=("DAY", "min"), spend=("SALES_VALUE", "sum")).reset_index()
    daily = vb.groupby(["household_key", "DAY"]).agg(visits=("BASKET_ID", "nunique"), spend=("spend", "sum")).reset_index()
    daily = daily.sort_values(["household_key", "DAY"])
    daily["next_day"] = daily.groupby("household_key").DAY.shift(-1)
    daily["gap_after"] = daily.next_day - daily.DAY

    # silence events: gap >= 30 days that ends with a return, or terminal silence (>=30d before data end)
    ev = daily[(daily.gap_after >= SILENCE_DAYS) |
               (daily.next_day.isna() & (LAST_DAY - daily.DAY >= SILENCE_DAYS))].copy()
    ev["returned"] = ev.next_day.notna()
    ev = ev[ev.DAY >= 140]                                   # need 20 weeks of history
    ev = ev.groupby("household_key").head(1)                 # first silence per household (independent events)

    by_hh = {h: g for h, g in daily.groupby("household_key")}
    weeks = range(1, 9)
    vis_ratio, spend_ratio, abrupt = [], [], []
    for h, s in zip(ev.household_key, ev.DAY):
        g = by_hh[h]
        base = g[(g.DAY > s - 140) & (g.DAY <= s - 56)]
        if base.visits.sum() < 4:
            continue
        bv, bs = base.visits.sum() / 12, base.spend.sum() / 12          # per-week baseline
        pre = g[g.DAY < s]          # exclude the final visit itself (it always sits in wk-1 by construction)
        rv, rs = [], []
        for k in weeks:
            w = pre[(pre.DAY >= s - 7 * k) & (pre.DAY < s - 7 * (k - 1))]
            rv.append(w.visits.sum() / bv)
            rs.append(w.spend.sum() / bs)
        vis_ratio.append(rv)
        spend_ratio.append(rs)
        last4 = pre[pre.DAY >= s - 28].visits.sum() / 4
        abrupt.append(last4 >= 0.8 * bv)

    vr, sr = np.array(vis_ratio), np.array(spend_ratio)
    return {
        "silence_threshold_days": SILENCE_DAYS,
        "n_first_silence_events": int(len(vr)),
        "reactivation_share": round(float(ev.returned.mean()), 4),
        "abrupt_stop_share": round(float(np.mean(abrupt)), 4),
        "visit_rate_vs_baseline_by_week_before_silence": {f"wk-{k}": round(float(np.median(vr[:, k - 1])), 3) for k in weeks},
        "spend_vs_baseline_by_week_before_silence": {f"wk-{k}": round(float(np.median(sr[:, k - 1])), 3) for k in weeks},
        "note": ("Baseline = weeks 9-20 before the last visit (final visit excluded from the weekly windows). "
                 "'abrupt' = last-4-week visit rate >= 80% of baseline. Curve shape -> generator decline phase; "
                 "abrupt share -> share of churners with no warning. CAVEAT: the panel only contains households "
                 "that remained frequent shoppers over the whole 2 years (survivorship), so reactivation_share is "
                 "biased up and is NOT copied into the B2B generator; only the decline *shape* is used."),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=DEFAULT_DIR)
    args = ap.parse_args()

    tx, pr = load(args.data_dir)
    visits = tx.groupby(["household_key", "BASKET_ID"]).DAY.min().reset_index()
    cal = {
        "source": "dunnhumby - The Complete Journey (2,500 households, 711 days); https://www.dunnhumby.com/source-files/",
        "generated_on": date.today().isoformat(),
        "usage": "Shapes only (CV, skew, decay, shares). Magnitudes are rescaled to B2B outlets in config/generator.yaml.",
        "cadence": cadence(visits),
        "basket": basket(tx),
        "pricing": {"soft_drinks": pricing(tx, pr, "SOFT DRINKS"), "beer": pricing(tx, pr, "BEERS/ALES")},
        "churn_dynamics": churn_dynamics(tx),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(cal, indent=2))
    print(json.dumps(cal, indent=2))


if __name__ == "__main__":
    main()
