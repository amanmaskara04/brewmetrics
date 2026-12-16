# BrewMetrics: B2B Churn & Revenue Growth Management Analytics

**Python · PostgreSQL · SQL (CTEs, window functions) · XGBoost · SHAP · statsmodels · Power BI (DAX, Power Query M, TMDL/PBIR) · Streamlit · Plotly**

> **Live interactive app: [brewmetrics-analytics.streamlit.app](https://brewmetrics-analytics.streamlit.app/)** · **Power BI:** [screenshots below](#power-bi-dashboard) and the full `.pbip` project in [`powerbi/`](powerbi/)

![BrewMetrics web app: overview](docs/img/app_overview.png)

This is an end-to-end growth-analytics project for **B2B beverage distribution**. NorthBrew Co., a fictional brewer, sells Core, Premium and Zero-Alcohol beers to 3,000 bars, restaurants, supermarkets, convenience stores and liquor stores over two years (1.07M order lines). One analytics stack answers four teams' questions:

| Team | Question | Solution | Headline result |
|---|---|---|---|
| **Sales** | Which valuable outlets will stop ordering in the next 30 days, and why? | XGBoost churn model on SQL-built RFM/trend features, with SHAP drivers per outlet | **ROC-AUC 0.927** on an out-of-time test set; top-10% lift 7.7×; 45 high-value outlets flagged for sales outreach |
| **Marketing / RGM** | How price-sensitive is each tier? What is the promo lift? Which discount still protects margin? | Log-log OLS with fixed effects, plus a discount-simulation grid | Core −1.82, Premium −1.10, Zero −2.09; break-even discount caps 19% / 11% / 34% |
| **Supply chain** | Which SKUs will stock out before the weekend? | Safety stock `Z·σ·√LT`, 4-week rolling forecast, Thursday stockout flag | Daily WAPE 0.34 vs 0.41 naive; 98% of weekend shortfalls flagged in advance |
| **Executives** | What drove net-revenue growth? | NR/hL and a Price-Volume-Mix bridge in Power BI | Exact PVM reconciliation at SKU level |

> **Data honesty note (hybrid design)**
> - The B2B beverage data is **simulated** by a seeded generator ([src/generate/generator.py](src/generate/generator.py)). The generator plants known truths (elasticities, promo lift, churn mechanisms), so every model can be **checked against ground truth**.
> - Order cadence, basket dispersion, promo depth and churn dynamics are **calibrated on real data** from [dunnhumby *The Complete Journey*](https://www.dunnhumby.com/source-files/): 2.6M grocery transactions from 2,500 households.
> - The same churn and elasticity methods are also **run on the real dunnhumby data**. Those results are reported separately and labelled as grocery households, not B2B outlets.
> - No real company's data is used. dunnhumby data is not redistributed here; download it from the source.

---

## Architecture

```
dunnhumby (real) ──calibrate──▶ config/calibration.json
                                     │
Seeded B2B generator ──▶ PostgreSQL star schema (dw) ──▶ SQL feature layer (feat: CTEs, LAG, NTILE, rolling windows)
                                                          │
          Python models: XGBoost + SHAP · log-log OLS · discount simulator · safety stock  ──▶ ml.*
                                                          │
                                            bi.* views ──▶ Power BI (4 pages, Import mode)
dunnhumby (real) ──DuckDB SQL──▶ same churn & elasticity methods ──▶ dh.*  (real-data validation)
```

| Schema | Contents |
|---|---|
| `dw` | Star schema: `fact_orders`, `fact_inventory_daily`, `dim_outlets`, `dim_skus`, `dim_promotions`, `dim_date`, `dim_warehouses` ([sql/10_dw_tables.sql](sql/10_dw_tables.sql)) |
| `feat` | Feature views: order intervals (LAG), snapshot features (90/60/30-day windows, rolling basket), RFM (NTILE), churn labels, weekly and daily demand cubes ([sql/20_feat_views.sql](sql/20_feat_views.sql)) |
| `ml` | Churn scores and drivers, elasticity, promo-sim grid, discount caps, safety stock, stockout risk |
| `bi` | Reporting views consumed by Power BI ([sql/40_bi_views.sql](sql/40_bi_views.sql)) |
| `dh` | Results of the dunnhumby real-data validation |

## Results

### 1. Outlet churn (30-day horizon)
An active outlet (≥1 order in the prior 90 days) counts as **churned** at month-end *t* if it places no order in (t, t+30]. Training uses 20 monthly snapshots with an **out-of-time** split: train ≤ Jun 2025, validation Jul–Sep 2025, test Oct–Nov 2025. The test set has 4,496 outlet-months with a 7.3% base rate.

| Model | ROC-AUC | PR-AUC | Brier | Lift @ top 10% | Capture @ top 10% |
|---|---|---|---|---|---|
| Rule: days since last order | 0.892 | 0.685 | – | 7.31 | 73.0% |
| Logistic regression | 0.918 | 0.726 | 0.034 | 7.62 | 76.1% |
| **XGBoost** | **0.927** | **0.743** | **0.032** | **7.65** | **76.4%** |

- Each scored outlet gets its **top-3 SHAP drivers in plain words**, for example "No order for 25 days (6.0x usual gap)" or "Basket 60% below normal".
- The Dec-2025 scoring snapshot flags **45 high-value outlets** (risk ≥ 10% and top half by revenue) for sales outreach.
- Figures: [SHAP beeswarm](reports/figures/churn_shap_beeswarm.png) · [calibration](reports/figures/churn_calibration.png)

### 2. Price elasticity & promo lift (log-log OLS)
The regression is fitted on a weekly SKU × channel × region cube (94k cells, R² 0.77). It has a price slope and promo slope per tier, and fixed effects for SKU, channel, region, month and tier-season. Standard errors are clustered by SKU.

| Tier | Estimated elasticity (95% CI) | Planted truth | Promo lift (est. / truth) |
|---|---|---|---|
| Core | −1.82 (−1.88, −1.76) | −1.8 | 16.2% / 15% |
| Premium | −1.10 (−1.21, −0.98) | −1.1 | 9.6% / 8% |
| Zero-Alcohol | −2.09 (−2.28, −1.90) | −2.3 | 29.9% / 25% |

Core and Premium recover the truth within their CIs. Zero-Alcohol is biased toward zero: it has the smallest volume and the strongest promo/seasonality confounding. That miss is reported, not tuned away. [Binned fit plot](reports/figures/elasticity_bins.png)

**Discount simulator.** Volume multiplier = `(1−d)^β · (1+lift)`, and gross margin = `V·[P(1−d) − C]`.

| Tier | GM-maximising discount | Break-even discount cap |
|---|---|---|
| Core | 5% | 19% |
| Premium | 5% | 11% |
| Zero-Alcohol | 6% | 34% |

### 3. Supply chain: safety stock & weekend stockout radar
- Safety stock is `SS = Z·σ_d·√LT` with Z = 1.65 (95% service level). A combined form adds lead-time variability: `Z·√(LT·σ_d² + d̄²·σ_LT²)`. Reorder point = `d̄·LT + SS`.
- The forecast is the mean of the same weekday over the prior 4 weeks. Daily WAPE is **0.34 vs 0.41 for a naive forecast** (weekly: 0.18 vs 0.19).
- The Thursday check flags any SKU-warehouse where `on hand + inbound < Fri–Sun forecast + SS`. It catches **98% of actual weekend shortfalls**, at 37% precision: a deliberately recall-first alert.

### 4. Real-data validation (dunnhumby: grocery households, not B2B outlets)

| Check | Result |
|---|---|
| Household 30-day churn, XGBoost (same pipeline, DuckDB SQL features) | ROC-AUC **0.866**, vs 0.859 logistic and 0.789 rule; lift @ top 10% 3.8× |
| Soft-drink elasticity, national brands | −1.54 (−1.70, −1.39); display +17%, mailer +42% |
| Soft-drink elasticity, private label | −0.65 (−0.95, −0.34) |
| Beer elasticity, national brands | −1.17 (−1.60, −0.73) |
| Price-Volume-Mix bridge, soft drinks Y1→Y2 | Components sum exactly to the revenue change |

## Power BI dashboard
The report is stored as a **Power BI Project** (PBIP): a TMDL semantic model and a PBIR report, generated by [powerbi/build_pbip.py](powerbi/build_pbip.py) and checked against Microsoft's published JSON schemas by [powerbi/validate_pbir.py](powerbi/validate_pbir.py). It is plain text, so every measure and visual is reviewable in Git.

The report uses a light **BrewMetrics** theme (`BrewMetricsLight.json`) that shares its palette with the web app: indigo for Core, orange for Premium, teal for Zero-Alcohol, plus reserved green / amber / red status colours.

| Page | Contents |
|---|---|
| **1 · Commercial overview** | 6 KPI cards · stacked **area** of net revenue by tier · **PVM waterfall** vs FY2024 · channel **donut** · channel × tier **matrix** · brand growth · NR/hL vs prior year |
| **2 · Outlet churn radar** | Scored outlets, average risk, high-value at-risk count, revenue at risk · risk-vs-value **scatter** coloured by risk band · revenue-at-risk **treemap** (channel → region) · risk-band donut · SHAP driver bars · **sales outreach list** with plain-language reasons |
| **3 · Pricing & promotions** | **What-If discount slider** driving simulated volume, NR and GM · **gauge** of discount vs break-even cap · GM change by discount depth per tier · estimated vs planted elasticity and promo lift · discount caps · **ribbon** of revenue by promo mechanic |
| **4 · Supply chain** | Fill rate, weekend alerts, shortfall units, safety stock, forecast vs naive WAPE · fill-rate **gauge** vs 98% target · weekly forecast vs actual · pre-weekend alert table · safety-stock **treemap** · weekly fill rate |

- 59 DAX measures, including time intelligence, a SKU-level PVM decomposition (`SUMX` over SKUs), and the What-If simulation. All are listed in [powerbi/dax/measures.dax](powerbi/dax/measures.dax).
- 54 visuals of 15 types; the Power Query M for every table is in [powerbi/m/](powerbi/m/).

| 1 · Commercial overview | 2 · Outlet churn radar |
|---|---|
| ![Power BI page 1](docs/img/powerbi_1_commercial.png) | ![Power BI page 2](docs/img/powerbi_2_churn.png) |
| **3 · Pricing & promotions** | **4 · Supply chain** |
| ![Power BI page 3](docs/img/powerbi_3_pricing.png) | ![Power BI page 4](docs/img/powerbi_4_supply.png) |

## Interactive web app (Streamlit)
The same results are served as a public, light-themed Streamlit app ([app/](app/)), so anyone can explore them without Power BI or a login. It is built like a product analytics dashboard: top navigation, a **3M / 6M / 12M / 24M** period selector kept in the URL (`?period=6M`, so views can be shared), a **Filters** popover that persists across pages, promo **annotations**, **Reset**, and an **Insights** panel with plain-language take-aways. Every chart sits in a card with a ⋮ menu (definition, CSV download, data preview), and every section shows the **SQL** view it comes from and an **Export** button.

| Page | What you can do |
|---|---|
| **Overview** | KPI cards with sparklines and deltas vs the prior period · net revenue by tier ($ or % share) · exact **PVM bridge** · weekday × month delivery heatmap · channel donut · top-outlet table with chips, trend sparklines and **View** buttons that open an outlet profile · brand growth · channel scorecard |
| **Outlets** | Search plus Healthy / Needs attention / At risk / Churned chips · **box-select** on the risk-vs-value bubble chart filters the outlet book · "gone quiet" list · revenue at risk by sales rep (click to filter) · channel × region heat · every outlet opens a profile with monthly revenue and its SHAP churn drivers |
| **Revenue growth** | Trade spend, trade rate and promo depth · price waterfall · channel → tier → base/promo **Sankey** · **What-If discount simulator** (gauge vs break-even cap, live volume / NR / GM, editable elasticity and COGS) · elasticity CIs vs planted truth · promo calendar |
| **Supply chain** | Fill-rate gauge vs target · tightest lines before the weekend (bullet chart) · **safety-stock calculator** with cost-of-service curve · treemap · forecast vs actual with a naive baseline · back-test · alert list |
| **Model lab** | Churn model: threshold slider driving ROC / PR / confusion matrix, global SHAP, gains, calibration, baselines · Real-data validation on dunnhumby |
| **Power BI** | Screenshots of all 4 report pages, the semantic-model diagram, and a browser for every DAX measure, read live from `build_pbip.py` |
| **About** | Pipeline, models, data-honesty note and a short guide |

The app reads small pre-aggregated parquet files in `app/data/` (1.4 MB, exported by `python -m src.export_app_data`), so it runs on Streamlit Community Cloud's free tier without a database. Run it locally with `streamlit run app/streamlit_app.py`.

| Outlets | Revenue growth |
|---|---|
| ![Outlets](docs/img/app_outlets.png) | ![Revenue growth](docs/img/app_pricing.png) |
| **Supply chain** | |
| ![Supply chain](docs/img/app_supply.png) | |

## How to run
Requirements: Python 3.12, Docker, and Power BI Desktop (Windows). Runtime is about 2 minutes on a laptop. Threads are capped at 4 and processes run at below-normal priority.

```powershell
py -3.12 -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env               # set a password
docker compose up -d                 # PostgreSQL 16 (1 GB memory cap)
python -m src.pipeline --skip-dh     # generate → load → SQL features → models → bi views
# optional real-data validation: download dunnhumby "The Complete Journey" into data/raw/dunnhumby/, then
python -m src.pipeline               # includes calibration + dunnhumby validation
pytest -q                            # data-quality, leakage, PVM and discount-cap tests
python powerbi/build_pbip.py         # regenerate the Power BI project
```
Open `powerbi/RGM_Simulator.pbip` in Power BI Desktop and click **Refresh**. For credentials, choose **Database** and enter the `PGUSER`/`PGPASSWORD` from `.env`; accept the unencrypted local connection.

## Publishing
- **Streamlit:** on share.streamlit.io, create an app from this repo with main file `app/streamlit_app.py` (Python 3.12). Dependencies come from `app/requirements.txt`.
- **Power BI:** *Publish to web* needs a Power BI work/school licence with the tenant setting enabled. With one: **Home → Publish**, then in the service **File → Embed report → Publish to web**. Without one, anyone can open `powerbi/RGM_Simulator.pbip` in the free Power BI Desktop.

## Repository layout
```
config/            generator.yaml (planted truths, seasonality, churn settings) · calibration.json (from dunnhumby)
sql/               star schema DDL · indexes · feature views · BI views
src/generate/      seeded day-by-day B2B simulator (orders, promos, inventory, churn states)
src/load/          COPY loader into PostgreSQL
src/models/        churn.py · elasticity.py · promo_sim.py · inventory.py
src/dunnhumby/     calibrate.py · validate.py (DuckDB)
src/pipeline.py    one-command orchestration
powerbi/           PBIP project · build & schema-validation scripts · DAX · M
app/               Streamlit app (7 pages, views/) · shared UI kit (lib.py) · pre-aggregated parquet
reports/           JSON results and figures
tests/             pytest suite
docs/              research notes · technical spec · implementation plan
```

## Documentation
| Doc | Contents |
|---|---|
| [docs/01_RESEARCH_NOTES.md](docs/01_RESEARCH_NOTES.md) | Domain research, methods, design decisions, sources |
| [docs/02_TECHNICAL_SPEC.md](docs/02_TECHNICAL_SPEC.md) | Architecture, generator, DDL, features, models, Power BI, acceptance criteria |
| [docs/03_IMPLEMENTATION_PLAN.md](docs/03_IMPLEMENTATION_PLAN.md) | Environment, phases, risks, résumé-evidence map |

## Data credit
dunnhumby, *The Complete Journey* (source files at dunnhumby.com). It is used for calibration and validation only and is not redistributed.
