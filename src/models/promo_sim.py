"""Discount What-If grid + margin-protecting discount caps per tier (uses *estimated* elasticity & lift).

vol_mult(d) = (1-d)^beta * exp(gamma)   (promo active when d > 0)
GM(d)       = V0*vol_mult*[P0*(1-d) - C]
Break-even cap = largest d with GM(d) >= GM(0);  GM-max discount = argmax GM(d).
Run:  python -m src.models.promo_sim
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.common import REPORTS, engine, safe_mode, write_table

safe_mode()
GRID = np.round(np.r_[0, np.arange(0.05, 0.401, 0.01)], 2)   # real trade promos start at ~5% depth


def main() -> None:
    eng = engine()
    el = pd.read_sql("SELECT tier, elasticity, promo_coef FROM ml.elasticity", eng)
    base = pd.read_sql("""
        SELECT s.tier, SUM(f.volume_hl) AS v0, SUM(f.gross_revenue)/SUM(f.volume_hl) AS p0,
               SUM(f.cogs)/SUM(f.volume_hl) AS c0, SUM(f.net_revenue) AS nr_actual
        FROM dw.fact_orders f JOIN dw.dim_skus s USING (sku_id) JOIN dw.dim_date d USING (date_key)
        WHERE d.year = 2025 GROUP BY s.tier""", eng)
    b = base.merge(el, on="tier")
    rows, caps = [], []
    for r in b.itertuples():
        gm0 = r.v0 * (r.p0 - r.c0)
        nr0 = r.v0 * r.p0
        for d in GRID:
            mult = (1 - d) ** r.elasticity * (np.exp(r.promo_coef) if d > 0 else 1.0)
            vol = r.v0 * mult
            nr = vol * r.p0 * (1 - d)
            gm = nr - vol * r.c0
            rows.append({"tier": r.tier, "discount_pct": d, "vol_mult": mult, "sim_volume_hl": vol, "sim_nr": nr,
                         "sim_gm": gm, "delta_volume_pct": mult - 1, "delta_nr_pct": nr / nr0 - 1,
                         "delta_gm_pct": gm / gm0 - 1, "delta_gm": gm - gm0, "gm_pct": gm / nr})
        g = pd.DataFrame([x for x in rows if x["tier"] == r.tier])
        ok = g[(g.discount_pct > 0) & (g.sim_gm >= gm0)]
        caps.append({"tier": r.tier, "elasticity": r.elasticity, "promo_lift_pct": np.expm1(r.promo_coef),
                     "base_volume_hl": r.v0, "list_price_hl": r.p0, "cogs_hl": r.c0, "base_gm": gm0,
                     "gm_max_discount": float(g.loc[g.sim_gm.idxmax(), "discount_pct"]),
                     "breakeven_discount_cap": float(ok.discount_pct.max()) if len(ok) else 0.0,
                     "gm_uplift_at_max": float(g.sim_gm.max() / gm0 - 1)})
    grid, caps = pd.DataFrame(rows), pd.DataFrame(caps)
    print(caps[["tier", "elasticity", "promo_lift_pct", "gm_max_discount", "breakeven_discount_cap"]].round(3).to_string(index=False))
    write_table(grid, "ml", "promo_sim_grid", eng)
    write_table(caps, "ml", "discount_caps", eng)
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "discount_caps.json").write_text(caps.round(4).to_json(orient="records", indent=2))


if __name__ == "__main__":
    main()
