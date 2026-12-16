import streamlit as st

import lib

lib.header("About", "menu_book", "How BrewMetrics was built: simulator → PostgreSQL star schema → SQL feature layer "
           "→ Python models → Power BI and this app", filters=(), period=False, annotations=False)

c1, c2 = st.columns([1.3, 1], gap="large")
with c1:
    lib.section("Pipeline")
    st.code("""dunnhumby (real) ──calibrate──▶ cadence, basket, promo depth, churn-decay shapes
                                     │
Seeded B2B simulator ──▶ PostgreSQL star schema (dw)
   Fact_Orders · Dim_Outlets · Dim_SKUs · Dim_Promotions · Dim_Date · Inventory
                                     │
SQL feature layer (feat) ── CTEs · LAG · NTILE · rolling windows · snapshot labels
                                     │
Python models (ml) ── XGBoost + SHAP · log-log OLS · discount simulator · safety stock
                                     │
bi.* views ──▶ Power BI (TMDL + PBIR, generated)  ·  this Streamlit app""", language=None)
    lib.section("Models")
    st.markdown("""
| Question | Method | Validation |
|---|---|---|
| 30-day outlet churn | XGBoost on 31 SQL features (recency vs usual gap, frequency & basket trends, SKU breadth, fill rate, promo dependency), SHAP drivers | Out-of-time test, ROC-AUC 0.927 vs 0.918 logistic vs 0.892 rule |
| Price elasticity & promo lift | log Q ~ log P × tier + promo share × tier + SKU/channel/region/month FE, SKU-clustered SEs | Recovers planted truths for Core & Premium |
| Discount caps | (1−d)^β·(1+lift) volume response → gross margin by depth | Break-even cap per tier |
| Safety stock & stockouts | Z·σ·√LT, 4-week same-weekday forecast, Thursday weekend check | 98% of real shortfalls flagged, back-tested |
| Revenue bridge | Exact SKU-level Price-Volume-Mix | Components sum to Δ revenue |
""")
with c2:
    lib.callout("<b>Data honesty.</b> NorthBrew Co. is fictional and its B2B orders are <b>simulated</b> by a seeded "
                "generator. Because the simulator plants known elasticities, promo lifts and churn mechanisms, every "
                "model can be checked against ground truth (the green ✓ badges mark charts with such a check). Its "
                "shapes are calibrated on real dunnhumby retail data, and the same methods are re-run on that real "
                "data in the <i>Model lab</i>. dunnhumby data is not redistributed.")
    st.space("small")
    lib.section("Using this app")
    st.markdown("""
- **Period pills** (3M · 6M · 12M · 24M) change every chart and the comparison window, and are kept in the URL so a view can be shared.
- **Filters** follow you across pages. **Reset** clears them.
- **Annotations** shade national trade promotions on time-series charts.
- **⋮ menus** on each card hold notes and the chart's data as CSV; **SQL** shows the warehouse views behind a section.
- **View** buttons open an outlet's revenue history and its SHAP churn drivers.
- **Insights** writes a rule-based summary of what is on screen.
""")
    lib.section("Stack")
    st.markdown("`Python 3.12` · `PostgreSQL 16` · `SQL` · `DuckDB` · `pandas` · `XGBoost` · `SHAP` · `statsmodels` · "
                "`Power BI (DAX, Power Query M, TMDL/PBIR)` · `Streamlit` · `Plotly`")
    lib.section("Scale")
    st.markdown("- 3,000 outlets × 2 years · 1.07M order lines · 48 SKUs · 60 promotions · 3 warehouses\n"
                "- Full pipeline runs in about 2 minutes on a laptop")
    st.link_button("Source code, SQL & Power BI project on GitHub", lib.REPO, icon=":material/code:", type="primary",
                   width="stretch")
lib.insights(["This page describes the method; open Overview, Outlets or Revenue growth for data-driven insights."])
