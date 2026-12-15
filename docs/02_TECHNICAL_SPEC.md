# 02 — Technical Specification

> What we build, how the pieces connect, and the exact contracts between them.
> Read [01_RESEARCH_NOTES.md](01_RESEARCH_NOTES.md) first for the *why*.

---

## 1. Goals and scope

**Business questions the project answers:**
1. **Sales:** Which high-value outlets are likely to stop ordering in the next 30 days, and *why*?
2. **Marketing / RGM:** How price-sensitive is each tier? How much true incremental volume does a promotion drive? What is the deepest discount that still protects gross margin?
3. **Supply chain:** Which SKUs are at risk of stocking out before the weekend, and what safety stock should each carry?
4. **Executive:** What drove the change in net revenue this year: price, volume or mix?

**In scope:** Synthetic data generator, PostgreSQL star schema, SQL feature views, churn model with SHAP, elasticity model, discount simulation, safety stock and forecast, 3-page Power BI report, documentation.

**Out of scope:** Real company data, real-time streaming, cloud deployment, a production API, and multi-currency.

---

## 2. Architecture

```
┌──────────────────┐   CSV/Parquet   ┌─────────────────────────────┐
│ 1. Generator     │ ──────────────▶ │ 2. PostgreSQL 16 (Docker)    │
│ src/generate/    │                 │  schema dw   : star schema   │
│ (numpy, pandas)  │                 │  schema feat : SQL features  │
│ planted truths → │                 │  schema ml   : model outputs │
│ ground_truth.json│                 │  schema bi   : BI views      │
└──────────────────┘                 └──────┬───────────────▲──────┘
                                            │ SQLAlchemy    │ write scores
                                            ▼               │
                                     ┌──────────────────────┴──────┐
                                     │ 3. Python analytics (src/)  │
                                     │  churn: XGBoost + SHAP      │
                                     │  elasticity: statsmodels OLS│
                                     │  promo sim: discount grid   │
                                     │  inventory: SS, ROP, fcst   │
                                     └─────────────────────────────┘
                                            │
                                            ▼  Import mode on bi.* views
                                     ┌─────────────────────────────┐
                                     │ 4. Power BI Desktop (.pbix) │
                                     │  Power Query (M) + DAX      │
                                     │  3 pages: Sales/RGM/Supply  │
                                     └─────────────────────────────┘
```

**Database schemas:**

| Schema | Holds | Written by |
|---|---|---|
| `dw` | Star schema tables (facts and dims) | loader (`src/db/load.py`) |
| `feat` | Feature views: RFM, intervals, promo ratios, weekly demand | SQL (`sql/20_*.sql`) |
| `ml` | Churn scores, SHAP drivers, elasticity coefs, promo grid, safety stock | Python models |
| `dh` | dunnhumby raw tables (beverage-filtered `causal_data`) plus real-data validation outputs | `src/dunnhumby/` |

**Hybrid data strategy:** dunnhumby feeds the generator's calibration (§3.4) and a separate real-data validation track (§6.5). It is **never** mixed into the `dw` B2B star schema.
| `bi` | Flat, friendly views for Power BI | SQL (`sql/40_*.sql`) |

---

## 3. Synthetic data generator

**Config file:** `config/generator.yaml`. Every number below is a parameter there. **Seeded** with `seed: 42` so runs are reproducible.

### 3.0 Calibration from dunnhumby (`src/dunnhumby/calibrate.py` → `config/calibration.json`)

Measure these from real dunnhumby data and use them in the generator instead of guessed numbers:

| Measured on dunnhumby | Used in generator for |
|---|---|
| Distribution of inter-visit gaps (household level); coefficient of variation per household | Order-cadence noise per outlet |
| Discount depth distribution and share of rows on promo (soft drinks, beer) | Promo depth range and promo frequency by tier |
| Price CV of top SKUs outside promotions | Size of the weekly exogenous price wobble |
| Basket size distribution (items and $ per visit) | Lognormal basket noise |
| How visit frequency and spend change in the 8 weeks before a household goes silent ≥ 30 days | Shape and length of the churn "decline phase" |
| Share of silent households who come back later | Reactivation rate |
| Display/mailer lift on soft drinks (from §6.5) | Plausibility check of the planted promo lift |

Calibrated values are **rescaled** to B2B magnitudes: outlets buy cases, not single cans, and order weekly, not every 3 days. What carries over is the *shape* of each distribution (CV, skew, decay curve), not the raw numbers. Document each mapping in `config/calibration.json`.

### 3.1 Scale (defaults)

| Entity | Count | Notes |
|---|---|---|
| Date range | 2024-01-01 → 2025-12-31 (2 years) | Enough for YoY PVM and 18+ monthly churn snapshots |
| Outlets | 3,000 | Across 5 regions and 5 channel types |
| SKUs | 48 | 12 brands × pack formats, spread across 3 tiers |
| Promotions | ~120 | Over 2 years |
| Warehouses | 3 | Each region maps to one warehouse |
| Order lines | ~1.5–2.5M | Fine for local Postgres |

### 3.2 Dimensions

**Outlets:**
- Channels: Bar/Pub, Restaurant, Supermarket, Convenience, Liquor Store.
- Each channel sets the order frequency: bars order ~weekly, supermarkets 2×/week, convenience stores every 2–3 weeks.
- Outlet size (S/M/L) scales the basket. Lognormal noise per outlet.

**SKUs:**
- Fields: brand, tier, pack type (Can 330ml ×24, Bottle 330ml ×24, Bottle 650ml ×12, Keg 30L, Keg 50L) and `litres_per_unit`.
- `hl_per_unit = litres_per_unit / 100`.
- Also: list price per unit, COGS per unit, lead time mean and std (days).
- **Kegs are on-premise only.**

**Promotions:**
- Types: TPR (% off), Volume Deal (buy 10 get 1), Bundle.
- Fields: depth 5–25%, start/end dates (1–4 weeks), eligible tier, channel and region.

### 3.3 Behaviour simulation (the planted truths)

**1. Demand (expected cases for each SKU, outlet and order):**
```
qty ~ Poisson( base_rate[sku, outlet]
               × size_factor × season(week) × weekday_factor
               × (net_price / list_price)^β_tier
               × exp(γ_tier · promo_flag)
               × health[outlet, t] )
```
- `season`: summer peak (+30% Jun–Aug) and a December peak. Fri/Sat deliveries carry 1.6× demand.
- Off-promo prices also wobble ±3% each week (exogenous list-price changes), so elasticity is identifiable without promos.

**2. Churn process:**
- Each outlet has a latent `health` score between 0 and 1. Healthy outlets stay near 1.
- A churn-destined outlet starts a **decline phase** of 4–10 weeks before stopping. During decline:
  - the order interval stretches (×1.2 → ×2.5)
  - the basket shrinks (−10% → −50%)
  - SKU breadth narrows
  - promo dependency rises: the outlet only orders when a promo runs
- **Service-driven churn:** Outlets that suffer ≥2 short-shipped orders get a higher hazard of entering decline. This links supply chain to churn.
- **Noise (keeps AUC realistic, ~0.85 instead of ~0.99):**
  - ~25% of churners stop **abruptly** with no decline phase (e.g. the bar closes)
  - ~10% of "declines" **recover**
  - random seasonal pauses for some outlets
- **Reactivation:** A small share of churned outlets come back months later.

**3. Fulfilment:**
- Daily inventory per SKU × warehouse is replenished on a reorder policy with stochastic lead time.
- When stock runs out, fulfilled qty < ordered qty. This creates the fill rate and short-shipment signals.

**4. Outputs:**
- CSVs in `data/raw/`.
- `data/raw/ground_truth.json`, holding the true elasticities, true lift, the churned outlet list with churn dates, and the noise settings. Used only for validation and **never** as model input.

---

## 4. Star schema (PostgreSQL 16)

Grain of `fact_orders`: **one row per order line** (order × SKU).

```sql
CREATE SCHEMA IF NOT EXISTS dw;

CREATE TABLE dw.dim_date (
  date_key        INT PRIMARY KEY,          -- yyyymmdd
  date            DATE NOT NULL UNIQUE,
  year            SMALLINT, quarter SMALLINT, month SMALLINT,
  iso_week        SMALLINT, day_of_week SMALLINT,  -- 1=Mon
  is_weekend      BOOLEAN, is_holiday BOOLEAN, season VARCHAR(10)
);

CREATE TABLE dw.dim_outlets (
  outlet_id       INT PRIMARY KEY,
  outlet_name     VARCHAR(100),
  channel         VARCHAR(20),   -- Bar/Pub, Restaurant, Supermarket, Convenience, Liquor Store
  premise_type    VARCHAR(10),   -- On / Off
  region          VARCHAR(20),
  warehouse_id    SMALLINT,
  outlet_size     CHAR(1),       -- S/M/L
  sales_rep_id    SMALLINT,
  onboard_date    DATE,
  latitude        NUMERIC(8,5), longitude NUMERIC(8,5)
);

CREATE TABLE dw.dim_skus (
  sku_id          INT PRIMARY KEY,
  sku_name        VARCHAR(100),
  brand           VARCHAR(40),
  tier            VARCHAR(15),   -- Core / Premium / Zero-Alcohol
  pack_type       VARCHAR(20),
  units_per_case  SMALLINT,
  litres_per_unit NUMERIC(8,3),  -- litres per sold unit (case or keg)
  hl_per_unit     NUMERIC(8,5),
  list_price      NUMERIC(10,2), -- per sold unit
  cogs_per_unit   NUMERIC(10,2),
  lead_time_days_mean NUMERIC(5,2),
  lead_time_days_sd   NUMERIC(5,2),
  launch_date     DATE
);

CREATE TABLE dw.dim_promotions (
  promo_id        INT PRIMARY KEY,
  promo_name      VARCHAR(100),
  promo_type      VARCHAR(20),   -- TPR / Volume Deal / Bundle
  discount_pct    NUMERIC(5,4),
  start_date      DATE, end_date DATE,
  eligible_tier   VARCHAR(15),   -- NULL = all
  eligible_channel VARCHAR(20),  -- NULL = all
  eligible_region VARCHAR(20)    -- NULL = all
);

CREATE TABLE dw.fact_orders (
  order_line_id   BIGSERIAL PRIMARY KEY,
  order_id        BIGINT NOT NULL,
  date_key        INT  NOT NULL REFERENCES dw.dim_date(date_key),
  outlet_id       INT  NOT NULL REFERENCES dw.dim_outlets(outlet_id),
  sku_id          INT  NOT NULL REFERENCES dw.dim_skus(sku_id),
  promo_id        INT      NULL REFERENCES dw.dim_promotions(promo_id),
  qty_ordered     INT  NOT NULL,
  qty_delivered   INT  NOT NULL,
  list_price      NUMERIC(10,2),
  discount_amt    NUMERIC(12,2),     -- total discount on the line
  gross_revenue   NUMERIC(12,2),     -- qty_delivered × list_price
  net_revenue     NUMERIC(12,2),     -- gross − discount
  cogs            NUMERIC(12,2),
  volume_hl       NUMERIC(12,5)      -- qty_delivered × hl_per_unit
);

-- Supply chain support (not part of the 4 headline tables)
CREATE TABLE dw.fact_inventory_daily (
  date_key        INT REFERENCES dw.dim_date(date_key),
  warehouse_id    SMALLINT,
  sku_id          INT REFERENCES dw.dim_skus(sku_id),
  on_hand_units   INT, inbound_units INT,
  PRIMARY KEY (date_key, warehouse_id, sku_id)
);

CREATE INDEX ix_fo_outlet_date ON dw.fact_orders (outlet_id, date_key);
CREATE INDEX ix_fo_sku_date    ON dw.fact_orders (sku_id, date_key);
CREATE INDEX ix_fo_promo       ON dw.fact_orders (promo_id) WHERE promo_id IS NOT NULL;
```

> The résumé's four headline tables are `fact_orders`, `dim_outlets`, `dim_skus` and `dim_promotions`. `dim_date` and `fact_inventory_daily` are standard supporting tables: Power BI needs a date table, and safety stock needs on-hand stock.

---

## 5. SQL feature layer (`feat` schema)

| View | Grain | Key techniques |
|---|---|---|
| `feat.outlet_orders` | outlet × order | Order-level rollup of lines (cases, NR, promo share, short-ship flag) |
| `feat.order_intervals` | outlet × order | `LAG(order_date)` → `gap_days`; rolling mean and std of the gap over the last 5 orders |
| `feat.snapshot_dates` | month-end dates | `generate_series` |
| `feat.outlet_snapshot_features` | outlet × snapshot | CTE chain. Recency, frequency 30/60/90, NR 30/90 and trend, basket rolling avg vs lifetime, gap ratio, promo dependency, SKU breadth, premium share, fill rate, short-ship count, tenure. **Only rows with date ≤ snapshot** |
| `feat.outlet_rfm` | outlet × snapshot | `NTILE(5)` for R, F and M → RFM segment label |
| `feat.churn_labels` | outlet × snapshot | 1 if no order in (snapshot, snapshot + 30d], for outlets active in the prior 90 days |
| `feat.weekly_sku_demand` | SKU × channel × week | Volume hL, avg net price/hL, promo flag. Input to elasticity |
| `feat.daily_sku_demand` | SKU × warehouse × day | Units. Input to safety stock and forecast |

**Example pattern (order intervals and shrinking basket):**
```sql
CREATE OR REPLACE VIEW feat.order_intervals AS
WITH o AS (
  SELECT outlet_id, order_id, order_date, cases, net_revenue
  FROM feat.outlet_orders
)
SELECT o.*,
       order_date - LAG(order_date) OVER w                       AS gap_days,
       AVG(cases) OVER (w ROWS BETWEEN 2 PRECEDING AND CURRENT ROW) AS basket_roll3,
       AVG(cases) OVER (w ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS basket_lifetime
FROM o
WINDOW w AS (PARTITION BY outlet_id ORDER BY order_date);
```

**Leakage rule:** Every feature at snapshot *t* uses `order_date <= t`. A test (`tests/test_leakage.py`) checks that no feature changes when future rows are deleted.

---

## 6. Models

### 6.1 Churn (`src/models/churn.py`)

| Item | Spec |
|---|---|
| Input | `feat.outlet_snapshot_features` ⨝ `feat.churn_labels` |
| Split | Out-of-time. Train: snapshots ≤ 2025-06; validation: 2025-07 to 2025-09; test: 2025-10 to 2025-11. The last label needs 30 days of future data. |
| Model | `xgboost.XGBClassifier(objective="binary:logistic", eval_metric="auc", scale_pos_weight=neg/pos)` |
| Tuning | `RandomizedSearchCV` with `TimeSeriesSplit` on train: depth, learning rate, n_estimators, subsample, colsample, min_child_weight |
| Baselines | Logistic regression on the same features, and a rule-based "recency > 21 days" model. XGBoost must beat both. |
| Metrics | ROC-AUC (target ≥ 0.85 on test), PR-AUC, lift and capture @ top 10%, Brier score and calibration curve |
| Explainability | `shap.TreeExplainer` → global beeswarm, plus top-3 drivers per outlet with sign and plain-English labels |
| Output tables | `ml.churn_scores(outlet_id, snapshot_date, churn_prob, risk_band, value_band, priority_flag)`; `ml.churn_shap_long(outlet_id, snapshot_date, feature, feature_value, shap_value, rank)`; `ml.model_metrics(run_id, metric, value)` |
| Priority | `priority_flag = churn_prob ≥ 0.5 AND NR last 90d in top 30%`. This is the "high-value at-risk" list. |
| Ground-truth check | Share of planted decline-phase churners caught in the top decile, and whether SHAP top drivers match the planted mechanisms |

### 6.2 Price elasticity and promo lift (`src/models/elasticity.py`)

- **Input:** `feat.weekly_sku_demand`.
- **Model:** `statsmodels.formula.api.ols`
  `np.log(volume_hl) ~ np.log(price_hl):C(tier) + promo_flag:C(tier) + C(sku_id) + C(channel) + C(week_of_year) + holiday_flag`
- **Standard errors:** Clustered by SKU.
- **Output:** `ml.elasticity(tier, elasticity, ci_low, ci_high, promo_coef, promo_lift_pct, r2, n_obs)`.
- **Validation:** The estimate falls within ±0.2 of the planted β, and the planted value lies inside the 95% CI.
- **Diagnostics:** Residual vs fitted plot, and a check of how large the SKU fixed effects are.

### 6.3 Discount simulation (`src/models/promo_sim.py`)

- **Grid:** d = 0%, 1%, …, 30% for each tier (and optionally each channel).
- **Formulas:**
  - `vol_mult = (1-d)^β · e^γ`
  - `NR = V0·vol_mult·P0·(1-d)`
  - `GM = NR − V0·vol_mult·C`
- **Output:** `ml.promo_sim_grid(tier, discount_pct, vol_mult, sim_volume_hl, sim_nr, sim_gm, delta_gm_vs_base)`, plus `ml.discount_caps(tier, gm_max_discount, breakeven_discount_cap)`.
- **Power BI:** The What-If slider reads the grid, or computes the same formula live in DAX. Both must give the same numbers, and a test asserts this.

### 6.4 Safety stock and forecast (`src/models/inventory.py`)

- **Forecast:**
  - 4-week rolling mean per SKU × warehouse × day-of-week.
  - Backtest weekly MAPE/WAPE vs a seasonal-naive forecast.
- **Safety stock:**
  - `SS = Z·σ_d·√LT`, with Z = 1.65 (95%) by default and set in config.
  - Also compute `SS_combined = Z·√(LT·σ_d² + d̄²·σ_LT²)`.
  - `ROP = d̄·LT + SS`.
- **Stockout flag:** On each Thursday snapshot, flag a SKU if `on_hand + inbound_due_by_Fri < fcst(Fri..Sun) + SS`.
- **Output tables:**
  - `ml.demand_forecast(date, warehouse_id, sku_id, forecast_units, actual_units)`
  - `ml.safety_stock(warehouse_id, sku_id, avg_daily_demand, sd_daily_demand, lt_mean, lt_sd, z, ss_units, ss_combined_units, rop_units)`
  - `ml.stockout_risk(snapshot_date, warehouse_id, sku_id, projected_on_hand, weekend_fcst, ss_units, risk_flag, gap_units)`
- **Validation:** Flags raised on Thursday vs actual short-shipments Fri–Sun. Report precision and recall.

### 6.5 Real-data validation on dunnhumby (`src/dunnhumby/`)

**Goal:** Show that the same pipelines work on real, messy data. The results are reported **separately**, labelled "real grocery data", and never mixed with B2B numbers.

| Track | Real-data setup | Output |
|---|---|---|
| **Churn** | Unit = household. Monthly snapshots over days 1–711. Label: active in prior 90 days and no visit in next 30 days (observed base rate ≈ 15%). Same RFM / LAG / rolling-basket / promo-dependency features, built with the same SQL patterns on `dh.transactions`. Out-of-time split. XGBoost + SHAP | `dh.churn_metrics`, SHAP beeswarm. Real AUC is reported **whatever it turns out to be** |
| **Elasticity and promo lift** | Soft drinks (117k rows) aggregated to product × store-group × week. Shelf price = (sales_value − coupon_match_disc)/qty. Paid price = (sales_value − retail_disc − coupon_match_disc)/qty. `ln(units) ~ ln(paid price) + display + mailer + product FE + week FE`. Split national vs private-label brand (`BRAND`) to get a real two-tier contrast. Beer is attempted but expected to be under-identified (only 0.4% of rows are discounted); report that honestly | `dh.elasticity`, `dh.promo_lift` (display, mailer, loyalty discount) |
| **PVM** | Real PVM bridge on the soft-drink category, first 51 weeks vs last 51 weeks, using $ per unit (or per litre where the size is parseable) | Validates the PVM math on real data |

**Loading rules:**
- `causal_data.csv` is 696 MB / ~36M rows. Stream it in chunks and keep only beverage `PRODUCT_ID`s before loading.
- Other tables load whole. `transaction_data` is 2.6M rows, ~140 MB.
- Raw files live in `data/raw/dunnhumby/` (git-ignored). The README credits dunnhumby as the source and links to its Source Files page; the data is not redistributed in the repo.

---

## 7. BI layer (`bi` schema) and Power BI

### 7.1 Views for Power BI
- `bi.fact_sales`: `fact_orders` with friendly names and `order_date`.
- `bi.dim_outlet`, `bi.dim_sku`, `bi.dim_promo`, `bi.dim_date`.
- `bi.churn_latest`: latest snapshot score per outlet with its top 3 drivers pivoted into text columns.
- `bi.churn_drivers`: long SHAP table for the latest snapshot.
- `bi.elasticity`, `bi.promo_sim_grid`, `bi.discount_caps`.
- `bi.safety_stock`, `bi.stockout_risk_latest`, `bi.forecast_vs_actual`.

### 7.2 Power Query (M)
- `pServer`, `pDatabase` text parameters, so the connection is not hard-coded.
- Source: `PostgreSQL.Database(pServer, pDatabase)`, then navigate to `bi` views.
- Transformations:
  - Set data types.
  - Map SHAP feature codes to readable driver labels via a merge with a `DriverLabels` mapping table.
  - Build a calculated `Risk Band` order column for sorting.
  - Unpivot the PVM components for the waterfall.
  - Disable load on helper queries.
- Save all M code as text in `powerbi/m/*.pq` for version control.

### 7.3 Core DAX measures (`powerbi/dax/measures.dax`)
```DAX
Net Revenue      = SUM ( fact_sales[net_revenue] )
Volume hL        = SUM ( fact_sales[volume_hl] )
NR per hL        = DIVIDE ( [Net Revenue], [Volume hL] )
Gross Margin     = [Net Revenue] - SUM ( fact_sales[cogs] )
GM %             = DIVIDE ( [Gross Margin], [Net Revenue] )
Promo Share %    = DIVIDE ( CALCULATE ( [Net Revenue], NOT ISBLANK ( fact_sales[promo_id] ) ), [Net Revenue] )
Fill Rate %      = DIVIDE ( SUM ( fact_sales[qty_delivered] ), SUM ( fact_sales[qty_ordered] ) )

NR PY            = CALCULATE ( [Net Revenue], SAMEPERIODLASTYEAR ( dim_date[date] ) )
Volume hL PY     = CALCULATE ( [Volume hL],  SAMEPERIODLASTYEAR ( dim_date[date] ) )
NR per hL PY     = DIVIDE ( [NR PY], [Volume hL PY] )

-- PVM (SKU-level, sums exactly to NR − NR PY for SKUs sold in both periods)
PVM Volume = ( [Volume hL] - [Volume hL PY] ) * [NR per hL PY]
PVM Price  = SUMX ( VALUES ( dim_sku[sku_id] ),
               [Volume hL] * ( [NR per hL] - [NR per hL PY] ) )
PVM Mix    = SUMX ( VALUES ( dim_sku[sku_id] ), [Volume hL] * [NR per hL PY] )
             - [Volume hL] * [NR per hL PY]

-- What-If (parameter table created via Modeling → New parameter)
Discount % = GENERATESERIES ( 0, 0.30, 0.01 )
Discount Value = SELECTEDVALUE ( 'Discount %'[Discount %], 0 )
Sim Volume hL  = SUMX ( VALUES ( dim_sku[tier] ),
                   [Volume hL] * POWER ( 1 - [Discount Value], [Tier Elasticity] )
                   * IF ( [Discount Value] > 0, EXP ( [Tier Promo Coef] ), 1 ) )
-- plus Sim NR, Sim GM, Δ GM vs Base, Break-even Cap (from bi.discount_caps)
```
> PVM measures must handle new/discontinued SKUs, which have a blank PY. These go into a separate "New/Discontinued" bar. Unit-test the bridge by checking that Volume + Price + Mix + Other = NR − NR PY.

### 7.4 Report pages

| Page | Audience | Visuals |
|---|---|---|
| **1. Commercial Overview** | Sales leadership | KPI cards (NR, hL, NR/hL, GM%, vs PY); PVM waterfall; NR/hL trend by tier; **High-Value At-Risk Outlets** table (churn prob, NR 90d, top 3 drivers, rep) with conditional formatting; slicers for region, channel and rep |
| **2. RGM & Promotions** | Marketing / RGM | Elasticity by tier with CI bars; promo lift by type and tier; **What-If discount slider** → simulated volume, NR and GM vs base; break-even cap reference line; promo calendar |
| **3. Supply Chain** | Supply planning | Stockout risk matrix (SKU × warehouse); safety stock vs on-hand bars; forecast vs actual line; fill rate trend; short-shipments by SKU |

Theme: one consistent colour per tier (Core, Premium, Zero) across all pages.

---

## 8. Acceptance criteria (definition of done)

| # | Criterion |
|---|---|
| A1 | `make all` (or `python -m src.pipeline`) rebuilds everything from scratch on a clean DB in < 15 min |
| A2 | Star schema loads with all FKs valid. Row counts are logged |
| A3 | Leakage test passes. Churn split is out-of-time |
| A4 | Churn XGBoost test ROC-AUC ≥ 0.85 and beats the logistic and rule baselines. PR-AUC and lift@10% are reported |
| A5 | Each outlet in `bi.churn_latest` has 3 readable drivers |
| A6 | Elasticity estimates are within ±0.2 of the planted truth for all 3 tiers |
| A7 | PVM components sum to the total ΔNR, with a tolerance under 0.01% |
| A8 | The DAX What-If result matches `ml.promo_sim_grid` for 3 sample discounts |
| A9 | Stockout flag precision and recall are reported against actual short-ships |
| A10 | The Power BI file opens and refreshes from the local Postgres. Screenshots are in `reports/` |
| A11 | README covers setup, results, limitations, and the statement that the data is simulated |
| A12 | `config/calibration.json` exists and the generator reads it. EDA shows synthetic vs dunnhumby distribution shapes side by side |
| A13 | dunnhumby real-data churn AUC, soft-drink elasticity (with CI) and display/mailer lift are reported in `docs/05_RESULTS.md`, clearly labelled as real grocery data |

---

## 9. Compute budget: can the laptop handle it? (measured 2026-12-16)

**Machine:** HP Pavilion Plus 14.
- CPU: Intel i5-12500H, 12 cores / 16 threads.
- RAM: 16 GB, but only ~3–4 GB is usually free with everyday apps open.
- Storage: NVMe SSD. D: has 210 GB free; **C: has only 13 GB free**.
- GPU: Intel Iris Xe only, so there is no CUDA. XGBoost runs on CPU, which is fine at this size.
- Docker's data disk is already on D: (`D:\Docker\DockerDesktopWSL`). ✅

**Benchmark at full planned scale** (venv: xgboost 3.4.1, shap 0.54.1, scikit-learn 1.10, statsmodels 0.15, pandas 3.1.2):

| Workload | Size | Time | Python RAM |
|---|---|---|---|
| Build fact table in pandas | 2.5M order lines | 0.9 s | 0.23 GB (table itself 0.14 GB) |
| Write Parquet | 2.5M rows | 1.8 s | 34 MB on disk |
| Order rollup + LAG gaps + rolling basket | 2.5M → ~600k orders | 8.4 s | 0.44 GB |
| One XGBoost fit | 66k rows × 35 features | 16 s | 0.53 GB |
| Hyper-parameter search | 30 configs × 5 folds = 150 fits | **7.3 min** | < 0.6 GB |
| SHAP TreeExplainer | all 66k rows | 5.9 s | 0.17 GB |
| Log-log OLS with fixed effects | 25k rows | 0.9 s | 0.24 GB |

**Verdict: the laptop is enough. Cloud training is not needed.** The whole project needs under 1 GB of RAM in Python. The slowest step, the hyper-parameter search, takes about 7 minutes and runs once.

**Rules to keep it smooth:**
1. Cap Docker/WSL memory. Create `C:\Users\HP\.wslconfig` with `[wsl2]` and `memory=3GB` and `processors=6`. Postgres for this project needs well under 1 GB.
2. Don't run the model training and Power BI Desktop at the same time. Power BI can use 1–2 GB. Close browser tabs when refreshing the report.
3. Keep `n_iter ≤ 30` for tuning and use early stopping. Run the search once and save the best parameters to `config/models.yaml`. Day-to-day pipeline runs then refit only once, which takes about 20 s.
4. Never load a large CSV (e.g. a 700 MB file) all at once. Read it in chunks and filter early, or use DuckDB.
5. Keep all data, caches and the venv on D: because C: has only 13 GB free.

**Optional cloud fallback** (only if something grows 10×): Kaggle Notebooks offers free CPU/GPU, ~30 GB RAM and a weekly GPU quota. Google Colab is free too. Push the feature table as Parquet (~5 MB), tune there, and copy back the best parameters. Everything else stays local.
