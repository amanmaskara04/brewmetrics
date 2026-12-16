import importlib.util

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import lib

ctx = lib.header("Power BI", "bar_chart_4_bars", "The same warehouse, modelled in Power BI: TMDL semantic model, "
                 "DAX measures and a PBIR report, all generated from code", filters=(), period=False,
                 annotations=False)


@st.cache_resource(show_spinner=False)
def pbip():
    spec = importlib.util.spec_from_file_location("build_pbip", lib.ROOT / "powerbi" / "build_pbip.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bp = pbip()
measures = [(t, *m) for t, ms in bp.MEASURES.items() for m in ms]
pages = bp.pages()
n_vis = sum(len(p.visuals) for p in pages)
vtypes = pd.Series([v["visual"]["visualType"] for p in pages for v in p.visuals]).value_counts()

k = st.columns(5)
lib.kpi(k[0], "Tables", f"{len(bp.TABLES) + len(bp.CALC_TABLES)}", f"{len(bp.CALC_TABLES)} calculated", neutral=True)
lib.kpi(k[1], "Relationships", f"{len(bp.RELATIONSHIPS)}", "star schema", neutral=True)
lib.kpi(k[2], "DAX measures", f"{len(measures)}", f"{len({m[4] for m in measures})} display folders", neutral=True)
lib.kpi(k[3], "Report pages", f"{len(pages)}", f"{n_vis} visuals", neutral=True)
lib.kpi(k[4], "Visual types", f"{len(vtypes)}", "gauge · treemap · ribbon", neutral=True)

# ------------------------------------------------------------------ report gallery
lib.section("Report pages", "Screenshots from Power BI Desktop, refreshed against the local PostgreSQL warehouse. "
                            "Power BI online publishing is not available for this project, so the .pbip ships in the repo.")
imgs = sorted((lib.ROOT / "docs" / "img").glob("powerbi_*.png"))
if imgs:
    names = [p.stem.split("_", 2)[-1].replace("_", " ").title() for p in imgs]
    labels = [pg.display if pg is not None else f"{i + 1} · {n}"
              for i, (n, pg) in enumerate(zip(names, pages + [None] * len(imgs)))]
    tabs = st.tabs(labels)
    for tab, img, pg in zip(tabs, imgs, pages + [None] * len(imgs)):
        with tab:
            st.image(str(img), width="stretch")
            if pg is not None:
                vt = pd.Series([v["visual"]["visualType"] for v in pg.visuals]).value_counts()
                lib.note(f"<b>{pg.display}</b> · {len(pg.visuals)} visuals: " +
                         ", ".join(f"{n}× {t}" for t, n in vt.items()))
else:
    st.info("Report screenshots are not in this build.")

# ------------------------------------------------------------------ model diagram + DAX
c1, c2 = st.columns([1.2, 1], gap="small")
with c1, lib.card("Semantic model", "Tables and relationships (arrows point from the many side to the one side)",
                  key="model", data=pd.DataFrame(bp.RELATIONSHIPS, columns=["from_table", "from_col", "to_table",
                                                                           "to_col"])):
    tabs_ = sorted({x for r in bp.RELATIONSHIPS for x in (r[0], r[2])})
    pos = {"fact_sales": (0, 0), "dim_date": (-1.6, 1.1), "dim_outlet": (1.6, 1.1), "dim_sku": (1.6, -1.1),
           "dim_promo": (-1.6, -1.1), "dim_warehouse": (3.2, 1.1), "churn_scores": (1.6, 2.4),
           "at_risk_outlets": (3.2, 2.4), "safety_stock": (0.2, -2.3), "stockout_alerts": (1.6, -2.5),
           "forecast_weekly": (3.2, -1.6)}
    for i, t in enumerate(x for x in tabs_ if x not in pos):
        pos[t] = (-3 + i * 0.8, 2.6)
    fig = go.Figure()
    for ft, fc, tt, tc in bp.RELATIONSHIPS:
        (x0, y0), (x1, y1) = pos[ft], pos[tt]
        fig.add_annotation(x=x1, y=y1, ax=x0, ay=y0, xref="x", yref="y", axref="x", ayref="y", showarrow=True,
                           arrowhead=2, arrowsize=1, arrowwidth=1.4, arrowcolor="#b9bdc6", standoff=22, startstandoff=22,
                           hovertext=f"{ft}[{fc}] → {tt}[{tc}]")
    kind = ["Fact" if t.startswith("fact") else "Dimension" if t.startswith("dim") else "Model output" for t in tabs_]
    col = {"Fact": lib.ACCENT, "Dimension": lib.SERIES[1], "Model output": lib.SERIES[2]}
    for kd in ["Fact", "Dimension", "Model output"]:
        ts = [t for t, k_ in zip(tabs_, kind) if k_ == kd]
        fig.add_scatter(x=[pos[t][0] for t in ts], y=[pos[t][1] for t in ts], mode="markers+text", name=kd, text=ts,
                        textposition="bottom center", textfont=dict(size=11, color=lib.INK),
                        marker=dict(size=34 if kd == "Fact" else 24, color=col[kd], symbol="square",
                                    line=dict(width=2, color="white")),
                        hovertemplate="%{text}<extra>" + kd + "</extra>")
    fig.update_layout(xaxis=dict(visible=False, range=[-2.4, 4.0]), yaxis=dict(visible=False, range=[-3.0, 3.0]),
                      legend=dict(y=1.02))
    lib.chart(fig, 430, key="pb_model")

with c2, lib.card("DAX measure browser", f"{len(measures)} measures in {len({m[4] for m in measures})} folders",
                  key="dax", data=pd.DataFrame(measures, columns=["table", "measure", "dax", "format", "folder"])):
    folders = sorted({m[4] for m in measures})
    fold = st.pills("Folder", folders, default="PVM" if "PVM" in folders else folders[0], key="pb_fold",
                    label_visibility="collapsed")
    sel = [m for m in measures if m[4] == fold] if fold else measures
    name = st.selectbox("Measure", [m[1] for m in sel], key="pb_measure", label_visibility="collapsed")
    m = next(x for x in sel if x[1] == name)
    st.code(f"{m[0]}[{m[1]}] =\n    {m[2]}", language="sql", wrap_lines=True)
    st.markdown(f"<span class='bm-pill'>format {m[3]}</span><span class='bm-pill'>home table {m[0]}</span>",
                unsafe_allow_html=True)
    st.space("small")
    lib.note("Time intelligence uses SAMEPERIODLASTYEAR on a marked date table; the PVM measures reproduce the "
             "Python bridge exactly (PVM Check = 0). The What-If page uses a GENERATESERIES parameter table.")

lib.section("Built as code", None)
c3, c4 = st.columns(2, gap="small")
with c3:
    lib.callout("<b>Generated, not hand-edited.</b> <code>powerbi/build_pbip.py</code> writes the whole Power BI "
                "Project: TMDL tables, Power Query M partitions over the <code>bi</code> schema, relationships, DAX "
                "measures, a custom theme and every PBIR visual. <code>validate_pbir.py</code> checks each visual "
                "against Microsoft's JSON schemas. Rebuild with <code>python powerbi/build_pbip.py</code>.")
with c4:
    vt = vtypes.rename_axis("visual").reset_index(name="count")
    st.dataframe(vt, hide_index=True, height=210, column_config={
        "visual": "Visual type", "count": st.column_config.ProgressColumn("Count", format="%d", min_value=0,
                                                                          max_value=int(vt["count"].max()))})
st.link_button("Open the .pbip project on GitHub", f"{lib.REPO}/tree/main/powerbi", icon=":material/open_in_new:")

lib.insights([f"**{len(measures)} DAX measures** across {len({m[4] for m in measures})} folders, over "
              f"{len(bp.TABLES) + len(bp.CALC_TABLES)} tables and {len(bp.RELATIONSHIPS)} relationships.",
              f"**{len(pages)} report pages, {n_vis} visuals**, {len(vtypes)} visual types.",
              "The report is generated from Python, so it can be rebuilt and diffed in git."])
