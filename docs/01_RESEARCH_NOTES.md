# 01 — Research Notes

> Background research behind the design choices in the B2B Retail Churn & RGM Simulator.
> Each section ends with the **decision** taken for this project.
> Date of research: 2026-12-16.

---

## 1. Business domain: B2B beverage distribution & RGM

**How the business works.** A brewer or beverage company sells to **outlets**, not to consumers:
- **On-premise**: bars, pubs, restaurants, hotels. They buy kegs and bottles, often weekly.
- **Off-premise**: supermarkets, convenience stores, kiosks, liquor stores. They buy cases of cans and bottles.

Outlets order on a regular rhythm, often through sales reps or a B2B ordering app. Orders peak before weekends. Delivery comes from a regional warehouse with a set lead time.

**Revenue Growth Management (RGM)** is the CPG discipline that grows net revenue through five levers:
1. **Pricing**: list price and price ladders across tiers.
2. **Promotions**: trade promotions, temporary price reductions (TPR), volume deals.
3. **Mix**: moving volume toward premium SKUs and pack sizes.
4. **Trade terms**: discounts and rebates given to outlets.
5. **Assortment**: which SKUs each outlet carries.

**Industry KPIs used in this project:**

| KPI | Definition | Why it matters |
|---|---|---|
| Volume (hL) | Liquid volume sold in hectolitres (1 hL = 100 L) | Brewers report volume in hL, not in cases |
| Net Revenue (NR) | Gross revenue − discounts − promo spend | The "real" top line |
| **NR/hL** | Net Revenue ÷ Volume hL | The headline RGM KPI. It captures price and mix in one number. Brewers report revenue as hectolitres × revenue per hectolitre |
| Gross Margin (GM) | NR − COGS | Shows whether promotions destroy value |
| PVM bridge | Splits the ΔNR between two periods into Price, Volume and Mix effects | Standard way to explain growth to executives |
| Fill rate | Delivered qty ÷ ordered qty | A supply chain KPI; stockouts frustrate outlets and can drive churn |

Heineken, for example, reports organic net revenue growth split into **volume** and **price/mix**, alongside NR per hectolitre.

**Decision:** Model a fictional brewer ("NorthBrew Co."). It is fictional to avoid using any real company's name or branding. It sells three tiers: **Core, Premium and Zero-Alcohol**. NR/hL, PVM and GM% are the headline measures.

---

## 2. Data source: is there a public dataset?

Searched Kaggle and other open data sources for B2B beverage data with outlets, SKUs and promotions:

| Candidate | What it has | What it lacks |
|---|---|---|
| Kaggle "Refreshment Sales" (yiorgos1973) | shop, brand, container, qty, sales (~6.3k rows) | No promotions or SKU master; too small for churn |
| Kaggle "Retail Sales of Alcohol & Liquor" | Monthly item-level warehouse and retail movement (~307k rows) | No outlets, no order-level grain, no promotions |
| Kaggle "4Ps of Marketing Impact on Supply Chain" | Promotion and discount effects | Synthetic, not beverage, no outlet history |

### 2.1 dunnhumby "The Complete Journey": checked in detail (2026-12-16)

The official zip was downloaded (135 MB) from dunnhumby's Source Files page; no form or registration was needed. It was then profiled locally in `data/raw/dunnhumby/`.

| Claim / question | Verified result |
|---|---|
| Size | ✅ 2,595,732 transaction rows · 2,500 households · 582 stores · 92k products · **102 weeks** (711 days), not 104 |
| Who are the customers? | ⚠️ **Households (B2C consumers)** who are frequent shoppers at one grocery retailer. They are not businesses or outlets |
| Demographics | ⚠️ Only **801 of 2,500** households. These are consumer attributes (age, income, kids), not business attributes |
| Prices and discounts | ✅ Real. The user guide gives formulas: loyalty price = (sales_value − retail_disc − coupon_match_disc)/qty; shelf price = (sales_value − coupon_match_disc)/qty. ~50% of all rows carry a loyalty discount |
| Promotions | ✅ 30 campaigns (Type A/B/C), coupons and redemptions, plus `causal_data` (in-store display and mailer by product × store × week). That file is 696 MB, so it must be read in chunks |
| Beer volume | ⚠️ `BEERS/ALES` = 795 products but only **17,810 rows (0.69%)**, $147k in sales. The median beer-buying household made only 4 beer baskets in 2 years |
| Beer promotions | ❌ Only **0.4%** of beer rows have a discount, and price variation is tiny (CV 0.05). That is not enough to estimate beer price elasticity |
| Zero-Alcohol tier | ❌ 20 products, **209 rows from 53 households** in total. Too small for any model |
| Soft drinks | ✅ 117,532 rows, 2,405 households, 65% discounted, price CV 0.21. Very good for elasticity and promo lift |
| Litres per pack | ✅ Parseable from `CURR_SIZE_OF_PRODUCT` (e.g. "6/12 OZ", "18PK 12 OZ") → hL |
| Churn signal | ✅ Monthly "no visit in next 30 days" rate among active households ≈ **14.9%** (range 12.9–19.4%). Median gap between visits is 3 days |
| COGS / margin, warehouse stock, lead times | ❌ Not in the data. These would have to be synthesised |
| Kaggle mirror (Baselight page) | ❌ The Baselight page is dead: the service shut down in July 2026. The official dunnhumby link works |
| Mendeley DOI 10.17632/7myy93ym6k.1 | ✅ Exists. It is a third-party re-upload (CC BY 4.0), not published by dunnhumby |

**Assessment:**
- Dunnhumby is excellent *real* data for **grocery retail**: household churn, soft-drink elasticity, and display/mailer/coupon lift.
- It does **not** support the B2B beverage story as written:
  - the customers are households, not outlets;
  - beer has almost no promotions;
  - Zero-Alcohol is basically absent;
  - there is no margin or inventory data.
- Assigning random "Pub/Bar" labels to households would be invented data that the model cannot learn from, and an interviewer who knows the dataset would spot it.

**Conclusion:** No public dataset contains outlet-level order history, a SKU master, a promotion calendar and inventory data all together.

**Decision (approved 2026-12-16): HYBRID.**
1. **Main data: a parameterised synthetic B2B generator in Python.** All résumé bullets (outlets, Core/Premium/Zero tiers, NR/hL, inventory) stay true.
2. **dunnhumby is used for two things:**
   - **(a) Calibration.** Real patterns are measured and fed into the generator: gaps between purchases, discount depth and how often discounts happen, the promo-vs-regular price gap, the basket-size distribution, and how activity decays before a customer goes silent.
   - **(b) Real-data validation.** The *same* churn and elasticity code runs on real dunnhumby households and soft drinks. This shows the methods work outside the simulator.
   - Dunnhumby is never relabelled as B2B outlets.

The synthetic generator also has an analytical benefit: the generator plants **known ground-truth** effects, such as true elasticities, true promo lift and true churn drivers. We can then *prove* the models recover them, which is a stronger story than "I got a high AUC."

> ⚠️ Honesty note: The final README and résumé must say the B2B data is **simulated / modelled on B2B beverage distribution**, calibrated on dunnhumby. Real-data results must be labelled as **dunnhumby grocery households / soft drinks**. The project framing ("Simulator") already does this.
>
> Possible extra résumé line once results exist: *"Validated churn and elasticity pipelines on real dunnhumby Complete Journey data (2.6M transactions, 2,500 households): household churn ROC-AUC = X; soft-drink price elasticity = Y."*

---

## 3. Churn in a non-contractual B2B setting

**Problem:** Outlets never "cancel." They just stop ordering. Churn therefore has to be **defined** with an inactivity window.

Findings:
- Window-based labels are standard. One B2B study labels churn by consecutive future periods with no purchases, such as a 3-month window.
- **The threshold choice changes the churn rate a lot.** One practitioner example roughly halved the churn rate by moving from 180 to 365 days. Indeed's engineering team suggests choosing the window by trading off Type I and Type II errors.
- **Customer-specific windows** compare recency to each customer's own normal ordering interval, as Optimove does. This matters because a weekly bar and a monthly kiosk behave differently.
- Microsoft Dynamics' transactional churn model frames churn as a **forecast over a fixed future horizon**.

**Decisions:**
- **Label:** At snapshot date *t*, an outlet that was active (≥1 order in the prior 90 days) is **churned = 1** if it places **zero orders in (t, t+30 days]**.
- **Robustness check:** Also report results for a relative definition: no order within 3× the outlet's own median inter-order interval. This goes in the appendix.
- **Snapshots:** Take monthly snapshots. Features use only data ≤ *t*; the label uses only data in (t, t+30]. This prevents leakage.
- **Validation:** Use an **out-of-time** split, not a random split. Train on early snapshots and test on the latest ones.

**Feature families (computed in SQL with window functions):**

| Family | Features | SQL technique |
|---|---|---|
| Recency | days since last order | `MAX(order_date)` |
| Frequency | orders in last 30/60/90 days; mean and std of inter-order gap; latest gap ÷ mean gap | `LAG(order_date) OVER (PARTITION BY outlet ORDER BY order_date)` |
| Monetary | NR in last 30/90 days; trend of 30d vs previous 30d | rolling `SUM() OVER (... RANGE BETWEEN INTERVAL '90 days' PRECEDING AND CURRENT ROW)` |
| Basket | avg cases per order; 3-order rolling avg vs long-run avg (shrinking basket) | `AVG() OVER (ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)` |
| RFM scores | R, F, M quintiles | `NTILE(5) OVER (ORDER BY ...)` |
| Promo dependency | promo NR ÷ total NR; share of orders with a promo | conditional aggregation |
| Assortment | distinct SKUs in 90 days; premium share | `COUNT(DISTINCT)` |
| Service | fill rate experienced; number of short-shipped orders | joins to fulfilment |
| Static | channel, region, outlet size, tenure | dims |

---

## 4. Churn model: XGBoost + SHAP

- **XGBoost 3.3.0** (released June 2026) requires **Python ≥ 3.12**. The machine already has Python 3.12.10 at `D:\tools\Python312`, which meets this.
- Use `xgboost.XGBClassifier`, the scikit-learn-compatible API. It works with `sklearn` tools such as `TimeSeriesSplit`, `RandomizedSearchCV` and `CalibratedClassifierCV`.
- SHAP's `TreeExplainer` gives exact, fast SHAP values for tree models. XGBoost can also produce them natively with `pred_contribs=True`, which is a useful fallback if `shap` has version issues.
- **Class imbalance:** Monthly churn is likely 5–15%. Use `scale_pos_weight`. Report **PR-AUC and lift@top-decile** alongside ROC-AUC, because ROC-AUC alone flatters imbalanced problems.
- **Target metric:** ROC-AUC ≈ 0.85+ on the **out-of-time** test set.

> ⚠️ Because the data is synthetic, the AUC depends on how much signal versus noise the generator injects. The generator must add realistic noise: random churn not explained by behaviour, and noisy signals. That way ~0.85 is *earned* and not ~0.99. Document the noise settings.

**Business output:** For each at-risk outlet, list the top 3 SHAP drivers in plain English. For example: "Order gap 2.4× normal", "Basket down 35% vs average", "2 short-shipments last month". Sales reps use these for outreach.

---

## 5. Price elasticity and promotional lift

- **Log-log OLS:** Regress `ln(Q)` on `ln(P)`. The coefficient on `ln(P)` is the **price elasticity**, because the log transform makes a constant-elasticity demand curve linear.
- **Promo flag:** Add a promotion dummy *γ*. **Incremental lift = e^γ − 1**, the % volume uplift beyond what the price cut alone explains.
- **Endogeneity caveat:** In real data, prices respond to demand, which biases OLS estimates. Instrumental-variable regression is the textbook fix. In our simulator, price variation is generated **exogenously**, so OLS is unbiased by design. Mention this as a known limitation for real-world use.

**Model specification (statsmodels formula API):**
```
ln(volume_hl) ~ ln(net_price_per_hl):C(tier) + promo_flag:C(tier)
                + C(sku_id) + C(channel) + C(week_of_year) + holiday_flag
```
- Grain: SKU × channel × week.
- SKU fixed effects absorb brand and pack level differences.
- `ln(price):C(tier)` gives a separate elasticity for Core, Premium and Zero-Alcohol.
- Use robust (HC3) or cluster-by-SKU standard errors.

**Ground truth planted in the generator** (to validate recovery):

| Tier | True own-price elasticity | True promo lift (beyond price) |
|---|---|---|
| Core | −1.8 | +15% |
| Premium | −1.1 | +8% |
| Zero-Alcohol | −2.3 | +25% |

*(These values are plausible design choices, not industry facts.)*

**Optimal discount cap:** With constant elasticity β, a discount *d* multiplies volume by `(1−d)^β × e^γ`. Gross margin at discount *d* is
`GM(d) = V0·(1−d)^β·e^γ · [P0(1−d) − C]`.
- The **discount cap** is the largest *d* such that `GM(d) ≥ GM(0)`. It protects margin while driving volume.
- The **GM-maximising d** is found by grid search over 0–30%.
- Pre-compute both and feed them to the Power BI What-If page.

---

## 6. Safety stock and stockout risk

- **Résumé formula (demand variability only):** `SS = Z × σ_demand × √LT`.
  - Z by cycle service level: 1.29 → 90%, 1.65 → 95%, 2.33 → 99%.
- **Combined formula (demand and lead-time variability):** `SS = Z × √(LT·σ_d² + d̄²·σ_LT²)`. Implement this as an option and compare it to the base formula.
- **Reorder point:** `ROP = d̄ × LT + SS`.
- **Forecast:** A 4-week rolling mean by SKU × warehouse × day-of-week, so the weekend profile is preserved. Weekly MAPE is reported as a baseline. Optionally compare it to a seasonal-naive forecast.
- **Pre-weekend stockout flag:** On Thursday, flag an SKU if
  `projected_on_hand(Fri start) < forecast(Fri+Sat+Sun) + SS`.

**Decision:** Daily demand per SKU × warehouse comes from `Fact_Orders`. Lead time mean and std are stored in `Dim_SKUs` (by supplier and brewery). The generator also simulates a daily inventory snapshot so on-hand stock exists.

---

## 7. Power BI

**Installation:** Power BI Desktop is **not installed** on this machine.
- The Microsoft Store version installs under `C:\Program Files\WindowsApps\...` and cannot be moved.
- The downloadable **.exe installer** reportedly lets you choose the install folder during setup and supports silent install. It needs admin rights.
- → Per the D:-drive rule: use the .exe installer and choose `D:\Apps\PowerBIDesktop`. **Ask the user before installing**, because part of it may still land on C:.

**Connection:** Power BI Desktop includes a built-in PostgreSQL connector, with the Npgsql driver bundled in current versions. Use **Import mode** on `bi.*` views. Import is faster for DAX and avoids gateway setup.

**What-If parameters:**
- Created via *Modeling → New parameter*. Under the hood this is `GENERATESERIES(0, 0.30, 0.01)` plus a `SELECTEDVALUE(...)` measure.
- Keep the series under ~1,000 values.

**Page plan (3 pages):**
1. **Commercial / Sales:** NR, hL, NR/hL, GM% KPI cards; YoY PVM waterfall; high-value at-risk outlets table with churn probability and top SHAP drivers; map or matrix by region and channel.
2. **RGM / Marketing:** Elasticity by tier; promo lift by mechanic; **What-If discount slider** showing simulated volume, NR and GM against baseline; break-even discount cap line.
3. **Supply Chain:** SKU safety stock, ROP, on-hand; pre-weekend stockout flags; forecast vs actual; fill rate trend.

---

## 8. PVM bridge math (exact decomposition)

For SKU *i*, let V = volume in hL, P = NR/hL and m = mix share (Vᵢ / V_total). Period 0 is the prior year (PY) and period 1 is the current year (CY).

| Effect | Formula |
|---|---|
| **Volume** | (V₁ − V₀) × P̄₀ where P̄₀ = total NR₀ / V₀ |
| **Mix** | V₁ × (Σᵢ m₁ᵢ·P₀ᵢ − P̄₀) |
| **Price** | Σᵢ V₁ᵢ × (P₁ᵢ − P₀ᵢ) |
| **Total** | NR₁ − NR₀ = Volume + Mix + Price ✔ (sums exactly) |

**Edge cases:** New SKUs have no P₀. Put them in a separate "New/Discontinued" bar, or use the tier average P₀. Document the choice.

---

## Sources

- Stratrix: AB InBev pricing lens (revenue = hL × revenue/hL) — https://www.stratrix.com/pricing-lens/how-premiumization-offsets-ab-inbev-s
- Heineken Q1 2025 trading update (price/mix, NR per hL) — https://ng.investing.com/news/transcripts/earnings-call-transcript-heineken-q1-2025-sees-modest-revenue-growth-93CH-1868474
- Kaggle Refreshment Sales — https://baselight.app/u/kaggle/dataset/yiorgos1973_refreshment_sales
- Kaggle Retail Sales of Alcohol & Liquor — https://baselight.app/u/kaggle/dataset/fatemehmohammadinia_retail_sales_data_set_of_alcohol_and_liquor
- Kaggle 4Ps of Marketing Impact on Supply Chain — https://baselight.app/u/kaggle/dataset/sarcasmos_4ps_of_marketing_impact_on_supply_chain
- B2B churn definitions (MDPI Applied Sciences) — https://mdpi.com/2076-3417/12/10/5001
- Indeed Engineering, "Defining churn" — https://engineering.indeedblog.com/blog/2020/01/defining-churn/
- Optimove, "Defining churn" — https://www.optimove.com/blog/defining-churn
- Silence isn't churn (BG/NBD) — https://blog.devgenius.io/silence-isnt-churn-customer-lifetime-value-with-bg-nbd-part-1-96d84a8384b7
- Microsoft Dynamics transactional churn — https://learn.microsoft.com/en-us/dynamics365/customer-insights/predict-transactional-churn
- XGBoost 3.3.0 release notes — https://xgboost.readthedocs.io/en/stable/changes/v3.3.0.html
- SHAP TreeExplainer docs — https://shap.readthedocs.io/en/stable/generated/shap.TreeExplainer.html
- INFORMS 2018, Estimating Lift for Promotions — https://matthewalanham.github.io/Students/2018/2018_INFORMSBA_EstimatingLiftforPromotions.pdf
- Sparse Regularization in Marketing & Economics (lift factor) — https://arxiv.org/pdf/1709.00379
- Aalto thesis on promotional sales modelling — https://sal.aalto.fi/publications/pdf-files/tstr11_public.pdf
- NC State SCM, Safety stock tutorial — https://scm.ncsu.edu/scm-articles/article/safety-stock-analysis-inventory-management-models-a-tutorial
- Safety stock (Wikipedia) — https://www.Wikipedia.org/wiki/Buffer_stock
- Microsoft Learn, Get Power BI Desktop — https://learn.microsoft.com/en-us/power-bi/fundamentals/desktop-get-the-desktop
- Power BI install path (community) — https://community.fabric.microsoft.com/t5/Desktop/Power-BI-Installation-Path/m-p/1591096
- Microsoft Learn, What-if parameters — https://learn.microsoft.com/power-bi/transform-model/desktop-what-if
- SQLBI, GENERATESERIES — https://www.sqlbi.com/articles/generating-a-series-of-numbers-in-dax/
