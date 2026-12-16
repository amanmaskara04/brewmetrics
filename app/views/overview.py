import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import lib

ctx = lib.header("Overview", "monitoring")
W = ctx.win
s = lib.apply(lib.sales(), ctx)
if s.empty:
    st.warning("No sales match these filters.")
    st.stop()

cur = s[s.month.isin(W.cur)]
A, B = s[s.month.isin(W.a)], s[s.month.isin(W.b)]


def kpis(df):
    nr, hl = df.net_revenue.sum(), df.volume_hl.sum()
    return {"nr": nr, "hl": hl, "nrhl": nr / hl if hl else np.nan, "gm": (nr - df.cogs.sum()) / nr if nr else np.nan,
            "promo": df.loc[df.on_promo, "net_revenue"].sum() / nr if nr else np.nan}


kc, ka, kb = kpis(cur), kpis(A), kpis(B)
monthly = s.groupby("month").agg(nr=("net_revenue", "sum"), hl=("volume_hl", "sum"), cogs=("cogs", "sum")).reindex(
    lib.MONTHS).fillna(0)
monthly["nrhl"], monthly["gm"] = monthly.nr / monthly.hl, (monthly.nr - monthly.cogs) / monthly.nr
spark = monthly.loc[lib.MONTHS[-max(W.n, 12):]]

# active outlets (outlet filters only: a tier filter does not apply to outlets)
book = lib.apply(lib.outlet_book(), ctx)
om = lib.outlet_months().reindex(book.outlet_id).fillna(0)
active_m = (om > 0).sum(axis=0)
act_cur = int((om[W.cur].sum(axis=1) > 0).sum())
act_a, act_b = int((om[W.a].sum(axis=1) > 0).sum()), int((om[W.b].sum(axis=1) > 0).sum())

# ------------------------------------------------------------------ section: revenue KPIs
lib.section("Revenue", "Net revenue = gross revenue − trade discounts. All figures are simulated B2B data.",
            sql=["bi.fact_sales", "bi.pvm_sku_year"], key="ov",
            export=cur.groupby(["month", "channel", "region", "tier", "brand"], as_index=False)[
                ["net_revenue", "gross_revenue", "discount_amt", "cogs", "volume_hl"]].sum(),
            export_name=f"brewmetrics_sales_{W.period}.csv")
k = st.columns(5)
lib.kpi(k[0], "Net revenue", lib.money(kc["nr"]), f"{lib.pct(lib.chg(ka['nr'], kb['nr']), sign=True)} {W.vs}",
        spark=spark.nr.round(0), kind="area", help="Sum of net revenue in the selected period.")
lib.kpi(k[1], "Volume", f"{lib.num(kc['hl'])} hL", f"{lib.pct(lib.chg(ka['hl'], kb['hl']), sign=True)} {W.vs}",
        spark=spark.hl.round(0), kind="bar", help="Hectolitres delivered.")
lib.kpi(k[2], "Net revenue per hL", f"${kc['nrhl']:,.1f}",
        f"{lib.pct(lib.chg(ka['nrhl'], kb['nrhl']), sign=True)} {W.vs}", spark=spark.nrhl.round(1), kind="line",
        help="The headline RGM metric: price and mix quality per unit of volume.")
lib.kpi(k[3], "Gross margin", lib.pct(kc["gm"]), f"{(ka['gm'] - kb['gm']) * 100:+.1f} pts {W.vs}",
        spark=spark.gm.round(4), kind="line")
lib.kpi(k[4], "Active outlets", f"{act_cur:,}", f"{lib.pct(lib.chg(act_a, act_b), sign=True)} {W.vs}",
        spark=active_m.loc[spark.index].tolist(), kind="bar",
        help="Outlets with at least one order in the period. Region, channel and premise filters apply.")

# ------------------------------------------------------------------ row: tier trend + PVM bridge
c1, c2 = st.columns([1.55, 1], gap="small")
t = cur.groupby(["month", "tier"]).net_revenue.sum().unstack("tier").reindex(columns=lib.TIER_ORDER).fillna(0)
with c1, lib.card("Net revenue by tier", f"Monthly net revenue, stacked by tier · {W.label}",
                  data=t.reset_index(), key="tier_trend",
                  info="Core = mainstream lagers, Premium = craft and imports, Zero-Alcohol = 0.0% beers.") as slot:
    with slot:
        mode = st.segmented_control("Units", ["$", "%"], default="$", key="tier_mode", required=True,
                                    label_visibility="collapsed")
    show = t.div(t.sum(axis=1), axis=0) if mode == "%" else t
    fig = go.Figure()
    for tier in [x for x in lib.TIER_ORDER if x in show and show[x].sum() > 0]:
        fig.add_scatter(x=show.index, y=show[tier], name=tier, mode="lines", stackgroup="one",
                        line=dict(width=1.5, color=lib.TIER_COLORS[tier]),
                        fillcolor=lib.TIER_COLORS[tier] + ("33" if mode == "%" else "40"),
                        hovertemplate=f"{tier}: " + ("%{y:.1%}" if mode == "%" else "%{y:$,.0f}") + "<extra></extra>")
    fig.update_layout(hovermode="x unified", legend=dict(traceorder="normal"), xaxis=dict(dtick="M1" if W.n <= 6 else ("M2" if W.n <= 12 else "M3"),
                                                        tickformat="%b %y"),
                      yaxis=dict(tickformat=".0%" if mode == "%" else "~s", tickprefix="" if mode == "%" else "$",
                                 range=[0, 1] if mode == "%" else None))
    lib.annotate(fig, ctx)
    lib.chart(fig, 360, key="ov_tier")

p = lib.pvm(s, W.a, W.b)
steps = [(W.b_name, p["r0"], "absolute"), ("Volume", p["volume"], "relative"), ("Mix", p["mix"], "relative"),
         ("Price", p["price"], "relative"), (W.a_name, p["r1"], "total")]
with c2, lib.card("Revenue bridge", f"Price · Volume · Mix, {W.b_name} → {W.a_name}",
                  verified="Reconciled: volume + mix + price sum exactly to the revenue change",
                  data=pd.DataFrame(steps, columns=["step", "value", "measure"]), key="pvm",
                  info="SKU-level PVM. Volume = Δ hL × prior average price · Mix = shift between SKUs at prior "
                       "prices · Price = current hL × Δ price per SKU."):
    fig = go.Figure(go.Waterfall(
        x=[x[0] for x in steps], y=[x[1] for x in steps], measure=[x[2] for x in steps],
        text=[lib.money(x[1]) if x[2] != "relative" else ("+" if x[1] >= 0 else "") + lib.money(x[1]) for x in steps],
        textposition="outside", textfont=dict(color=lib.INK, size=12), cliponaxis=False,
        increasing=dict(marker=dict(color=lib.UP)), decreasing=dict(marker=dict(color=lib.DOWN)),
        totals=dict(marker=dict(color=lib.ACCENT)), connector=dict(line=dict(color=lib.AXIS, width=1, dash="dot")),
        hovertemplate="%{x}: %{text}<extra></extra>"))
    lo, hi = min(p["r0"], p["r1"]), max(p["r0"], p["r1"])
    span = max(hi - lo, abs(p["volume"]) + abs(p["mix"]) + abs(p["price"]))
    fig.update_layout(showlegend=False, yaxis=dict(range=[max(lo - span * 1.6, 0), hi + span * 0.6],
                                                   tickprefix="$", tickformat="~s"), margin=dict(t=24))
    lib.chart(fig, 360, key="ov_pvm")

# ------------------------------------------------------------------ heatmap: when outlets order
wd = lib.load("sales_weekday").copy()
wd["m"] = pd.to_datetime(dict(year=wd.year, month=wd.month, day=1))
hm = wd.pivot_table(index=["day_of_week", "day_name"], columns="m", values="volume_hl", aggfunc="sum").sort_index()
hm = hm.loc[:, hm.columns.isin(W.cur if W.n >= 6 else lib.MONTHS[-6:])]
with lib.card("When outlets take deliveries", "Delivered volume by weekday and month · whole business "
              "(not affected by filters) · no Sunday deliveries", data=hm.rename(columns=lambda c: c.strftime("%Y-%m")).reset_index(), key="heat"):
    z = hm.values
    fig = go.Figure(go.Heatmap(z=z, x=[c.strftime("%b %y") for c in hm.columns], y=hm.index.get_level_values(1),
                               colorscale=lib.SEQ, xgap=3, ygap=3, showscale=False,
                               hovertemplate="%{y} · %{x}<br>%{z:,.0f} hL<extra></extra>"))
    fig.update_layout(yaxis=dict(autorange="reversed", showgrid=False), xaxis=dict(showgrid=False, side="bottom"),
                      margin=dict(t=4))
    lib.chart(fig, 270, key="ov_heat")
    lib.ramp_legend(lib.SEQ[1:], "Less volume", "More volume")

# ------------------------------------------------------------------ row: channel donut + top outlets
c3, c4 = st.columns([1, 1.7], gap="small")
ch = cur.groupby("channel").net_revenue.sum().reindex(lib.CHANNEL_ORDER).dropna()
ch = ch[ch > 0]
with c3, lib.card("Revenue by channel", f"Share of net revenue · {W.label}",
                  data=ch.rename("net_revenue").reset_index(), key="donut"):
    fig = go.Figure(go.Pie(labels=ch.index, values=ch.values, hole=0.68, sort=False, direction="clockwise",
                           marker=dict(colors=[lib.CHANNEL_COLORS[c] for c in ch.index],
                                       line=dict(color="white", width=3)),
                           textinfo="none", hovertemplate="<b>%{label}</b><br>%{value:$,.0f} · %{percent}<extra></extra>"))
    fig.add_annotation(text=f"<b>{lib.money(ch.sum())}</b>", x=0.5, y=0.54, showarrow=False,
                       font=dict(size=24, color=lib.INK))
    fig.add_annotation(text="net revenue", x=0.5, y=0.43, showarrow=False, font=dict(size=12, color=lib.INK2))
    fig.update_layout(showlegend=True, legend=dict(orientation="h", y=-0.08, yanchor="top", x=0.5, xanchor="center"),
                      margin=dict(t=10, b=10))
    lib.chart(fig, 400, key="ov_donut")

with c4:
    focus = st.session_state.get("ov_focus")
    bk = book.copy()
    bk["nr_period"] = bk.outlet_id.map(lib.outlet_months()[W.cur].sum(axis=1)).fillna(0)
    if focus:
        bk = bk[bk.channel == focus]
    top = bk.sort_values("nr_period", ascending=False).head(10).reset_index(drop=True)
    top["nr_period"] = top.nr_period.round(0)
    om_all = lib.outlet_months()
    top["trend"] = [om_all.loc[i, W.cur].round(0).tolist() if i in om_all.index else [] for i in top.outlet_id]
    top["view"] = ":material/open_in_new: View"
    top["channel_chip"] = top.channel.apply(lambda x: [x])
    top["status_chip"] = top.status.apply(lambda x: [x])
    with lib.card("Top outlets", f"Largest customers by net revenue · {W.label}"
                  + (f" · {focus}" if focus else ""), key="top_outlets",
                  data=top[["outlet_id", "outlet_name", "channel", "region", "nr_period", "churn_prob", "status"]]):
        st.pills("Focus channel", list(ch.index), key="ov_focus", label_visibility="collapsed")
        def _view():
            lib.open_outlet(top.iloc[st.session_state["ov_view"]["row"]].outlet_id)

        st.dataframe(
            top, hide_index=True, height=392, key="ov_top",
            column_order=["view", "outlet_name", "channel_chip", "nr_period", "trend", "churn_prob", "status_chip"],
            column_config={
                "view": st.column_config.ButtonColumn("", type="tertiary", on_click=_view, key="ov_view",
                                                      width=80),
                "outlet_name": st.column_config.TextColumn("Outlet", width=170),
                "channel_chip": st.column_config.MultiselectColumn("Channel", options=lib.CHANNEL_ORDER,
                                                                   color=[lib.CHANNEL_COLORS[c] + "33" for c in
                                                                          lib.CHANNEL_ORDER]),
                "nr_period": st.column_config.NumberColumn("Net revenue ($)", format="localized", width=110),
                "trend": st.column_config.AreaChartColumn("Trend", y_min=0, width=110),
                "churn_prob": st.column_config.ProgressColumn("Churn risk", format="percent", min_value=0,
                                                              max_value=0.5, help="30-day churn probability",
                                                              width=110),
                "status_chip": st.column_config.MultiselectColumn(
                    "Status", options=lib.STATUS_ORDER, color=[lib.STATUS_COLORS[x] + "33" for x in lib.STATUS_ORDER]),
                "recency_days": st.column_config.NumberColumn("Last order", format="%d d", width=80,
                                                              help="Days since the last order"),
            })

# ------------------------------------------------------------------ row: brand growth + channel scorecard
c5, c6 = st.columns([1, 1.25], gap="small")
br = s[s.month.isin(W.a) | s.month.isin(W.b)].assign(side=lambda x: np.where(x.month.isin(W.a), "a", "b"))
br = br.pivot_table(index=["brand", "tier"], columns="side", values="net_revenue", aggfunc="sum").reset_index().dropna()
br["growth"] = br["a"] / br["b"] - 1
br = br.sort_values("growth")
with c5, lib.card("Brand growth", f"Net revenue change by brand, {W.vs}", key="brands",
                  data=br.rename(columns={"a": W.a_name, "b": W.b_name})):
    fig = go.Figure(go.Bar(x=br.growth, y=br.brand, orientation="h",
                           marker=dict(color=np.where(br.growth >= 0, lib.UP, lib.DOWN), cornerradius=4),
                           customdata=np.c_[br.tier, br["b"], br["a"]],
                           text=[lib.pct(g, sign=True) for g in br.growth], textposition="outside",
                           textfont=dict(color=lib.INK2), cliponaxis=False,
                           hovertemplate="<b>%{y}</b> (%{customdata[0]})<br>" + W.b_name + " %{customdata[1]:$,.0f}"
                                         "<br>" + W.a_name + " %{customdata[2]:$,.0f}<br>Growth %{x:+.1%}<extra></extra>"))
    spanb = max(abs(br.growth.min()), abs(br.growth.max()), 0.01)
    fig.update_layout(xaxis=dict(tickformat="+.0%", showgrid=True, zeroline=True, zerolinecolor=lib.AXIS,
                                 range=[min(br.growth.min(), 0) - spanb * 0.45, max(br.growth.max(), 0) + spanb * 0.45]),
                      yaxis=dict(showgrid=False), margin=dict(r=10), bargap=0.35)
    lib.chart(fig, 400, key="ov_brand")

sc = s[s.month.isin(W.a) | s.month.isin(W.b)].assign(side=lambda x: np.where(x.month.isin(W.a), "a", "b"))
g = sc.groupby(["channel", "side"]).agg(nr=("net_revenue", "sum"), hl=("volume_hl", "sum"), cogs=("cogs", "sum"),
                                        disc=("discount_amt", "sum"), gross=("gross_revenue", "sum")).unstack("side")
out = pd.DataFrame({"Net revenue": g[("nr", "a")], "Growth": g[("nr", "a")] / g[("nr", "b")] - 1,
                    "NR / hL": g[("nr", "a")] / g[("hl", "a")],
                    "GM %": (g[("nr", "a")] - g[("cogs", "a")]) / g[("nr", "a")],
                    "Trade %": g[("disc", "a")] / g[("gross", "a")]}).reindex(lib.CHANNEL_ORDER).dropna(how="all")
out["Trend"] = cur.groupby(["channel", "month"]).net_revenue.sum().groupby(level=0).apply(lambda x: x.round(0).tolist())
out = out.reset_index().rename(columns={"index": "Channel", "channel": "Channel"})
with c6, lib.card("Channel scorecard", f"{W.a_name} · growth {W.vs}", key="scorecard", data=out.drop(columns="Trend")):
    st.dataframe(out, hide_index=True, height=250, column_config={
        "Net revenue": st.column_config.ProgressColumn("Net revenue", format="compact", min_value=0, width=130,
                                                       max_value=float(out["Net revenue"].max())),
        "Growth": st.column_config.NumberColumn(format="percent", help=W.vs),
        "NR / hL": st.column_config.NumberColumn(format="dollar"),
        "GM %": st.column_config.NumberColumn(format="percent"),
        "Trade %": st.column_config.NumberColumn("Trade %", format="percent", help="Trade discount as % of gross revenue"),
        "Trend": st.column_config.LineChartColumn("Trend", y_min=0, width=100),
    })
    drivers = {"volume": p["volume"], "mix": p["mix"], "price": p["price"]}
    lead = max(drivers, key=lambda x: abs(drivers[x]))
    lib.callout(f"<b>Read-out.</b> Net revenue moved {lib.money(p['r1'] - p['r0'])} {W.vs}. The largest driver was "
                f"<b>{lead}</b> ({lib.money(drivers[lead])}); NR/hL moved "
                f"{lib.pct(lib.chg(ka['nrhl'], kb['nrhl']), sign=True)} while volume moved "
                f"{lib.pct(lib.chg(ka['hl'], kb['hl']), sign=True)}.")

lib.maybe_outlet_dialog()

# ------------------------------------------------------------------ insights
best, worst = br.iloc[-1], br.iloc[0]
mix_a = A.groupby("tier").net_revenue.sum() / A.net_revenue.sum()
mix_b = B.groupby("tier").net_revenue.sum() / B.net_revenue.sum()
dmix = (mix_a - mix_b).reindex(lib.TIER_ORDER).fillna(0)
fast = out.sort_values("Growth").iloc[-1] if len(out) else None
lib.insights([
    f"**Net revenue {lib.pct(lib.chg(ka['nr'], kb['nr']), sign=True)} {W.vs}** "
    f"({lib.money(kb['nr'])} → {lib.money(ka['nr'])}); the PVM bridge puts {lib.money(p['price'])} on price, "
    f"{lib.money(p['mix'])} on mix and {lib.money(p['volume'])} on volume.",
    f"**Tier mix:** {dmix.idxmax()} gained {dmix.max() * 100:+.1f} pts of revenue share; "
    f"{dmix.idxmin()} moved {dmix.min() * 100:+.1f} pts.",
    f"**Fastest-growing brand:** {best.brand} ({lib.pct(best.growth, sign=True)}); "
    f"**weakest:** {worst.brand} ({lib.pct(worst.growth, sign=True)}).",
    (f"**Channel to watch:** {fast.Channel} grew {lib.pct(fast.Growth, sign=True)} at "
     f"${fast['NR / hL']:,.0f}/hL." if fast is not None else "No channel data."),
    f"**Active outlets:** {act_cur:,} ordered in the {W.label} ({lib.pct(lib.chg(act_a, act_b), sign=True)} {W.vs}).",
])
