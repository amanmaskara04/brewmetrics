"""BrewMetrics shared layer: data loading, period/filter state, palette, Plotly template and UI components.

Every page calls ``header()`` first; it renders the title row, the period pills (synced to ``?period=``),
the Filters popover and the Annotations toggle, and returns a ``Ctx`` with the current selections.
"""
from __future__ import annotations

import html
import json
import re
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

APP = Path(__file__).parent
ROOT = APP.parent
DATA = APP / "data"
REPO = "https://github.com/amanmaskara04/brewmetrics"
TITLE = "BrewMetrics: B2B Churn & Revenue Growth Management Analytics"

# ================================================================== palette (validated with the dataviz checker)
INK, INK2, INK3 = "#18181b", "#5f6672", "#9aa1ab"
GRID, AXIS, LINE = "#eef0f3", "#d5d8de", "#e6e8ec"
ACCENT = "#5b5bd6"
TIER_ORDER = ["Core", "Premium", "Zero-Alcohol"]
TIER_COLORS = {"Core": "#5b5bd6", "Premium": "#ea6a1f", "Zero-Alcohol": "#0d9488"}     # all-pairs PASS
SERIES = ["#5b5bd6", "#0d9488", "#ea6a1f", "#d6409f", "#2f8fdb", "#b58a00"]           # adjacent PASS
CHANNEL_ORDER = ["Supermarket", "Convenience", "Liquor Store", "Bar/Pub", "Restaurant"]
CHANNEL_COLORS = dict(zip(CHANNEL_ORDER, SERIES))
STATUS_ORDER = ["Healthy", "Needs attention", "At risk", "Churned"]
STATUS_COLORS = {"Healthy": "#16a34a", "Needs attention": "#d97706", "At risk": "#dc2626", "Churned": "#9aa1ab"}
UP, DOWN, TOTAL = "#16a34a", "#dc2626", "#64748b"
SEQ = ["#f4f4fe", "#e2e2fb", "#c7c6f5", "#a5a4ee", "#8483e4", "#5b5bd6", "#4744b8", "#353194", "#24206b"]
HEAT = ["#fff7f0", "#fde0c8", "#f9ae7c", "#ea6a1f", "#b4430e", "#7a2a06"]
PERIODS = {"3M": 3, "6M": 6, "12M": 12, "24M": 24}
MONTHS = pd.date_range("2024-01-01", "2025-12-01", freq="MS")

pio.templates["brew"] = go.layout.Template(
    layout=go.Layout(
        font=dict(family="Inter, Segoe UI, system-ui, sans-serif", size=12, color=INK),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", colorway=SERIES,
        margin=dict(l=4, r=8, t=8, b=4),
        xaxis=dict(gridcolor=GRID, linecolor=AXIS, zerolinecolor=AXIS, tickfont=dict(color=INK2, size=11),
                   title=dict(font=dict(color=INK2, size=12)), showgrid=False, ticks="", automargin=True),
        yaxis=dict(gridcolor=GRID, linecolor="rgba(0,0,0,0)", zerolinecolor=AXIS, tickfont=dict(color=INK2, size=11),
                   title=dict(font=dict(color=INK2, size=12)), showgrid=True, ticks="", automargin=True),
        legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="left", x=0, font=dict(color=INK2, size=12),
                    title=dict(text=""), bgcolor="rgba(0,0,0,0)", itemsizing="constant"),
        hoverlabel=dict(bgcolor="white", bordercolor=LINE, font=dict(color=INK, size=12,
                                                                     family="Inter, Segoe UI, sans-serif")),
        hovermode="closest", bargap=0.3, bargroupgap=0.08,
    ),
    data=dict(
        scatter=[go.Scatter(line=dict(width=2), marker=dict(size=8, line=dict(width=1.5, color="white")))],
        bar=[go.Bar(marker=dict(line=dict(width=0), cornerradius=4))],
    ),
)
pio.templates.default = "plotly_white+brew"
PLOTLY_CONFIG = {"displaylogo": False, "displayModeBar": "hover",
                 "modeBarButtonsToRemove": ["lasso2d", "autoScale2d", "toggleSpikelines", "hoverCompareCartesian",
                                            "hoverClosestCartesian"], "toImageButtonOptions": {"scale": 2}}


def chart(fig: go.Figure, height: int = 340, key: str | None = None, **kw):
    fig.update_layout(height=height, legend_title_text="")
    return st.plotly_chart(fig, config=PLOTLY_CONFIG, theme=None, key=key, **kw)


# ================================================================== data
@st.cache_data(show_spinner=False)
def load(name: str) -> pd.DataFrame:
    return pd.read_parquet(DATA / f"{name}.parquet")


@st.cache_data(show_spinner=False)
def results() -> dict:
    return json.loads((DATA / "results.json").read_text())


@st.cache_data(show_spinner=False)
def sales() -> pd.DataFrame:
    s = load("sales_monthly").merge(load("dim_sku")[["sku_id", "sku_name", "brand", "tier", "pack_type",
                                                     "pack_family"]], on="sku_id")
    s["month"] = pd.to_datetime(s["month"])
    s["year"] = s["month"].dt.year
    return s


@st.cache_data(show_spinner=False)
def outlet_months() -> pd.DataFrame:
    """Dense outlet x month net-revenue matrix (24 columns) for trends and period sums."""
    om = load("outlet_monthly").copy()
    om["month"] = pd.to_datetime(om.month)
    return om.pivot_table(index="outlet_id", columns="month", values="net_revenue", aggfunc="sum").reindex(
        columns=MONTHS).fillna(0.0)


@st.cache_data(show_spinner=False)
def outlet_book() -> pd.DataFrame:
    """Every outlet ever onboarded, with its latest churn score (active) or 'Churned' status."""
    o = load("dim_outlet").copy()
    c = load("churn_latest")
    keep = ["outlet_id", "churn_prob", "risk_band", "value_band", "priority_flag", "nr_90", "nr_at_risk",
            "recency_days", "driver_1", "driver_2", "driver_3"]
    o = o.merge(c[keep], on="outlet_id", how="left")
    om = load("outlet_monthly")
    o["last_order_month"] = pd.to_datetime(o.outlet_id.map(om.groupby("outlet_id").month.max()))
    o["status"] = o.risk_band.map({"Low": "Healthy", "Elevated": "Needs attention", "High": "At risk"}).fillna("Churned")
    o["drivers"] = o[["driver_1", "driver_2", "driver_3"]].apply(lambda r: [x for x in r if isinstance(x, str)], axis=1)
    return o


@st.cache_data(show_spinner=False)
def sql_view(name: str) -> str:
    """Return the CREATE statement of a warehouse view from the repo's sql/ folder."""
    for f in sorted((ROOT / "sql").glob("*.sql")):
        txt = f.read_text(encoding="utf-8-sig")
        m = re.search(rf"^CREATE (OR REPLACE )?(MATERIALIZED )?VIEW {re.escape(name)}\b.*?;[ \t]*$", txt,
                      flags=re.S | re.M)
        if m:
            return f"-- {f.name}\n" + m.group(0).strip()
    return f"-- {name}: definition not found"


# ================================================================== period & filters
@dataclass
class Window:
    period: str
    n: int
    cur: pd.DatetimeIndex          # months shown
    a: pd.DatetimeIndex            # comparison, current side
    b: pd.DatetimeIndex            # comparison, prior side
    label: str
    vs: str
    a_name: str
    b_name: str


def window(period: str) -> Window:
    n = PERIODS.get(period, 12)
    cur = MONTHS[-n:]
    if n < 24:
        return Window(period, n, cur, cur, MONTHS[-2 * n:-n], f"last {n} months", f"vs prior {n}M",
                      f"Last {n}M", f"Prior {n}M")
    return Window(period, n, cur, MONTHS[-12:], MONTHS[:12], "last 24 months", "FY25 vs FY24", "FY2025", "FY2024")


@dataclass
class Ctx:
    period: str = "12M"
    win: Window | None = None
    regions: list = field(default_factory=list)
    channels: list = field(default_factory=list)
    tiers: list = field(default_factory=list)
    premise: str = "All"
    warehouses: list = field(default_factory=list)
    annotations: bool = False

    @property
    def scope(self) -> str:
        parts = [", ".join(self.regions) if self.regions else "All regions",
                 ", ".join(self.channels) if self.channels else "all channels"]
        if self.tiers and len(self.tiers) < 3:
            parts.append(", ".join(self.tiers))
        if self.premise != "All":
            parts.append(f"{self.premise}-premise")
        if self.warehouses:
            parts.append(", ".join(self.warehouses))
        return " · ".join(parts)


FILTER_KEYS = ["f_region", "f_channel", "f_tier", "f_premise", "f_wh"]


def _persist(k: str) -> None:
    st.session_state[k] = st.session_state["_w" + k]


def _reset() -> None:
    for k in FILTER_KEYS:
        st.session_state.pop(k, None)
        st.session_state.pop("_w" + k, None)
    st.session_state["period"] = "12M"
    st.session_state["annotations"] = False


def _ms(label: str, k: str, options: list, placeholder: str):
    return st.multiselect(label, options, default=[x for x in st.session_state.get(k, []) if x in options],
                          key="_w" + k, on_change=_persist, args=(k,), placeholder=placeholder)


def header(title: str, icon_name: str, sub: str | None = None, *,
           filters: tuple = ("region", "channel", "tier", "premise"), period: bool = True,
           annotations: bool = True) -> Ctx:
    """Page title, actions and the control bar. Returns the current selections."""
    ctx = Ctx()
    top = st.container()
    if period or filters or annotations:
        with st.container(horizontal=True, vertical_alignment="center", gap="medium"):
            if period:
                ctx.period = st.segmented_control("Period", list(PERIODS), default="12M", key="period",
                                                  bind="query-params", required=True,
                                                  label_visibility="collapsed") or "12M"
            if filters:
                active = sum(1 for k in FILTER_KEYS if st.session_state.get(k) not in (None, [], "All"))
                with st.popover(f"Filters{f' · {active}' if active else ''}", icon=":material/tune:"):
                    if "region" in filters:
                        _ms("Region", "f_region", sorted(load("dim_outlet").region.unique()), "All regions")
                    if "channel" in filters:
                        _ms("Channel", "f_channel", CHANNEL_ORDER, "All channels")
                    if "tier" in filters:
                        _ms("Tier", "f_tier", TIER_ORDER, "All tiers")
                    if "warehouse" in filters:
                        _ms("Warehouse", "f_wh", sorted(load("safety_stock").warehouse_name.unique()), "All warehouses")
                    if "premise" in filters:
                        st.segmented_control("Premise", ["All", "On", "Off"], key="_wf_premise",
                                             default=st.session_state.get("f_premise", "All"),
                                             on_change=_persist, args=("f_premise",),
                                             help="On-premise: bars & restaurants. Off-premise: retail.")
                    st.caption("Filters apply to every chart on this page that carries the dimension, "
                               "and follow you across pages.")
            if annotations:
                if "annotations" not in st.session_state:
                    st.session_state["annotations"] = False
                ctx.annotations = st.toggle("Annotations", key="annotations",
                                            help="Shade national trade promotions on time-series charts.")
    ctx.win = window(ctx.period)
    ctx.regions = st.session_state.get("f_region", []) if "region" in filters else []
    ctx.channels = st.session_state.get("f_channel", []) if "channel" in filters else []
    ctx.tiers = st.session_state.get("f_tier", []) if "tier" in filters else []
    ctx.premise = (st.session_state.get("f_premise") or "All") if "premise" in filters else "All"
    ctx.warehouses = st.session_state.get("f_wh", []) if "warehouse" in filters else []
    subtitle = sub if sub is not None else f"{ctx.scope} · {ctx.win.label}"
    with top, st.container(horizontal=True, vertical_alignment="center", gap="small"):
        st.markdown(f'<div class="bm-title">{icon(icon_name)}{html.escape(title)}</div>'
                    f'<div class="bm-sub">{html.escape(subtitle)}</div>', width="stretch", unsafe_allow_html=True)
        st.button("Reset", icon=":material/restart_alt:", type="tertiary", on_click=_reset, key="hdr_reset")
        if st.button("Insights", icon=":material/auto_awesome:", key="hdr_insights"):
            st.session_state["_show_insights"] = True
    # keep annotation state alive on pages that do not render the toggle
    if not annotations and "annotations" in st.session_state:
        st.session_state["annotations"] = st.session_state["annotations"]
    return ctx


def apply(df: pd.DataFrame, ctx: Ctx) -> pd.DataFrame:
    m = pd.Series(True, index=df.index)
    if ctx.regions and "region" in df:
        m &= df.region.isin(ctx.regions)
    if ctx.channels and "channel" in df:
        m &= df.channel.isin(ctx.channels)
    if ctx.tiers and "tier" in df:
        m &= df.tier.isin(ctx.tiers)
    if ctx.premise != "All" and "premise_type" in df:
        m &= df.premise_type.eq(ctx.premise)
    if ctx.warehouses and "warehouse_name" in df:
        m &= df.warehouse_name.isin(ctx.warehouses)
    return df[m]


# ================================================================== formatting
def money(x: float, dp: int = 1) -> str:
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "–"
    if x < 0:
        return "−" + money(-x, dp)
    if x >= 1e9:
        return f"${x / 1e9:.{dp}f}B"
    if x >= 1e6:
        return f"${x / 1e6:.{dp}f}M"
    if x >= 1e3:
        return f"${x / 1e3:.{dp}f}K"
    return f"${x:,.0f}"


def num(x: float, dp: int = 1) -> str:
    a = abs(x)
    if a >= 1e6:
        return f"{x / 1e6:.{dp}f}M"
    if a >= 1e3:
        return f"{x / 1e3:.{dp}f}K"
    return f"{x:,.0f}"


def pct(x: float, dp: int = 1, sign: bool = False) -> str:
    if x is None or not np.isfinite(x):
        return "–"
    return f"{x:+.{dp}%}" if sign else f"{x:.{dp}%}"


def chg(a: float, b: float) -> float:
    return a / b - 1 if b else np.nan


# ================================================================== components
CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Material+Symbols+Rounded:opsz,wght,FILL,GRAD@24,500,0,0');
.block-container {padding-top: 4.6rem; padding-bottom: 4rem; max-width: 1380px;}
.bm-title {display:flex; align-items:center; gap:.55rem; font-size:2rem; font-weight:700; letter-spacing:-.025em;
           color:#18181b; line-height:1.15;}
.bm-title .material-symbols-rounded {font-size:2.05rem; color:#5b5bd6;}
.bm-sub {color:#5f6672; font-size:.9rem; margin-top:.3rem;}
.bm-sec {display:flex; align-items:center; gap:.4rem; font-size:1.14rem; font-weight:650; color:#18181b;}
.bm-sec .material-symbols-rounded {font-size:1.05rem; color:#9aa1ab; cursor:help;}
.bm-card-t {display:flex; align-items:center; gap:.4rem; font-weight:650; font-size:.98rem; color:#18181b;
            line-height:1.3;}
.bm-card-s {color:#5f6672; font-size:.83rem; margin-top:.1rem; line-height:1.35;}
.bm-check {display:inline-flex; align-items:center; justify-content:center; width:20px; height:20px;
           border-radius:6px; background:#e8f6ee; color:#16a34a; cursor:help;}
.bm-check .material-symbols-rounded {font-size:15px; font-weight:700;}
.bm-count {display:inline-block; padding:2px 9px; border-radius:7px; background:#f1f2f5; color:#5f6672;
           font-size:.8rem; font-weight:500; white-space:nowrap;}
.bm-callout {border:1px solid #e6e8ec; border-left:3px solid #5b5bd6; border-radius:10px; padding:.75rem 1rem;
             color:#3f4550; font-size:.9rem; background:#fafaff;}
.bm-callout b {color:#18181b;}
.bm-note {font-size:.8rem; color:#5f6672;}
.bm-legend {display:flex; align-items:center; gap:.5rem; justify-content:center; font-size:.8rem; color:#5f6672;}
.bm-legend .bar {width:220px; height:9px; border-radius:5px;}
.bm-pill {display:inline-block; padding:2px 10px; border-radius:999px; font-size:.75rem; font-weight:600;
          background:#efeffd; color:#4744b8; margin-right:6px;}
div[data-testid="stMetricLabel"] p {color:#5f6672 !important; font-size:.86rem !important; font-weight:500;}
div[data-testid="stPopoverBody"] {min-width: 340px;}
</style>
"""


def page_setup() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def icon(name: str) -> str:
    return f'<span class="material-symbols-rounded">{name}</span>'


def check(tip: str) -> str:
    return f'<span class="bm-check" title="{html.escape(tip)}">{icon("check")}</span>'


def section(title: str, help: str | None = None, *, sql: list[str] | None = None, export: pd.DataFrame | None = None,
            export_name: str = "data.csv", key: str = "") -> None:
    """Section heading with optional SQL popover and CSV export on the right."""
    with st.container(horizontal=True, vertical_alignment="center", gap="small"):
        h = f'<span title="{html.escape(help)}">{icon("help")}</span>' if help else ""
        st.markdown(f'<div class="bm-sec">{html.escape(title)}{h}</div>', width="stretch", unsafe_allow_html=True)
        if sql:
            with st.popover("SQL", icon=":material/data_object:", type="tertiary"):
                st.caption("Warehouse views behind this section (PostgreSQL, from the repo's sql/ folder).")
                for v in sql:
                    st.code(sql_view(v), language="sql", wrap_lines=False)
        if export is not None:
            st.download_button("Export", export.to_csv(index=False).encode(), export_name, "text/csv",
                               icon=":material/download:", key=f"exp_{key or title}", on_click="ignore")


@contextmanager
def card(title: str, sub: str | None = None, *, verified: str | None = None, data: pd.DataFrame | None = None,
         info: str | None = None, key: str = "", height: int | str = "content"):
    """Bordered chart card with title, subtitle, optional verified badge and a ⋮ menu (notes + data).

    Yields a small right-aligned slot in the header for card-level controls.
    """
    with st.container(border=True, height=height):
        with st.container(horizontal=True, vertical_alignment="top", gap="small", wrap=False):
            badge = check(verified) if verified else ""
            s = f'<div class="bm-card-s">{sub}</div>' if sub else ""
            st.markdown(f'<div class="bm-card-t">{html.escape(title)}{badge}</div>{s}', width="stretch",
                        unsafe_allow_html=True)
            slot = st.container(horizontal=True, width="content", gap="small", vertical_alignment="center")
            if data is not None or info:
                with st.popover("", icon=":material/more_vert:", type="tertiary"):
                    if info:
                        st.markdown(f'<div class="bm-note">{info}</div>', unsafe_allow_html=True)
                    if data is not None:
                        st.download_button("Download data (CSV)", data.to_csv(index=False).encode(),
                                           f"{re.sub(r'[^a-z0-9]+', '_', title.lower()).strip('_')}.csv", "text/csv",
                                           icon=":material/download:", key=f"dl_{key or title}", on_click="ignore",
                                           width="stretch")
                        st.dataframe(data.head(500), height=220, hide_index=True)
        yield slot


def callout(html_: str) -> None:
    st.markdown(f'<div class="bm-callout">{html_}</div>', unsafe_allow_html=True)


def note(text: str) -> None:
    st.markdown(f'<div class="bm-note">{text}</div>', unsafe_allow_html=True)


def ramp_legend(colors: list[str], lo: str = "Fewer", hi: str = "More") -> None:
    st.markdown(f'<div class="bm-legend">{lo}<div class="bar" style="background:linear-gradient(90deg,'
                f'{",".join(colors)})"></div>{hi}</div>', unsafe_allow_html=True)


def annotate(fig: go.Figure, ctx: Ctx, lo=None, hi=None, row=None, col=None) -> None:
    """Shade national trade promotions on a time axis when Annotations is on."""
    if not ctx.annotations:
        return
    p = load("dim_promo")
    p = p[p.eligible_channel.isna() & p.eligible_region.isna()].copy()
    p["start_date"], p["end_date"] = pd.to_datetime(p.start_date), pd.to_datetime(p.end_date)
    lo = lo if lo is not None else ctx.win.cur[0]
    hi = hi if hi is not None else ctx.win.cur[-1] + pd.offsets.MonthEnd(0)
    p = p[(p.end_date >= lo) & (p.start_date <= hi)]
    for _, r in p.iterrows():
        x0, x1 = max(r.start_date, lo), min(r.end_date, hi)
        fig.add_vrect(x0=x0, x1=x1, fillcolor="rgba(181,138,0,0.12)", line_width=0, layer="below")
        fig.add_annotation(x=x0, y=1, yref="paper", yanchor="bottom", xanchor="left", showarrow=False,
                           text=f"{(r.eligible_tier or 'All')[:4]} −{r.discount_pct:.0%}",
                           font=dict(size=10, color="#7a5d00"))


def kpi(col, label: str, value: str, delta: str | None = None, *, spark=None, kind: str = "area",
        help: str | None = None, inverse: bool = False, neutral: bool = False) -> None:
    col.metric(label, value, delta, border=True, chart_data=list(spark) if spark is not None else None,
               chart_type=kind, help=help, delta_color="off" if neutral else ("inverse" if inverse else "normal"),
               delta_arrow="off" if neutral else "auto")


# ================================================================== insights
def insights(items: list[str]) -> None:
    """Open the Insights dialog if the header button was pressed. Call at the end of a page."""
    if st.session_state.pop("_show_insights", False):
        _insights_dialog(items)


@st.dialog("Insights", icon=":material/auto_awesome:", width="medium")
def _insights_dialog(items: list[str]) -> None:
    st.caption("Generated from the data on screen, with your filters and period applied. Rule-based, no LLM.")
    for it in items:
        st.markdown(f"- {it}")


# ================================================================== outlet drill-down (shared)
def open_outlet(oid: int) -> None:
    st.session_state["_open_outlet"] = int(oid)


def maybe_outlet_dialog() -> None:
    oid = st.session_state.pop("_open_outlet", None)
    if oid is not None:
        _outlet_dialog(oid)


@st.dialog("Outlet detail", width="large", icon=":material/storefront:")
def _outlet_dialog(oid: int) -> None:
    b = outlet_book()
    o = b[b.outlet_id == oid].iloc[0]
    color = STATUS_COLORS[o.status]
    st.markdown(f"### {html.escape(o.outlet_name)}")
    st.markdown(f"<span class='bm-pill'>{o.channel}</span><span class='bm-pill'>{o.region}</span>"
                f"<span class='bm-pill'>Size {o.outlet_size}</span><span class='bm-pill'>{o.sales_rep}</span>"
                f"<span class='bm-pill' style='background:{color}1f;color:{color}'>{o.status}</span>",
                unsafe_allow_html=True)
    k = st.columns(4)
    k[0].metric("30-day churn risk", "–" if pd.isna(o.churn_prob) else f"{o.churn_prob:.0%}", border=True)
    k[1].metric("Net revenue, 90 days", money(o.nr_90) if pd.notna(o.nr_90) else "–", border=True)
    k[2].metric("Days since last order", "–" if pd.isna(o.recency_days) else f"{o.recency_days:.0f}", border=True)
    k[3].metric("Customer since", pd.to_datetime(o.onboard_date).strftime("%b %Y"), border=True)
    c1, c2 = st.columns([1.35, 1], gap="medium")
    with c1:
        om = outlet_months()
        h = om.loc[oid] if oid in om.index else pd.Series(0.0, index=MONTHS)
        fig = go.Figure()
        fig.add_bar(x=h.index, y=h.values, name="Net revenue", marker_color="#c7c6f5",
                    hovertemplate="%{x|%b %Y}: %{y:$,.0f}<extra></extra>")
        fig.add_scatter(x=h.index, y=h.rolling(3, min_periods=1).mean(), name="3-month average", mode="lines",
                        line=dict(color=ACCENT, width=2), hovertemplate="3-mo avg %{y:$,.0f}<extra></extra>")
        fig.update_layout(yaxis=dict(tickprefix="$", tickformat="~s"), xaxis=dict(dtick="M3", tickformat="%b %y"),
                          hovermode="x unified", margin=dict(t=30))
        st.markdown("**Monthly net revenue**")
        chart(fig, 290, key=f"od_rev_{oid}")
    with c2:
        st.markdown("**Why: top SHAP drivers**")
        dr = load("churn_drivers")
        dr = dr[dr.outlet_id == oid].sort_values("rank")
        if dr.empty:
            st.info("This outlet has stopped ordering, so it is no longer scored.")
        else:
            fig = go.Figure(go.Bar(x=dr.shap_value, y=dr.driver_text, orientation="h",
                                   marker=dict(color=np.where(dr.shap_value >= 0, DOWN, ACCENT), cornerradius=4),
                                   text=[f"{x:+.2f}" for x in dr.shap_value], textposition="outside",
                                   textfont=dict(color=INK2), cliponaxis=False,
                                   hovertemplate="%{y}<br>SHAP (log-odds) %{x:+.3f}<extra></extra>"))
            fig.update_layout(yaxis=dict(autorange="reversed", showgrid=False),
                              xaxis=dict(zeroline=True, showgrid=True, title="Push toward churn (log-odds)"),
                              margin=dict(r=40))
            chart(fig, 290, key=f"od_shap_{oid}")
            note("Red pushes the risk up; indigo pulls it down.")


# ================================================================== analytics helpers
def pvm(df: pd.DataFrame, a_months, b_months) -> dict:
    """Exact SKU-level Price-Volume-Mix bridge of net revenue from window b (prior) to window a (current)."""
    d = df[df.month.isin(a_months) | df.month.isin(b_months)]
    d = d.assign(side=np.where(d.month.isin(a_months), 1, 0))
    g = d.groupby(["sku_id", "side"])[["volume_hl", "net_revenue"]].sum().unstack("side").fillna(0.0)
    for c in [("volume_hl", 0), ("volume_hl", 1), ("net_revenue", 0), ("net_revenue", 1)]:
        if c not in g:
            g[c] = 0.0
    v0, v1, r0, r1 = g[("volume_hl", 0)], g[("volume_hl", 1)], g[("net_revenue", 0)], g[("net_revenue", 1)]
    p0, p1 = r0 / v0.replace(0, np.nan), r1 / v1.replace(0, np.nan)
    p0, p1 = p0.fillna(p1), p1.fillna(p0)
    pbar0 = r0.sum() / v0.sum() if v0.sum() else 0.0
    vol = (v1.sum() - v0.sum()) * pbar0
    mix = float((v1 * p0).sum() - v1.sum() * pbar0)
    price = float((v1 * (p1 - p0)).sum())
    return {"r0": float(r0.sum()), "r1": float(r1.sum()), "volume": float(vol), "mix": mix, "price": price}


def roc_pr(y: np.ndarray, p: np.ndarray) -> dict:
    order = np.argsort(-p)
    y, p = y[order], p[order]
    tp, fp = np.cumsum(y), np.cumsum(1 - y)
    P, N = y.sum(), len(y) - y.sum()
    tpr, fpr = np.r_[0, tp / P], np.r_[0, fp / N]
    prec = np.r_[1, tp / np.arange(1, len(y) + 1)]
    auc = float(np.trapezoid(tpr, fpr))
    ap = float(np.sum(np.diff(np.r_[0, tp / P]) * (tp / np.arange(1, len(y) + 1))))
    return {"fpr": fpr, "tpr": tpr, "recall": tpr, "precision": prec, "auc": auc, "ap": ap, "p_sorted": p,
            "y_sorted": y}
