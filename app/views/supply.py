from statistics import NormalDist

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import lib

ctx = lib.header("Supply chain", "local_shipping", filters=("warehouse", "tier"))
W = ctx.win
inv = lib.results().get("inventory_results", {})
ss = lib.apply(lib.load("safety_stock"), ctx)
so = lib.apply(lib.load("stockout_latest"), ctx)
hist = lib.apply(lib.load("stockout_history"), ctx).copy()
hist["snapshot_date"] = pd.to_datetime(hist.snapshot_date)
fc = lib.apply(lib.load("forecast_weekly"), ctx).copy()
fc["week"] = pd.to_datetime(fc.week)
sal = lib.apply(lib.sales(), ctx)
if ss.empty:
    st.warning("No SKU-warehouse lines match these filters.")
    st.stop()

# ------------------------------------------------------------------ KPIs
fm = sal.groupby("month").agg(o=("qty_ordered", "sum"), d=("qty_delivered", "sum")).reindex(lib.MONTHS).fillna(0)
fill = lambda m: fm.loc[m, "d"].sum() / fm.loc[m, "o"].sum()  # noqa: E731
f_cur, f_a, f_b = fill(W.cur), fill(W.a), fill(W.b)
spark = (fm.d / fm.o).loc[lib.MONTHS[-max(W.n, 12):]]
lib.section("Service & inventory health", "Fill rate = delivered ÷ ordered cases. Alerts come from a Thursday check of "
                                          "projected stock vs Friday–Sunday demand plus safety stock.",
            sql=["feat.daily_sku_demand", "bi.stockout_risk_latest"], key="sv",
            export=so, export_name="brewmetrics_stockout_check.csv")
k = st.columns(5)
lib.kpi(k[0], "Fill rate", lib.pct(f_cur), f"{(f_a - f_b) * 100:+.2f} pts {W.vs}", spark=spark.round(4), kind="line",
        help="Tier filter applies (the warehouse filter does not: orders are not tagged by warehouse here).")
lib.kpi(k[1], "Weekend alerts", f"{int(so.risk_flag.sum())}", f"of {len(so)} lines", neutral=True,
        help="SKU-warehouse lines flagged at the latest Thursday check.")
lib.kpi(k[2], "Shortfalls caught", f"{inv.get('flag_recall', 0):.0%}", f"precision {inv.get('flag_precision', 0):.0%}",
        neutral=True, help="Back-test: of weekends that actually ran short, the share flagged on Thursday.")
wape, wape_n = inv.get("wape_daily_rolling4", 0), inv.get("wape_daily_naive", 0)
lib.kpi(k[3], "Daily forecast WAPE", f"{wape:.1%}", f"{(wape - wape_n) * 100:+.1f} pts vs naive", inverse=True)
lib.kpi(k[4], "Safety stock (units)", lib.num(ss.ss_units.sum()), "at 95% service", neutral=True)

# ------------------------------------------------------------------ gauge + tightest lines
c1, c2 = st.columns([1, 1.6], gap="small")
target = 0.98
with c1, lib.card("Service level", f"Fill rate vs a {target:.0%} target · {W.label}", key="svc"):
    fig = go.Figure(go.Indicator(
        mode="gauge+number+delta", value=f_cur * 100,
        number=dict(suffix="%", valueformat=".1f", font=dict(size=44, color=lib.INK)),
        delta=dict(reference=target * 100, valueformat=".2f", suffix=" pts", increasing=dict(color=lib.UP),
                   decreasing=dict(color=lib.DOWN)),
        gauge=dict(axis=dict(range=[90, 100], ticksuffix="%", tickcolor=lib.AXIS, tickfont=dict(color=lib.INK2)),
                   bar=dict(color=lib.ACCENT, thickness=0.3), bgcolor="#f1f2f5", borderwidth=0,
                   steps=[dict(range=[90, target * 100], color="#fdecec"), dict(range=[target * 100, 100],
                                                                               color="#e8f6ee")],
                   threshold=dict(line=dict(color=lib.INK, width=3), thickness=0.85, value=target * 100))))
    fig.update_layout(margin=dict(t=30, b=10, l=46, r=46))
    lib.chart(fig, 300, key="sp_gauge")
    lib.note(f"{fm.loc[W.cur, 'o'].sum() - fm.loc[W.cur, 'd'].sum():,.0f} cases ordered but not delivered in the "
             f"{W.label}.")

a = so.sort_values("gap_units", ascending=False).head(12)[::-1]
lab = a.sku_name.str.replace(r" \d+x\d+.*$", "", regex=True) + " · " + a.warehouse_name.str.split().str[0]
with c2, lib.card("Tightest lines this weekend", "Projected stock (bar) vs weekend forecast + safety stock (tick)",
                  verified="Back-tested: the Thursday check caught "
                           f"{inv.get('flag_recall', 0):.0%} of real weekend shortfalls", key="tight",
                  data=so.sort_values("gap_units", ascending=False)):
    fig = go.Figure()
    fig.add_bar(x=a.projected_on_hand, y=lab, orientation="h", name="Projected on hand",
                marker_color=np.where(a.risk_flag, "#f6b3b3", "#c7c6f5"),
                hovertemplate="%{y}<br>On hand %{x:,.0f}<extra></extra>")
    fig.add_scatter(x=a.wkend_fcst + a.ss_units, y=lab, mode="markers", name="Weekend need (forecast + SS)",
                    marker=dict(symbol="line-ns", size=20, line=dict(width=3, color=lib.INK)),
                    hovertemplate="Need %{x:,.0f}<extra></extra>")
    fig.update_layout(xaxis=dict(title="Units", showgrid=True), yaxis=dict(showgrid=False), bargap=0.3)
    lib.chart(fig, 380, key="sp_tight")

# ------------------------------------------------------------------ safety stock calculator
lib.section("Safety-stock calculator", "SS = Z·σ·√LT per SKU-warehouse from daily demand. Change the service target "
                                       "and lead times to see the inventory cost.", key="ssc",
            export=ss, export_name="brewmetrics_safety_stock.csv")
with st.container(border=True):
    c0, c1_ = st.columns([1, 2.6], gap="large")
    with c0:
        svc = st.select_slider("Target service level", [0.80, 0.85, 0.90, 0.95, 0.975, 0.99, 0.995, 0.999], 0.95,
                               format_func=lambda x: f"{x:.1%}", key="ss_svc")
        z = NormalDist().inv_cdf(svc)
        lt_mult = st.slider("Lead-time multiplier", 0.5, 2.0, 1.0, 0.1, key="ss_lt",
                            help="Stress-test slower supplier lead times.")
        use_ltv = st.toggle("Include lead-time variability", value=False, key="ss_ltv",
                            help="SS = Z·√(LT·σd² + d̄²·σLT²) instead of Z·σd·√LT")
        st.markdown(f"<span class='bm-pill'>Z = {z:.2f}</span><span class='bm-pill'>stockout risk "
                    f"{1 - svc:.1%} per cycle</span>", unsafe_allow_html=True)
    LT = ss.lead_time_days_mean * lt_mult

    def ss_at(zz):
        if use_ltv:
            return zz * np.sqrt(LT * ss.sd_daily_demand ** 2 + ss.avg_daily_demand ** 2 * (ss.lead_time_days_sd * lt_mult) ** 2)
        return zz * ss.sd_daily_demand * np.sqrt(LT)

    v = ss.assign(ss_new=ss_at(z))
    v = v.assign(rop_new=v.avg_daily_demand * LT + v.ss_new, days_cover=v.ss_new / v.avg_daily_demand.replace(0, np.nan))
    with c1_:
        kk = st.columns(3)
        lib.kpi(kk[0], "Total safety stock", f"{v.ss_new.sum():,.0f} units",
                f"{lib.pct(v.ss_new.sum() / ss.ss_units.sum() - 1, sign=True)} vs current plan", neutral=True)
        lib.kpi(kk[1], "Average buffer", f"{v.days_cover.mean():.1f} days", "of demand", neutral=True)
        lib.kpi(kk[2], "Reorder points", f"{v.rop_new.sum():,.0f} units", "sum across lines", neutral=True)
        cv = pd.DataFrame([(sl, ss_at(NormalDist().inv_cdf(sl)).sum()) for sl in np.linspace(0.80, 0.999, 60)],
                          columns=["service", "units"])
        fig = go.Figure(go.Scatter(x=cv.service, y=cv.units, mode="lines", line=dict(color=lib.ACCENT, width=2.5),
                                   fill="tozeroy", fillcolor="rgba(91,91,214,0.08)",
                                   hovertemplate="Service %{x:.1%}<br>%{y:,.0f} units<extra></extra>"))
        fig.add_scatter(x=[svc], y=[v.ss_new.sum()], mode="markers", marker=dict(size=13, color=lib.DOWN),
                        hovertemplate="Selected %{x:.1%}: %{y:,.0f} units<extra></extra>")
        fig.update_layout(xaxis=dict(title="Cycle service level", tickformat=".0%", showgrid=True),
                          yaxis=dict(tickformat="~s"), showlegend=False, margin=dict(t=20))
        st.markdown('<div class="bm-card-t">The cost of service</div><div class="bm-card-s">Total safety stock '
                    'needed for each service target: the last points of service are the most expensive</div>',
                    unsafe_allow_html=True)
        lib.chart(fig, 250, key="sp_cos")

c3, c4 = st.columns([1.3, 1], gap="small")
with c3, lib.card("Where the buffer sits", "Safety stock by warehouse → tier → SKU (click a box to zoom)", key="tree"):
    tm = v.assign(units=v.ss_new.clip(lower=0.1))
    fig = px.treemap(tm, path=[px.Constant("All warehouses"), "warehouse_name", "tier", "sku_name"], values="units",
                     color="tier", color_discrete_map={**lib.TIER_COLORS, "(?)": "#e2e2fb"}, maxdepth=3)
    fig.update_traces(marker=dict(line=dict(color="white", width=2)), root_color="#f5f6f8",
                      hovertemplate="<b>%{label}</b><br>%{value:,.0f} units<br>%{percentRoot:.1%} of total<extra></extra>")
    fig.update_layout(margin=dict(t=4, l=0, r=0, b=0))
    lib.chart(fig, 400, key="sp_tree")
with c4, lib.card("Demand level vs volatility", "Bubble = safety stock; log scales", key="vol"):
    fig = go.Figure()
    for t in lib.TIER_ORDER:
        d = v[v.tier == t]
        if d.empty:
            continue
        fig.add_scatter(x=d.avg_daily_demand, y=d.sd_daily_demand, mode="markers", name=t, text=d.sku_name,
                        customdata=np.c_[d.warehouse_name, d.ss_new, d.rop_new],
                        marker=dict(color=lib.TIER_COLORS[t], size=np.clip(np.sqrt(d.ss_new) * 1.3, 6, 32), opacity=0.8,
                                    line=dict(width=1.5, color="white")),
                        hovertemplate="<b>%{text}</b><br>%{customdata[0]}<br>Demand %{x:.1f}/day · σ %{y:.1f}"
                                      "<br>SS %{customdata[1]:,.0f} · ROP %{customdata[2]:,.0f}<extra></extra>")
    fig.update_layout(xaxis=dict(title="Average daily demand (units)", type="log", showgrid=True, dtick=1),
                      yaxis=dict(title="σ daily demand", type="log", dtick=1), legend=dict(traceorder="normal"))
    lib.chart(fig, 400, key="sp_vol")

# ------------------------------------------------------------------ forecast
lib.section("Forecast vs actual", "4-week same-weekday rolling average, aggregated to weeks. Naive = last week.",
            key="fcs", sql=["feat.weekly_sku_demand"])
g = fc.groupby("week")[["actual_units", "forecast_units", "naive_units"]].sum().reset_index()
g = g[g.forecast_units > 0]
if len(g) > 2 and g.actual_units.iloc[-1] < 0.6 * g.actual_units.iloc[:-1].median():
    g = g.iloc[:-1]                                      # drop the partial final week
g = g[g.week >= W.cur[0]] if len(g[g.week >= W.cur[0]]) > 4 else g
wp = (g.actual_units - g.forecast_units).abs().sum() / g.actual_units.sum()
wn = (g.actual_units - g.naive_units).abs().sum() / g.actual_units.sum()
c5, c6 = st.columns([1.8, 1], gap="small")
with c5, lib.card("Weekly demand", f"Weekly WAPE {wp:.1%} vs naive {wn:.1%} · FY2025 scoring window", key="fc",
                  data=g) as slot:
    with slot:
        show_naive = st.toggle("Naive", key="fc_naive")
    fig = go.Figure()
    fig.add_scatter(x=g.week, y=g.forecast_units * 1.2, line=dict(width=0), hoverinfo="skip", showlegend=False)
    fig.add_scatter(x=g.week, y=g.forecast_units * 0.8, line=dict(width=0), fill="tonexty",
                    fillcolor="rgba(234,106,31,0.10)", name="±20% band", hoverinfo="skip")
    fig.add_scatter(x=g.week, y=g.actual_units, name="Actual", line=dict(color=lib.ACCENT, width=2),
                    hovertemplate="Actual %{y:,.0f}<extra></extra>")
    fig.add_scatter(x=g.week, y=g.forecast_units, name="Forecast", line=dict(color=lib.SERIES[2], width=2, dash="dash"),
                    hovertemplate="Forecast %{y:,.0f}<extra></extra>")
    if show_naive:
        fig.add_scatter(x=g.week, y=g.naive_units, name="Naive", line=dict(color="#94a3b8", width=1.5, dash="dot"),
                        hovertemplate="Naive %{y:,.0f}<extra></extra>")
    fig.update_layout(hovermode="x unified", yaxis=dict(tickformat="~s"), xaxis=dict(tickformat="%b %y"),
                      legend=dict(traceorder="normal"))
    lib.annotate(fig, ctx, lo=g.week.min(), hi=g.week.max())
    lib.chart(fig, 360, key="sp_fc")
err = fc.assign(err=fc.forecast_units - fc.actual_units).groupby("tier").agg(
    ae=("err", lambda x: x.abs().sum()), e=("err", "sum"), a=("actual_units", "sum")).reindex(lib.TIER_ORDER).dropna()
err["WAPE"], err["Bias"] = err.ae / err.a, err.e / err.a
with c6, lib.card("Accuracy by tier", "Weekly WAPE and bias (forecast − actual)", key="acc", data=err.reset_index()):
    fig = go.Figure()
    fig.add_bar(x=err.index, y=err.WAPE, name="WAPE", marker_color=[lib.TIER_COLORS[t] for t in err.index],
                text=[f"{x:.1%}" for x in err.WAPE], textposition="outside", textfont=dict(color=lib.INK2))
    fig.add_bar(x=err.index, y=err.Bias, name="Bias", marker_color="#d5d8de",
                text=[f"{x:+.1%}" for x in err.Bias], textposition="outside", textfont=dict(color=lib.INK2))
    fig.update_layout(barmode="group", yaxis=dict(tickformat=".0%"))
    lib.chart(fig, 360, key="sp_acc")

# ------------------------------------------------------------------ back-test
c7, c8 = st.columns([1.4, 1], gap="small")
hw = hist.groupby([pd.Grouper(key="snapshot_date", freq="MS"), "warehouse_name"]).risk_flag.sum().reset_index()
piv = hw.pivot(index="warehouse_name", columns="snapshot_date", values="risk_flag").fillna(0)
with c7, lib.card("Stockout flags by month", "Thursday flags per warehouse", key="flags",
                  data=piv.rename(columns=lambda c: c.strftime("%Y-%m")).reset_index()):
    fig = go.Figure(go.Heatmap(z=piv.values, x=piv.columns, y=piv.index, colorscale=lib.HEAT[:5], xgap=3, ygap=3,
                               showscale=False, hovertemplate="%{y} · %{x|%b %Y}<br>%{z:.0f} flags<extra></extra>"))
    fig.update_layout(xaxis=dict(showgrid=False, tickformat="%b %y"), yaxis=dict(showgrid=False))
    lib.chart(fig, 230, key="sp_flags")
    lib.ramp_legend(lib.HEAT[:5], "Fewer flags", "More flags")
bt = hist.assign(hit=hist.risk_flag & hist.actual_weekend_short)
m = bt.groupby(pd.Grouper(key="snapshot_date", freq="QS")).agg(short=("actual_weekend_short", "sum"),
                                                               hit=("hit", "sum")).reset_index()
m["recall"] = m.hit / m.short.replace(0, np.nan)
with c8, lib.card("Back-test by quarter", "Share of real weekend shortfalls flagged on Thursday", key="bt",
                  data=m):
    fig = go.Figure(go.Bar(x=m.snapshot_date, y=m.recall, marker_color=lib.ACCENT,
                           text=[f"{x:.0%}" if pd.notna(x) else "" for x in m.recall], textposition="outside",
                           textfont=dict(color=lib.INK2), hovertemplate="%{x|%b %Y}<br>caught %{y:.0%}<extra></extra>"))
    fig.update_layout(yaxis=dict(tickformat=".0%", range=[0, 1.15]), xaxis=dict(tickformat="Q%q %y", dtick="M3"))
    lib.chart(fig, 266, key="sp_bt")

al = so[so.risk_flag].sort_values("gap_units", ascending=False)
snap = pd.to_datetime(lib.load("stockout_latest").snapshot_date.iloc[0]).strftime("%a %d %b %Y")
with lib.card("Weekend alert list", f"Latest Thursday check, {snap} · lines short of weekend forecast + safety stock",
              key="alerts", data=al) as slot:
    with slot:
        st.markdown(f'<span class="bm-count">{len(al)} alerts</span>', unsafe_allow_html=True)
    st.dataframe(al[["warehouse_name", "sku_name", "tier", "projected_on_hand", "wkend_fcst", "ss_units", "gap_units"]],
                 hide_index=True, column_config={
                     "warehouse_name": "Warehouse", "sku_name": st.column_config.TextColumn("SKU", width="large"),
                     "tier": "Tier",
                     "projected_on_hand": st.column_config.NumberColumn("Projected on hand", format="localized"),
                     "wkend_fcst": st.column_config.NumberColumn("Fri–Sun forecast", format="%.0f"),
                     "ss_units": st.column_config.NumberColumn("Safety stock", format="%.0f"),
                     "gap_units": st.column_config.ProgressColumn("Gap (units)", format="%.0f", min_value=0,
                                                                  max_value=float(max(so.gap_units.max(), 1)))})

lib.insights([
    f"**Fill rate {lib.pct(f_cur)}** in the {W.label} ({(f_a - f_b) * 100:+.2f} pts {W.vs}); "
    f"{'above' if f_cur >= target else 'below'} the {target:.0%} target.",
    f"**{int(so.risk_flag.sum())} SKU-warehouse lines** are flagged for the coming weekend; the biggest gap is "
    f"{al.sku_name.iloc[0]} at {al.warehouse_name.iloc[0]} ({al.gap_units.iloc[0]:,.0f} units)." if len(al) else
    "**No weekend alerts** for the lines in scope.",
    f"**Moving from 95% to 99% service** would need {lib.pct(ss_at(NormalDist().inv_cdf(0.99)).sum() / ss_at(NormalDist().inv_cdf(0.95)).sum() - 1, sign=True)} more safety stock.",
    f"**Forecast:** weekly WAPE {wp:.1%} vs {wn:.1%} for the naive last-week forecast.",
])
