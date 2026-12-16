import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import lib

lib.hero("Commercial overview", "Where did FY2025 net revenue come from?",
         "3,000 B2B outlets · 48 SKUs across Core, Premium and Zero-Alcohol · FY2024 → FY2025. "
         "Filter the business below; every chart and the Price-Volume-Mix bridge recompute live.")

s = lib.sales()

# ------------------------------------------------------------------ filters (one row)
f1, f2, f3, f4 = st.columns([1.2, 1.6, 1.4, 1.0])
regions = f1.multiselect("Region", sorted(s.region.unique()), placeholder="All regions")
channels = f2.multiselect("Channel", sorted(s.channel.unique()), placeholder="All channels")
tiers = f3.pills("Tier", lib.TIER_ORDER, selection_mode="multi", default=lib.TIER_ORDER)
premise = f4.segmented_control("Premise", ["All", "On", "Off"], default="All")

m = pd.Series(True, index=s.index)
if regions:
    m &= s.region.isin(regions)
if channels:
    m &= s.channel.isin(channels)
if tiers:
    m &= s.tier.isin(tiers)
if premise and premise != "All":
    m &= s.premise_type.eq(premise)
d = s[m]
if d.empty:
    st.warning("No sales match these filters.")
    st.stop()


# ------------------------------------------------------------------ KPI row
def yr(df, y):
    return df[df.year == y]


a, b = yr(d, 2025), yr(d, 2024)


def k(df):
    nr, hl = df.net_revenue.sum(), df.volume_hl.sum()
    return {"nr": nr, "hl": hl, "nrhl": nr / hl if hl else 0, "gm": (nr - df.cogs.sum()) / nr if nr else 0,
            "promo": df.loc[df.on_promo, "net_revenue"].sum() / nr if nr else 0,
            "fill": df.qty_delivered.sum() / df.qty_ordered.sum() if df.qty_ordered.sum() else 0}


k1, k0 = k(a), k(b)
monthly = d.groupby("month").agg(nr=("net_revenue", "sum"), hl=("volume_hl", "sum"), cogs=("cogs", "sum"),
                                 qo=("qty_ordered", "sum"), qd=("qty_delivered", "sum")).reset_index()
monthly["nrhl"] = monthly.nr / monthly.hl
monthly["gm"] = (monthly.nr - monthly.cogs) / monthly.nr
spark = monthly.tail(12)

cols = st.columns(5)
cols[0].metric("Net revenue FY25", lib.money(k1["nr"]), lib.pct(k1["nr"] / k0["nr"] - 1, sign=True) + " vs FY24",
               border=True, chart_data=spark.nr.round(0).tolist(), chart_type="area")
cols[1].metric("Volume FY25", f"{lib.num(k1['hl'])} hL", lib.pct(k1["hl"] / k0["hl"] - 1, sign=True) + " vs FY24",
               border=True, chart_data=spark.hl.round(0).tolist(), chart_type="area")
cols[2].metric("Net revenue per hL", f"${k1['nrhl']:,.1f}", lib.pct(k1["nrhl"] / k0["nrhl"] - 1, sign=True) + " vs FY24",
               border=True, chart_data=spark.nrhl.round(1).tolist(), chart_type="line")
cols[3].metric("Gross margin", lib.pct(k1["gm"]), f"{(k1['gm'] - k0['gm']) * 100:+.1f} pts vs FY24",
               border=True, chart_data=spark.gm.round(4).tolist(), chart_type="line")
cols[4].metric("Revenue sold on promo", lib.pct(k1["promo"]), f"{(k1['promo'] - k0['promo']) * 100:+.1f} pts vs FY24",
               delta_color="inverse", border=True)

st.write("")

# ------------------------------------------------------------------ PVM waterfall + trend
c1, c2 = st.columns([1, 1.35], gap="medium")
with c1, st.container(border=True):
    p = lib.pvm(d)
    steps = [("FY2024", p["r0"], "absolute"), ("Volume", p["volume"], "relative"), ("Mix", p["mix"], "relative"),
             ("Price", p["price"], "relative"), ("FY2025", p["r1"], "total")]
    fig = go.Figure(go.Waterfall(
        x=[x[0] for x in steps], y=[x[1] for x in steps], measure=[x[2] for x in steps],
        text=[lib.money(x[1]) if x[2] != "relative" else ("+" if x[1] >= 0 else "") + lib.money(x[1])
              for x in steps],
        textposition="outside", textfont=dict(color=lib.INK, size=12),
        increasing=dict(marker=dict(color=lib.POS)), decreasing=dict(marker=dict(color=lib.NEG)),
        totals=dict(marker=dict(color="#9aa3ad")), connector=dict(line=dict(color=lib.AXIS, width=1, dash="dot")),
        hovertemplate="%{x}: %{text}<extra></extra>"))
    lo = min(p["r0"], p["r1"]) * 0.80
    fig.update_layout(title="Net revenue bridge: Price · Volume · Mix", showlegend=False,
                      yaxis=dict(range=[lo, max(p["r0"], p["r1"]) * 1.08], tickprefix="$", tickformat="~s"))
    lib.chart(fig, 380)
    lib.note("SKU-level decomposition. Volume = ΔhL × FY24 avg price · Mix = shift between SKUs · "
             "Price = FY25 hL × Δ price per SKU. Components sum exactly to the change.")

with c2, st.container(border=True):
    metric = st.segmented_control("Trend metric", ["Net revenue", "Volume (hL)", "NR per hL", "Gross margin %"],
                                  default="Net revenue", label_visibility="collapsed", key="trend_metric")
    t = d.groupby(["month", "tier"]).agg(nr=("net_revenue", "sum"), hl=("volume_hl", "sum"),
                                         cogs=("cogs", "sum")).reset_index()
    t["NR per hL"], t["Gross margin %"] = t.nr / t.hl, (t.nr - t.cogs) / t.nr
    t = t.rename(columns={"nr": "Net revenue", "hl": "Volume (hL)"})
    metric = metric or "Net revenue"
    if metric in ("Net revenue", "Volume (hL)"):
        fig = px.area(t, x="month", y=metric, color="tier", color_discrete_map=lib.TIER_COLORS,
                      category_orders={"tier": lib.TIER_ORDER})
        fig.update_traces(line=dict(width=1.5))
    else:
        fig = px.line(t, x="month", y=metric, color="tier", color_discrete_map=lib.TIER_COLORS,
                      category_orders={"tier": lib.TIER_ORDER}, markers=True)
    fmt = {"Net revenue": dict(tickprefix="$", tickformat="~s"), "Volume (hL)": dict(tickformat="~s"),
           "NR per hL": dict(tickprefix="$"), "Gross margin %": dict(tickformat=".0%")}[metric]
    fig.update_layout(title=f"{metric} by tier, monthly", hovermode="x unified", yaxis=fmt,
                      xaxis=dict(title=None, dtick="M3", tickformat="%b %y"), yaxis_title=None)
    lib.chart(fig, 380)

# ------------------------------------------------------------------ mix + seasonality
c3, c4 = st.columns([1, 1.35], gap="medium")
with c3, st.container(border=True):
    mix = a.groupby(["channel", "tier", "brand"], as_index=False).net_revenue.sum()
    fig = px.sunburst(mix, path=["channel", "tier", "brand"], values="net_revenue", color="tier",
                      color_discrete_map={**lib.TIER_COLORS, "(?)": "#d6dbe1"}, maxdepth=2)
    fig.update_traces(insidetextorientation="radial", marker=dict(line=dict(color="white", width=2)),
                      hovertemplate="<b>%{label}</b><br>%{value:$,.0f}<br>%{percentRoot:.1%} of total<extra></extra>",
                      branchvalues="total")
    fig.update_layout(title="FY25 revenue mix: channel → tier (click a slice to see brands)", margin=dict(t=40, b=0))
    lib.chart(fig, 420)

with c4, st.container(border=True):
    wd = lib.load("sales_weekday")
    regionless = not (regions or channels or (tiers and len(tiers) < 3) or (premise and premise != "All"))
    hm = wd.groupby(["month", "day_of_week", "day_name"], as_index=False).volume_hl.sum()
    hm = hm[hm.day_of_week != 0] if (hm[hm.day_of_week == 0].volume_hl.sum() == 0) else hm
    piv = hm.pivot_table(index="day_name", columns="month", values="volume_hl", aggfunc="sum")
    order = hm.drop_duplicates("day_name").sort_values("day_of_week").day_name.tolist()
    piv = piv.reindex(order)
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    fig = go.Figure(go.Heatmap(z=piv.values / 2, x=months[: piv.shape[1]], y=piv.index, colorscale=lib.SEQ,
                               xgap=2, ygap=2, colorbar=dict(title="hL/yr", thickness=10, outlinewidth=0),
                               hovertemplate="%{y} · %{x}<br>%{z:,.0f} hL per year<extra></extra>"))
    fig.update_layout(title="Seasonality: delivered volume by weekday × month (avg FY24–25)",
                      yaxis=dict(autorange="reversed", showgrid=False), xaxis=dict(showgrid=False))
    lib.chart(fig, 420)
    if not regionless:
        lib.note("Seasonality heatmap shows the whole business (not filtered).")

# ------------------------------------------------------------------ brand growth + channel scorecard
c5, c6 = st.columns([1, 1.35], gap="medium")
with c5, st.container(border=True):
    br = d[d.year.isin([2024, 2025])].pivot_table(index=["brand", "tier"], columns="year", values="net_revenue",
                                                  aggfunc="sum").reset_index().dropna()
    br["growth"] = br[2025] / br[2024] - 1
    br = br.sort_values("growth")
    fig = go.Figure(go.Bar(x=br.growth, y=br.brand, orientation="h",
                           marker=dict(color=np.where(br.growth >= 0, lib.POS, lib.NEG), cornerradius=4),
                           customdata=np.c_[br.tier, br[2024], br[2025]],
                           text=[lib.pct(g, sign=True) for g in br.growth], textposition="outside",
                           textfont=dict(color=lib.INK2), cliponaxis=False,
                           hovertemplate="<b>%{y}</b> (%{customdata[0]})<br>FY24 %{customdata[1]:$,.0f}"
                                         "<br>FY25 %{customdata[2]:$,.0f}<br>Growth %{x:+.1%}<extra></extra>"))
    span = max(abs(br.growth.min()), abs(br.growth.max()))
    fig.update_layout(title="Brand net revenue growth FY25 vs FY24",
                      xaxis=dict(tickformat="+.0%", showgrid=True, zeroline=True, zerolinecolor=lib.AXIS,
                                 range=[min(br.growth.min(), 0) - span * 0.9, max(br.growth.max(), 0) + span * 0.35]),
                      yaxis=dict(showgrid=False), margin=dict(r=40))
    lib.chart(fig, 420)

with c6, st.container(border=True):
    st.markdown("**Channel scorecard, FY25**")
    sc = d.groupby(["channel", "year"]).agg(nr=("net_revenue", "sum"), hl=("volume_hl", "sum"),
                                            cogs=("cogs", "sum"), disc=("discount_amt", "sum"),
                                            gross=("gross_revenue", "sum")).reset_index()
    cur = sc[sc.year == 2025].set_index("channel")
    prev = sc[sc.year == 2024].set_index("channel")
    out = pd.DataFrame({
        "Net revenue": cur.nr / 1e6, "YoY": (cur.nr / prev.nr - 1) * 100, "NR / hL": cur.nr / cur.hl,
        "GM %": (cur.nr - cur.cogs) / cur.nr, "Trade %": cur.disc / cur.gross,
    }).sort_values("Net revenue", ascending=False)
    trend = d[d.year == 2025].groupby(["channel", "month"]).net_revenue.sum().groupby(level=0).apply(list)
    out["FY25 trend"] = trend
    st.dataframe(out, height=230, column_config={
        "channel": st.column_config.TextColumn("Channel"),
        "Net revenue": st.column_config.ProgressColumn("Net revenue", format="$%.1fM", min_value=0,
                                                       max_value=float(out["Net revenue"].max())),
        "YoY": st.column_config.NumberColumn(format="%+.1f%%"),
        "NR / hL": st.column_config.NumberColumn(format="$%.0f"),
        "GM %": st.column_config.NumberColumn(format="percent"),
        "Trade %": st.column_config.NumberColumn("Trade % of gross", format="percent", width="small"),
        "FY25 trend": st.column_config.AreaChartColumn(y_min=0),
    })
    lib.callout(f"<b>Read-out:</b> FY25 NR/hL moved {lib.pct(k1['nrhl'] / k0['nrhl'] - 1, sign=True)} "
                f"while volume moved {lib.pct(k1['hl'] / k0['hl'] - 1, sign=True)}; the bridge shows price "
                f"contributed {lib.money(p['price'])} and mix {lib.money(p['mix'])} against a volume effect of "
                f"{lib.money(p['volume'])}.")
