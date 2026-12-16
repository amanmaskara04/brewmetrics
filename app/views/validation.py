import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import lib

lib.hero("Evidence · real data", "Do the same methods hold up on real transactions?",
         "The churn and elasticity pipelines were re-run on dunnhumby “The Complete Journey”: 2.6M real grocery "
         "transactions from 2,500 households over 711 days. These are <b>households, not B2B outlets</b>, so they "
         "validate the methods, not the NorthBrew numbers.")

r = lib.results().get("dunnhumby_results", {})
cal = lib.results().get("calibration", {})
if not r:
    st.info("dunnhumby results not available in this build.")
    st.stop()

ch = r["churn"]
tm = pd.DataFrame(ch["test_metrics"])
xgb = tm[tm.model == "XGBoost"].iloc[0]
k = st.columns(4)
k[0].metric("Household churn ROC-AUC", f"{xgb.roc_auc:.3f}", "XGBoost, out-of-time", delta_color="off", delta_arrow="off",
            border=True)
k[1].metric("Lift in top 10%", f"{xgb.lift_top10:.1f}×", border=True)
k[2].metric("Households · snapshots", f"{ch['households']:,} · {ch['snapshots']}", border=True)
k[3].metric("30-day silence base rate", f"{ch['base_rate']:.1%}", border=True)

c1, c2 = st.columns(2, gap="medium")
with c1, st.container(border=True):
    tm = tm.sort_values("roc_auc")
    fig = go.Figure(go.Bar(x=tm.roc_auc, y=tm.model, orientation="h",
                           marker_color=[lib.POS if m == "XGBoost" else "#b6d5f8" for m in tm.model],
                           text=[f"{x:.3f}" for x in tm.roc_auc], textposition="outside"))
    fig.update_layout(title="Household churn: ROC-AUC on the test window", xaxis=dict(range=[0.5, 0.95],
                                                                                       showgrid=True),
                      yaxis=dict(showgrid=False), margin=dict(r=40))
    lib.chart(fig, 300)
with c2, st.container(border=True):
    names = {"visits_30": "Visits, last 30 days", "visits_90": "Visits, last 90 days",
             "recency_days": "Days since last visit", "sd_gap": "Irregularity of visit gaps",
             "spend_trend_30": "Spend trend (30d vs prior)", "r_score": "Recency score (NTILE)",
             "spend_90": "Spend, last 90 days", "avg_gap": "Average gap between visits",
             "f_score": "Frequency score (NTILE)", "spend_30": "Spend, last 30 days"}
    tf = pd.DataFrame(ch["top_features"]).sort_values("mean_abs_shap")
    tf["label"] = tf.feature.map(names).fillna(tf.feature)
    fig = go.Figure(go.Bar(x=tf.mean_abs_shap, y=tf.label, orientation="h", marker_color=lib.POS))
    fig.update_layout(title="What predicts a household going quiet (mean |SHAP|)", yaxis=dict(showgrid=False),
                      xaxis=dict(showgrid=True))
    lib.chart(fig, 300)

c3, c4 = st.columns([1.3, 1], gap="medium")
with c3, st.container(border=True):
    e = pd.DataFrame(r["elasticity"])
    e["label"] = e.category + " · " + e.segment
    fig = go.Figure()
    for i, row in e.iterrows():
        fig.add_scatter(x=[row.elasticity], y=[row.label], mode="markers", showlegend=False,
                        marker=dict(size=14, color=lib.SERIES[i]),
                        error_x=dict(type="data", symmetric=False, array=[row.ci_high - row.elasticity],
                                     arrayminus=[row.elasticity - row.ci_low], color=lib.SERIES[i], thickness=2, width=8),
                        hovertemplate=f"{row.label}<br>β = {row.elasticity:.2f} [{row.ci_low:.2f}, {row.ci_high:.2f}]"
                                      f"<br>{row.n_products} products · {row.n_obs:,} obs<extra></extra>")
    fig.add_vline(x=-1, line=dict(color=lib.AXIS, dash="dot"), annotation_text="unit elastic",
                  annotation_font_color=lib.INK2)
    fig.update_layout(title="Real price elasticities (log-log, product + week fixed effects, 95% CI)",
                      xaxis=dict(title="Elasticity", showgrid=True), yaxis=dict(showgrid=False, autorange="reversed"))
    lib.chart(fig, 300)
with c4, st.container(border=True):
    lifts = e.assign(label=e.category + "<br>" + e.segment)[["label", "display_lift_pct", "mailer_lift_pct"]]
    fig = go.Figure()
    fig.add_bar(x=lifts.label, y=lifts.display_lift_pct, name="In-store display", marker_color=lib.SERIES[0])
    fig.add_bar(x=lifts.label, y=lifts.mailer_lift_pct, name="Mailer feature", marker_color=lib.SERIES[1])
    fig.update_layout(title="Promo-support lift beyond price", barmode="group", yaxis=dict(tickformat=".0%"),
                      xaxis=dict(tickangle=0))
    lib.chart(fig, 300)

st.write("")
c5, c6 = st.columns(2, gap="medium")
with c5, st.container(border=True):
    pv = r["soft_drink_pvm"]
    steps = [("Year 1", pv["revenue_p0"], "absolute"), ("Volume", pv["volume_effect"], "relative"),
             ("Mix", pv["mix_effect"], "relative"), ("Price", pv["price_effect"], "relative"),
             ("Year 2", pv["revenue_p1"], "total")]
    fig = go.Figure(go.Waterfall(x=[s[0] for s in steps], y=[s[1] for s in steps], measure=[s[2] for s in steps],
                                 text=[lib.money(s[1], 0) if s[2] != "relative" else ("+" if s[1] >= 0 else "") + lib.money(s[1], 1) for s in steps], textposition="outside",
                                 increasing=dict(marker=dict(color=lib.POS)), decreasing=dict(marker=dict(color=lib.NEG)),
                                 totals=dict(marker=dict(color="#9aa3ad")),
                                 connector=dict(line=dict(color=lib.AXIS, dash="dot", width=1))))
    fig.update_layout(title=f"Soft-drink revenue bridge, real data ({pv['products_in_both_periods']} products)",
                      yaxis=dict(range=[pv["revenue_p0"] * 0.8, pv["revenue_p1"] * 1.08], tickprefix="$"),
                      showlegend=False)
    lib.chart(fig, 320)
    lib.note("Same PVM code as the B2B bridge; components reconcile exactly to the revenue change.")
with c6, st.container(border=True):
    cd = cal.get("churn_dynamics", {})
    vr, sp = cd.get("visit_rate_vs_baseline_by_week_before_silence"), cd.get("spend_vs_baseline_by_week_before_silence")
    if vr and sp:
        weeks = [w for w in vr if w != "wk-1"][::-1]
        fig = go.Figure()
        fig.add_scatter(x=weeks, y=[vr[w] for w in weeks], name="Visit rate", mode="lines+markers",
                        line=dict(color=lib.POS))
        fig.add_scatter(x=weeks, y=[sp[w] for w in weeks], name="Spend", mode="lines+markers",
                        line=dict(color=lib.SERIES[1]))
        fig.add_hline(y=1, line=dict(color=lib.AXIS, dash="dot"))
        fig.update_layout(title="How real customers fade before going silent (vs own baseline)",
                          yaxis=dict(tickformat=".0%", range=[0, 1.1]), xaxis=dict(title="Weeks before silence"),
                          hovermode="x unified")
        lib.chart(fig, 320)
        lib.note(f"{cd.get('abrupt_stop_share', 0):.0%} of real churners stopped abruptly; the rest faded. "
                 "These shapes were used to calibrate the B2B simulator's churn mechanisms.")
