import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import lib

ctx = lib.header("Model lab", "science", "How the churn model was tested, and whether the methods hold on real data",
                 filters=(), period=False, annotations=False)
view = st.segmented_control("View", ["Churn model", "Real-data validation"], default="Churn model", key="view",
                            bind="query-params", required=True, label_visibility="collapsed")
notes: list[str] = []

# ================================================================== churn model
if view == "Churn model":
    mm = lib.load("model_metrics")
    t = lib.load("churn_test")
    y, p = t.actual_churn_30d.astype(int).to_numpy(), t.churn_prob.to_numpy()
    rp = lib.roc_pr(y, p)
    xgb = mm[mm.model == "XGBoost"].iloc[0]
    lib.section("Out-of-time test", "Trained on snapshots up to Jun-2025, tuned on Jul–Sep 2025, tested on "
                                    f"Oct–Nov 2025 ({len(t):,} outlet-months). No test outlet-month is seen in training.",
                sql=["feat.churn_labels"], key="oot", export=mm, export_name="brewmetrics_model_metrics.csv")
    k = st.columns(4)
    lib.kpi(k[0], "ROC-AUC", f"{xgb.roc_auc:.3f}", f"vs {mm[mm.model != 'XGBoost'].roc_auc.max():.3f} best baseline")
    lib.kpi(k[1], "PR-AUC", f"{xgb.pr_auc:.3f}", f"base rate {xgb.base_rate:.1%}", neutral=True)
    lib.kpi(k[2], "Lift in top 10%", f"{xgb.lift_top10:.1f}×", "vs random outreach", neutral=True)
    lib.kpi(k[3], "Churners caught in top 10%", f"{xgb.capture_top10:.0%}", "of all churners", neutral=True)

    with st.container(horizontal=True, vertical_alignment="center"):
        thr = st.slider("Decision threshold", 0.02, 0.80, 0.20, 0.01, key="thr", format="%.2f", width=420)
    pred = p >= thr
    tp, fp = int((pred & (y == 1)).sum()), int((pred & (y == 0)).sum())
    fn, tn = int((~pred & (y == 1)).sum()), int((~pred & (y == 0)).sum())
    prec, rec = tp / max(tp + fp, 1), tp / max(tp + fn, 1)

    c1, c2, c3 = st.columns(3, gap="small")
    with c1, lib.card("ROC curve", f"AUC {rp['auc']:.3f} · red dot = your threshold",
                      verified="Out-of-time test window, never seen in training", key="roc"):
        fig = go.Figure()
        fig.add_scatter(x=[0, 1], y=[0, 1], mode="lines", line=dict(color=lib.AXIS, dash="dot", width=1),
                        hoverinfo="skip", showlegend=False)
        fig.add_scatter(x=rp["fpr"], y=rp["tpr"], mode="lines", line=dict(color=lib.ACCENT, width=2.5), showlegend=False,
                        fill="tozeroy", fillcolor="rgba(91,91,214,0.08)",
                        hovertemplate="FPR %{x:.2f} · TPR %{y:.2f}<extra></extra>")
        fig.add_scatter(x=[fp / max(fp + tn, 1)], y=[rec], mode="markers", marker=dict(size=12, color=lib.DOWN),
                        showlegend=False, hovertemplate="threshold point<extra></extra>")
        fig.update_layout(xaxis=dict(title="False positive rate", showgrid=True), yaxis=dict(title="True positive rate"))
        lib.chart(fig, 320, key="ml_roc")
    with c2, lib.card("Precision–recall", f"Average precision {rp['ap']:.3f}", key="pr"):
        fig = go.Figure()
        fig.add_scatter(x=rp["recall"], y=rp["precision"], mode="lines", line=dict(color=lib.ACCENT, width=2.5),
                        showlegend=False, hovertemplate="Recall %{x:.2f} · Precision %{y:.2f}<extra></extra>")
        fig.add_hline(y=y.mean(), line=dict(color=lib.AXIS, dash="dot", width=1), annotation_text="base rate",
                      annotation_font_color=lib.INK2)
        fig.add_scatter(x=[rec], y=[prec], mode="markers", marker=dict(size=12, color=lib.DOWN), showlegend=False)
        fig.update_layout(xaxis=dict(title="Recall", showgrid=True), yaxis=dict(title="Precision", range=[0, 1.02]))
        lib.chart(fig, 320, key="ml_pr")
    with c3, lib.card("Confusion matrix", f"At threshold {thr:.2f} · precision {prec:.0%} · recall {rec:.0%}",
                      key="cm"):
        z = np.array([[tn, fp], [fn, tp]])
        fig = go.Figure(go.Heatmap(z=z, x=["Predicted stay", "Predicted churn"], y=["Stayed", "Churned"],
                                   colorscale=lib.SEQ[:6], showscale=False, xgap=4, ygap=4,
                                   text=[[f"{v:,}" for v in r] for r in z], texttemplate="%{text}",
                                   textfont=dict(size=20), hovertemplate="%{y} / %{x}: %{z:,}<extra></extra>"))
        fig.update_layout(yaxis=dict(autorange="reversed", showgrid=False), xaxis=dict(showgrid=False))
        lib.chart(fig, 320, key="ml_cm")

    c4, c5, c6 = st.columns(3, gap="small")
    fi = lib.load("feature_importance").sort_values("mean_abs_shap", ascending=False).head(12)[::-1]
    with c4, lib.card("Global drivers", "Mean |SHAP| across the test set", key="fi", data=fi[::-1]):
        fig = go.Figure(go.Bar(x=fi.mean_abs_shap, y=fi.label, orientation="h", marker=dict(color=lib.ACCENT),
                               hovertemplate="%{y}: %{x:.3f}<extra></extra>"))
        fig.update_layout(yaxis=dict(showgrid=False), xaxis=dict(showgrid=True), bargap=0.3)
        lib.chart(fig, 360, key="ml_fi")
    with c5, lib.card("Cumulative gains", "Share of churners caught by contacting the riskiest outlets first",
                      key="gains"):
        n = len(p)
        frac, cap = np.arange(1, n + 1) / n, np.cumsum(rp["y_sorted"]) / y.sum()
        fig = go.Figure()
        fig.add_scatter(x=frac, y=cap, mode="lines", line=dict(color=lib.ACCENT, width=2.5), name="XGBoost",
                        hovertemplate="Top %{x:.0%} → %{y:.0%} of churners<extra></extra>")
        fig.add_scatter(x=[0, 1], y=[0, 1], mode="lines", line=dict(color=lib.AXIS, dash="dot", width=1), name="Random",
                        hoverinfo="skip")
        fig.add_vline(x=0.10, line=dict(color=lib.INK2, dash="dash", width=1), annotation_text="top 10%",
                      annotation_font_color=lib.INK2)
        fig.update_layout(xaxis=dict(title="Share of outlets contacted", tickformat=".0%", showgrid=True),
                          yaxis=dict(title="Share of churners caught", tickformat=".0%"))
        lib.chart(fig, 360, key="ml_gains")
    with c6, lib.card("Calibration", "Mean predicted vs observed churn, by decile", key="cal"):
        cal = pd.DataFrame({"p": p, "y": y, "b": pd.qcut(p, 10, duplicates="drop")}).groupby("b", observed=True).agg(
            pred=("p", "mean"), obs=("y", "mean"))
        fig = go.Figure()
        fig.add_scatter(x=[0, cal.pred.max()], y=[0, cal.pred.max()], mode="lines", name="Perfect",
                        line=dict(color=lib.AXIS, dash="dot", width=1), hoverinfo="skip")
        fig.add_scatter(x=cal.pred, y=cal.obs, mode="lines+markers", line=dict(color=lib.ACCENT), name="XGBoost",
                        hovertemplate="Predicted %{x:.1%} → observed %{y:.1%}<extra></extra>")
        fig.update_layout(xaxis=dict(title="Mean predicted", tickformat=".0%", showgrid=True),
                          yaxis=dict(title="Observed churn rate", tickformat=".0%"))
        lib.chart(fig, 360, key="ml_cal")

    with lib.card("XGBoost vs baselines", "Same out-of-time test set", key="cmp", data=mm):
        fig = go.Figure()
        for i, (metric, label) in enumerate([("roc_auc", "ROC-AUC"), ("pr_auc", "PR-AUC")]):
            fig.add_bar(x=mm.model, y=mm[metric], name=label, marker_color=lib.SERIES[i],
                        text=[f"{x:.3f}" for x in mm[metric]], textposition="outside", textfont=dict(color=lib.INK2))
        fig.update_layout(barmode="group", yaxis=dict(range=[0, 1.08]))
        lib.chart(fig, 300, key="ml_cmp")
        planted = lib.results().get("churn_results", {}).get("planted_decline_outlets_in_top_decile")
        if planted is not None:
            lib.note(f"Ground-truth check: the simulator planted slowly declining outlets; {planted:.0%} of "
                     "outlet-months that were mid-decline in the test window ranked in the model's top risk decile "
                     "(random would be 10%).")
    notes = [f"**ROC-AUC {xgb.roc_auc:.3f}** out-of-time, ahead of every baseline.",
             f"**Contacting the riskiest 10%** of outlets catches {xgb.capture_top10:.0%} of churners "
             f"({xgb.lift_top10:.1f}× lift).",
             f"**At threshold {thr:.2f}:** precision {prec:.0%}, recall {rec:.0%}, {tp + fp:,} outlets flagged.",
             f"**Top global driver:** {fi.label.iloc[-1]}."]

# ================================================================== real-data validation
else:
    r = lib.results().get("dunnhumby_results", {})
    cal = lib.results().get("calibration", {})
    lib.callout("The churn and elasticity pipelines were re-run on <b>dunnhumby “The Complete Journey”</b>: 2.6M real "
                "grocery transactions from 2,500 households over 711 days. These are <b>households, not B2B "
                "outlets</b>, so they validate the methods, not the NorthBrew numbers.")
    if not r:
        st.info("dunnhumby results not available in this build.")
        st.stop()
    ch = r["churn"]
    tm = pd.DataFrame(ch["test_metrics"])
    xgb = tm[tm.model == "XGBoost"].iloc[0]
    st.space("small")
    k = st.columns(4)
    lib.kpi(k[0], "Household churn ROC-AUC", f"{xgb.roc_auc:.3f}", "XGBoost, out-of-time", neutral=True)
    lib.kpi(k[1], "Lift in top 10%", f"{xgb.lift_top10:.1f}×", neutral=True)
    lib.kpi(k[2], "Households · snapshots", f"{ch['households']:,} · {ch['snapshots']}", neutral=True)
    lib.kpi(k[3], "30-day silence base rate", f"{ch['base_rate']:.1%}", neutral=True)

    c1, c2 = st.columns(2, gap="small")
    with c1, lib.card("Household churn: ROC-AUC", "Test window, real transactions",
                      verified="Real data, out-of-time split", key="dh_auc", data=tm):
        tm = tm.sort_values("roc_auc")
        fig = go.Figure(go.Bar(x=tm.roc_auc, y=tm.model, orientation="h",
                               marker_color=[lib.ACCENT if m == "XGBoost" else "#c7c6f5" for m in tm.model],
                               text=[f"{x:.3f}" for x in tm.roc_auc], textposition="outside",
                               textfont=dict(color=lib.INK2)))
        fig.update_layout(xaxis=dict(range=[0.5, 0.95], showgrid=True), yaxis=dict(showgrid=False))
        lib.chart(fig, 290, key="dh_auc_c")
    with c2, lib.card("What predicts a household going quiet", "Mean |SHAP|", key="dh_fi"):
        names = {"visits_30": "Visits, last 30 days", "visits_90": "Visits, last 90 days",
                 "recency_days": "Days since last visit", "sd_gap": "Irregularity of visit gaps",
                 "spend_trend_30": "Spend trend (30d vs prior)", "r_score": "Recency score (NTILE)",
                 "spend_90": "Spend, last 90 days", "avg_gap": "Average gap between visits",
                 "f_score": "Frequency score (NTILE)", "spend_30": "Spend, last 30 days"}
        tf = pd.DataFrame(ch["top_features"]).sort_values("mean_abs_shap")
        tf["label"] = tf.feature.map(names).fillna(tf.feature)
        fig = go.Figure(go.Bar(x=tf.mean_abs_shap, y=tf.label, orientation="h", marker_color=lib.ACCENT))
        fig.update_layout(yaxis=dict(showgrid=False), xaxis=dict(showgrid=True))
        lib.chart(fig, 290, key="dh_fi_c")

    e = pd.DataFrame(r["elasticity"])
    e["label"] = e.category + " · " + e.segment
    c3, c4 = st.columns([1.3, 1], gap="small")
    with c3, lib.card("Real price elasticities", "Log-log, product + week fixed effects, 95% CI", key="dh_el", data=e):
        fig = go.Figure()
        for i, row in e.reset_index(drop=True).iterrows():
            fig.add_scatter(x=[row.elasticity], y=[row.label], mode="markers", showlegend=False,
                            marker=dict(size=14, color=lib.SERIES[i % len(lib.SERIES)]),
                            error_x=dict(type="data", symmetric=False, array=[row.ci_high - row.elasticity],
                                         arrayminus=[row.elasticity - row.ci_low],
                                         color=lib.SERIES[i % len(lib.SERIES)], thickness=2, width=8),
                            hovertemplate=f"{row.label}<br>β = {row.elasticity:.2f} [{row.ci_low:.2f}, {row.ci_high:.2f}]"
                                          f"<br>{row.n_products} products · {row.n_obs:,} obs<extra></extra>")
        fig.add_vline(x=-1, line=dict(color=lib.AXIS, dash="dot"), annotation_text="unit elastic",
                      annotation_font_color=lib.INK2)
        fig.update_layout(xaxis=dict(title="Elasticity", showgrid=True), yaxis=dict(showgrid=False, autorange="reversed"))
        lib.chart(fig, 300, key="dh_el_c")
    with c4, lib.card("Promo-support lift beyond price", "In-store display vs mailer feature", key="dh_lift"):
        fig = go.Figure()
        fig.add_bar(x=e.category + "<br>" + e.segment, y=e.display_lift_pct, name="In-store display",
                    marker_color=lib.SERIES[0])
        fig.add_bar(x=e.category + "<br>" + e.segment, y=e.mailer_lift_pct, name="Mailer feature",
                    marker_color=lib.SERIES[1])
        fig.update_layout(barmode="group", yaxis=dict(tickformat=".0%"), xaxis=dict(tickangle=0))
        lib.chart(fig, 300, key="dh_lift_c")

    c5, c6 = st.columns(2, gap="small")
    pv = r["soft_drink_pvm"]
    with c5, lib.card("Soft-drink revenue bridge (real data)", f"{pv['products_in_both_periods']} products · same PVM "
                      "code as the B2B bridge", verified="Components reconcile exactly to the revenue change",
                      key="dh_pvm"):
        steps = [("Year 1", pv["revenue_p0"], "absolute"), ("Volume", pv["volume_effect"], "relative"),
                 ("Mix", pv["mix_effect"], "relative"), ("Price", pv["price_effect"], "relative"),
                 ("Year 2", pv["revenue_p1"], "total")]
        fig = go.Figure(go.Waterfall(
            x=[s_[0] for s_ in steps], y=[s_[1] for s_ in steps], measure=[s_[2] for s_ in steps],
            text=[lib.money(s_[1], 0) if s_[2] != "relative" else ("+" if s_[1] >= 0 else "") + lib.money(s_[1])
                  for s_ in steps], textposition="outside", textfont=dict(color=lib.INK), cliponaxis=False,
            increasing=dict(marker=dict(color=lib.UP)), decreasing=dict(marker=dict(color=lib.DOWN)),
            totals=dict(marker=dict(color=lib.ACCENT)), connector=dict(line=dict(color=lib.AXIS, dash="dot", width=1))))
        fig.update_layout(yaxis=dict(range=[pv["revenue_p0"] * 0.8, pv["revenue_p1"] * 1.08], tickprefix="$"),
                          showlegend=False)
        lib.chart(fig, 310, key="dh_pvm_c")
    with c6, lib.card("How real customers fade before going silent", "Visit rate and spend vs their own baseline",
                      key="dh_fade"):
        cd = cal.get("churn_dynamics", {})
        vr, sp = cd.get("visit_rate_vs_baseline_by_week_before_silence"), cd.get("spend_vs_baseline_by_week_before_silence")
        if vr and sp:
            weeks = [w for w in vr if w != "wk-1"][::-1]
            fig = go.Figure()
            fig.add_scatter(x=weeks, y=[vr[w] for w in weeks], name="Visit rate", mode="lines+markers",
                            line=dict(color=lib.SERIES[0]))
            fig.add_scatter(x=weeks, y=[sp[w] for w in weeks], name="Spend", mode="lines+markers",
                            line=dict(color=lib.SERIES[2]))
            fig.add_hline(y=1, line=dict(color=lib.AXIS, dash="dot"))
            fig.update_layout(yaxis=dict(tickformat=".0%", range=[0, 1.1]), xaxis=dict(title="Weeks before silence"),
                              hovermode="x unified")
            lib.chart(fig, 310, key="dh_fade_c")
            lib.note(f"{cd.get('abrupt_stop_share', 0):.0%} of real churners stopped abruptly; the rest faded. These "
                     "shapes calibrated the simulator's churn mechanisms.")
    notes = [f"**Household churn ROC-AUC {xgb.roc_auc:.3f}** on real transactions with the same feature recipe.",
             f"**{len(e)} real elasticity estimates**, all negative, between {e.elasticity.min():.2f} and "
             f"{e.elasticity.max():.2f}.",
             "**The same PVM code** reconciles exactly on real soft-drink data."]

lib.insights(notes)
