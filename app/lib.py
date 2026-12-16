"""Shared data loading, palette, Plotly template and small UI helpers for the Streamlit app."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

DATA = Path(__file__).parent / "data"
REPO = "https://github.com/amanmaskara04/b2b-rgm-churn-simulator"

# ------------------------------------------------------------------ palette (validated reference slots)
INK, INK2, GRID, AXIS = "#191919", "#666666", "#eceef1", "#c2c2c2"
TIER_ORDER = ["Core", "Premium", "Zero-Alcohol"]
TIER_COLORS = {"Core": "#257de0", "Premium": "#f47230", "Zero-Alcohol": "#00b894"}
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
RISK_COLORS = {"High": "#dc3c3d", "Elevated": "#f18a59", "Low": "#0aac23"}
RISK_ORDER = ["High", "Elevated", "Low"]
POS, NEG, NEUTRAL = "#257de0", "#ec4647", "#c2c2c2"
SEQ = ["#eef5fe", "#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]

pio.templates["northbrew"] = go.layout.Template(
    layout=go.Layout(
        font=dict(family="Inter, Segoe UI, system-ui, sans-serif", size=12, color=INK),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        colorway=SERIES,
        margin=dict(l=8, r=8, t=72, b=8),
        title=dict(font=dict(size=14, color=INK), x=0, xanchor="left", xref="paper", y=0.97, yref="container",
                   yanchor="top"),
        xaxis=dict(gridcolor=GRID, linecolor=AXIS, zerolinecolor=AXIS, tickfont=dict(color=INK2),
                   title=dict(font=dict(color=INK2, size=12)), showgrid=False, ticks=""),
        yaxis=dict(gridcolor=GRID, linecolor="rgba(0,0,0,0)", zerolinecolor=AXIS, tickfont=dict(color=INK2),
                   title=dict(font=dict(color=INK2, size=12)), showgrid=True, ticks=""),
        legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0, font=dict(color=INK2),
                    title=dict(text=""), bgcolor="rgba(0,0,0,0)"),
        hoverlabel=dict(bgcolor="white", bordercolor="#d0d4da", font=dict(color=INK, size=12)),
        hovermode="closest",
        bargap=0.28, bargroupgap=0.08,
    ),
    data=dict(
        scatter=[go.Scatter(line=dict(width=2), marker=dict(size=8, line=dict(width=1.5, color="white")))],
        bar=[go.Bar(marker=dict(line=dict(width=0), cornerradius=4))],
    ),
)
pio.templates.default = "plotly_white+northbrew"

PLOTLY_CONFIG = {"displaylogo": False, "modeBarButtonsToRemove": ["lasso2d", "select2d", "autoScale2d"],
                 "toImageButtonOptions": {"scale": 2}}


def chart(fig: go.Figure, height: int = 360, key: str | None = None, **kw):
    fig.update_layout(height=height, legend_title_text="")
    return st.plotly_chart(fig, config=PLOTLY_CONFIG, theme=None, key=key, **kw)


# ------------------------------------------------------------------ data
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


# ------------------------------------------------------------------ formatting
def money(x: float, dp: int = 1) -> str:
    if x < 0:
        return "−" + money(-x, dp)
    a = abs(x)
    if a >= 1e9:
        return f"${x / 1e9:.{dp}f}B"
    if a >= 1e6:
        return f"${x / 1e6:.{dp}f}M"
    if a >= 1e3:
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
    return f"{x:+.{dp}%}" if sign else f"{x:.{dp}%}"


# ------------------------------------------------------------------ UI
CSS = """
<style>
.block-container {padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1400px;}
h1 {font-weight: 700 !important; letter-spacing: -0.02em;}
.nb-hero {padding: 0.2rem 0 0.6rem 0;}
.nb-hero .eyebrow {font-size: 0.78rem; font-weight: 600; letter-spacing: 0.08em; text-transform: uppercase; color: #257de0;}
.nb-hero h1 {margin: 0.1rem 0 0.25rem 0; padding: 0; font-size: 2.0rem; line-height: 1.2;}
.nb-hero p {color: #666; margin: 0; font-size: 0.98rem; max-width: 980px;}
.nb-note {font-size: 0.82rem; color: #666;}
.nb-pill {display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 0.75rem; font-weight: 600;
          background: #eef5fe; color: #1b64be; margin-right: 6px;}
.nb-pill.warn {background: #fff4e5; color: #9a5b00;}
.nb-callout {background: #ffffff; border: 1px solid #e3e5e8; border-left: 4px solid #257de0; border-radius: 0.6rem;
             padding: 0.8rem 1rem; color: #333; font-size: 0.92rem;}
.nb-callout b {color: #191919;}
div[data-testid="stMetric"] {background: #fff;}
div[data-testid="stMetricLabel"] p {color: #666 !important; font-size: 0.82rem !important;}
section[data-testid="stSidebar"] .nb-side {font-size: 0.8rem; color: #666;}
div[data-testid="stTabs"] button p {font-weight: 600;}
</style>
"""


def page_setup() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def hero(eyebrow: str, title: str, sub: str) -> None:
    st.markdown(f'<div class="nb-hero"><div class="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{sub}</p></div>',
                unsafe_allow_html=True)


def callout(html: str) -> None:
    st.markdown(f'<div class="nb-callout">{html}</div>', unsafe_allow_html=True)


def note(text: str) -> None:
    st.markdown(f'<div class="nb-note">{text}</div>', unsafe_allow_html=True)


def section(title: str, sub: str | None = None) -> None:
    st.markdown(f"#### {title}")
    if sub:
        note(sub)


# ------------------------------------------------------------------ analytics helpers
def pvm(df: pd.DataFrame, y0: int = 2024, y1: int = 2025) -> dict:
    """Exact SKU-level Price-Volume-Mix bridge of net revenue between two years."""
    g = df[df.year.isin([y0, y1])].groupby(["sku_id", "year"])[["volume_hl", "net_revenue"]].sum().unstack("year")
    g = g.fillna(0.0)
    v0, v1 = g[("volume_hl", y0)], g[("volume_hl", y1)]
    r0, r1 = g[("net_revenue", y0)], g[("net_revenue", y1)]
    p0 = (r0 / v0.replace(0, np.nan))
    p1 = (r1 / v1.replace(0, np.nan))
    p0 = p0.fillna(p1)       # new SKU: no price change attributed
    p1 = p1.fillna(p0)
    pbar0 = r0.sum() / v0.sum() if v0.sum() else 0.0
    vol = (v1.sum() - v0.sum()) * pbar0
    mix = float((v1 * p0).sum() - v1.sum() * pbar0)
    price = float((v1 * (p1 - p0)).sum())
    return {"r0": float(r0.sum()), "r1": float(r1.sum()), "volume": float(vol), "mix": mix, "price": price}


def roc_pr(y: np.ndarray, p: np.ndarray) -> dict:
    order = np.argsort(-p)
    y, p = y[order], p[order]
    tp = np.cumsum(y)
    fp = np.cumsum(1 - y)
    P, N = y.sum(), len(y) - y.sum()
    tpr, fpr = np.r_[0, tp / P], np.r_[0, fp / N]
    prec = np.r_[1, tp / np.arange(1, len(y) + 1)]
    auc = float(np.trapezoid(tpr, fpr))
    ap = float(np.sum(np.diff(np.r_[0, tp / P]) * (tp / np.arange(1, len(y) + 1))))
    return {"fpr": fpr, "tpr": tpr, "recall": tpr, "precision": prec, "auc": auc, "ap": ap, "p_sorted": p,
            "y_sorted": y}
