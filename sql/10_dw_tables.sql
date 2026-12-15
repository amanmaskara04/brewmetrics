-- Star schema for the B2B beverage RGM simulator ------------------------------------------
CREATE SCHEMA IF NOT EXISTS dw;
CREATE SCHEMA IF NOT EXISTS feat;
CREATE SCHEMA IF NOT EXISTS ml;
CREATE SCHEMA IF NOT EXISTS bi;
CREATE SCHEMA IF NOT EXISTS dh;

DROP TABLE IF EXISTS dw.fact_orders, dw.fact_inventory_daily, dw.dim_promotions, dw.dim_skus,
                     dw.dim_outlets, dw.dim_warehouses, dw.dim_date CASCADE;

CREATE TABLE dw.dim_date (
  date_key     INT PRIMARY KEY,               -- yyyymmdd
  date         DATE NOT NULL UNIQUE,
  year         SMALLINT, quarter SMALLINT, month SMALLINT, month_name VARCHAR(3),
  iso_year     SMALLINT, iso_week SMALLINT,
  day_of_week  SMALLINT,                      -- 1 = Monday
  day_name     VARCHAR(3),
  is_weekend   BOOLEAN, is_holiday BOOLEAN,
  season       VARCHAR(10),
  week_start   DATE
);

CREATE TABLE dw.dim_warehouses (
  warehouse_id   SMALLINT PRIMARY KEY,
  warehouse_name VARCHAR(40)
);

CREATE TABLE dw.dim_skus (
  sku_id              INT PRIMARY KEY,
  sku_name            VARCHAR(100),
  brand               VARCHAR(40),
  tier                VARCHAR(15) CHECK (tier IN ('Core','Premium','Zero-Alcohol')),
  pack_type           VARCHAR(20),
  pack_family         VARCHAR(10),
  units_per_case      SMALLINT,
  litres_per_unit     NUMERIC(8,3),
  hl_per_unit         NUMERIC(8,5),
  list_price          NUMERIC(10,2),          -- 2024 base list price per sold unit
  cogs_per_unit       NUMERIC(10,2),
  lead_time_days_mean NUMERIC(5,2),
  lead_time_days_sd   NUMERIC(5,2),
  launch_date         DATE
);

CREATE TABLE dw.dim_outlets (
  outlet_id     INT PRIMARY KEY,
  channel       VARCHAR(20),
  premise_type  VARCHAR(3),
  region        VARCHAR(20),
  warehouse_id  SMALLINT REFERENCES dw.dim_warehouses(warehouse_id),
  outlet_size   CHAR(1),
  sales_rep_id  SMALLINT,
  outlet_name   VARCHAR(100),
  onboard_date  DATE
);

CREATE TABLE dw.dim_promotions (
  promo_id         INT PRIMARY KEY,
  promo_name       VARCHAR(120),
  promo_type       VARCHAR(20),
  discount_pct     NUMERIC(5,4),
  start_date       DATE,
  end_date         DATE,
  eligible_tier    VARCHAR(15),
  eligible_channel VARCHAR(20),               -- NULL = all channels
  eligible_region  VARCHAR(20)                -- NULL = all regions
);

CREATE TABLE dw.fact_orders (
  order_line_id  BIGINT PRIMARY KEY,
  order_id       BIGINT NOT NULL,
  date_key       INT NOT NULL REFERENCES dw.dim_date(date_key),
  outlet_id      INT NOT NULL REFERENCES dw.dim_outlets(outlet_id),
  sku_id         INT NOT NULL REFERENCES dw.dim_skus(sku_id),
  promo_id       INT NULL REFERENCES dw.dim_promotions(promo_id),
  qty_ordered    INT NOT NULL,
  qty_delivered  INT NOT NULL,
  list_price     NUMERIC(10,2),
  gross_revenue  NUMERIC(12,2),
  discount_amt   NUMERIC(12,2),
  net_revenue    NUMERIC(12,2),
  cogs           NUMERIC(12,2),
  volume_hl      NUMERIC(12,5)
);

CREATE TABLE dw.fact_inventory_daily (
  date_key        INT REFERENCES dw.dim_date(date_key),
  warehouse_id    SMALLINT REFERENCES dw.dim_warehouses(warehouse_id),
  sku_id          INT REFERENCES dw.dim_skus(sku_id),
  on_hand_units   INT,
  inbound_units   INT,                        -- units arriving next day
  on_order_units  INT,
  PRIMARY KEY (date_key, warehouse_id, sku_id)
);
