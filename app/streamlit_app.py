"""NorthBrew RGM & Churn Simulator: Streamlit front end.

Run locally:  streamlit run app/streamlit_app.py
"""
import streamlit as st

st.set_page_config(page_title="BrewMetrics · Churn & RGM Simulator", page_icon="🍺", layout="wide",
                   initial_sidebar_state="expanded")

import lib  # noqa: E402  (after set_page_config)

lib.page_setup()

pages = {
    "Dashboard": [
        st.Page("views/overview.py", title="Commercial overview", icon=":material/insights:", default=True),
        st.Page("views/churn.py", title="Outlet churn radar", icon=":material/person_alert:"),
        st.Page("views/pricing.py", title="Pricing & promotions", icon=":material/sell:"),
        st.Page("views/supply.py", title="Supply chain", icon=":material/local_shipping:"),
    ],
    "Evidence": [
        st.Page("views/validation.py", title="Real-data validation", icon=":material/verified:"),
        st.Page("views/about.py", title="Method & data", icon=":material/menu_book:"),
    ],
}
nav = st.navigation(pages, position="sidebar", expanded=True)

with st.sidebar:
    st.markdown("### 🍺 BrewMetrics")
    st.markdown('<div class="nb-side">B2B beverage churn &amp; Revenue Growth Management analytics for '
                '<b>NorthBrew Co.</b>, a fictional brewer; the B2B data is <b>simulated</b> with planted ground truth and '
                'calibrated on real dunnhumby retail data.</div>', unsafe_allow_html=True)
    st.link_button("View code on GitHub", lib.REPO, icon=":material/code:", width="stretch")

nav.run()
