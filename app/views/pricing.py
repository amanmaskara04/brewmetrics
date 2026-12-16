import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import lib

lib.hero("Marketing · Revenue Growth Management", "How deep can a promotion go before it destroys margin?",
         "Price elasticity and promo lift are estimated per tier with a log-log OLS on a weekly SKU × channel × region "
         "cube. The simulator below re-prices FY2025 volume under any discount: change the assumptions and watch "
         "the break-even cap move.")

el = lib.load("elasticity").set_index("tier").reindex(lib.TIER_ORDER)
caps = lib.load("discount_caps").set_index("tier").reindex(lib.TIER_ORDER)

tab_sim, tab_est, tab_promo = st.tabs(["What-If discount simulator", "Elasticity estimates", "Promotion calendar"])

# ================================================================== simulator
with tab_sim:
    c0, c1 = st.columns([1.2, 2.6], gap="large")
    with c0:
        tier = st.segmented_control("Tier", lib.TIER_ORDER, default="Core", key="sim_tier") or "Core"
        disc = st.slider("Trade discount", 0.0, 0.40, 0.10, 0.01, format="%.2f",
                         help="Off-invoice discount on list price for the whole year's volume.")
        with st.expander("Model assumptions (editable)", expanded=True):
            beta = st.slider("Price elasticity β", -3.5, -0.3, float(round(el.loc[tier, "elasticity"], 2)), 0.01,
                             key=f"beta_{tier}", help=f"Estimated {el.loc[tier, 'elasticity']:.2f}; "
                                                       f"planted truth {el.loc[tier, 'true_elasticity']:.2f}")
            lift = st.slider("Incremental promo lift", 0.0, 0.50, float(round(el.loc[tier, "promo_lift_pct"], 3)),
                             0.005, key=f"lift_{tier}", format="%.3f",
                             help="Extra volume from the promo event itself (display, feature, urgency).")
            cogs = st.slider("COGS per hL ($)", 50.0, 400.0, float(round(caps.loc[tier, "cogs_hl"], 0)), 1.0,
                             key=f"cogs_{tier}")
        st.caption(f"Baseline FY25: {lib.num(caps.loc[tier, 'base_volume_hl'])} hL at list "
                   f"${caps.loc[tier, 'list_price_hl']:,.0f}/hL")

    V0, P = float(caps.loc[tier, "base_volume_hl"]), float(caps.loc[tier, "list_price_hl"])

    def sim(d, b=beta, l=lift, c=cogs):
        d = np.asarray(d, dtype=float)
        mult = (1 - d) ** b * np.where(d > 0, 1 + l, 1.0)
        vol = V0 * mult
        return vol, vol * P * (1 - d), vol * (P * (1 - d) - c)

    v0, n0, g0 = sim(0.0)
    v1, n1, g1 = sim(disc)
    grid = np.round(np.r_[0, np.arange(0.05, 0.401, 0.005)], 3)   # trade promos start at ~5%
    gv, gn, gg = sim(grid)
    ok = grid[(gg >= g0) & (grid > 0)]
    be = float(ok.max()) if len(ok) else 0.0
    best = float(grid[np.argmax(gg)])

    with c1:
        k = st.columns(4)
        k[0].metric("Volume vs no promo", f"{lib.num(float(v1), 0)} hL", lib.pct(float(v1 / v0 - 1), sign=True),
                    border=True)
        k[1].metric("Net revenue vs no promo", lib.money(float(n1)), lib.pct(float(n1 / n0 - 1), sign=True),
                    border=True)
        k[2].metric("Gross margin vs no promo", lib.money(float(g1)), lib.pct(float(g1 / g0 - 1), sign=True),
                    border=True)
        k[3].metric("Break-even cap", f"{be:.1%}", f"GM peaks at {best:.1%}", delta_color="off", delta_arrow="off",
                    border=True)

        with st.container(border=True):
            fig = go.Figure()
            fig.add_hrect(y0=0, y1=max(float((gg / g0 - 1).max()) * 1.15, 0.02), fillcolor="rgba(10,172,35,0.05)",
                          line_width=0)
            fig.add_scatter(x=grid, y=gn / n0 - 1, name="Net revenue", line=dict(color=lib.SERIES[3], width=2),
                            hovertemplate="Discount %{x:.1%}<br>NR %{y:+.1%}<extra></extra>")
            fig.add_scatter(x=grid, y=gv / v0 - 1, name="Volume", line=dict(color=lib.SERIES[6], width=2, dash="dot"),
                            hovertemplate="Discount %{x:.1%}<br>Volume %{y:+.1%}<extra></extra>")
            fig.add_scatter(x=grid, y=gg / g0 - 1, name="Gross margin", line=dict(color=lib.TIER_COLORS[tier], width=3),
                            hovertemplate="Discount %{x:.1%}<br>GM %{y:+.1%}<extra></extra>")
            fig.add_hline(y=0, line=dict(color=lib.AXIS, width=1))
            fig.add_vline(x=disc, line=dict(color=lib.INK, width=1, dash="dash"),
                          annotation_text=f"your discount {disc:.0%}", annotation_font_color=lib.INK)
            if be > 0:
                fig.add_scatter(x=[be], y=[float(sim(be)[2] / g0 - 1)], mode="markers+text", name="Break-even cap",
                                marker=dict(size=12, color=lib.NEG, symbol="diamond"), text=[f"cap {be:.0%}"],
                                textposition="top right", textfont=dict(color=lib.INK))
            fig.update_layout(title=f"{tier}: change vs no promotion, by discount depth",
                              xaxis=dict(title="Discount off list", tickformat=".0%", showgrid=True),
                              yaxis=dict(title=None, tickformat="+.0%"), hovermode="x unified")
            lib.chart(fig, 400)
        verdict = ("protects margin" if g1 >= g0 else "costs margin")
        lib.callout(f"At <b>{disc:.0%}</b> off, {tier} volume moves {lib.pct(float(v1 / v0 - 1), sign=True)} and gross "
                    f"margin {lib.pct(float(g1 / g0 - 1), sign=True)}: this promotion <b>{verdict}</b>. "
                    f"Discounts deeper than <b>{be:.0%}</b> earn less gross margin than not promoting at all.")

    st.write("")
    with st.container(border=True):
        rows = []
        for t in lib.TIER_ORDER:
            b, l = float(el.loc[t, "elasticity"]), float(el.loc[t, "promo_lift_pct"])
            Vt, Pt, Ct = float(caps.loc[t, "base_volume_hl"]), float(caps.loc[t, "list_price_hl"]), float(caps.loc[t, "cogs_hl"])
            mult = (1 - grid) ** b * np.where(grid > 0, 1 + l, 1.0)
            gm = Vt * mult * (Pt * (1 - grid) - Ct)
            rows.append(pd.DataFrame({"tier": t, "discount": grid, "gm_change": gm / gm[0] - 1}))
        allc = pd.concat(rows)
        fig = px.line(allc, x="discount", y="gm_change", color="tier", color_discrete_map=lib.TIER_COLORS,
                      category_orders={"tier": lib.TIER_ORDER})
        fig.add_hline(y=0, line=dict(color=lib.AXIS, width=1))
        for t in lib.TIER_ORDER:
            capv = float(caps.loc[t, "breakeven_discount_cap"])
            fig.add_scatter(x=[capv], y=[0], mode="markers", marker=dict(size=11, color=lib.TIER_COLORS[t],
                                                                         symbol="diamond"),
                            showlegend=False, hovertemplate=f"{t} break-even cap {capv:.0%}<extra></extra>")
        fig.update_traces(selector=dict(mode="lines"), line=dict(width=2.5))
        fig.update_layout(title="All tiers at estimated elasticities: gross-margin change vs discount (◆ = break-even cap)",
                          xaxis=dict(title="Discount off list", tickformat=".0%", showgrid=True),
                          yaxis=dict(title=None, tickformat="+.0%"), hovermode="x unified")
        lib.chart(fig, 340)
        lib.note("Volume multiplier = (1 − d)^β × (1 + promo lift); gross margin = volume × [list × (1 − d) − COGS]. "
                 "Zero-Alcohol tolerates the deepest discounts because it is the most price-elastic tier.")

# ================================================================== estimates
with tab_est:
    c1, c2 = st.columns(2, gap="medium")
    with c1, st.container(border=True):
        fig = go.Figure()
        for i, t in enumerate(lib.TIER_ORDER):
            r = el.loc[t]
            fig.add_scatter(x=[r.elasticity], y=[t], mode="markers", name="Estimate (95% CI)" if i == 0 else None,
                            showlegend=i == 0, marker=dict(size=14, color=lib.TIER_COLORS[t]),
                            error_x=dict(type="data", symmetric=False, array=[r.ci_high - r.elasticity],
                                         arrayminus=[r.elasticity - r.ci_low], color=lib.TIER_COLORS[t], thickness=2,
                                         width=8),
                            hovertemplate=f"{t}<br>β = {r.elasticity:.2f} [{r.ci_low:.2f}, {r.ci_high:.2f}]<extra></extra>")
            fig.add_scatter(x=[r.true_elasticity], y=[t], mode="markers", name="Planted truth" if i == 0 else None,
                            showlegend=i == 0, marker=dict(size=14, color="white", symbol="x-thin-open",
                                                           line=dict(width=3, color=lib.INK)),
                            hovertemplate=f"{t} truth {r.true_elasticity:.2f}<extra></extra>")
        fig.update_layout(title="Price elasticity by tier: estimate vs planted truth",
                          xaxis=dict(title="Elasticity (% volume per 1% price)", showgrid=True),
                          yaxis=dict(showgrid=False, autorange="reversed"))
        lib.chart(fig, 330)
    with c2, st.container(border=True):
        lf = el.reset_index()[["tier", "promo_lift_pct", "true_promo_lift_pct"]]
        fig = go.Figure()
        fig.add_bar(x=lf.tier, y=lf.promo_lift_pct, name="Estimated", marker_color=[lib.TIER_COLORS[t] for t in lf.tier],
                    text=[f"{x:.1%}" for x in lf.promo_lift_pct], textposition="outside")
        fig.add_bar(x=lf.tier, y=lf.true_promo_lift_pct, name="Planted truth", marker_color="#d6dbe1",
                    text=[f"{x:.1%}" for x in lf.true_promo_lift_pct], textposition="outside")
        fig.update_layout(title="Incremental promo lift beyond the price effect", barmode="group",
                          yaxis=dict(tickformat=".0%", range=[0, lf[["promo_lift_pct", "true_promo_lift_pct"]].max().max() * 1.3]))
        lib.chart(fig, 330)

    with st.container(border=True):
        pts = lib.load("elasticity_points")
        fig = px.scatter(pts, x="p_dev", y="q_dev", color="tier", color_discrete_map=lib.TIER_COLORS,
                         category_orders={"tier": lib.TIER_ORDER}, facet_col="tier",
                         facet_col_spacing=0.06)
        for i, t in enumerate(lib.TIER_ORDER, start=1):
            sub = pts[pts.tier == t]
            xs = np.linspace(sub.p_dev.min(), sub.p_dev.max(), 20)
            b = float(el.loc[t, "elasticity"])
            fig.add_scatter(x=xs, y=b * xs + (sub.q_dev.mean() - b * sub.p_dev.mean()), mode="lines",
                            line=dict(color=lib.INK, width=1.5, dash="dash"), showlegend=False, row=1, col=i,
                            hoverinfo="skip")
        fig.for_each_annotation(lambda a: a.update(text=a.text.split("=")[-1], font=dict(color=lib.INK)))
        fig.update_layout(title="Demand curves: binned log price vs log volume after fixed effects (dashed = fitted β)",
                          showlegend=False)
        fig.update_xaxes(title="log price deviation", showgrid=True)
        fig.update_yaxes(title=None)
        fig.update_yaxes(title="log volume deviation", col=1)
        lib.chart(fig, 330)

    st.dataframe(el.reset_index()[["tier", "elasticity", "ci_low", "ci_high", "true_elasticity", "truth_in_ci",
                                   "promo_lift_pct", "true_promo_lift_pct", "n_obs", "r2"]],
                 hide_index=True, column_config={
                     "tier": "Tier", "elasticity": st.column_config.NumberColumn("β estimate", format="%.3f"),
                     "ci_low": st.column_config.NumberColumn("CI low", format="%.3f"),
                     "ci_high": st.column_config.NumberColumn("CI high", format="%.3f"),
                     "true_elasticity": st.column_config.NumberColumn("Planted β", format="%.2f"),
                     "truth_in_ci": st.column_config.CheckboxColumn("Truth in CI"),
                     "promo_lift_pct": st.column_config.NumberColumn("Promo lift", format="percent"),
                     "true_promo_lift_pct": st.column_config.NumberColumn("Planted lift", format="percent"),
                     "n_obs": st.column_config.NumberColumn("Obs", format="localized"),
                     "r2": st.column_config.NumberColumn("R²", format="%.3f")})
    lib.note("Zero-Alcohol is biased toward zero (−2.09 vs −2.3): it is the smallest tier with the heaviest "
             "promo/seasonality confounding. Reported as-is rather than tuned away.")

# ================================================================== calendar
with tab_promo:
    pr = lib.load("dim_promo").copy()
    pr["start_date"], pr["end_date"] = pd.to_datetime(pr.start_date), pd.to_datetime(pr.end_date)
    pr["tier"] = pr.eligible_tier.fillna("All tiers")
    pr["scope"] = pr.eligible_channel.fillna("All channels") + " · " + pr.eligible_region.fillna("all regions")
    types = st.pills("Promo mechanic", sorted(pr.promo_type.unique()), selection_mode="multi",
                     default=sorted(pr.promo_type.unique()))
    pv = pr[pr.promo_type.isin(types)] if types else pr
    with st.container(border=True):
        pv = pv.sort_values("start_date")
        fig = px.timeline(pv, x_start="start_date", x_end="end_date", y="promo_type", color="tier",
                          color_discrete_map={**lib.TIER_COLORS, "All tiers": "#9aa3ad"},
                          custom_data=["promo_name", "discount_pct", "scope"])
        fig.update_traces(marker_line=dict(width=1.5, color="white"), opacity=0.9,
                          hovertemplate="<b>%{customdata[0]}</b><br>%{base|%d %b %Y} → %{x|%d %b %Y}"
                                        "<br>Depth %{customdata[1]:.0%}<br>%{customdata[2]}<extra></extra>")
        fig.update_layout(title=f"Promotion calendar: {len(pv)} trade promotions, FY2024–25",
                          yaxis=dict(title=None, showgrid=False), xaxis=dict(showgrid=True, dtick="M2",
                                                                             tickformat="%b %y"),
                          barmode="overlay")
        lib.chart(fig, 340)

    c1, c2 = st.columns([1, 1.4], gap="medium")
    with c1, st.container(border=True):
        fig = px.box(pv, x="promo_type", y="discount_pct", color="promo_type", points="all",
                     color_discrete_sequence=lib.SERIES[3:])
        fig.update_layout(title="Discount depth by mechanic", showlegend=False,
                          yaxis=dict(tickformat=".0%", title=None), xaxis_title=None)
        lib.chart(fig, 340)
    with c2, st.container(border=True):
        s = lib.sales()
        mp = s.groupby(["month", "on_promo"]).net_revenue.sum().reset_index()
        mp["type"] = np.where(mp.on_promo, "On promotion", "Base (no promo)")
        fig = px.bar(mp, x="month", y="net_revenue", color="type",
                     color_discrete_map={"On promotion": lib.SERIES[1], "Base (no promo)": "#b6d5f8"},
                     category_orders={"type": ["Base (no promo)", "On promotion"]})
        fig.update_traces(marker_line=dict(width=1, color="white"))
        fig.update_layout(title="Monthly net revenue: base vs promoted", yaxis=dict(tickprefix="$", tickformat="~s",
                                                                                     title=None),
                          xaxis=dict(title=None, dtick="M3", tickformat="%b %y"), hovermode="x unified")
        lib.chart(fig, 340)
