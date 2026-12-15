-- Feature layer: behavioural churn features (RFM, order intervals, promo dependency) and demand cubes.
-- Leakage rule: every feature at snapshot t uses only orders with order_date <= t.

DROP MATERIALIZED VIEW IF EXISTS feat.outlet_snapshot_features, feat.outlet_rfm, feat.churn_labels,
                                 feat.weekly_sku_demand, feat.daily_sku_demand, feat.weekly_active_outlets CASCADE;
DROP VIEW IF EXISTS feat.order_intervals, feat.outlet_orders, feat.snapshot_dates CASCADE;

-- 1. Order-level rollup of order lines --------------------------------------------------------
CREATE VIEW feat.outlet_orders AS
SELECT f.outlet_id,
       f.order_id,
       d.date                                                    AS order_date,
       SUM(f.qty_ordered)                                        AS cases_ordered,
       SUM(f.qty_delivered)                                      AS cases_delivered,
       SUM(f.net_revenue)                                        AS net_revenue,
       SUM(f.volume_hl)                                          AS volume_hl,
       COUNT(DISTINCT f.sku_id)                                  AS n_skus,
       SUM(f.net_revenue) FILTER (WHERE f.promo_id IS NOT NULL)  AS promo_nr,
       SUM(f.volume_hl)   FILTER (WHERE s.tier = 'Premium')      AS premium_hl,
       SUM(f.volume_hl)   FILTER (WHERE s.tier = 'Zero-Alcohol') AS zero_hl,
       BOOL_OR(f.qty_delivered < f.qty_ordered)                  AS short_shipped
FROM dw.fact_orders f
JOIN dw.dim_date d ON d.date_key = f.date_key
JOIN dw.dim_skus s ON s.sku_id  = f.sku_id
GROUP BY f.outlet_id, f.order_id, d.date;

-- 2. Order intervals & rolling basket (LAG + window frames) -------------------------------------
CREATE VIEW feat.order_intervals AS
SELECT o.*,
       o.order_date - LAG(o.order_date) OVER w                                         AS gap_days,
       AVG(o.cases_ordered) OVER (w ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)          AS basket_roll3,
       AVG(o.cases_ordered) OVER (w ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)  AS basket_lifetime,
       AVG(o.n_skus)        OVER (w ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)          AS breadth_roll3,
       AVG(o.n_skus)        OVER (w ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)  AS breadth_lifetime,
       ROW_NUMBER() OVER w                                                             AS order_seq
FROM feat.outlet_orders o
WINDOW w AS (PARTITION BY o.outlet_id ORDER BY o.order_date, o.order_id);

-- 3. Monthly snapshot dates (label needs 30 days of future) -------------------------------------
CREATE VIEW feat.snapshot_dates AS
SELECT (gs + INTERVAL '1 month - 1 day')::date AS snapshot_date
FROM generate_series(DATE '2024-04-01', DATE '2025-11-01', INTERVAL '1 month') gs
UNION ALL SELECT MAX(date) FROM dw.dim_date;          -- scoring snapshot (no label yet)

-- 4. Outlet x snapshot feature table ---------------------------------------------------------------
CREATE MATERIALIZED VIEW feat.outlet_snapshot_features AS
WITH oi AS (
    SELECT i.*, LAG(i.order_date) OVER (PARTITION BY i.outlet_id ORDER BY i.order_date, i.order_id) AS prev_date
    FROM feat.order_intervals i
),
hist AS (               -- every order up to the snapshot (lifetime) joined to each snapshot
    SELECT s.snapshot_date, oi.*
    FROM feat.snapshot_dates s
    JOIN oi ON oi.order_date <= s.snapshot_date AND oi.order_date > s.snapshot_date - 365
),
agg AS (
    SELECT snapshot_date, outlet_id,
           MAX(order_date)                                                               AS last_order_date,
           COUNT(*) FILTER (WHERE order_date > snapshot_date - 30)                       AS orders_30,
           COUNT(*) FILTER (WHERE order_date > snapshot_date - 60)                       AS orders_60,
           COUNT(*) FILTER (WHERE order_date > snapshot_date - 90)                       AS orders_90,
           COUNT(*) FILTER (WHERE order_date > snapshot_date - 180
                              AND order_date <= snapshot_date - 90)                      AS orders_prev_90,
           COALESCE(SUM(net_revenue) FILTER (WHERE order_date > snapshot_date - 30), 0)  AS nr_30,
           COALESCE(SUM(net_revenue) FILTER (WHERE order_date > snapshot_date - 60
                                               AND order_date <= snapshot_date - 30), 0) AS nr_prev_30,
           COALESCE(SUM(net_revenue) FILTER (WHERE order_date > snapshot_date - 90), 0)  AS nr_90,
           COALESCE(SUM(volume_hl)   FILTER (WHERE order_date > snapshot_date - 90), 0)  AS hl_90,
           COALESCE(SUM(promo_nr)    FILTER (WHERE order_date > snapshot_date - 90), 0)  AS promo_nr_90,
           COALESCE(SUM(premium_hl)  FILTER (WHERE order_date > snapshot_date - 90), 0)  AS premium_hl_90,
           COALESCE(SUM(zero_hl)     FILTER (WHERE order_date > snapshot_date - 90), 0)  AS zero_hl_90,
           COUNT(*) FILTER (WHERE short_shipped AND order_date > snapshot_date - 60)     AS short_ships_60,
           SUM(cases_delivered) FILTER (WHERE order_date > snapshot_date - 90)::numeric
             / NULLIF(SUM(cases_ordered) FILTER (WHERE order_date > snapshot_date - 90), 0) AS fill_rate_90,
           AVG(gap_days)                                                                 AS avg_gap_365,
           STDDEV_SAMP(gap_days)                                                         AS sd_gap_365,
           AVG(gap_days) FILTER (WHERE order_date > snapshot_date - 90)                  AS avg_gap_90,
           AVG(cases_ordered)                                                            AS basket_365
    FROM hist
    GROUP BY snapshot_date, outlet_id
),
last_order AS (         -- rolling-window values as of the most recent order before the snapshot
    SELECT DISTINCT ON (snapshot_date, outlet_id)
           snapshot_date, outlet_id, gap_days AS last_gap, basket_roll3, basket_lifetime,
           breadth_roll3, breadth_lifetime
    FROM hist
    ORDER BY snapshot_date, outlet_id, order_date DESC, order_id DESC
),
skus AS (
    SELECT s.snapshot_date, f.outlet_id,
           COUNT(DISTINCT f.sku_id) FILTER (WHERE d.date > s.snapshot_date - 90)  AS skus_90,
           COUNT(DISTINCT f.sku_id) FILTER (WHERE d.date <= s.snapshot_date - 90) AS skus_prev_90
    FROM feat.snapshot_dates s
    JOIN dw.dim_date d    ON d.date > s.snapshot_date - 180 AND d.date <= s.snapshot_date
    JOIN dw.fact_orders f ON f.date_key = d.date_key
    GROUP BY s.snapshot_date, f.outlet_id
)
SELECT a.snapshot_date, a.outlet_id,
       o.channel, o.premise_type, o.region, o.outlet_size, o.warehouse_id, o.sales_rep_id,
       (a.snapshot_date - o.onboard_date)                                 AS tenure_days,
       (a.snapshot_date - a.last_order_date)                              AS recency_days,
       a.orders_30, a.orders_60, a.orders_90, a.orders_prev_90,
       a.orders_90::numeric / NULLIF(a.orders_prev_90, 0)                 AS freq_trend,
       a.nr_30, a.nr_90, a.hl_90,
       a.nr_30 / NULLIF(a.nr_prev_30, 0)                                  AS nr_trend_30,
       a.avg_gap_365, a.sd_gap_365, a.avg_gap_90, l.last_gap,
       (a.snapshot_date - a.last_order_date) / NULLIF(a.avg_gap_365, 0)   AS recency_vs_gap,
       l.last_gap / NULLIF(a.avg_gap_365, 0)                              AS last_gap_ratio,
       l.basket_roll3, a.basket_365,
       l.basket_roll3 / NULLIF(a.basket_365, 0)                           AS basket_ratio,
       l.breadth_roll3 / NULLIF(l.breadth_lifetime, 0)                    AS breadth_ratio,
       k.skus_90, k.skus_90::numeric / NULLIF(k.skus_prev_90, 0)          AS sku_breadth_trend,
       a.promo_nr_90 / NULLIF(a.nr_90, 0)                                 AS promo_dependency,
       a.premium_hl_90 / NULLIF(a.hl_90, 0)                               AS premium_share,
       a.zero_hl_90 / NULLIF(a.hl_90, 0)                                  AS zero_share,
       a.short_ships_60, a.fill_rate_90
FROM agg a
JOIN dw.dim_outlets o  ON o.outlet_id = a.outlet_id
JOIN last_order l      ON l.snapshot_date = a.snapshot_date AND l.outlet_id = a.outlet_id
LEFT JOIN skus k       ON k.snapshot_date = a.snapshot_date AND k.outlet_id = a.outlet_id
WHERE a.orders_90 > 0;                                -- "active" = ordered in the last 90 days
CREATE UNIQUE INDEX ON feat.outlet_snapshot_features (snapshot_date, outlet_id);

-- 5. RFM quintiles per snapshot (NTILE) ------------------------------------------------------------
CREATE MATERIALIZED VIEW feat.outlet_rfm AS
SELECT snapshot_date, outlet_id,
       NTILE(5) OVER (PARTITION BY snapshot_date ORDER BY recency_days DESC) AS r_score,
       NTILE(5) OVER (PARTITION BY snapshot_date ORDER BY orders_90)         AS f_score,
       NTILE(5) OVER (PARTITION BY snapshot_date ORDER BY nr_90)             AS m_score
FROM feat.outlet_snapshot_features;
CREATE UNIQUE INDEX ON feat.outlet_rfm (snapshot_date, outlet_id);

-- 6. 30-day churn label --------------------------------------------------------------------------
CREATE MATERIALIZED VIEW feat.churn_labels AS
SELECT f.snapshot_date, f.outlet_id,
       CASE WHEN f.snapshot_date + 30 > (SELECT MAX(date) FROM dw.dim_date) THEN NULL
            WHEN EXISTS (SELECT 1 FROM feat.outlet_orders o
                         WHERE o.outlet_id = f.outlet_id
                           AND o.order_date >  f.snapshot_date
                           AND o.order_date <= f.snapshot_date + 30) THEN 0 ELSE 1 END AS churn_30d
FROM feat.outlet_snapshot_features f;
CREATE UNIQUE INDEX ON feat.churn_labels (snapshot_date, outlet_id);

-- 7. Weekly demand cube for elasticity (SKU x channel x region x week keeps promo eligibility homogeneous)
CREATE MATERIALIZED VIEW feat.weekly_sku_demand AS
SELECT d.week_start, f.sku_id, s.tier, s.brand, s.pack_type, o.channel, o.region,
       SUM(f.qty_ordered)                                              AS units,
       SUM(f.qty_ordered * s.hl_per_unit)                              AS volume_hl,
       SUM(f.net_revenue) / NULLIF(SUM(f.volume_hl), 0)                AS net_price_hl,
       SUM(f.gross_revenue) / NULLIF(SUM(f.volume_hl), 0)              AS list_price_hl,
       COALESCE(SUM(f.qty_ordered) FILTER (WHERE f.promo_id IS NOT NULL), 0)::numeric
         / NULLIF(SUM(f.qty_ordered), 0)                               AS promo_share,
       MAX(CASE WHEN d.is_holiday THEN 1 ELSE 0 END)                   AS holiday_flag,
       COUNT(DISTINCT f.outlet_id)                                     AS n_outlets
FROM dw.fact_orders f
JOIN dw.dim_date d    ON d.date_key = f.date_key
JOIN dw.dim_skus s    ON s.sku_id = f.sku_id
JOIN dw.dim_outlets o ON o.outlet_id = f.outlet_id
GROUP BY d.week_start, f.sku_id, s.tier, s.brand, s.pack_type, o.channel, o.region;   -- keep stocked-out lines: volume = true demand

-- 7b. Customer-base control: outlets ordering *anything* that week (exogenous to a single SKU's price)
CREATE MATERIALIZED VIEW feat.weekly_active_outlets AS
SELECT d.week_start, o.channel, o.region, COUNT(DISTINCT f.outlet_id) AS active_outlets
FROM dw.fact_orders f
JOIN dw.dim_date d    ON d.date_key = f.date_key
JOIN dw.dim_outlets o ON o.outlet_id = f.outlet_id
GROUP BY d.week_start, o.channel, o.region;

-- 8. Daily demand per SKU x warehouse (true demand = ordered units) --------------------------------
CREATE MATERIALIZED VIEW feat.daily_sku_demand AS
WITH agg AS (           -- aggregate first, then densify onto the date x warehouse x sku grid
    SELECT f.date_key, o.warehouse_id, f.sku_id,
           SUM(f.qty_ordered) AS units_ordered, SUM(f.qty_delivered) AS units_delivered
    FROM dw.fact_orders f
    JOIN dw.dim_outlets o ON o.outlet_id = f.outlet_id
    GROUP BY f.date_key, o.warehouse_id, f.sku_id
)
SELECT d.date, d.date_key, d.day_of_week, w.warehouse_id, s.sku_id,
       COALESCE(a.units_ordered, 0)   AS units_ordered,
       COALESCE(a.units_delivered, 0) AS units_delivered
FROM dw.dim_date d
CROSS JOIN dw.dim_warehouses w
CROSS JOIN dw.dim_skus s
LEFT JOIN agg a ON a.date_key = d.date_key AND a.warehouse_id = w.warehouse_id AND a.sku_id = s.sku_id;
CREATE UNIQUE INDEX ON feat.daily_sku_demand (warehouse_id, sku_id, date_key);
