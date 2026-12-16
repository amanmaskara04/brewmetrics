import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import lib

ctx = lib.header("Revenue growth", "sell")
W = ctx.win
s = lib.apply(lib.sales(), ctx)
if s.empty:
    st.warning("No sales match these filters.")
    st.stop()
cur, A, B = s[s.month.isin(W.cur)], s[s.month.isin(W.a)], s[s.month.isin(W.b)]
el = lib.load("elasticity").set_index("tier").reindex(lib.TIER_ORDER)
caps = lib.load("discount_caps").set_index("tier").reindex(lib.TIER_ORDER)


def k(df):
    g, d, nr = df.gross_revenue.sum(), df.discount_amt.sum(), df.net_revenue.sum()
    pg = df.loc[df.on_promo, "gross_revenue"].sum()
    return {"trade": d, "rate": d / g if g else np.nan, "promo": df.loc[df.on_promo, "net_revenue"].sum() / nr,
            "depth": df.loc[df.on_promo, "discount_amt"].sum() / pg if pg else np.nan,
            "nrhl": nr / df.volume_hl.sum()}


kc, ka, kb = k(cur), k(A), k(B)
mo = s.groupby("month").agg(g=("gross_revenue", "sum"), d=("discount_amt", "sum"), nr=("net_revenue", "sum"),
                            hl=("volume_hl", "sum")).reindex(lib.MONTHS).fillna(0)
pn = s[s.on_promo].groupby("month").net_revenue.sum().reindex(lib.MONTHS).fillna(0)
sp = mo.loc[lib.MONTHS[-max(W.n, 12):]]

# ------------------------------------------------------------------ KPIs
lib.section("Trade & pricing health", "Trade spend = off-invoice discounts given on promoted orders.",
            sql=["bi.fact_sales"], key="tp",
            export=cur.groupby(["month", "tier", "channel", "on_promo"], as_index=False)[
                ["gross_revenue", "discount_amt", "net_revenue", "cogs", "volume_hl"]].sum(),
            export_name=f"brewmetrics_trade_{W.period}.csv")
c = st.columns(5)
lib.kpi(c[0], "Trade spend", lib.money(kc["trade"]), f"{lib.pct(lib.chg(ka['trade'], kb['trade']), sign=True)} {W.vs}",
        spark=sp.d.round(0), kind="bar", inverse=True)
lib.kpi(c[1], "Trade rate", lib.pct(kc["rate"]), f"{(ka['rate'] - kb['rate']) * 100:+.2f} pts {W.vs}",
        spark=(sp.d / sp.g).round(4), kind="line", inverse=True, help="Trade spend ÷ gross revenue")
lib.kpi(c[2], "Revenue sold on promo", lib.pct(kc["promo"]), f"{(ka['promo'] - kb['promo']) * 100:+.1f} pts {W.vs}",
        spark=(pn.loc[sp.index] / sp.nr).round(4), kind="area", inverse=True)
lib.kpi(c[3], "Average promo depth", lib.pct(kc["depth"]), f"{(ka['depth'] - kb['depth']) * 100:+.1f} pts {W.vs}",
        inverse=True, help="Discount ÷ gross revenue, promoted lines only")
lib.kpi(c[4], "Net revenue per hL", f"${kc['nrhl']:,.1f}", f"{lib.pct(lib.chg(ka['nrhl'], kb['nrhl']), sign=True)} {W.vs}",
        spark=(sp.nr / sp.hl).round(1), kind="line")

# ------------------------------------------------------------------ price waterfall + sankey
c1, c2 = st.columns([1, 1.25], gap="small")
g, d, nr, cogs = cur.gross_revenue.sum(), cur.discount_amt.sum(), cur.net_revenue.sum(), cur.cogs.sum()
steps = [("Gross revenue", g, "absolute"), ("Trade discounts", -d, "relative"), ("Net revenue", nr, "total"),
         ("Cost of goods", -cogs, "relative"), ("Gross margin", nr - cogs, "total")]
with c1, lib.card("Price waterfall", f"From list price to gross margin · {W.label}",
                  verified="Reconciled: each total equals the sum of the steps before it", key="pw",
                  data=pd.DataFrame(steps, columns=["step", "value", "measure"])):
    fig = go.Figure(go.Waterfall(
        x=[x[0] for x in steps], y=[x[1] for x in steps], measure=[x[2] for x in steps],
        text=[lib.money(abs(x[1])) if x[2] != "relative" else "−" + lib.money(abs(x[1])) for x in steps],
        textposition="outside", textfont=dict(color=lib.INK), cliponaxis=False,
        decreasing=dict(marker=dict(color=lib.DOWN)), totals=dict(marker=dict(color=lib.ACCENT)),
        increasing=dict(marker=dict(color=lib.UP)), connector=dict(line=dict(color=lib.AXIS, dash="dot", width=1)),
        hovertemplate="%{x}: %{text}<extra></extra>"))
    fig.data[0].update(measure=["absolute", "relative", "total", "relative", "total"])
    fig.update_layout(showlegend=False, yaxis=dict(tickprefix="$", tickformat="~s", range=[0, g * 1.15]))
    lib.chart(fig, 380, key="pr_pw")
    lib.note(f"Trade discounts take {d / g:.1%} of gross; COGS takes {cogs / nr:.1%} of net revenue.")

flow = cur.assign(kind=np.where(cur.on_promo, "On promotion", "Base price")).groupby(
    ["channel", "tier", "kind"], as_index=False).net_revenue.sum()
chs = [x for x in lib.CHANNEL_ORDER if x in flow.channel.unique()]
tis = [x for x in lib.TIER_ORDER if x in flow.tier.unique()]
nodes = chs + tis + ["Base price", "On promotion"]
idx = {n: i for i, n in enumerate(nodes)}
l1 = flow.groupby(["channel", "tier"], as_index=False).net_revenue.sum()
l2 = flow.groupby(["tier", "kind"], as_index=False).net_revenue.sum()
src = [idx[a] for a in l1.channel] + [idx[a] for a in l2.tier]
tgt = [idx[a] for a in l1.tier] + [idx[a] for a in l2.kind]
val = list(l1.net_revenue) + list(l2.net_revenue)
ncol = [lib.CHANNEL_COLORS[c] for c in chs] + [lib.TIER_COLORS[t] for t in tis] + ["#94a3b8", "#b58a00"]
lcol = [lib.CHANNEL_COLORS[c] + "38" for c in l1.channel] + [lib.TIER_COLORS[t] + "38" for t in l2.tier]
with c2, lib.card("Revenue flow", f"Net revenue from channel, through tier, to base vs promoted price · {W.label}",
                  key="sankey", data=flow):
    fig = go.Figure(go.Sankey(
        arrangement="snap",
        node=dict(label=[f"{n}  {lib.money(v)}" for n, v in zip(nodes, [
            flow[flow.channel == n].net_revenue.sum() if n in chs else
            flow[flow.tier == n].net_revenue.sum() if n in tis else flow[flow.kind == n].net_revenue.sum()
            for n in nodes])], color=ncol, pad=14, thickness=14, line=dict(width=0)),
        link=dict(source=src, target=tgt, value=val, color=lcol,
                  hovertemplate="%{source.label} → %{target.label}<br>%{value:$,.0f}<extra></extra>")))
    fig.update_layout(font=dict(size=12, color=lib.INK), margin=dict(l=4, r=4, t=8, b=8))
    lib.chart(fig, 410, key="pr_sankey")

# ------------------------------------------------------------------ simulator
lib.section("What-if discount simulator", "Re-prices FY2025 volume of one tier under any trade discount, using the "
                                          "estimated elasticity and promo lift. Edit the assumptions to stress-test.",
            sql=["feat.weekly_sku_demand"], key="sim")
with st.container(border=True):
    kr = st.container()
    c0, c1, c2 = st.columns([1.05, 1.15, 1.9], gap="medium")
    with c0:
        tier = st.segmented_control("Tier", lib.TIER_ORDER, default="Core", key="sim_tier", required=True,
                                    bind="query-params") or "Core"
        disc = st.slider("Trade discount", 0.0, 0.40, 0.10, 0.01, format="%.2f", key="sim_disc",
                         help="Off-invoice discount on list price for the whole year's volume.")
        with st.expander("Model assumptions", icon=":material/tune:"):
            beta = st.slider("Price elasticity β", -3.5, -0.3, float(round(el.loc[tier, "elasticity"], 2)), 0.01,
                             key=f"beta_{tier}", help=f"Estimated {el.loc[tier, 'elasticity']:.2f}; planted truth "
                                                      f"{el.loc[tier, 'true_elasticity']:.2f}")
            lift = st.slider("Incremental promo lift", 0.0, 0.50, float(round(el.loc[tier, "promo_lift_pct"], 3)),
                             0.005, key=f"lift_{tier}", format="%.3f")
            cogs_hl = st.slider("COGS per hL ($)", 50.0, 400.0, float(round(caps.loc[tier, "cogs_hl"], 0)), 1.0,
                                key=f"cogs_{tier}")
        lib.note(f"Baseline FY25: {lib.num(caps.loc[tier, 'base_volume_hl'])} hL at list "
                 f"${caps.loc[tier, 'list_price_hl']:,.0f}/hL.")

    V0, P = float(caps.loc[tier, "base_volume_hl"]), float(caps.loc[tier, "list_price_hl"])

    def sim(dd, b=beta, l_=lift, c_=cogs_hl):
        dd = np.asarray(dd, dtype=float)
        vol = V0 * (1 - dd) ** b * np.where(dd > 0, 1 + l_, 1.0)
        return vol, vol * P * (1 - dd), vol * (P * (1 - dd) - c_)

    v0, n0, g0 = sim(0.0)
    v1, n1, g1 = sim(disc)
    grid = np.round(np.r_[0, np.arange(0.05, 0.401, 0.005)], 3)
    gv, gn, gg = sim(grid)
    ok = grid[(gg >= g0) & (grid > 0)]
    be = float(ok.max()) if len(ok) else 0.0
    best = float(grid[np.argmax(gg)])
    gm_chg = float(g1 / g0 - 1)

    with c1:
        safe = disc <= be
        fig = go.Figure(go.Indicator(
            mode="gauge+number", value=disc * 100, number=dict(suffix="%", font=dict(size=40, color=lib.INK)),
            gauge=dict(axis=dict(range=[0, 40], ticksuffix="%", tickcolor=lib.AXIS, tickfont=dict(color=lib.INK2)),
                       bar=dict(color=lib.ACCENT if safe else lib.DOWN, thickness=0.32),
                       bgcolor="#f1f2f5", borderwidth=0,
                       steps=[dict(range=[0, be * 100], color="#e8f6ee"), dict(range=[be * 100, 40], color="#fdecec")],
                       threshold=dict(line=dict(color=lib.INK, width=3), thickness=0.85, value=be * 100))))
        fig.update_layout(margin=dict(t=24, b=0, l=44, r=44))
        st.markdown(f'<div class="bm-card-t">Discount vs break-even cap</div><div class="bm-card-s">Black tick = '
                    f'{tier} cap at {be:.1%}</div>', unsafe_allow_html=True)
        lib.chart(fig, 230, key="pr_gauge")
        st.markdown(f"<div style='text-align:center' class='bm-note'><b style='color:{lib.UP if safe else lib.DOWN}'>"
                    f"{'Inside' if safe else 'Beyond'} the cap</b> · gross margin {gm_chg:+.1%} vs no promotion"
                    "</div>", unsafe_allow_html=True)

    with c2:
        st.markdown('<div class="bm-card-t">Change vs no promotion, by discount depth</div><div class="bm-card-s">'
                    'Dashed line = your discount · ◆ = break-even cap</div>', unsafe_allow_html=True)
        fig = go.Figure()
        fig.add_hrect(y0=0, y1=max(float((gg / g0 - 1).max()) * 1.15, 0.02), fillcolor="rgba(22,163,74,0.05)",
                      line_width=0)
        fig.add_scatter(x=grid, y=gv / v0 - 1, name="Volume", line=dict(color="#94a3b8", width=2, dash="dot"),
                        hovertemplate="Volume %{y:+.1%}<extra></extra>")
        fig.add_scatter(x=grid, y=gn / n0 - 1, name="Net revenue", line=dict(color=lib.SERIES[4], width=2),
                        hovertemplate="NR %{y:+.1%}<extra></extra>")
        fig.add_scatter(x=grid, y=gg / g0 - 1, name="Gross margin", line=dict(color=lib.TIER_COLORS[tier], width=3),
                        hovertemplate="GM %{y:+.1%}<extra></extra>")
        fig.add_hline(y=0, line=dict(color=lib.AXIS, width=1))
        fig.add_vline(x=disc, line=dict(color=lib.INK, width=1, dash="dash"))
        if be > 0:
            fig.add_scatter(x=[be], y=[float(sim(be)[2] / g0 - 1)], mode="markers+text", name="Break-even cap",
                            marker=dict(size=12, color=lib.DOWN, symbol="diamond"), text=[f"cap {be:.0%}"],
                            textposition="top right", textfont=dict(color=lib.INK), hoverinfo="skip")
        fig.update_layout(xaxis=dict(title="Discount off list", tickformat=".0%", showgrid=True),
                          yaxis=dict(tickformat="+.0%"), hovermode="x unified", margin=dict(t=30))
        lib.chart(fig, 300, key="pr_curve")
    with kr:
        kk = st.columns(4)
        lib.kpi(kk[0], "Volume (hL)", lib.num(float(v1)), f"{lib.pct(float(v1 / v0 - 1), sign=True)} vs no promo")
        lib.kpi(kk[1], "Net revenue", lib.money(float(n1)), f"{lib.pct(float(n1 / n0 - 1), sign=True)} vs no promo")
        lib.kpi(kk[2], "Gross margin", lib.money(float(g1)), f"{lib.pct(gm_chg, sign=True)} vs no promo")
        lib.kpi(kk[3], "Break-even cap", f"{be:.1%}", f"GM peaks at {best:.1%}", neutral=True)
    lib.callout(f"At <b>{disc:.0%}</b> off, {tier} volume moves {lib.pct(float(v1 / v0 - 1), sign=True)} and gross "
                f"margin {gm_chg:+.1%}: this promotion <b>{'protects' if g1 >= g0 else 'costs'} margin</b>. Gross "
                f"margin peaks at {best:.1%} off; anything deeper than <b>{be:.1%}</b> earns less than not promoting.")

# ------------------------------------------------------------------ elasticity evidence
lib.section("Elasticity evidence", "Log-log OLS on a weekly SKU × channel × region cube with SKU, channel, region and "
                                   "tier-month fixed effects; SKU-clustered standard errors.", key="el",
            export=el.reset_index(), export_name="brewmetrics_elasticity.csv")
c3, c4, c5 = st.columns([1.1, 1, 1], gap="small")
with c3, lib.card("Price elasticity by tier", "Estimate with 95% CI vs the planted truth (×)",
                  verified="Core and Premium recover the planted elasticity inside the 95% CI", key="ci",
                  info="Zero-Alcohol is biased toward zero (−2.09 vs −2.3): the smallest tier with the heaviest "
                       "promo/seasonality confounding. Reported as-is rather than tuned away."):
    fig = go.Figure()
    for i, t in enumerate(lib.TIER_ORDER):
        r = el.loc[t]
        fig.add_scatter(x=[r.elasticity], y=[t], mode="markers", name="Estimate", showlegend=i == 0,
                        marker=dict(size=14, color=lib.TIER_COLORS[t]),
                        error_x=dict(type="data", symmetric=False, array=[r.ci_high - r.elasticity],
                                     arrayminus=[r.elasticity - r.ci_low], color=lib.TIER_COLORS[t], thickness=2,
                                     width=8),
                        hovertemplate=f"{t}<br>β = {r.elasticity:.2f} [{r.ci_low:.2f}, {r.ci_high:.2f}]<extra></extra>")
        fig.add_scatter(x=[r.true_elasticity], y=[t], mode="markers", name="Planted truth", showlegend=i == 0,
                        marker=dict(size=13, color=lib.INK, symbol="x-thin-open", line=dict(width=3, color=lib.INK)),
                        hovertemplate=f"{t} truth {r.true_elasticity:.2f}<extra></extra>")
    fig.update_layout(xaxis=dict(title="% volume change per 1% price change", showgrid=True),
                      yaxis=dict(showgrid=False, autorange="reversed"))
    lib.chart(fig, 300, key="pr_ci")
with c4, lib.card("Promo lift beyond price", "Extra volume from the promo event itself", key="lift",
                  data=el.reset_index()[["tier", "promo_lift_pct", "true_promo_lift_pct"]]):
    lf = el.reset_index()
    fig = go.Figure()
    fig.add_bar(x=lf.tier, y=lf.promo_lift_pct, name="Estimated", marker_color=[lib.TIER_COLORS[t] for t in lf.tier],
                text=[f"{x:.1%}" for x in lf.promo_lift_pct], textposition="outside", textfont=dict(color=lib.INK2))
    fig.add_bar(x=lf.tier, y=lf.true_promo_lift_pct, name="Planted truth", marker_color="#d5d8de",
                text=[f"{x:.1%}" for x in lf.true_promo_lift_pct], textposition="outside", textfont=dict(color=lib.INK2))
    fig.update_layout(barmode="group", yaxis=dict(tickformat=".0%", range=[0, lf[["promo_lift_pct",
                                                                               "true_promo_lift_pct"]].max().max() * 1.3]))
    lib.chart(fig, 300, key="pr_lift")
rows = []
for t in lib.TIER_ORDER:
    b_, l_ = float(el.loc[t, "elasticity"]), float(el.loc[t, "promo_lift_pct"])
    Vt, Pt, Ct = (float(caps.loc[t, x]) for x in ("base_volume_hl", "list_price_hl", "cogs_hl"))
    gm = Vt * (1 - grid) ** b_ * np.where(grid > 0, 1 + l_, 1.0) * (Pt * (1 - grid) - Ct)
    rows.append(pd.DataFrame({"tier": t, "discount": grid, "gm_change": gm / gm[0] - 1}))
allc = pd.concat(rows)
with c5, lib.card("Margin-safe discount caps", "GM change vs discount · ◆ = cap", key="caps",
                  data=caps.reset_index()[["tier", "elasticity", "promo_lift_pct", "gm_max_discount",
                                           "breakeven_discount_cap"]]):
    fig = go.Figure()
    for t in lib.TIER_ORDER:
        d_ = allc[allc.tier == t]
        fig.add_scatter(x=d_.discount, y=d_.gm_change, name=t, mode="lines", line=dict(color=lib.TIER_COLORS[t], width=2.5),
                        hovertemplate=f"{t} " + "%{y:+.1%}<extra></extra>")
        capv = float(caps.loc[t, "breakeven_discount_cap"])
        fig.add_scatter(x=[capv], y=[0], mode="markers", showlegend=False, marker=dict(size=11, symbol="diamond",
                                                                                         color=lib.TIER_COLORS[t]),
                        hovertemplate=f"{t} cap {capv:.0%}<extra></extra>")
    fig.add_hline(y=0, line=dict(color=lib.AXIS, width=1))
    fig.update_layout(xaxis=dict(tickformat=".0%", showgrid=True), yaxis=dict(tickformat="+.0%"),
                      hovermode="x unified")
    lib.chart(fig, 300, key="pr_caps")

with lib.card("Demand curves", "Binned log price vs log volume after fixed effects; dashed line = fitted β",
              key="dc", data=lib.load("elasticity_points")):
    pts = lib.load("elasticity_points")
    fig = px.scatter(pts, x="p_dev", y="q_dev", color="tier", color_discrete_map=lib.TIER_COLORS,
                     category_orders={"tier": lib.TIER_ORDER}, facet_col="tier", facet_col_spacing=0.05)
    for i, t in enumerate(lib.TIER_ORDER, start=1):
        sub = pts[pts.tier == t]
        xs = np.linspace(sub.p_dev.min(), sub.p_dev.max(), 20)
        b_ = float(el.loc[t, "elasticity"])
        fig.add_scatter(x=xs, y=b_ * xs + (sub.q_dev.mean() - b_ * sub.p_dev.mean()), mode="lines",
                        line=dict(color=lib.INK, width=1.5, dash="dash"), showlegend=False, row=1, col=i,
                        hoverinfo="skip")
    fig.for_each_annotation(lambda a: a.update(text=f"<b>{a.text.split('=')[-1]}</b>", font=dict(color=lib.INK)))
    fig.update_layout(showlegend=False, margin=dict(t=28))
    fig.update_xaxes(title="log price deviation", showgrid=True)
    fig.update_yaxes(title=None)
    fig.update_yaxes(title="log volume deviation", col=1)
    lib.chart(fig, 300, key="pr_dc")

# ------------------------------------------------------------------ promotions
pr = lib.load("dim_promo").copy()
pr["start_date"], pr["end_date"] = pd.to_datetime(pr.start_date), pd.to_datetime(pr.end_date)
pr["tier"] = pr.eligible_tier.fillna("All tiers")
pr["scope"] = pr.eligible_channel.fillna("All channels") + " · " + pr.eligible_region.fillna("all regions")
lo, hi = W.cur[0], W.cur[-1] + pd.offsets.MonthEnd(0)
pv = pr[(pr.end_date >= lo) & (pr.start_date <= hi)]
if ctx.tiers:
    pv = pv[pv.tier.isin(ctx.tiers + ["All tiers"])]
lib.section("Promotion calendar", "Every trade promotion that ran in the selected period.", key="pc",
            export=pv.drop(columns=["scope"]), export_name="brewmetrics_promotions.csv")
c6, c7 = st.columns([1.5, 1], gap="small")
with c6, lib.card("Promotions timeline", f"{len(pv)} promotions in the {W.label} · colour = tier", key="tl"):
    pv = pv.sort_values("start_date")
    fig = px.timeline(pv, x_start="start_date", x_end="end_date", y="promo_type", color="tier",
                      color_discrete_map={**lib.TIER_COLORS, "All tiers": "#94a3b8"},
                      custom_data=["promo_name", "discount_pct", "scope"])
    fig.update_traces(marker_line=dict(width=1.5, color="white"), opacity=0.92,
                      hovertemplate="<b>%{customdata[0]}</b><br>%{base|%d %b %Y} → %{x|%d %b %Y}"
                                    "<br>Depth %{customdata[1]:.0%}<br>%{customdata[2]}<extra></extra>")
    fig.update_layout(yaxis=dict(title=None, showgrid=False), xaxis=dict(showgrid=True, range=[lo, hi],
                                                                         tickformat="%b %y"),
                      barmode="overlay", legend=dict(traceorder="normal"))
    lib.chart(fig, 330, key="pr_tl")
mp = cur.groupby(["month", "on_promo"]).net_revenue.sum().unstack().reindex(columns=[False, True]).fillna(0)
with c7, lib.card("Base vs promoted revenue", "Monthly net revenue; hatched = sold on promotion", key="bp",
                  data=mp.rename(columns={False: "base", True: "promoted"}).reset_index()):
    fig = go.Figure()
    fig.add_bar(x=mp.index, y=mp[False], name="Base price", marker_color=lib.ACCENT,
                hovertemplate="Base %{y:$,.0f}<extra></extra>")
    fig.add_bar(x=mp.index, y=mp[True], name="On promotion",
                marker=dict(color="#fbe7d4", pattern=dict(shape="/", fgcolor=lib.SERIES[2], size=7, solidity=0.35),
                            line=dict(width=0)), hovertemplate="Promoted %{y:$,.0f}<extra></extra>")
    fig.update_layout(barmode="stack", yaxis=dict(tickprefix="$", tickformat="~s"), hovermode="x unified",
                      xaxis=dict(tickformat="%b %y", dtick="M1" if W.n <= 6 else ("M2" if W.n <= 12 else "M4")))
    lib.annotate(fig, ctx)
    lib.chart(fig, 330, key="pr_bp")

lib.insights([
    f"**Trade spend {lib.money(kc['trade'])}** in the {W.label} ({lib.pct(kc['rate'])} of gross revenue); "
    f"{lib.pct(lib.chg(ka['trade'], kb['trade']), sign=True)} {W.vs}.",
    f"**{lib.pct(kc['promo'])} of net revenue** was sold on promotion at an average depth of {lib.pct(kc['depth'])}.",
    "**Break-even caps:** " + ", ".join(f"{t} {caps.loc[t, 'breakeven_discount_cap']:.0%}" for t in lib.TIER_ORDER)
    + ". Deeper discounts earn less gross margin than not promoting.",
    f"**Most elastic tier:** {el.elasticity.idxmin()} (β {el.elasticity.min():.2f}); least elastic: "
    f"{el.elasticity.idxmax()} (β {el.elasticity.max():.2f}).",
    f"**Your scenario:** {tier} at {disc:.0%} off moves gross margin {gm_chg:+.1%} vs no promotion.",
])
