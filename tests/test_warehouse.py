"""Data-quality and leakage checks on the Postgres star schema and feature layer."""
from tests.conftest import scalar


def test_star_schema_row_counts(db):
    assert scalar(db, "select count(*) from dw.dim_outlets") == 3000
    assert scalar(db, "select count(*) from dw.dim_skus") == 48
    assert scalar(db, "select count(*) from dw.fact_orders") > 1_000_000


def test_no_orphan_foreign_keys(db):
    assert scalar(db, """select count(*) from dw.fact_orders f
                         left join dw.dim_outlets o using (outlet_id) where o.outlet_id is null""") == 0
    assert scalar(db, """select count(*) from dw.fact_orders f
                         left join dw.dim_skus s using (sku_id) where s.sku_id is null""") == 0


def test_revenue_identities(db):
    assert scalar(db, """select count(*) from dw.fact_orders
                         where abs(gross_revenue - discount_amt - net_revenue) > 0.01""") == 0
    assert scalar(db, "select count(*) from dw.fact_orders where qty_delivered > qty_ordered") == 0


def test_features_only_use_history_before_snapshot(db):
    # last order used for features can never be after the snapshot date
    assert scalar(db, """select count(*) from feat.outlet_snapshot_features
                         where recency_days < 0""") == 0
    # an outlet is only scored once it is onboarded
    assert scalar(db, "select count(*) from feat.outlet_snapshot_features where tenure_days < 0") == 0


def test_scoring_snapshot_is_unlabelled(db):
    assert scalar(db, """select count(*) from feat.churn_labels
                         where snapshot_date = (select max(snapshot_date) from feat.churn_labels)
                           and churn_30d is not null""") == 0


def test_label_rate_reasonable(db):
    rate = scalar(db, "select avg(churn_30d::int) from feat.churn_labels where churn_30d is not null")
    assert 0.03 < rate < 0.15
