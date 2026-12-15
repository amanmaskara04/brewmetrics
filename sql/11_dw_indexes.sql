CREATE INDEX IF NOT EXISTS ix_fo_outlet_date ON dw.fact_orders (outlet_id, date_key);
CREATE INDEX IF NOT EXISTS ix_fo_sku_date    ON dw.fact_orders (sku_id, date_key);
CREATE INDEX IF NOT EXISTS ix_fo_order       ON dw.fact_orders (order_id);
CREATE INDEX IF NOT EXISTS ix_fo_promo       ON dw.fact_orders (promo_id) WHERE promo_id IS NOT NULL;
ANALYZE dw.fact_orders; ANALYZE dw.fact_inventory_daily;
