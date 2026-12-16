import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import lib

lib.hero("Sales · churn radar", "Which valuable outlets will stop ordering in the next 30 days?",
         "XGBoost scores every active outlet on 31-Dec-2025 from SQL-built recency, frequency, basket and "
         "fill-rate trends. SHAP turns each score into plain-language reasons a sales rep can act on.")

cl = lib.load("churn_latest").copy()
drivers = lib.load("churn_drivers")
dim_o = lib.load("dim_outlet")
cl = cl.merge(dim_o[["outlet_id", "premise_type", "onboard_date"]], on="outlet_id", how="left")

tab_radar, tab_model = st.tabs(["Outlet radar", "Model performance"])

# ================================================================== radar
with tab_radar:
    f1, f2, f3, f4 = st.columns([1.3, 1.3, 1.6, 1.2])
    ch = f1.multiselect("Channel", sorted(cl.channel.unique()), placeholder="All channels")
    rg = f2.multiselect("Region", sorted(cl.region.unique()), placeholder="All regions")
    thr = f3.slider("Flag outlets with churn risk ≥", 0.05, 0.60, 0.10, 0.01, format="%.2f",
                    help="Decision threshold for the outreach list. Lower = more outlets, more false alarms.")
    min_val = f4.segmented_control("Outlet value", ["All", "Top half", "Top 25%"], default="Top half")

    v = cl.copy()
    if ch:
        v = v[v.channel.isin(ch)]
    if rg:
        v = v[v.region.isin(rg)]
    q = {"All": 0.0, "Top half": 0.5, "Top 25%": 0.75}[min_val or "All"]
    cut = cl.nr_90.quantile(q) if q else -1
    v["flag"] = (v.churn_prob >= thr) & (v.nr_90 >= cut)

    flagged = v[v.flag]
    k = st.columns(4)
    k[0].metric("Active outlets scored", f"{len(v):,}", border=True)
    k[1].metric("Flagged for outreach", f"{len(flagged):,}", f"{len(flagged) / max(len(v), 1):.1%} of outlets",
                delta_color="off", delta_arrow="off", border=True)
    k[2].metric("90-day revenue of flagged outlets", lib.money(flagged.nr_90.sum()), border=True)
    k[3].metric("Annual revenue at risk", lib.money((flagged.churn_prob * flagged.nr_90 * 4).sum()),
                help="Σ churn probability × 90-day revenue × 4", border=True)

    c1, c2 = st.columns([1.45, 1], gap="medium")
    with c1, st.container(border=True):
        v["status"] = np.where(v.flag, "Flagged", np.where(v.churn_prob >= thr, "Risky, lower value", "Healthy"))
        colors = {"Flagged": lib.RISK_COLORS["High"], "Risky, lower value": lib.RISK_COLORS["Elevated"],
                  "Healthy": "#9dc8f7"}
        fig = px.scatter(v, x="churn_prob", y="nr_90", color="status", color_discrete_map=colors,
                         category_orders={"status": ["Flagged", "Risky, lower value", "Healthy"]},
                         custom_data=["outlet_id", "outlet_name", "channel", "region", "driver_1"],
                         log_y=True, opacity=0.85)
        fig.update_traces(marker=dict(size=8, line=dict(width=1, color="white")),
                          hovertemplate="<b>%{customdata[1]}</b><br>%{customdata[2]} · %{customdata[3]}"
                                        "<br>Churn risk %{x:.1%}<br>90-day NR %{y:$,.0f}"
                                        "<br>%{customdata[4]}<extra></extra>")
        fig.add_vline(x=thr, line=dict(color=lib.INK2, dash="dash", width=1),
                      annotation_text=f"threshold {thr:.0%}", annotation_position="top right",
                      annotation_font_color=lib.INK2)
        if cut > 0:
            fig.add_hline(y=cut, line=dict(color=lib.INK2, dash="dot", width=1))
        fig.update_layout(title="Risk vs value: click an outlet to drill down",
                          xaxis=dict(title="30-day churn probability", tickformat=".0%", showgrid=True),
                          yaxis=dict(title="Net revenue, last 90 days", tickprefix="$", dtick=1), dragmode="pan")
        ev = lib.chart(fig, 440, key="risk_scatter", on_select="rerun", selection_mode="points")

    with c2, st.container(border=True):
        hm = v.assign(exp=v.churn_prob * v.nr_90 * 4).pivot_table(index="channel", columns="region", values="exp",
                                                                   aggfunc="sum").fillna(0)
        fig = go.Figure(go.Heatmap(z=hm.values, x=hm.columns, y=hm.index, colorscale=["#fff4e5", "#f18a59", "#b3261e"],
                                   xgap=3, ygap=3, text=[[lib.money(x, 0) for x in r] for r in hm.values],
                                   texttemplate="%{text}", textfont=dict(size=11),
                                   colorbar=dict(thickness=10, outlinewidth=0, tickprefix="$", tickformat="~s"),
                                   hovertemplate="%{y} · %{x}<br>Expected annual NR at risk %{z:$,.0f}<extra></extra>"))
        fig.update_layout(title="Where the revenue at risk sits: channel × region",
                          xaxis=dict(showgrid=False, side="bottom"), yaxis=dict(showgrid=False, autorange="reversed"))
        lib.chart(fig, 440)

    # ------------------------------------------------------------------ drill-down + outreach list
    sel_id = None
    try:
        pts = ev.selection.points if ev else []
        if pts:
            sel_id = int(pts[0]["customdata"][0])
    except Exception:  # noqa: BLE001
        sel_id = None

    lib.section("Outreach list", "Sorted by expected revenue at risk. Select a row to see the outlet's history "
                                 "and why the model is worried.")
    lst = flagged.assign(exp_risk=flagged.churn_prob * flagged.nr_90 * 4).sort_values("exp_risk", ascending=False)
    show = lst[["outlet_id", "outlet_name", "channel", "region", "sales_rep", "churn_prob", "nr_90", "exp_risk",
                "recency_days", "driver_1", "driver_2", "driver_3"]]
    tbl = st.dataframe(show, hide_index=True, height=320, on_select="rerun", selection_mode="single-row",
                       key="outreach", column_config={
                           "outlet_id": st.column_config.NumberColumn("ID", format="%d", width="small"),
                           "outlet_name": st.column_config.TextColumn("Outlet", width="medium"),
                           "channel": "Channel", "region": "Region", "sales_rep": "Rep",
                           "churn_prob": st.column_config.ProgressColumn("Churn risk", format="percent",
                                                                         min_value=0, max_value=1),
                           "nr_90": st.column_config.NumberColumn("NR 90d ($)", format="compact"),
                           "exp_risk": st.column_config.NumberColumn("Annual NR at risk ($)", format="compact"),
                           "recency_days": st.column_config.NumberColumn("Days since order", format="%d"),
                           "driver_1": "Driver 1", "driver_2": "Driver 2", "driver_3": "Driver 3"})
    st.download_button("Download outreach list (CSV)", show.to_csv(index=False).encode(), "outreach_list.csv",
                       "text/csv", icon=":material/download:")
    if tbl and tbl.selection.rows:
        sel_id = int(show.iloc[tbl.selection.rows[0]].outlet_id)
    if sel_id is None and len(lst):
        sel_id = int(lst.iloc[0].outlet_id)

    if sel_id is not None:
        o = cl[cl.outlet_id == sel_id].iloc[0]
        st.markdown(f"#### {o.outlet_name}  ·  <span class='nb-pill'>{o.channel}</span>"
                    f"<span class='nb-pill'>{o.region}</span><span class='nb-pill'>Size {o.outlet_size}</span>"
                    f"<span class='nb-pill warn'>Risk {o.churn_prob:.0%}</span>", unsafe_allow_html=True)
        d1, d2 = st.columns([1.4, 1], gap="medium")
        with d1, st.container(border=True):
            h = lib.load("outlet_monthly")
            h = h[h.outlet_id == sel_id].copy()
            h["month"] = pd.to_datetime(h.month)
            full = pd.DataFrame({"month": pd.date_range("2024-01-01", "2025-12-01", freq="MS")})
            h = full.merge(h, on="month", how="left").fillna({"net_revenue": 0, "orders": 0})
            fig = go.Figure()
            fig.add_bar(x=h.month, y=h.net_revenue, name="Net revenue", marker_color="#9dc8f7",
                        hovertemplate="%{x|%b %Y}: %{y:$,.0f}<extra></extra>")
            fig.add_scatter(x=h.month, y=h.net_revenue.rolling(3, min_periods=1).mean(), name="3-month avg",
                            line=dict(color=lib.POS, width=2), mode="lines",
                            hovertemplate="3-mo avg %{y:$,.0f}<extra></extra>")
            fig.update_layout(title="Monthly net revenue", yaxis=dict(tickprefix="$", tickformat="~s"),
                              xaxis=dict(dtick="M3", tickformat="%b %y"), hovermode="x unified")
            lib.chart(fig, 300)
        with d2, st.container(border=True):
            dr = drivers[drivers.outlet_id == sel_id].sort_values("rank")
            if dr.empty:
                st.info("No driver detail for this outlet.")
            else:
                fig = go.Figure(go.Bar(
                    x=dr.shap_value, y=dr.driver_text, orientation="h",
                    marker=dict(color=np.where(dr.shap_value >= 0, lib.NEG, lib.POS), cornerradius=4),
                    text=[f"{x:+.2f}" for x in dr.shap_value], textposition="outside",
                    hovertemplate="%{y}<br>SHAP (log-odds) %{x:+.3f}<extra></extra>"))
                fig.update_layout(title="Why: top SHAP drivers", yaxis=dict(autorange="reversed", showgrid=False),
                                  xaxis=dict(title="Push toward churn (log-odds)", zeroline=True, showgrid=True),
                                  margin=dict(r=50))
                fig.update_traces(cliponaxis=False)
                lib.chart(fig, 300)
                lib.note("Red bars push the risk up; blue bars pull it down.")

# ================================================================== model performance
with tab_model:
    res = lib.results().get("churn_results", {})
    mm = lib.load("model_metrics")
    t = lib.load("churn_test")
    y, p = t.actual_churn_30d.astype(int).to_numpy(), t.churn_prob.to_numpy()
    rp = lib.roc_pr(y, p)

    lib.callout("<b>Out-of-time test:</b> trained on snapshots up to Jun-2025, tuned on Jul–Sep 2025, tested on "
                f"Oct–Nov 2025 ({len(t):,} outlet-months, base churn rate {y.mean():.1%}). "
                "No outlet-month from the test window is seen during training.")
    st.write("")
    k = st.columns(4)
    xgb = mm[mm.model == "XGBoost"].iloc[0]
    k[0].metric("ROC-AUC (XGBoost)", f"{xgb.roc_auc:.3f}", border=True)
    k[1].metric("PR-AUC", f"{xgb.pr_auc:.3f}", f"base rate {xgb.base_rate:.1%}", delta_color="off", border=True)
    k[2].metric("Lift in top 10%", f"{xgb.lift_top10:.1f}×", border=True)
    k[3].metric("Churners caught in top 10%", f"{xgb.capture_top10:.0%}", border=True)

    thr2 = st.slider("Decision threshold", 0.02, 0.80, 0.20, 0.01, key="thr2", format="%.2f")
    pred = p >= thr2
    tp, fp = int((pred & (y == 1)).sum()), int((pred & (y == 0)).sum())
    fn, tn = int((~pred & (y == 1)).sum()), int((~pred & (y == 0)).sum())

    c1, c2, c3 = st.columns(3, gap="medium")
    with c1, st.container(border=True):
        fig = go.Figure()
        fig.add_scatter(x=[0, 1], y=[0, 1], mode="lines", line=dict(color=lib.AXIS, dash="dot", width=1),
                        hoverinfo="skip", showlegend=False)
        fig.add_scatter(x=rp["fpr"], y=rp["tpr"], mode="lines", line=dict(color=lib.POS, width=2.5),
                        name=f"XGBoost AUC {rp['auc']:.3f}", fill="tozeroy", fillcolor="rgba(37,125,224,0.08)",
                        hovertemplate="FPR %{x:.2f} · TPR %{y:.2f}<extra></extra>")
        fpr_t, tpr_t = fp / max(fp + tn, 1), tp / max(tp + fn, 1)
        fig.add_scatter(x=[fpr_t], y=[tpr_t], mode="markers", marker=dict(size=12, color=lib.NEG),
                        name=f"threshold {thr2:.2f}")
        fig.update_layout(title="ROC curve", xaxis=dict(title="False positive rate", showgrid=True),
                          yaxis=dict(title="True positive rate"), legend=dict(x=0.98, y=0.02, xanchor="right", yanchor="bottom", orientation="v"))
        lib.chart(fig, 340)
    with c2, st.container(border=True):
        fig = go.Figure()
        fig.add_scatter(x=rp["recall"], y=rp["precision"], mode="lines", line=dict(color=lib.POS, width=2.5),
                        name=f"AP {rp['ap']:.3f}", hovertemplate="Recall %{x:.2f} · Precision %{y:.2f}<extra></extra>")
        fig.add_hline(y=y.mean(), line=dict(color=lib.AXIS, dash="dot", width=1),
                      annotation_text="base rate", annotation_font_color=lib.INK2)
        prec_t, rec_t = tp / max(tp + fp, 1), tp / max(tp + fn, 1)
        fig.add_scatter(x=[rec_t], y=[prec_t], mode="markers", marker=dict(size=12, color=lib.NEG),
                        name=f"threshold {thr2:.2f}")
        fig.update_layout(title="Precision–recall curve", xaxis=dict(title="Recall", showgrid=True),
                          yaxis=dict(title="Precision", range=[0, 1.02]),
                          legend=dict(x=0.98, y=0.98, xanchor="right", yanchor="top", orientation="v"))
        lib.chart(fig, 340)
    with c3, st.container(border=True):
        z = np.array([[tn, fp], [fn, tp]])
        fig = go.Figure(go.Heatmap(z=z, x=["Predicted stay", "Predicted churn"], y=["Actually stayed", "Actually churned"],
                                   colorscale=lib.SEQ, showscale=False, xgap=3, ygap=3,
                                   text=[[f"{v:,}" for v in r] for r in z], texttemplate="%{text}",
                                   textfont=dict(size=18), hovertemplate="%{y} / %{x}: %{z:,}<extra></extra>"))
        fig.update_layout(title=f"Confusion matrix at {thr2:.2f}", yaxis=dict(autorange="reversed", showgrid=False),
                          xaxis=dict(side="bottom", showgrid=False))
        lib.chart(fig, 340)
        lib.note(f"Precision {prec_t:.0%} · recall {rec_t:.0%} · outlets flagged {tp + fp:,}")

    c4, c5, c6 = st.columns(3, gap="medium")
    with c4, st.container(border=True):
        fi = lib.load("feature_importance").sort_values("mean_abs_shap", ascending=False).head(12)[::-1]
        fig = go.Figure(go.Bar(x=fi.mean_abs_shap, y=fi.label, orientation="h", marker=dict(color=lib.POS),
                               hovertemplate="%{y}: %{x:.3f}<extra></extra>"))
        fig.update_layout(title="Global drivers (mean |SHAP|)", yaxis=dict(showgrid=False),
                          xaxis=dict(showgrid=True), margin=dict(l=8))
        lib.chart(fig, 380)
    with c5, st.container(border=True):
        n = len(p)
        frac = np.arange(1, n + 1) / n
        cap = np.cumsum(rp["y_sorted"]) / y.sum()
        fig = go.Figure()
        fig.add_scatter(x=frac, y=cap, mode="lines", line=dict(color=lib.POS, width=2.5), name="XGBoost",
                        hovertemplate="Top %{x:.0%} of outlets → %{y:.0%} of churners<extra></extra>")
        fig.add_scatter(x=[0, 1], y=[0, 1], mode="lines", line=dict(color=lib.AXIS, dash="dot", width=1),
                        name="Random", hoverinfo="skip")
        fig.add_vline(x=0.10, line=dict(color=lib.INK2, dash="dash", width=1), annotation_text="top 10%",
                      annotation_font_color=lib.INK2)
        fig.update_layout(title="Cumulative gains", xaxis=dict(title="Share of outlets contacted", tickformat=".0%",
                                                               showgrid=True),
                          yaxis=dict(title="Share of churners caught", tickformat=".0%"),
                          legend=dict(x=0.98, y=0.02, xanchor="right", yanchor="bottom", orientation="v"))
        lib.chart(fig, 380)
    with c6, st.container(border=True):
        bins = pd.qcut(p, 10, duplicates="drop")
        cal = pd.DataFrame({"p": p, "y": y, "b": bins}).groupby("b", observed=True).agg(pred=("p", "mean"),
                                                                                       obs=("y", "mean"))
        fig = go.Figure()
        fig.add_scatter(x=[0, cal.pred.max()], y=[0, cal.pred.max()], mode="lines",
                        line=dict(color=lib.AXIS, dash="dot", width=1), name="Perfect", hoverinfo="skip")
        fig.add_scatter(x=cal.pred, y=cal.obs, mode="lines+markers", line=dict(color=lib.POS),
                        name="XGBoost", hovertemplate="Predicted %{x:.1%} → observed %{y:.1%}<extra></extra>")
        fig.update_layout(title="Calibration by decile", xaxis=dict(title="Mean predicted", tickformat=".0%",
                                                                    showgrid=True),
                          yaxis=dict(title="Observed churn rate", tickformat=".0%"),
                          legend=dict(x=0.02, y=0.98, xanchor="left", yanchor="top", orientation="v"))
        lib.chart(fig, 380)

    with st.container(border=True):
        cmp = mm.copy()
        fig = go.Figure()
        for i, (metric, label) in enumerate([("roc_auc", "ROC-AUC"), ("pr_auc", "PR-AUC")]):
            fig.add_bar(x=cmp.model, y=cmp[metric], name=label, marker_color=lib.SERIES[i],
                        text=[f"{x:.3f}" for x in cmp[metric]], textposition="outside")
        fig.update_layout(title="XGBoost vs baselines on the same test set", barmode="group",
                          yaxis=dict(range=[0, 1.05]))
        lib.chart(fig, 320)
        planted = res.get("planted_decline_outlets_in_top_decile")
        if planted is not None:
            lib.note(f"Ground-truth check: the simulator planted slowly declining outlets; "
                     f"{planted:.0%} of outlet-months that were mid-decline in the test window ranked in the model's top risk "
                     f"decile (random would be 10%).")
