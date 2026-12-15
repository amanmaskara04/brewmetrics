"""Discount simulator: break-even cap logic must agree with the GM formula."""
import json

import numpy as np

from src.common import REPORTS


def gm(row, d):
    mult = (1 - d) ** row["elasticity"] * (np.exp(np.log1p(row["promo_lift_pct"])) if d > 0 else 1)
    return row["base_volume_hl"] * mult * (row["list_price_hl"] * (1 - d) - row["cogs_hl"])


def test_breakeven_cap_is_last_discount_with_gm_at_or_above_baseline():
    caps = json.loads((REPORTS / "discount_caps.json").read_text())
    assert {c["tier"] for c in caps} == {"Core", "Premium", "Zero-Alcohol"}
    for c in caps:
        cap = c["breakeven_discount_cap"]
        base = gm(c, 0)
        assert gm(c, cap) >= base * 0.999, c["tier"]
        assert gm(c, round(cap + 0.01, 2)) < base, c["tier"]
        assert 0.05 <= c["gm_max_discount"] <= cap
