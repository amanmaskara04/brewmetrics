"""BrewMetrics: B2B Churn & Revenue Growth Management Analytics (Streamlit front end).

Run locally:  streamlit run app/streamlit_app.py
"""
from pathlib import Path

import streamlit as st

HERE = Path(__file__).parent
st.set_page_config(page_title="BrewMetrics · B2B Churn & RGM Analytics", page_icon=str(HERE / "static" / "logo.svg"),
                   layout="wide", initial_sidebar_state="collapsed")

import lib  # noqa: E402  (after set_page_config)

lib.page_setup()
st.logo(str(HERE / "static" / "wordmark.svg"), icon_image=str(HERE / "static" / "logo.svg"), link=lib.REPO,
        size="large")

pages = [
    st.Page("views/overview.py", title="Overview", icon=":material/monitoring:", default=True, url_path="overview"),
    st.Page("views/outlets.py", title="Outlets", icon=":material/storefront:", url_path="outlets"),
    st.Page("views/pricing.py", title="Revenue growth", icon=":material/sell:", url_path="revenue-growth"),
    st.Page("views/supply.py", title="Supply chain", icon=":material/local_shipping:", url_path="supply-chain"),
    st.Page("views/models.py", title="Model lab", icon=":material/science:", url_path="model-lab"),
    st.Page("views/powerbi.py", title="Power BI", icon=":material/bar_chart_4_bars:", url_path="power-bi"),
    st.Page("views/about.py", title="About", icon=":material/menu_book:", url_path="about"),
]
nav = st.navigation(pages, position="top")
nav.run()
