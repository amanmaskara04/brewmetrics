"""Price-Volume-Mix bridge must reconcile exactly to the revenue change."""
import numpy as np
import pandas as pd

from src.dunnhumby.validate import pvm


def test_pvm_components_sum_to_revenue_delta():
    rng = np.random.default_rng(0)
    rows = []
    for prod in range(25):
        base_p = rng.uniform(1, 5)
        for wk in range(1, 103):
            rows.append({"PRODUCT_ID": prod, "WEEK_NO": wk, "units": rng.integers(1, 40),
                         "paid_price": base_p * (1.05 if wk >= 52 else 1.0) * rng.uniform(0.9, 1.1)})
    out = pvm(pd.DataFrame(rows))
    delta = out["revenue_p1"] - out["revenue_p0"]
    assert out["check_sum_equals_delta"]
    assert abs(out["volume_effect"] + out["mix_effect"] + out["price_effect"] - delta) < 0.05
    assert out["price_effect"] > 0  # prices were raised ~5% in P1
