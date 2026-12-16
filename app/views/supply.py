from statistics import NormalDist

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import lib

lib.hero("Supply chain", "Which SKUs will run out before the weekend?",
         "Safety stock Z·σ·√LT per SKU-warehouse, a 4-week same-weekday rolling forecast, and a Thursday check "
         "that flags any line whose stock won't cover Friday–Sunday demand plus safety stock.")

ss = lib.load("safety_stock")
inv = lib.results().get("inventory_results", {})
so = lib.load("stockout_latest")
hist = lib.load("stockout_history")
fc = lib.load("forecast_weekly")
fc["week"] = pd.to_datetime(fc.week)

k = st.columns(5)
s_all = lib.sales()
fill = s_all.qty_delivered.sum() / s_all.qty_ordered.sum()
k[0].metric("Fill rate", f"{fill:.1%}", border=True)
k[1].metric("Weekend alerts", f"{int(so.risk_flag.sum())}", f"of {len(so)} lines", delta_color="off",
            delta_arrow="off", border=True)
k[2].metric("Shortfalls caught", f"{inv.get('flag_recall', 0):.0%}",
            f"precision {inv.get('flag_precision', 0):.0%}", delta_color="off", delta_arrow="off", border=True,
            help="Of weekends that actually ran short, the share flagged on Thursday.")
k[3].metric("Daily forecast WAPE", f"{inv.get('wape_daily_rolling4', 0):.1%}",
            f"{inv.get('wape_daily_rolling4', 0) - inv.get('wape_daily_naive', 0):+.1%} vs naive", delta_color="inverse",
            border=True)
k[4].metric("Checks back-tested", f"{inv.get('n_thursday_checks', 0):,}", border=True)

tab_ss, tab_alert, tab_fc = st.tabs(["Safety-stock calculator", "Weekend stockout radar", "Forecast vs actual"])

# ================================================================== safety stock
with tab_ss:
    c0, c1 = st.columns([1, 2.3], gap="large")
    with c0:
        svc = st.select_slider("Target service level", [0.80, 0.85, 0.90, 0.95, 0.975, 0.99, 0.995, 0.999], 0.95,
                               format_func=lambda x: f"{x:.1%}")
        z = NormalDist().inv_cdf(svc)
        lt_mult = st.slider("Lead-time multiplier", 0.5, 2.0, 1.0, 0.1,
                            help="Stress-test slower supplier lead times.")
        use_ltv = st.toggle("Include lead-time variability", value=False,
                            help="SS = Z·√(LT·σd² + d̄²·σLT²) instead of Z·σd·√LT")
        whs = st.multiselect("Warehouse", sorted(ss.warehouse_name.unique()), placeholder="All warehouses")
        st.markdown(f"<span class='nb-pill'>Z = {z:.2f}</span>", unsafe_allow_html=True)

    v = ss[ss.warehouse_name.isin(whs)] if whs else ss.copy()
    LT = v.lead_time_days_mean * lt_mult
    if use_ltv:
        v = v.assign(ss_new=z * np.sqrt(LT * v.sd_daily_demand ** 2 + v.avg_daily_demand ** 2 *
                                        (v.lead_time_days_sd * lt_mult) ** 2))
    else:
        v = v.assign(ss_new=z * v.sd_daily_demand * np.sqrt(LT))
    v = v.assign(rop_new=v.avg_daily_demand * LT + v.ss_new,
                 days_cover=lambda x: x.ss_new / x.avg_daily_demand.replace(0, np.nan))
    base_total = (ss[ss.warehouse_name.isin(whs)] if whs else ss).ss_units.sum()

    with c1:
        kk = st.columns(3)
        kk[0].metric("Total safety stock", f"{v.ss_new.sum():,.0f} units",
                     lib.pct(v.ss_new.sum() / base_total - 1, sign=True) + " vs current plan", delta_color="off", border=True)
        kk[1].metric("Avg cover held as buffer", f"{v.days_cover.mean():.1f} days", border=True)
        kk[2].metric("Stockout risk", f"{1 - svc:.1%}", "per replenishment cycle", delta_color="off",
                     delta_arrow="off", border=True)
        with st.container(border=True):
            curve = []
            for sl in np.linspace(0.80, 0.999, 60):
                zz = NormalDist().inv_cdf(sl)
                if use_ltv:
                    tot = (zz * np.sqrt(LT * v.sd_daily_demand ** 2 + v.avg_daily_demand ** 2 *
                                        (v.lead_time_days_sd * lt_mult) ** 2)).sum()
                else:
                    tot = (zz * v.sd_daily_demand * np.sqrt(LT)).sum()
                curve.append((sl, tot))
            cv = pd.DataFrame(curve, columns=["service", "units"])
            fig = go.Figure(go.Scatter(x=cv.service, y=cv.units, mode="lines", line=dict(color=lib.POS, width=2.5),
                                       fill="tozeroy", fillcolor="rgba(37,125,224,0.08)",
                                       hovertemplate="Service %{x:.1%}<br>%{y:,.0f} units<extra></extra>"))
            fig.add_scatter(x=[svc], y=[v.ss_new.sum()], mode="markers", marker=dict(size=13, color=lib.NEG),
                            hovertemplate="Selected %{x:.1%}: %{y:,.0f} units<extra></extra>")
            fig.update_layout(title="The cost of service: total safety stock vs target service level",
                              xaxis=dict(title="Cycle service level", tickformat=".0%", showgrid=True),
                              yaxis=dict(title="Units", tickformat="~s"), showlegend=False)
            lib.chart(fig, 300)

    c2, c3 = st.columns([1.3, 1], gap="medium")
    with c2, st.container(border=True):
        tm = v.assign(units=v.ss_new.clip(lower=0.1))
        fig = px.treemap(tm, path=[px.Constant("All warehouses"), "warehouse_name", "tier", "sku_name"], values="units",
                         color="tier", color_discrete_map={**lib.TIER_COLORS, "(?)": "#e8ebef"}, maxdepth=3)
        fig.update_traces(marker=dict(line=dict(color="white", width=2)), root_color="#f6f7f9",
                          hovertemplate="<b>%{label}</b><br>%{value:,.0f} units<br>%{percentRoot:.1%} of total<extra></extra>")
        fig.update_layout(title="Where the buffer sits: warehouse → tier (click a box for SKUs)", margin=dict(t=40))
        lib.chart(fig, 420)
    with c3, st.container(border=True):
        sc = v.copy()
        fig = px.scatter(sc, x="avg_daily_demand", y="sd_daily_demand", size="ss_new", color="tier",
                         color_discrete_map=lib.TIER_COLORS, category_orders={"tier": lib.TIER_ORDER},
                         hover_name="sku_name", custom_data=["warehouse_name", "ss_new", "rop_new"], size_max=28)
        fig.update_traces(hovertemplate="<b>%{hovertext}</b><br>%{customdata[0]}<br>Demand %{x:.1f}/day · σ %{y:.1f}"
                                        "<br>SS %{customdata[1]:,.0f} · ROP %{customdata[2]:,.0f}<extra></extra>",
                          marker=dict(line=dict(width=1.5, color="white")))
        fig.update_layout(title="Demand level vs volatility (bubble = safety stock)",
                          xaxis=dict(title="Avg daily demand (units)", showgrid=True, type="log", dtick=1),
                          yaxis=dict(title="σ daily demand", type="log", dtick=1))
        lib.chart(fig, 420)

    st.dataframe(v.sort_values("ss_new", ascending=False)[
        ["warehouse_name", "sku_name", "tier", "avg_daily_demand", "sd_daily_demand", "lead_time_days_mean",
         "ss_units", "ss_new", "rop_new", "days_cover"]], hide_index=True, height=300, column_config={
        "warehouse_name": "Warehouse", "sku_name": "SKU", "tier": "Tier",
        "avg_daily_demand": st.column_config.NumberColumn("d̄ / day", format="%.1f"),
        "sd_daily_demand": st.column_config.NumberColumn("σ / day", format="%.1f"),
        "lead_time_days_mean": st.column_config.NumberColumn("LT days", format="%.1f"),
        "ss_units": st.column_config.NumberColumn("SS @95%", format="%.0f"),
        "ss_new": st.column_config.NumberColumn("SS (scenario)", format="%.0f"),
        "rop_new": st.column_config.NumberColumn("Reorder point", format="%.0f"),
        "days_cover": st.column_config.NumberColumn("Buffer days", format="%.1f")})

# ================================================================== alerts
with tab_alert:
    snap = pd.to_datetime(so.snapshot_date.iloc[0]).strftime("%a %d %b %Y")
    lib.callout(f"<b>Latest Thursday check: {snap}.</b> A line is flagged when projected on-hand + inbound < "
                "Friday–Sunday forecast + safety stock. Gap = how many units short of that cover.")
    st.write("")
    c1, c2 = st.columns([1.25, 1], gap="medium")
    with c1, st.container(border=True):
        a = so.sort_values("gap_units", ascending=False).head(15)[::-1]
        fig = go.Figure()
        fig.add_bar(x=a.projected_on_hand, y=a.sku_name + " · " + a.warehouse_name.str.split().str[0],
                    orientation="h", name="Projected on hand", marker_color="#b6d5f8")
        fig.add_scatter(x=a.wkend_fcst + a.ss_units, y=a.sku_name + " · " + a.warehouse_name.str.split().str[0],
                        mode="markers", name="Weekend forecast + SS",
                        marker=dict(symbol="line-ns", size=18, line=dict(width=3, color=lib.NEG)))
        fig.update_layout(title="Tightest 15 lines: stock vs weekend requirement",
                          xaxis=dict(title="Units", showgrid=True), yaxis=dict(showgrid=False),
                          margin=dict(l=8))
        lib.chart(fig, 460)
    with c2, st.container(border=True):
        h = hist.copy()
        h["snapshot_date"] = pd.to_datetime(h.snapshot_date)
        hw = h.groupby([pd.Grouper(key="snapshot_date", freq="MS"), "warehouse_name"]).agg(
            flags=("risk_flag", "sum"), short=("actual_weekend_short", "sum")).reset_index()
        piv = hw.pivot(index="warehouse_name", columns="snapshot_date", values="flags").fillna(0)
        fig = go.Figure(go.Heatmap(z=piv.values, x=piv.columns, y=piv.index, colorscale=["#fff4e5", "#f18a59", "#b3261e"],
                                   xgap=2, ygap=2, colorbar=dict(title="flags", thickness=10, outlinewidth=0),
                                   hovertemplate="%{y} · %{x|%b %Y}<br>%{z:.0f} Thursday flags<extra></extra>"))
        fig.update_layout(title="Stockout flags per month and warehouse", xaxis=dict(showgrid=False, dtick="M3",
                                                                                     tickformat="%b %y"),
                          yaxis=dict(showgrid=False))
        lib.chart(fig, 220)
        bt = h.assign(hit=h.risk_flag & h.actual_weekend_short)
        m = bt.groupby(pd.Grouper(key="snapshot_date", freq="QS")).agg(flags=("risk_flag", "sum"),
                                                                       short=("actual_weekend_short", "sum"),
                                                                       hit=("hit", "sum")).reset_index()
        m["recall"] = m.hit / m.short.replace(0, np.nan)
        fig = go.Figure(go.Bar(x=m.snapshot_date, y=m.recall, marker_color=lib.POS,
                               text=[f"{x:.0%}" if pd.notna(x) else "" for x in m.recall], textposition="outside",
                               hovertemplate="%{x|Q%q %Y}<br>caught %{y:.0%}<extra></extra>"))
        fig.update_layout(title="Back-test: share of real shortfalls flagged, by quarter",
                          yaxis=dict(tickformat=".0%", range=[0, 1.15]), xaxis=dict(dtick="M3", tickformat="%b %y"))
        lib.chart(fig, 220)
    st.dataframe(so[so.risk_flag].sort_values("gap_units", ascending=False)[
        ["warehouse_name", "sku_name", "tier", "projected_on_hand", "wkend_fcst", "ss_units", "gap_units"]],
        hide_index=True, column_config={
            "warehouse_name": "Warehouse", "sku_name": "SKU", "tier": "Tier",
            "projected_on_hand": st.column_config.NumberColumn("Projected on hand", format="%d"),
            "wkend_fcst": st.column_config.NumberColumn("Fri–Sun forecast", format="%.0f"),
            "ss_units": st.column_config.NumberColumn("Safety stock", format="%.0f"),
            "gap_units": st.column_config.ProgressColumn("Gap (units)", format="%.0f", min_value=0,
                                                         max_value=float(max(so.gap_units.max(), 1)))})

# ================================================================== forecast
with tab_fc:
    c0, c1, c2 = st.columns([1, 1.6, 1])
    wh = c0.selectbox("Warehouse", ["All"] + sorted(fc.warehouse_name.unique()))
    sku_opts = ["All SKUs"] + sorted(fc.sku_name.unique())
    sku = c1.selectbox("SKU", sku_opts)
    show_naive = c2.toggle("Show naive forecast", value=False)
    f = fc
    if wh != "All":
        f = f[f.warehouse_name == wh]
    if sku != "All SKUs":
        f = f[f.sku_name == sku]
    g = f.groupby("week")[["actual_units", "forecast_units", "naive_units"]].sum().reset_index()
    g = g[g.forecast_units > 0]
    wape = (g.actual_units - g.forecast_units).abs().sum() / g.actual_units.sum()
    wape_n = (g.actual_units - g.naive_units).abs().sum() / g.actual_units.sum()
    with st.container(border=True):
        fig = go.Figure()
        fig.add_scatter(x=g.week, y=g.forecast_units * 1.2, line=dict(width=0), hoverinfo="skip", showlegend=False)
        fig.add_scatter(x=g.week, y=g.forecast_units * 0.8, line=dict(width=0), fill="tonexty",
                        fillcolor="rgba(244,114,48,0.10)", name="±20% band", hoverinfo="skip")
        fig.add_scatter(x=g.week, y=g.actual_units, name="Actual demand", line=dict(color=lib.POS, width=2),
                        hovertemplate="Actual %{y:,.0f}<extra></extra>")
        fig.add_scatter(x=g.week, y=g.forecast_units, name="4-week rolling forecast",
                        line=dict(color=lib.SERIES[1], width=2, dash="dash"),
                        hovertemplate="Forecast %{y:,.0f}<extra></extra>")
        if show_naive:
            fig.add_scatter(x=g.week, y=g.naive_units, name="Naive (last week)",
                            line=dict(color="#9aa3ad", width=1.5, dash="dot"), hovertemplate="Naive %{y:,.0f}<extra></extra>")
        fig.update_layout(title=f"Weekly units: forecast vs actual · WAPE {wape:.1%} (naive {wape_n:.1%})",
                          hovermode="x unified", yaxis=dict(title=None, tickformat="~s"),
                          xaxis=dict(dtick="M2", tickformat="%b %y"),
                          )
        fig.update_xaxes(rangeslider=dict(visible=True, thickness=0.06))
        lib.chart(fig, 420)
    with st.container(border=True):
        err = f.assign(err=f.forecast_units - f.actual_units)
        e = err.groupby("tier").apply(lambda x: pd.Series({
            "WAPE": (x.err.abs().sum() / x.actual_units.sum()) if x.actual_units.sum() else np.nan,
            "Bias": x.err.sum() / x.actual_units.sum() if x.actual_units.sum() else np.nan}),
            include_groups=False).reset_index()
        fig = go.Figure()
        fig.add_bar(x=e.tier, y=e.WAPE, name="WAPE", marker_color=[lib.TIER_COLORS.get(t, lib.POS) for t in e.tier],
                    text=[f"{x:.1%}" for x in e.WAPE], textposition="outside")
        fig.add_bar(x=e.tier, y=e.Bias, name="Bias (forecast − actual)", marker_color="#d6dbe1",
                    text=[f"{x:+.1%}" for x in e.Bias], textposition="outside")
        fig.update_layout(title="Forecast accuracy by tier", barmode="group", yaxis=dict(tickformat=".0%"))
        lib.chart(fig, 300)
