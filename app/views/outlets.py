import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import lib

ctx = lib.header("Outlets", "storefront", filters=("region", "channel", "premise"))
W = ctx.win
book = lib.apply(lib.outlet_book(), ctx).copy()
om = lib.outlet_months()
book["nr_period"] = book.outlet_id.map(om[W.cur].sum(axis=1)).fillna(0).round(0)
book["exp_risk"] = (book.churn_prob * book.nr_90 * 4).fillna(0)
snap = pd.to_datetime(lib.load("churn_latest").snapshot_date.iloc[0]).strftime("%d %b %Y")

# ------------------------------------------------------------------ section: outlet book (search + status)
lib.section("Outlet book", f"Every outlet scored by the XGBoost churn model on {snap}. Churned = no orders in the "
                           "final scoring window, so no longer scored.",
            sql=["feat.outlet_snapshot_features", "bi.churn_latest"], key="ob",
            export=book.drop(columns=["drivers"]), export_name="brewmetrics_outlets.csv")
with st.container(horizontal=True, vertical_alignment="center", gap="small"):
    q = st.text_input("Search", placeholder="Search by outlet, rep, region or churn driver", key="ob_q",
                      label_visibility="collapsed", icon=":material/search:", width="stretch")
    status = st.pills("Status", lib.STATUS_ORDER, selection_mode="multi", key="ob_status",
                      default=["Healthy", "Needs attention", "At risk"], label_visibility="collapsed")

active = book[book.status != "Churned"]
churned_recent = book[(book.status == "Churned") & book.last_order_month.isin(W.cur)]
k = st.columns(4)
lib.kpi(k[0], "Active outlets", f"{len(active):,}", f"{(active.status == 'Healthy').mean():.0%} healthy",
        neutral=True, help=f"Outlets scored on {snap}.")
risky = active[active.status != "Healthy"]
lib.kpi(k[1], "Needs attention or at risk", f"{len(risky):,}",
        f"{(active.status == 'At risk').sum()} at risk · {(active.status == 'Needs attention').sum()} watch",
        neutral=True)
lib.kpi(k[2], "Annual revenue at risk", lib.money(active.exp_risk.sum()),
        f"{active.exp_risk.sum() / max(active.nr_90.sum() * 4, 1):.1%} of run-rate", neutral=True,
        help="Σ churn probability × 90-day net revenue × 4")
lib.kpi(k[3], "Outlets lost", f"{len(churned_recent):,}", f"last order in the {W.label}", neutral=True,
        help="Outlets whose final order falls in the selected period and that have since stopped ordering.")

# ------------------------------------------------------------------ apply search + status
v = book.copy()
if status:
    v = v[v.status.isin(status)]
if q:
    ql = q.lower()
    hay = (v.outlet_name + " " + v.sales_rep + " " + v.region + " " + v.channel + " " +
           v.driver_1.fillna("") + " " + v.driver_2.fillna("") + " " + v.driver_3.fillna("")).str.lower()
    v = v[hay.str.contains(ql, regex=False)]

# ------------------------------------------------------------------ row: bubble + gone quiet
c1, c2 = st.columns([1.55, 1], gap="small")
sc = v[v.status != "Churned"].copy()
with c1, lib.card("Risk vs value", "Bubble size = 90-day revenue. Drag a box to filter the table below.",
                  verified="Scores come from a model validated out-of-time (ROC-AUC 0.927)", key="bubble",
                  data=sc[["outlet_id", "outlet_name", "churn_prob", "nr_90", "status"]]):
    fig = go.Figure()
    for stt in ["Healthy", "Needs attention", "At risk"]:
        d = sc[sc.status == stt]
        if d.empty:
            continue
        fig.add_scatter(x=d.churn_prob, y=d.nr_90.clip(lower=50), mode="markers", name=stt,
                        customdata=np.c_[d.outlet_id, d.outlet_name, d.channel, d.region, d.driver_1.fillna("")],
                        marker=dict(color=lib.STATUS_COLORS[stt], opacity=0.72,
                                    size=np.clip(np.sqrt(d.nr_90.clip(lower=0)) / 9, 5, 30),
                                    line=dict(width=1, color="white")),
                        hovertemplate="<b>%{customdata[1]}</b><br>%{customdata[2]} · %{customdata[3]}"
                                      "<br>Churn risk %{x:.1%} · 90-day NR %{y:$,.0f}<br>%{customdata[4]}<extra></extra>")
    fig.update_layout(xaxis=dict(title="30-day churn probability (log)", type="log", tickformat=".0%", showgrid=True,
                                 tickvals=[0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5],
                                 ticktext=["0.5%", "1%", "2%", "5%", "10%", "20%", "50%"]),
                      yaxis=dict(title="Net revenue, last 90 days", type="log",
                                 tickvals=[100, 1e3, 1e4, 1e5], ticktext=["$100", "$1K", "$10K", "$100K"]),
                      dragmode="select", legend=dict(traceorder="normal"))
    ev = lib.chart(fig, 430, key="ob_bubble", on_select="rerun", selection_mode=("box", "points"))

quiet = active.sort_values("recency_days", ascending=False).head(10).reset_index(drop=True)
quiet["view"] = ":material/open_in_new: View"
with c2, lib.card("Gone quiet", f"{(active.recency_days >= 21).sum()} active outlets silent 21+ days",
                  key="quiet",
                  data=quiet[["outlet_id", "outlet_name", "recency_days", "nr_90", "churn_prob"]]):

    def _qv():
        lib.open_outlet(quiet.iloc[st.session_state["ob_qv"]["row"]].outlet_id)

    st.dataframe(quiet, hide_index=True, height=392, key="ob_quiet",
                 column_order=["view", "outlet_name", "recency_days", "nr_90", "churn_prob"], column_config={
                     "view": st.column_config.ButtonColumn("", type="tertiary", on_click=_qv, key="ob_qv", width=80),
                     "outlet_name": st.column_config.TextColumn("Outlet", width=150),
                     "recency_days": st.column_config.NumberColumn("Silent", format="%d d"),
                     "nr_90": st.column_config.NumberColumn("NR 90d", format="compact"),
                     "churn_prob": st.column_config.ProgressColumn("Risk", format="percent", min_value=0,
                                                                   max_value=1)})

# ------------------------------------------------------------------ row: reps + heat
c3, c4 = st.columns([1, 1.15], gap="small")
reps = active.groupby("sales_rep").agg(exp=("exp_risk", "sum"), n=("status", lambda x: (x != "Healthy").sum()),
                                       outlets=("outlet_id", "count")).sort_values("exp").tail(12)
with c3, lib.card("Revenue at risk by sales rep", "Top 12 reps · click a bar to filter the table", key="reps",
                  data=reps.reset_index()):
    fig = go.Figure(go.Bar(x=reps.exp, y=reps.index, orientation="h", marker=dict(color=lib.ACCENT, cornerradius=4),
                           text=[lib.money(x) for x in reps.exp], textposition="outside", textfont=dict(color=lib.INK2),
                           cliponaxis=False, customdata=np.c_[reps.n, reps.outlets],
                           hovertemplate="<b>%{y}</b><br>%{x:$,.0f} annual NR at risk<br>%{customdata[0]} of "
                                         "%{customdata[1]} outlets flagged<extra></extra>"))
    fig.update_layout(xaxis=dict(showgrid=True, tickprefix="$", tickformat="~s", range=[0, reps.exp.max() * 1.22]),
                      yaxis=dict(showgrid=False), bargap=0.35)
    rev = lib.chart(fig, 400, key="ob_reps", on_select="rerun", selection_mode="points")

hm = active.pivot_table(index="channel", columns="region", values="exp_risk", aggfunc="sum").reindex(
    [c for c in lib.CHANNEL_ORDER if c in active.channel.unique()]).fillna(0)
with c4, lib.card("Where the risk sits", "Annual revenue at risk, channel × region", key="heat",
                  data=hm.reset_index()):
    fig = go.Figure(go.Heatmap(z=hm.values, x=hm.columns, y=hm.index, colorscale=lib.HEAT[:5], xgap=3, ygap=3,
                               showscale=False, text=[[lib.money(x, 0) for x in r] for r in hm.values],
                               texttemplate="%{text}", textfont=dict(size=12),
                               hovertemplate="%{y} · %{x}<br>%{z:$,.0f} at risk<extra></extra>"))
    fig.update_layout(xaxis=dict(showgrid=False, side="top"), yaxis=dict(showgrid=False, autorange="reversed"))
    lib.chart(fig, 372, key="ob_heat")
    lib.ramp_legend(lib.HEAT[:5], "Less at risk", "More at risk")

# ------------------------------------------------------------------ selections -> table filter
sel_ids, sel_rep, label = None, None, []
try:
    pts = ev.selection.points if ev else []
    if pts:
        sel_ids = {int(p["customdata"][0]) for p in pts}
        label.append(f"{len(sel_ids)} outlets selected in the chart")
except Exception:  # noqa: BLE001
    pass
try:
    rp = rev.selection.points if rev else []
    if rp:
        sel_rep = rp[0]["y"]
        label.append(sel_rep)
except Exception:  # noqa: BLE001
    pass
t = v.copy()
if sel_ids:
    t = t[t.outlet_id.isin(sel_ids)]
if sel_rep:
    t = t[t.sales_rep == sel_rep]
t = t.sort_values(["exp_risk", "nr_period"], ascending=False).reset_index(drop=True)
t["trend"] = [om.loc[i, W.cur].round(0).tolist() if i in om.index else [] for i in t.outlet_id]
t["view"] = ":material/open_in_new: View"
t["channel_chip"], t["status_chip"] = t.channel.apply(lambda x: [x]), t.status.apply(lambda x: [x])

with lib.card("All outlets", "Sorted by expected revenue at risk" + (f" · filtered to {', '.join(label)}" if label
                                                                      else ""), key="all") as slot:
    with slot:
        st.markdown(f'<span class="bm-count">{len(t):,} outlets</span>', unsafe_allow_html=True)

    def _av():
        lib.open_outlet(t.iloc[st.session_state["ob_av"]["row"]].outlet_id)

    st.dataframe(
        t, hide_index=True, height=520, key="ob_all",
        column_order=["view", "outlet_name", "channel_chip", "nr_period", "trend", "churn_prob", "status_chip",
                      "drivers", "region", "outlet_size", "sales_rep", "recency_days"],
        column_config={
            "view": st.column_config.ButtonColumn("", type="tertiary", on_click=_av, key="ob_av", width=80,
                                                  pinned=True),
            "outlet_name": st.column_config.TextColumn("Outlet", width=170, pinned=True),
            "channel_chip": st.column_config.MultiselectColumn(
                "Channel", options=lib.CHANNEL_ORDER, color=[lib.CHANNEL_COLORS[c] + "33" for c in lib.CHANNEL_ORDER]),
            "nr_period": st.column_config.NumberColumn("Net revenue ($)", format="localized", help=W.label),
            "trend": st.column_config.AreaChartColumn("Trend", y_min=0, width=110),
            "churn_prob": st.column_config.ProgressColumn("Churn risk", format="percent", min_value=0, max_value=1,
                                                          width=110),
            "status_chip": st.column_config.MultiselectColumn(
                "Status", options=lib.STATUS_ORDER, color=[lib.STATUS_COLORS[x] + "33" for x in lib.STATUS_ORDER]),
            "drivers": st.column_config.ListColumn("Why (SHAP drivers)", width="large"),
            "region": "Region", "outlet_size": st.column_config.TextColumn("Size", width=50),
            "sales_rep": "Rep",
            "recency_days": st.column_config.NumberColumn("Last order", format="%d d"),
        })

lib.maybe_outlet_dialog()

top_cell = hm.stack().idxmax() if hm.size else ("–", "–")
lib.insights([x for x in [
    f"**{len(risky):,} of {len(active):,} active outlets** need attention or are at risk, carrying "
    f"**{lib.money(active.exp_risk.sum())}** of expected annual revenue at risk.",
    f"**Hot spot:** {top_cell[0]} in {top_cell[1]} holds the most revenue at risk "
    f"({lib.money(hm.loc[top_cell]) if hm.size else '–'}).",
    (f"**Rep with most at stake:** {reps.index[-1]} ({lib.money(reps.exp.iloc[-1])} across {int(reps.n.iloc[-1])} "
     "flagged outlets).") if len(reps) else None,
    (f"**{(active.recency_days >= 21).sum()} active outlets** have been silent for three weeks or more; the longest "
     f"gap is {quiet.recency_days.max():.0f} days ({quiet.outlet_name.iloc[0]}).") if len(quiet) else None,
    f"**{len(churned_recent):,} outlets** placed their last order in the {W.label} and have since stopped ordering.",
] if x])
