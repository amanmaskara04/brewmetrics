# 03 — Implementation Plan

> A step-by-step build order with environment setup, tasks, checkpoints and risks.
> The full design is in [02_TECHNICAL_SPEC.md](02_TECHNICAL_SPEC.md).

---

## 0. Environment (everything on D:)

| Tool | Status on this machine | Plan |
|---|---|---|
| Python 3.12 | ✅ `D:\tools\Python312\python.exe` (3.12.10) | Create venv at `D:\B2B\.venv`. **Don't use** the default `python` (3.15 at C:\Python315): XGBoost, SHAP and statsmodels wheels may not exist for it yet |
| pip cache | — | `setx PIP_CACHE_DIR D:\cache\pip` |
| Docker | ✅ `D:\tools\Docker` (29.8.1) | Run PostgreSQL 16 in a container. Bind-mount data to `D:\B2B\.pgdata` or use a named volume. Check where Docker Desktop's WSL disk image lives (Settings → Resources → Disk image location) and make sure it is on D: |
| PostgreSQL client | ❌ no `psql` | Use `docker exec -it b2b-pg psql ...`. No host install needed |
| Git | ✅ | `git init` in `D:\B2B` |
| VS Code | ✅ `D:\VS CODE` | Python, Jupyter and SQLTools extensions |
| Power BI Desktop | ❌ not installed | Use the **.exe installer** (not the Microsoft Store version, which can only go to C:) and choose `D:\Apps\PowerBIDesktop`. ⚠️ **Confirm with the user before installing**: some components may still go to C:. Windows only, which is fine here |

**Setup commands (PowerShell):**
```powershell
cd D:\B2B
& D:\tools\Python312\python.exe -m venv .venv
.\.venv\Scripts\Activate.ps1
$env:PIP_CACHE_DIR = "D:\cache\pip"
pip install -r requirements.txt
docker compose up -d          # starts postgres:16 on localhost:5432
```

**`requirements.txt` (initial):**
```
numpy
pandas
pyarrow
pyyaml
python-dotenv
sqlalchemy>=2
psycopg[binary]>=3
scikit-learn
xgboost>=3
shap
statsmodels
matplotlib
seaborn
jupyter
pytest
```

---

## 1. Repository layout

```
D:\B2B
├── README.md
├── docs/                     01 research · 02 spec · 03 plan · 04 data dictionary · 05 results
├── docker-compose.yml        postgres:16, env from .env
├── .env.example              PGHOST, PGPORT, PGUSER, PGPASSWORD, PGDATABASE
├── .gitignore                .venv, data/raw, .pgdata, *.pbix backups, .env
├── requirements.txt
├── config/
│   ├── generator.yaml        scale, seeds, planted truths, noise levels
│   └── models.yaml           snapshot dates, splits, Z, hyper-param search space
├── sql/
│   ├── 00_schemas.sql
│   ├── 10_dw_tables.sql      star schema DDL + indexes
│   ├── 20_feat_views.sql     CTE/window-function features
│   ├── 30_ml_tables.sql      output table DDL
│   └── 40_bi_views.sql       Power BI views
├── src/
│   ├── config.py             load yaml/.env
│   ├── db.py                 SQLAlchemy engine, run_sql_file()
│   ├── generate/             outlets.py, skus.py, promotions.py, demand.py, churn.py, inventory.py, main.py
│   ├── load/load_dw.py       CSV → dw.* (COPY for speed)
│   ├── models/               churn.py, explain.py, elasticity.py, promo_sim.py, inventory.py
│   ├── dunnhumby/            load.py, calibrate.py, validate_churn.py, validate_elasticity.py
│   └── pipeline.py           runs everything end-to-end
├── notebooks/                01_eda · 02_churn · 03_elasticity · 04_inventory (storytelling only)
├── powerbi/
│   ├── RGM_Simulator.pbix
│   ├── dax/measures.dax
│   ├── m/*.pq
│   └── theme.json
├── reports/figures/          SHAP plots, calibration, elasticity, dashboard screenshots
├── tests/                    test_generator, test_leakage, test_pvm, test_promo_sim, test_safety_stock
└── data/raw/  data/processed/   (git-ignored)
```

---

## 2. Phases

### Phase 1: Foundation (day 1)
- [ ] `git init`, `.gitignore`, venv, `requirements.txt`, `docker-compose.yml`, `.env`
- [ ] `src/db.py` with a connection test
- [ ] `sql/00_schemas.sql` and `sql/10_dw_tables.sql` applied
- **Checkpoint:** `python -m src.db --ping` prints the Postgres version. `\dt dw.*` shows 6 tables.

### Phase 2a: dunnhumby load and calibration (days 2–3)
- [x] Download the official zip (135 MB) → `data/raw/dunnhumby/` *(done 2026-12-16)*
- [ ] `src/dunnhumby/load.py`: load `dh.*` tables; stream `causal_data` in chunks, keeping only beverage products
- [ ] `src/dunnhumby/calibrate.py`: measure the spec §3.0 distributions → `config/calibration.json`
- [ ] Notebook `00_dunnhumby_eda.ipynb`: gap distributions, discount depth, pre-silence decay curves
- **Checkpoint:** `calibration.json` has all §3.0 fields, each with a source note.

### Phase 2b: Synthetic data generator (days 4–6), *the most important phase*
- [ ] `generator.yaml` with every parameter from spec §3. Noise and shape parameters are read from `calibration.json`
- [ ] Dimensions: outlets, SKUs (with hL conversion), promotions calendar, dates
- [ ] Order simulation: channel cadence, seasonality, weekday factor, price wobble, promos, Poisson qty
- [ ] Health and churn process: decline phase, abrupt churn, recovery, service-driven hazard, reactivation
- [ ] Inventory simulation: reorder policy, stochastic lead time, short-shipments fed back into `qty_delivered`
- [ ] Write CSVs and `ground_truth.json`
- [ ] `tests/test_generator.py`: reproducible with a fixed seed; churn rate 5–15% per month; hL math; no orders after churn date (unless reactivated)
- **Checkpoint:** EDA notebook shows sensible seasonality, a weekend peak, tier mix (~60% Core / 30% Premium / 10% Zero by hL), monthly churn rate and fill rate ~95–98%.

### Phase 3: Load and SQL features (days 5–6)
- [ ] `load_dw.py` uses Postgres `COPY`. Validate row counts and FKs
- [ ] `20_feat_views.sql`: `outlet_orders`, `order_intervals` (LAG), rolling windows, `outlet_snapshot_features` (CTE chain), `outlet_rfm` (NTILE), `churn_labels`, `weekly_sku_demand`, `daily_sku_demand`
- [ ] For large views, use a materialized view with `REFRESH`
- [ ] `tests/test_leakage.py`
- **Checkpoint:** Feature table has ~3,000 outlets × ~20 snapshots. Label rate matches the generator.

### Phase 4: Churn model and SHAP (days 7–9)
- [ ] Baselines: rule-based and logistic regression
- [ ] XGBoost with TimeSeriesSplit random search. Early stopping on the validation set
- [ ] Test metrics: ROC-AUC, PR-AUC, lift@10%, calibration. Save figures
- [ ] SHAP: global importance and beeswarm; per-outlet top 3 drivers mapped to plain-English text
- [ ] Write `ml.churn_scores`, `ml.churn_shap_long`, `ml.model_metrics`
- [ ] Ground-truth recovery report
- **Checkpoint:** Test AUC ≥ 0.85. If it is much higher (> 0.95), the generator is too clean: raise the noise. If lower, check the features before touching the model.

### Phase 5: Elasticity, promo simulation and inventory (days 10–12)
- [ ] Log-log OLS with tier interactions and fixed effects. Compare to the planted β
- [ ] Discount grid, GM-max and break-even caps. `tests/test_promo_sim.py`
- [ ] Rolling forecast with backtest MAPE; SS, SS_combined, ROP; Thursday stockout flags; precision and recall
- **Checkpoint:** All `ml.*` tables populated. Elasticity within ±0.2 of truth.

### Phase 5b: Real-data validation on dunnhumby (days +2)
- [ ] Household churn: same feature SQL and same XGBoost/SHAP code on `dh.*` → `dh.churn_metrics`
- [ ] Soft-drink log-log elasticity with display/mailer/loyalty-discount lift; national vs private-label contrast; beer attempt documented
- [ ] Real PVM bridge on soft drinks
- **Checkpoint:** Real results written to `docs/05_RESULTS.md` with honest labels (A13).

### Phase 6: BI views and Power BI (days 13–16)
- [ ] `40_bi_views.sql`
- [ ] Install Power BI Desktop on D:. Installer: `D:\Apps\_installers\PBIDesktopSetup_x64.exe`. Command: `-passive -norestart ACCEPT_EULA=1 INSTALLLOCATION="D:\Apps\PowerBIDesktop"`. Needs admin (UAC prompt)
- [ ] Power Query: parameters, connection, types, driver-label merge, PVM unpivot
- [ ] Model: star relationships (single direction), mark the date table
- [ ] DAX measures (spec §7.3) and what-if parameter
- [ ] 3 pages, theme, tooltips, drill-through from at-risk outlet to outlet detail
- [ ] Reconcile: Power BI NR/hL and PVM vs a SQL check query; What-If vs `ml.promo_sim_grid`
- **Checkpoint:** Acceptance criteria A7, A8 and A10 pass.

### Phase 7: Pipeline, docs and polish (days 17–18)
- [ ] `src/pipeline.py` with an end-to-end rebuild (A1)
- [ ] `docs/04_DATA_DICTIONARY.md` and `docs/05_RESULTS.md` (metrics, plots, business insights)
- [ ] README: screenshots, results table, limitations, "simulated data" statement
- [ ] Final résumé bullets updated with the **actual** numbers achieved

---

## 3. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Synthetic data too clean → AUC 0.99 that nobody believes | Credibility | Noise settings in config (abrupt churn, recoveries, pauses). Report baselines alongside XGBoost |
| Data leakage in snapshot features | Inflated AUC | Strict `<= snapshot` filters, leakage test, out-of-time split |
| Python 3.15 on PATH | Package install failures | Always use the `.venv` built from 3.12 |
| SHAP/XGBoost version mismatch | SHAP crashes | Pin working versions. Fallback: `booster.predict(dmatrix, pred_contribs=True)` |
| Feature views slow on ~2M rows | Long refresh | Indexes, materialized views, pre-aggregate to outlet-order grain |
| PVM breaks for new/discontinued SKUs | Bridge doesn't sum | Separate "New/Discontinued" bucket. Unit test |
| Power BI installs to C: | Violates D:-only rule | .exe installer with custom path. Ask the user first |
| Elasticity biased by collinearity between promo and price | Wrong β | Exogenous non-promo price wobble in the generator. Report CIs |

---

## 4. Mapping résumé claims → evidence

| Résumé claim | Evidence in repo |
|---|---|
| Star schema in PostgreSQL (Fact_Orders, Dim_Outlets, Dim_SKUs, Dim_Promotions) | `sql/10_dw_tables.sql`, ER diagram in README |
| CTEs and window functions (LAG, NTILE, rolling aggregates) for RFM, intervals and promo ratios | `sql/20_feat_views.sql` |
| XGBoost 30-day churn, ~0.85+ ROC-AUC | `src/models/churn.py`, `ml.model_metrics`, `docs/05_RESULTS.md` |
| SHAP outlet-level drivers for sales outreach | `ml.churn_shap_long`, `bi.churn_latest`, Page 1 table |
| Log-log OLS elasticity across Core/Premium/Zero, promo lift | `src/models/elasticity.py`, `ml.elasticity` |
| SKU safety stock Z·σ·√LT and 4-week rolling forecast, weekend stockout flags | `src/models/inventory.py`, `ml.safety_stock`, `ml.stockout_risk` |
| 3-page Power BI on SQL views and ML tables | `powerbi/RGM_Simulator.pbix`, screenshots |
| DAX and M: NR/hL, PVM, What-If | `powerbi/dax/measures.dax`, `powerbi/m/*.pq` |
| Margin-protecting discount caps | `ml.discount_caps`, Page 2 |

> Rule: only put a number on the résumé after it appears in `docs/05_RESULTS.md`.

---

## 5. Decisions

| # | Decision | Status |
|---|---|---|
| 1 | Install Power BI Desktop (.exe) to `D:\Apps\PowerBIDesktop` | ✅ Approved 2026-12-16 (do it in Phase 6) |
| 2 | Scale: 3,000 outlets × 2 years (~2.5M lines) | ✅ Approved. The laptop handles it (see spec §9) |
| 3 | Public GitHub portfolio repo | ✅ Approved. Create it at the end of Phase 1 |
| 4 | Primary dataset | ✅ **Hybrid** (2026-12-16): synthetic B2B as the main data; dunnhumby for calibration and real-data validation (research §2, spec §3.0 and §6.5) |
| 5 | Optional extras: survival analysis, Streamlit demo, Optuna | Later |

**Environment ready (2026-12-16):**
- Postgres 16.16 is running in Docker as `b2b-pg`; Python connects to it.
- Power BI Desktop 2.161.732.0 is installed at `D:\Apps\PowerBIDesktop`.
- Git repo initialised (no commits yet).
- `config/calibration.json` was produced from dunnhumby.
- `config/generator.yaml` is a draft.

**Also done:** venv at `D:\B2B\.venv` (Python 3.12.10, xgboost 3.4.1, shap 0.54.1, scikit-learn 1.10, statsmodels 0.15, pandas 3.1.2). dunnhumby raw files are in `data/raw/dunnhumby/`.
