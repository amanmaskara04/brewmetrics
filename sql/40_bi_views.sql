-- Flat, friendly views for Power BI (Import mode) ---------------------------------------------
CREATE SCHEMA IF NOT EXISTS bi;

CREATE OR REPLACE VIEW bi.dim_date AS
SELECT date_key, date, year, quarter, month, month_name, iso_week, day_of_week, day_name,
       is_weekend, is_holiday, season, week_start FROM dw.dim_date;

CREATE OR REPLACE VIEW bi.dim_outlet AS
SELECT outlet_id, outlet_name, channel, premise_type, region, warehouse_id, outlet_size,
       'Rep ' || LPAD(sales_rep_id::text, 2, '0') AS sales_rep, onboard_date FROM dw.dim_outlets;

CREATE OR REPLACE VIEW bi.dim_sku AS
SELECT sku_id, sku_name, brand, tier, pack_type, pack_family, hl_per_unit, list_price, cogs_per_unit,
       lead_time_days_mean, lead_time_days_sd FROM dw.dim_skus;

CREATE OR REPLACE VIEW bi.dim_promo AS SELECT * FROM dw.dim_promotions;

CREATE OR REPLACE VIEW bi.dim_warehouse AS SELECT * FROM dw.dim_warehouses;

CREATE OR REPLACE VIEW bi.fact_sales AS
SELECT f.order_line_id, f.order_id, f.date_key, f.outlet_id, f.sku_id, f.promo_id,
       f.qty_ordered, f.qty_delivered, f.list_price, f.gross_revenue, f.discount_amt,
       f.net_revenue, f.cogs, f.volume_hl, (f.promo_id IS NOT NULL) AS on_promo
FROM dw.fact_orders f;

-- SKU x year cube for the Price-Volume-Mix bridge (SQL reconciliation of the DAX measures)
CREATE OR REPLACE VIEW bi.pvm_sku_year AS
SELECT s.sku_id, s.tier, d.year, SUM(f.volume_hl) AS volume_hl, SUM(f.net_revenue) AS net_revenue,
       SUM(f.net_revenue) / NULLIF(SUM(f.volume_hl), 0) AS nr_per_hl
FROM dw.fact_orders f JOIN dw.dim_skus s USING (sku_id) JOIN dw.dim_date d USING (date_key)
GROUP BY s.sku_id, s.tier, d.year;

-- Churn: latest scores with top-3 SHAP drivers pivoted to text columns
CREATE OR REPLACE VIEW bi.churn_latest AS
SELECT c.outlet_id, o.outlet_name, o.channel, o.region, o.outlet_size,
       'Rep ' || LPAD(o.sales_rep_id::text, 2, '0') AS sales_rep,
       c.snapshot_date, c.churn_prob, c.risk_band, c.value_band, c.priority_flag, c.nr_90, c.nr_at_risk,
       c.recency_days,
       MAX(d.driver_text) FILTER (WHERE d.rank = 1) AS driver_1,
       MAX(d.driver_text) FILTER (WHERE d.rank = 2) AS driver_2,
       MAX(d.driver_text) FILTER (WHERE d.rank = 3) AS driver_3
FROM ml.churn_scores c
JOIN dw.dim_outlets o USING (outlet_id)
LEFT JOIN ml.churn_drivers d USING (outlet_id)
GROUP BY c.outlet_id, o.outlet_name, o.channel, o.region, o.outlet_size, o.sales_rep_id, c.snapshot_date,
         c.churn_prob, c.risk_band, c.value_band, c.priority_flag, c.nr_90, c.nr_at_risk, c.recency_days;

CREATE OR REPLACE VIEW bi.churn_drivers      AS SELECT * FROM ml.churn_drivers;
CREATE OR REPLACE VIEW bi.feature_importance AS SELECT * FROM ml.feature_importance;
CREATE OR REPLACE VIEW bi.model_metrics      AS SELECT * FROM ml.model_metrics;
CREATE OR REPLACE VIEW bi.elasticity         AS SELECT * FROM ml.elasticity;
CREATE OR REPLACE VIEW bi.promo_sim_grid     AS SELECT * FROM ml.promo_sim_grid;
CREATE OR REPLACE VIEW bi.discount_caps      AS SELECT * FROM ml.discount_caps;
CREATE OR REPLACE VIEW bi.safety_stock       AS SELECT * FROM ml.safety_stock;
CREATE OR REPLACE VIEW bi.forecast_weekly    AS SELECT * FROM ml.forecast_weekly;

CREATE OR REPLACE VIEW bi.stockout_risk_latest AS
SELECT r.*, s.sku_name, s.tier, w.warehouse_name
FROM ml.stockout_risk r
JOIN dw.dim_skus s USING (sku_id)
JOIN dw.dim_warehouses w USING (warehouse_id)
WHERE r.snapshot_date = (SELECT MAX(snapshot_date) FROM ml.stockout_risk);
