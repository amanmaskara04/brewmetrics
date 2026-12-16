"""Generate the Power BI Project (PBIP: TMDL semantic model + PBIR report) for the RGM simulator.

Output: powerbi/RGM_Simulator.pbip (+ .SemanticModel/ and .Report/ folders). Open the .pbip in Power BI
Desktop, Refresh (PostgreSQL credentials from .env), then Publish.
Run:  python powerbi/build_pbip.py
"""
from __future__ import annotations

import json
import os
import shutil
import uuid
from pathlib import Path

OUT = Path(__file__).parent
NAME = "RGM_Simulator"
SM = OUT / f"{NAME}.SemanticModel"
RP = OUT / f"{NAME}.Report"
SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/"
T = "\t"

# Validated reference palette (dataviz skill): slots 1-3 pass all-pairs CVD checks -> one per tier
CORE, PREMIUM, ZERO = "#257de0", "#f47230", "#00b894"
PALETTE = [CORE, PREMIUM, ZERO, "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]


def gid(seed: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"northbrew/{seed}"))


def q(name: str) -> str:
    """Quote a TMDL object name if needed."""
    return name if name.replace("_", "").isalnum() else "'" + name.replace("'", "''") + "'"


# ================================================================== semantic model: tables
M_TYPES = {"int64": "Int64.Type", "double": "type number", "string": "type text", "dateTime": "type date",
           "boolean": "type logical"}
FMT = {"int64": "0", "double": "#,0.00", "dateTime": "yyyy-mm-dd"}

TABLES: dict[str, dict] = {
    "dim_date": {"view": "dim_date", "cols": {
        "date_key": "int64", "date": "dateTime", "year": "int64", "quarter": "int64", "month": "int64",
        "month_name": "string", "iso_week": "int64", "day_of_week": "int64", "day_name": "string",
        "is_weekend": "boolean", "is_holiday": "boolean", "season": "string", "week_start": "dateTime"},
        "sort_by": {"month_name": "month", "day_name": "day_of_week"}, "date_table": "date"},
    "dim_outlet": {"view": "dim_outlet", "cols": {
        "outlet_id": "int64", "outlet_name": "string", "channel": "string", "premise_type": "string",
        "region": "string", "warehouse_id": "int64", "outlet_size": "string", "sales_rep": "string",
        "onboard_date": "dateTime"}},
    "dim_sku": {"view": "dim_sku", "cols": {
        "sku_id": "int64", "sku_name": "string", "brand": "string", "tier": "string", "pack_type": "string",
        "pack_family": "string", "hl_per_unit": "double", "list_price": "double", "cogs_per_unit": "double",
        "lead_time_days_mean": "double", "lead_time_days_sd": "double"}},
    "dim_promo": {"view": "dim_promo", "cols": {
        "promo_id": "int64", "promo_name": "string", "promo_type": "string", "discount_pct": "double",
        "start_date": "dateTime", "end_date": "dateTime", "eligible_tier": "string",
        "eligible_channel": "string", "eligible_region": "string"}},
    "dim_warehouse": {"view": "dim_warehouse", "cols": {"warehouse_id": "int64", "warehouse_name": "string"}},
    "fact_sales": {"view": "fact_sales", "cols": {
        "order_line_id": "int64", "order_id": "int64", "date_key": "int64", "outlet_id": "int64",
        "sku_id": "int64", "promo_id": "int64", "qty_ordered": "int64", "qty_delivered": "int64",
        "list_price": "double", "gross_revenue": "double", "discount_amt": "double", "net_revenue": "double",
        "cogs": "double", "volume_hl": "double", "on_promo": "boolean"}},
    "churn_scores": {"view": "churn_latest", "cols": {
        "outlet_id": "int64", "outlet_name": "string", "channel": "string", "region": "string",
        "sales_rep": "string", "snapshot_date": "dateTime", "churn_prob": "double", "risk_band": "string",
        "value_band": "string", "priority_flag": "boolean", "nr_90": "double", "nr_at_risk": "double",
        "recency_days": "int64", "driver_1": "string", "driver_2": "string", "driver_3": "string"}},
    "at_risk_outlets": {"view": "churn_latest", "filter": "each [priority_flag] = true", "cols": {
        "outlet_id": "int64", "outlet_name": "string", "channel": "string", "region": "string",
        "sales_rep": "string", "churn_prob": "double", "nr_90": "double", "nr_at_risk": "double",
        "recency_days": "int64", "driver_1": "string", "driver_2": "string", "driver_3": "string"}},
    "feature_importance": {"view": "feature_importance", "top": ("mean_abs_shap", 10), "cols": {
        "feature": "string", "label": "string", "mean_abs_shap": "double"}},
    "model_metrics": {"view": "model_metrics", "cols": {
        "model": "string", "roc_auc": "double", "pr_auc": "double", "lift_top10": "double",
        "capture_top10": "double", "base_rate": "double", "n": "int64"}},
    "elasticity": {"view": "elasticity", "cols": {
        "tier": "string", "elasticity": "double", "ci_low": "double", "ci_high": "double",
        "true_elasticity": "double", "promo_lift_pct": "double", "true_promo_lift_pct": "double",
        "n_obs": "int64", "r2": "double"}},
    "promo_sim_grid": {"view": "promo_sim_grid", "cols": {
        "tier": "string", "discount_pct": "double", "vol_mult": "double", "sim_volume_hl": "double",
        "sim_nr": "double", "sim_gm": "double", "delta_volume_pct": "double", "delta_nr_pct": "double",
        "delta_gm_pct": "double", "gm_pct": "double"}},
    "discount_caps": {"view": "discount_caps", "cols": {
        "tier": "string", "elasticity": "double", "promo_lift_pct": "double", "base_volume_hl": "double",
        "list_price_hl": "double", "cogs_hl": "double", "base_gm": "double", "gm_max_discount": "double",
        "breakeven_discount_cap": "double"}},
    "safety_stock": {"view": "safety_stock", "cols": {
        "warehouse_id": "int64", "sku_id": "int64", "warehouse_name": "string", "tier": "string",
        "avg_daily_demand": "double", "sd_daily_demand": "double", "lead_time_days_mean": "double",
        "z": "double", "ss_units": "double", "ss_combined_units": "double", "rop_units": "double"}},
    "stockout_alerts": {"view": "stockout_risk_latest", "filter": "each [risk_flag] = true", "cols": {
        "snapshot_date": "dateTime", "warehouse_id": "int64", "sku_id": "int64", "warehouse_name": "string",
        "sku_name": "string", "tier": "string", "projected_on_hand": "double", "wkend_fcst": "double",
        "ss_units": "double", "gap_units": "double", "actual_weekend_short": "boolean"}},
    "forecast_weekly": {"view": "forecast_weekly", "cols": {
        "warehouse_id": "int64", "sku_id": "int64", "week": "dateTime", "actual_units": "double",
        "forecast_units": "double", "naive_units": "double"}},
}

# per-column display formats
COL_FMT = {"churn_prob": "0%", "discount_pct": "0%", "promo_lift_pct": "0.0%", "true_promo_lift_pct": "0.0%",
           "gm_max_discount": "0%", "breakeven_discount_cap": "0%", "delta_gm_pct": "0.0%",
           "delta_volume_pct": "0.0%", "delta_nr_pct": "0.0%", "gm_pct": "0.0%", "nr_90": "$#,0",
           "nr_at_risk": "$#,0", "elasticity": "0.00", "true_elasticity": "0.00", "ci_low": "0.00",
           "ci_high": "0.00", "roc_auc": "0.000", "pr_auc": "0.000", "lift_top10": "0.0x", "capture_top10": "0%",
           "base_rate": "0.0%", "projected_on_hand": "#,0", "wkend_fcst": "#,0", "ss_units": "#,0",
           "gap_units": "#,0", "rop_units": "#,0", "ss_combined_units": "#,0", "mean_abs_shap": "0.000"}

RELATIONSHIPS = [
    ("fact_sales", "date_key", "dim_date", "date_key"),
    ("fact_sales", "outlet_id", "dim_outlet", "outlet_id"),
    ("fact_sales", "sku_id", "dim_sku", "sku_id"),
    ("fact_sales", "promo_id", "dim_promo", "promo_id"),
    ("dim_outlet", "warehouse_id", "dim_warehouse", "warehouse_id"),
    ("churn_scores", "outlet_id", "dim_outlet", "outlet_id"),
    ("at_risk_outlets", "outlet_id", "dim_outlet", "outlet_id"),
    ("safety_stock", "sku_id", "dim_sku", "sku_id"),
    ("stockout_alerts", "sku_id", "dim_sku", "sku_id"),
    ("forecast_weekly", "sku_id", "dim_sku", "sku_id"),
]

# ================================================================== measures (home table -> list)
MEASURES: dict[str, list[tuple[str, str, str, str]]] = {   # (name, DAX, format, folder)
    "fact_sales": [
        ("Net Revenue", "SUM ( fact_sales[net_revenue] )", "$#,0", "Revenue"),
        ("Gross Revenue", "SUM ( fact_sales[gross_revenue] )", "$#,0", "Revenue"),
        ("Volume hL", "SUM ( fact_sales[volume_hl] )", "#,0", "Revenue"),
        ("NR per hL", "DIVIDE ( [Net Revenue], [Volume hL] )", "$#,0.0", "Revenue"),
        ("Gross Margin", "[Net Revenue] - SUM ( fact_sales[cogs] )", "$#,0", "Revenue"),
        ("GM %", "DIVIDE ( [Gross Margin], [Net Revenue] )", "0.0%", "Revenue"),
        ("Promo Share %", "DIVIDE ( CALCULATE ( [Net Revenue], fact_sales[on_promo] = TRUE () ), [Net Revenue] )",
         "0.0%", "Revenue"),
        ("Fill Rate %", "DIVIDE ( SUM ( fact_sales[qty_delivered] ), SUM ( fact_sales[qty_ordered] ) )", "0.0%",
         "Supply"),
        ("NR PY", "CALCULATE ( [Net Revenue], SAMEPERIODLASTYEAR ( dim_date[date] ) )", "$#,0", "Time"),
        ("Volume hL PY", "CALCULATE ( [Volume hL], SAMEPERIODLASTYEAR ( dim_date[date] ) )", "#,0", "Time"),
        ("NR per hL PY", "DIVIDE ( [NR PY], [Volume hL PY] )", "$#,0.0", "Time"),
        ("NR YoY %", "DIVIDE ( [Net Revenue] - [NR PY], [NR PY] )", "+0.0%;-0.0%", "Time"),
        ("NR per hL YoY %", "DIVIDE ( [NR per hL] - [NR per hL PY], [NR per hL PY] )", "+0.0%;-0.0%", "Time"),
        ("PVM Volume", "( [Volume hL] - [Volume hL PY] ) * [NR per hL PY]", "$#,0", "PVM"),
        ("PVM Price", "SUMX ( VALUES ( dim_sku[sku_id] ), [Volume hL] * ( [NR per hL] - [NR per hL PY] ) )",
         "$#,0", "PVM"),
        ("PVM Mix", "SUMX ( VALUES ( dim_sku[sku_id] ), [Volume hL] * [NR per hL PY] ) - [Volume hL] * [NR per hL PY]",
         "$#,0", "PVM"),
        ("PVM Check", "[PVM Volume] + [PVM Price] + [PVM Mix] - ( [Net Revenue] - [NR PY] )", "$#,0.00", "PVM"),
        ("PVM Value", 'SWITCH ( SELECTEDVALUE ( pvm_step[Step] ), "Volume", [PVM Volume], "Mix", [PVM Mix], '
                      '"Price", [PVM Price] )', "$#,0", "PVM"),
    ],
    "churn_scores": [
        ("Outlets Scored", "COUNTROWS ( churn_scores )", "#,0", "Churn"),
        ("Avg Churn Risk", "AVERAGE ( churn_scores[churn_prob] )", "0.0%", "Churn"),
        ("High-Value At-Risk Outlets", "COUNTROWS ( at_risk_outlets )", "#,0", "Churn"),
        ("Revenue at Risk (annualised)", "SUM ( at_risk_outlets[nr_at_risk] )", "$#,0", "Churn"),
    ],
    "feature_importance": [("Mean |SHAP|", "SUM ( feature_importance[mean_abs_shap] )", "0.000", "Churn")],
    "elasticity": [
        ("Estimated Elasticity", "AVERAGE ( elasticity[elasticity] )", "0.00", "RGM"),
        ("Planted Elasticity", "AVERAGE ( elasticity[true_elasticity] )", "0.00", "RGM"),
        ("Estimated Promo Lift", "AVERAGE ( elasticity[promo_lift_pct] )", "0.0%", "RGM"),
        ("Planted Promo Lift", "AVERAGE ( elasticity[true_promo_lift_pct] )", "0.0%", "RGM"),
    ],
    "promo_sim_grid": [("GM Change vs No Promo", "AVERAGE ( promo_sim_grid[delta_gm_pct] )", "+0.0%;-0.0%", "RGM")],
    "discount_caps": [
        ("Selected Discount", "SELECTEDVALUE ( discount_scenario[Discount %], 0 )", "0%", "What-If"),
        ("Sim Volume hL", "SUMX ( discount_caps, discount_caps[base_volume_hl] * POWER ( 1 - [Selected Discount], "
                          "discount_caps[elasticity] ) * IF ( [Selected Discount] > 0, 1 + discount_caps[promo_lift_pct], 1 ) )",
         "#,0", "What-If"),
        ("Sim Net Revenue", "SUMX ( discount_caps, discount_caps[base_volume_hl] * POWER ( 1 - [Selected Discount], "
                            "discount_caps[elasticity] ) * IF ( [Selected Discount] > 0, 1 + discount_caps[promo_lift_pct], 1 ) "
                            "* discount_caps[list_price_hl] * ( 1 - [Selected Discount] ) )", "$#,0", "What-If"),
        ("Sim Gross Margin", "SUMX ( discount_caps, discount_caps[base_volume_hl] * POWER ( 1 - [Selected Discount], "
                             "discount_caps[elasticity] ) * IF ( [Selected Discount] > 0, 1 + discount_caps[promo_lift_pct], 1 ) "
                             "* ( discount_caps[list_price_hl] * ( 1 - [Selected Discount] ) - discount_caps[cogs_hl] ) )",
         "$#,0", "What-If"),
        ("Base Volume hL", "SUM ( discount_caps[base_volume_hl] )", "#,0", "What-If"),
        ("Base Net Revenue", "SUMX ( discount_caps, discount_caps[base_volume_hl] * discount_caps[list_price_hl] )",
         "$#,0", "What-If"),
        ("Base Gross Margin", "SUM ( discount_caps[base_gm] )", "$#,0", "What-If"),
        ("Sim Volume Change %", "DIVIDE ( [Sim Volume hL] - [Base Volume hL], [Base Volume hL] )", "+0.0%;-0.0%", "What-If"),
        ("Sim NR Change %", "DIVIDE ( [Sim Net Revenue] - [Base Net Revenue], [Base Net Revenue] )", "+0.0%;-0.0%",
         "What-If"),
        ("Sim GM Change %", "DIVIDE ( [Sim Gross Margin] - [Base Gross Margin], [Base Gross Margin] )", "+0.0%;-0.0%",
         "What-If"),
        ("Break-even Discount Cap", "MIN ( discount_caps[breakeven_discount_cap] )", "0%", "What-If"),
    ],
    "stockout_alerts": [
        ("Stockout Alerts", "COUNTROWS ( stockout_alerts )", "#,0", "Supply"),
        ("Shortfall Units", "SUM ( stockout_alerts[gap_units] )", "#,0", "Supply"),
    ],
    "safety_stock": [
        ("Safety Stock Units", "SUM ( safety_stock[ss_units] )", "#,0", "Supply"),
        ("Reorder Point Units", "SUM ( safety_stock[rop_units] )", "#,0", "Supply"),
    ],
    "forecast_weekly": [
        ("Actual Units", "SUM ( forecast_weekly[actual_units] )", "#,0", "Supply"),
        ("Forecast Units (4-wk rolling)", "SUM ( forecast_weekly[forecast_units] )", "#,0", "Supply"),
        ("Forecast WAPE", "DIVIDE ( SUMX ( forecast_weekly, ABS ( forecast_weekly[actual_units] - "
                          "forecast_weekly[forecast_units] ) ), [Actual Units] )", "0.0%", "Supply"),
        ("Naive WAPE", "DIVIDE ( SUMX ( forecast_weekly, ABS ( forecast_weekly[actual_units] - "
                       "forecast_weekly[naive_units] ) ), [Actual Units] )", "0.0%", "Supply"),
    ],
}

CALC_TABLES = {
    "discount_scenario": ('SELECTCOLUMNS ( GENERATESERIES ( 0, 40, 1 ), "Discount %", [Value] / 100 )',
                          {"Discount %": ("double", "[Discount %]", "0%")}),
    "pvm_step": ('DATATABLE ( "Step", STRING, "Order", INTEGER, { { "Volume", 1 }, { "Mix", 2 }, { "Price", 3 } } )',
                 {"Step": ("string", "[Step]", None), "Order": ("int64", "[Order]", "0")}),
}


def m_query(t: str, spec: dict) -> str:
    cols = spec["cols"]
    sel = ", ".join(f'"{c}"' for c in cols)
    types = ", ".join(f'{{"{c}", {M_TYPES[dt]}}}' for c, dt in cols.items())
    lines = ["let",
             "    Source = PostgreSQL.Database(pServer, pDatabase),",
             f'    Data = Source{{[Schema="bi",Item="{spec["view"]}"]}}[Data],']
    last = "Data"
    if "filter" in spec:   # filter first: the filter column may not be among the selected columns
        lines.append(f"    Filtered = Table.SelectRows({last}, {spec['filter']}),")
        last = "Filtered"
    lines.append(f"    Selected = Table.SelectColumns({last}, {{{sel}}}),")
    last = "Selected"
    if "top" in spec:
        col, n = spec["top"]
        lines.append(f'    Top = Table.FirstN(Table.Sort({last}, {{{{"{col}", Order.Descending}}}}), {n}),')
        last = "Top"
    lines += [f"    Typed = Table.TransformColumnTypes({last}, {{{types}}})", "in", "    Typed"]
    return "\n".join(lines)


def table_tmdl(t: str, spec: dict) -> str:
    out = [f"table {q(t)}", f"{T}lineageTag: {gid('t/' + t)}"]
    if spec.get("date_table"):
        out.append(f"{T}dataCategory: Time")
    out.append("")
    for name, dax, fmt, folder in MEASURES.get(t, []):
        out += [f"{T}measure {q(name)} = {dax}", f"{T}{T}formatString: {fmt}", f"{T}{T}displayFolder: {folder}",
                f"{T}{T}lineageTag: {gid('m/' + name)}", ""]
    for c, dt in spec["cols"].items():
        out.append(f"{T}column {q(c)}")
        out.append(f"{T}{T}dataType: {dt}")
        fmt = COL_FMT.get(c, FMT.get(dt))
        if fmt:
            out.append(f"{T}{T}formatString: {fmt}")
        if spec.get("date_table") == c:
            out.append(f"{T}{T}isKey")
        out += [f"{T}{T}lineageTag: {gid(f'c/{t}/{c}')}", f"{T}{T}summarizeBy: none", f"{T}{T}sourceColumn: {c}"]
        if c in spec.get("sort_by", {}):
            out.append(f"{T}{T}sortByColumn: {spec['sort_by'][c]}")
        out += ["", f"{T}{T}annotation SummarizationSetBy = Automatic", ""]
    out.append(f"{T}partition {q(t)} = m")
    out.append(f"{T}{T}mode: import")
    out.append(f"{T}{T}source =")
    out += [f"{T * 4}{line}" for line in m_query(t, spec).splitlines()]
    out += ["", f"{T}annotation PBI_ResultType = Table", ""]
    return "\n".join(out)


def calc_table_tmdl(t: str, dax: str, cols: dict) -> str:
    out = [f"table {q(t)}", f"{T}lineageTag: {gid('t/' + t)}", ""]
    for name, dax_m, fmt, folder in MEASURES.get(t, []):
        out += [f"{T}measure {q(name)} = {dax_m}", f"{T}{T}formatString: {fmt}", ""]
    for c, (dt, src, fmt) in cols.items():
        out += [f"{T}column {q(c)}", f"{T}{T}dataType: {dt}"]
        if fmt:
            out.append(f"{T}{T}formatString: {fmt}")
        out += [f"{T}{T}lineageTag: {gid(f'c/{t}/{c}')}", f"{T}{T}summarizeBy: none",                 f"{T}{T}sourceColumn: {src}"]
        if t == "pvm_step" and c == "Step":
            out.append(f"{T}{T}sortByColumn: Order")
        out += ["", f"{T}{T}annotation SummarizationSetBy = Automatic", ""]
    out += [f"{T}partition {q(t)} = calculated", f"{T}{T}mode: import", f"{T}{T}source = {dax}", "",
            f"{T}annotation PBI_Id = {gid('pbi/' + t).replace('-', '')}", ""]
    return "\n".join(out)


def build_semantic_model() -> None:
    d = SM / "definition"
    (d / "tables").mkdir(parents=True, exist_ok=True)
    (SM / "definition.pbism").write_text(json.dumps({
        "$schema": SCHEMA + "item/semanticModel/definitionProperties/1.0.0/schema.json",
        "version": "4.2", "settings": {}}, indent=2))
    (d / "database.tmdl").write_text("database\n\tcompatibilityLevel: 1600\n\n", encoding="utf-8")
    all_tables = list(TABLES) + list(CALC_TABLES)
    model = ["model Model", f"{T}culture: en-US", f"{T}defaultPowerBIDataSourceVersion: powerBI_V3",
             f"{T}sourceQueryCulture: en-US", f"{T}dataAccessOptions", f"{T}{T}legacyRedirects",
             f"{T}{T}returnErrorValuesAsNull", "",
             f"annotation PBI_QueryOrder = {json.dumps(['pServer', 'pDatabase'] + list(TABLES))}", "",
             "annotation __PBI_TimeIntelligenceEnabled = 0", ""]
    model += [f"ref table {q(t)}" for t in all_tables] + [""]
    (d / "model.tmdl").write_text("\n".join(model), encoding="utf-8")
    expr = []
    for p, v in [("pServer", "localhost:5432"), ("pDatabase", "rgm")]:
        expr += [f'expression {p} = "{v}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]',
                 f"{T}lineageTag: {gid('e/' + p)}", "", f"{T}annotation PBI_ResultType = Text", ""]
    (d / "expressions.tmdl").write_text("\n".join(expr), encoding="utf-8")
    rel = []
    for ft, fc, tt, tc in RELATIONSHIPS:
        rel += [f"relationship {gid(f'r/{ft}/{fc}/{tt}')}", f"{T}fromColumn: {q(ft)}.{q(fc)}",
                f"{T}toColumn: {q(tt)}.{q(tc)}", ""]
    (d / "relationships.tmdl").write_text("\n".join(rel), encoding="utf-8")
    for t, spec in TABLES.items():
        (d / "tables" / f"{t}.tmdl").write_text(table_tmdl(t, spec), encoding="utf-8")
    for t, (dax, cols) in CALC_TABLES.items():
        (d / "tables" / f"{t}.tmdl").write_text(calc_table_tmdl(t, dax, cols), encoding="utf-8")


# ================================================================== report (PBIR)
VC = SCHEMA + "item/report/definition/visualContainer/2.13.0/schema.json"


def lit(v) -> dict:
    if isinstance(v, bool):
        s = "true" if v else "false"
    elif isinstance(v, (int, float)):
        s = f"{v}D"
    else:
        s = "'" + str(v).replace("'", "''") + "'"
    return {"expr": {"Literal": {"Value": s}}}


def fld(entity: str, prop: str, measure: bool = False) -> dict:
    kind = "Measure" if measure else "Column"
    return {kind: {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}}


def proj(entity: str, prop: str, measure: bool = False, display: str | None = None) -> dict:
    p = {"field": fld(entity, prop, measure), "queryRef": f"{entity}.{prop}", "nativeQueryRef": prop}
    if display:
        p["displayName"] = display
    return p


def M(entity, prop, display=None):
    return proj(entity, prop, True, display)


def C(entity, prop, display=None):
    return proj(entity, prop, False, display)


class Page:
    def __init__(self, name: str, display: str, filters: list | None = None):
        self.name, self.display, self.filters, self.visuals = name, display, filters or [], []

    def add(self, vtype: str, x, y, w, h, roles: dict | None = None, title: str | None = None,
            sort: tuple | None = None, objects: dict | None = None, subtitle: str | None = None,
            not_blank: tuple | None = None):
        vid = f"{self.name}_{len(self.visuals):02d}"
        visual: dict = {"visualType": vtype, "drillFilterOtherVisuals": True}
        if roles:
            visual["query"] = {"queryState": {r: {"projections": ps} for r, ps in roles.items()}}
            if sort:
                f, direction = sort
                visual["query"]["sortDefinition"] = {"sort": [{"field": f, "direction": direction}],
                                                     "isDefaultSort": False}
        if objects:
            visual["objects"] = objects
        vco = {}
        if title:
            vco["title"] = [{"properties": {"show": lit(True), "text": lit(title), "fontSize": lit(11),
                                            "fontColor": {"solid": {"color": lit("#191919")}}}}]
        if subtitle:
            vco["subTitle"] = [{"properties": {"show": lit(True), "text": lit(subtitle), "fontSize": lit(9),
                                               "fontColor": {"solid": {"color": lit("#666666")}}}}]
        if vco:
            visual["visualContainerObjects"] = vco
        container = {}
        if not_blank:   # visual-level filter: <entity>[<column>] is not blank
            ent, col = not_blank
            container["filterConfig"] = {"filters": [{
                "name": f"{vid}_nb", "type": "Categorical", "field": fld(ent, col),
                "filter": {"Version": 2, "From": [{"Name": "x", "Entity": ent, "Type": 0}],
                           "Where": [{"Condition": {"Not": {"Expression": {"In": {
                               "Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "x"}},
                                                           "Property": col}}],
                               "Values": [[{"Literal": {"Value": "null"}}]]}}}}}]}}]}
        self.visuals.append({"$schema": VC, "name": vid, **container,
                             "position": {"x": x, "y": y, "z": len(self.visuals) * 1000, "width": w, "height": h,
                                          "tabOrder": len(self.visuals) * 1000},
                             "visual": visual})

    def text(self, x, y, w, h, title: str, sub: str):
        objects = {"general": [{"properties": {"paragraphs": [
            {"textRuns": [{"value": title, "textStyle": {"fontWeight": "bold", "fontSize": "15pt", "color": "#191919"}}]},
            {"textRuns": [{"value": sub, "textStyle": {"fontSize": "9pt", "color": "#666666"}}]}]}}]}
        self.add("textbox", x, y, w, h, objects=objects)

    def card(self, x, y, w, h, entity, measure, label):
        self.add("card", x, y, w, h, {"Values": [M(entity, measure, label)]},
                 objects={"categoryLabels": [{"properties": {"show": lit(True)}}]})

    def slicer(self, x, y, w, h, entity, col, label, single=False):
        objects = {"data": [{"properties": {"mode": lit("Dropdown")}}]}
        if single is not False:   # What-If slider: single-value mode, preset to `single`
            objects = {"data": [{"properties": {"mode": lit("Single")}}],
                       "general": [{"properties": {"filter": {"filter": {
                           "Version": 2, "From": [{"Name": "s", "Entity": entity, "Type": 0}],
                           "Where": [{"Condition": {"Comparison": {"ComparisonKind": 0,
                               "Left": {"Column": {"Expression": {"SourceRef": {"Source": "s"}}, "Property": col}},
                               "Right": {"Literal": {"Value": f"{single}D"}}}}}]}}}}]}
        self.add("slicer", x, y, w, h, {"Values": [C(entity, col, label)]}, objects=objects)


def year_filter(year: int) -> dict:
    return {"filters": [{
        "name": "yearFilter", "type": "Categorical", "field": fld("dim_date", "year"),
        "filter": {"Version": 2, "From": [{"Name": "d", "Entity": "dim_date", "Type": 0}],
                   "Where": [{"Condition": {"In": {
                       "Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "d"}}, "Property": "year"}}],
                       "Values": [[{"Literal": {"Value": f"{year}L"}}]]}}}]}}]}


def pages() -> list[Page]:
    W = 1280
    # ---------------------------------------------------------------- Page 1: Sales
    p1 = Page("sales", "1 · Commercial & Churn", filters=[2025])
    p1.text(16, 4, 760, 66, "Commercial Overview — FY2025 vs FY2024",
            "NorthBrew Co. (fictional) · simulated B2B beverage data · churn risk scored on 31-Dec-2025")
    p1.slicer(860, 4, 200, 64, "dim_outlet", "region", "Region")
    p1.slicer(1068, 4, 196, 64, "dim_outlet", "channel", "Channel")
    cards = [("fact_sales", "Net Revenue", "Net revenue"), ("fact_sales", "Volume hL", "Volume (hL)"),
             ("fact_sales", "NR per hL", "NR per hL"), ("fact_sales", "NR per hL YoY %", "NR/hL vs PY"),
             ("fact_sales", "GM %", "Gross margin %"), ("churn_scores", "High-Value At-Risk Outlets",
                                                        "High-value outlets at risk")]
    for i, (e, m, lab) in enumerate(cards):
        p1.card(16 + i * 209, 72, 201, 84, e, m, lab)
    p1.add("waterfallChart", 16, 166, 412, 250, {"Category": [C("pvm_step", "Step")], "Y": [M("fact_sales", "PVM Value", "Δ Net revenue")]},
           title="Net revenue bridge vs FY2024", subtitle="Price-Volume-Mix at SKU level")
    p1.add("lineChart", 436, 166, 412, 250, {"Category": [C("dim_date", "month_name", "Month")],
                                              "Y": [M("fact_sales", "NR per hL")], "Series": [C("dim_sku", "tier", "Tier")]},
           title="Net revenue per hL by tier", subtitle="FY2025, monthly")
    p1.add("clusteredBarChart", 856, 166, 408, 250, {"Category": [C("feature_importance", "label", "Driver")],
                                                     "Y": [M("feature_importance", "Mean |SHAP|")]},
           title="What drives churn risk (SHAP)", subtitle="Mean |SHAP| on the out-of-time test set",
           sort=(fld("feature_importance", "Mean |SHAP|", True), "Descending"))
    p1.add("tableEx", 16, 426, 1248, 284, {"Values": [
        C("at_risk_outlets", "outlet_name", "Outlet"), C("at_risk_outlets", "channel", "Channel"),
        C("at_risk_outlets", "region", "Region"), C("at_risk_outlets", "sales_rep", "Rep"),
        C("at_risk_outlets", "churn_prob", "30-day churn risk"), C("at_risk_outlets", "nr_90", "NR last 90d"),
        C("at_risk_outlets", "driver_1", "Driver 1"), C("at_risk_outlets", "driver_2", "Driver 2"),
        C("at_risk_outlets", "driver_3", "Driver 3")]},
        title="High-value outlets at risk — sales outreach list",
        subtitle="Churn risk ≥ 10% and top-half revenue; drivers from SHAP",
        sort=(fld("at_risk_outlets", "nr_90"), "Descending"))

    # ---------------------------------------------------------------- Page 2: RGM
    p2 = Page("rgm", "2 · Pricing & Promotions")
    p2.text(16, 4, 900, 66, "Revenue Growth Management — elasticity, promo lift & discount What-If",
            "Log-log OLS by tier (SKU, channel, region, tier-month fixed effects) · planted ground truth shown for validation")
    p2.slicer(16, 72, 280, 84, "discount_scenario", "Discount %", "What-If discount", single=0.1)
    for i, (m, lab) in enumerate([("Selected Discount", "Discount applied"),
                                  ("Sim Volume Change %", "Volume vs no promo"),
                                  ("Sim NR Change %", "Net revenue vs no promo"),
                                  ("Sim GM Change %", "Gross margin vs no promo")]):
        p2.card(304 + i * 241, 72, 233, 84, "discount_caps", m, lab)
    p2.add("lineChart", 16, 166, 620, 270, {"Category": [C("promo_sim_grid", "discount_pct", "Discount")],
                                             "Y": [M("promo_sim_grid", "GM Change vs No Promo", "GM change")],
                                             "Series": [C("promo_sim_grid", "tier", "Tier")]},
           title="Gross margin change by discount depth",
           subtitle="Above 0% = promo protects margin; crossing 0% = break-even discount cap")
    p2.add("clusteredBarChart", 644, 166, 306, 270, {"Category": [C("elasticity", "tier", "Tier")],
                                                      "Y": [M("elasticity", "Estimated Elasticity", "Estimated"),
                                                            M("elasticity", "Planted Elasticity", "Planted truth")]},
           objects={"dataPoint": [
               {"properties": {"fill": {"solid": {"color": lit("#257de0")}}}, "selector": {"metadata": "elasticity.Estimated Elasticity"}},
               {"properties": {"fill": {"solid": {"color": lit("#b8c0ca")}}}, "selector": {"metadata": "elasticity.Planted Elasticity"}}]},
           title="Price elasticity by tier", subtitle="Estimated vs planted")
    p2.add("clusteredBarChart", 958, 166, 306, 270, {"Category": [C("elasticity", "tier", "Tier")],
                                                      "Y": [M("elasticity", "Estimated Promo Lift", "Estimated"),
                                                            M("elasticity", "Planted Promo Lift", "Planted truth")]},
           objects={"dataPoint": [
               {"properties": {"fill": {"solid": {"color": lit("#257de0")}}}, "selector": {"metadata": "elasticity.Estimated Promo Lift"}},
               {"properties": {"fill": {"solid": {"color": lit("#b8c0ca")}}}, "selector": {"metadata": "elasticity.Planted Promo Lift"}}]},
           title="Incremental promo lift by tier", subtitle="Beyond the price effect")
    p2.add("tableEx", 16, 446, 620, 264, {"Values": [
        C("discount_caps", "tier", "Tier"), C("discount_caps", "elasticity", "Elasticity"),
        C("discount_caps", "promo_lift_pct", "Promo lift"), C("discount_caps", "gm_max_discount", "GM-max discount"),
        C("discount_caps", "breakeven_discount_cap", "Break-even cap")]},
        title="Margin-protecting discount caps", subtitle="Deepest discount that keeps gross margin ≥ no-promo level")
    p2.add("clusteredColumnChart", 644, 446, 620, 264, {"Category": [C("dim_promo", "promo_type", "Promo type")],
                                                        "Y": [M("fact_sales", "Net Revenue", "Net revenue")],
                                                        "Series": [C("dim_sku", "tier", "Tier")]},
           not_blank=("dim_promo", "promo_type"),
           title="Net revenue sold on promotion", subtitle="By promo mechanic and tier, FY2024–25")

    # ---------------------------------------------------------------- Page 3: Supply chain
    p3 = Page("supply", "3 · Supply Chain")
    p3.text(16, 4, 900, 66, "Supply Chain — safety stock & pre-weekend stockout radar",
            "SS = Z·σ·√LT (Z = 1.65, 95% service) · 4-week same-weekday rolling forecast · Thursday check for Fri–Sun")
    for i, (e, m, lab) in enumerate([("fact_sales", "Fill Rate %", "Fill rate (2 yrs)"),
                                     ("stockout_alerts", "Stockout Alerts", "SKU-warehouse alerts this weekend"),
                                     ("stockout_alerts", "Shortfall Units", "Units short vs forecast + SS"),
                                     ("forecast_weekly", "Forecast WAPE", "Forecast WAPE (weekly)"),
                                     ("forecast_weekly", "Naive WAPE", "Naive WAPE (weekly)")]):
        p3.card(16 + i * 250, 72, 242, 84, e, m, lab)
    p3.add("tableEx", 16, 166, 640, 300, {"Values": [
        C("stockout_alerts", "warehouse_name", "Warehouse"), C("stockout_alerts", "sku_name", "SKU"),
        C("stockout_alerts", "tier", "Tier"), C("stockout_alerts", "projected_on_hand", "Projected on hand"),
        C("stockout_alerts", "wkend_fcst", "Fri–Sun forecast"), C("stockout_alerts", "ss_units", "Safety stock"),
        C("stockout_alerts", "gap_units", "Gap")]},
        title="Pre-weekend stockout alerts", subtitle="Latest Thursday check · sorted by gap",
        sort=(fld("stockout_alerts", "gap_units"), "Descending"))
    p3.add("lineChart", 664, 166, 600, 300, {"Category": [C("forecast_weekly", "week", "Week")],
                                              "Y": [M("forecast_weekly", "Actual Units", "Actual"),
                                                    M("forecast_weekly", "Forecast Units (4-wk rolling)", "Forecast")]},
           title="Weekly demand: forecast vs actual", subtitle="All SKUs and warehouses, FY2025")
    p3.add("clusteredBarChart", 16, 476, 640, 234, {"Category": [C("safety_stock", "warehouse_name", "Warehouse")],
                                                     "Y": [M("safety_stock", "Safety Stock Units", "Safety stock")],
                                                     "Series": [C("safety_stock", "tier", "Tier")]},
           title="Safety stock by warehouse and tier", subtitle="Units, last 8 weeks of demand")
    p3.add("lineChart", 664, 476, 600, 234, {"Category": [C("dim_date", "week_start", "Week")],
                                              "Y": [M("fact_sales", "Fill Rate %", "Fill rate")]},
           title="Weekly fill rate", subtitle="Delivered ÷ ordered units")
    return [p1, p2, p3]


THEME = {
    "name": "NorthBrew Light",
    "dataColors": PALETTE,
    "background": "#ffffff", "foreground": "#191919", "tableAccent": CORE,
    "good": "#0aac23", "neutral": "#fbb315", "bad": "#dc3c3d",
    "maximum": "#1757ac", "center": "#efefef", "minimum": "#cce3fd",
    "textClasses": {
        "title": {"fontFace": "Segoe UI Semibold", "fontSize": 11, "color": "#191919"},
        "label": {"fontFace": "Segoe UI", "fontSize": 9, "color": "#666666"},
        "callout": {"fontFace": "Segoe UI Semibold", "fontSize": 22, "color": "#191919"},
        "header": {"fontFace": "Segoe UI Semibold", "fontSize": 12, "color": "#191919"}},
    "visualStyles": {
        "*": {"*": {
            "background": [{"show": True, "color": {"solid": {"color": "#ffffff"}}, "transparency": 0}],
            "border": [{"show": True, "color": {"solid": {"color": "#e7e7e7"}}, "radius": 8}],
            "padding": [{"top": 8, "bottom": 8, "left": 10, "right": 10}],
            "dropShadow": [{"show": False}],
            "categoryAxis": [{"gridlineColor": {"solid": {"color": "#e7e7e7"}}, "labelColor": {"solid": {"color": "#666666"}}}],
            "valueAxis": [{"gridlineColor": {"solid": {"color": "#e7e7e7"}}, "labelColor": {"solid": {"color": "#666666"}}}],
            "legend": [{"labelColor": {"solid": {"color": "#666666"}}, "position": "Top"}]}},
        "page": {"*": {"background": [{"color": {"solid": {"color": "#f9f9f9"}}, "transparency": 0}]}},
        "textbox": {"*": {"background": [{"show": False}], "border": [{"show": False}]}},
        "lineChart": {"*": {"lineStyles": [{"strokeWidth": 2}]}},
        "card": {"*": {"labels": [{"color": {"solid": {"color": "#191919"}}, "fontSize": 22}],
                       "categoryLabels": [{"color": {"solid": {"color": "#666666"}}, "fontSize": 9}]}},
    },
}


def build_report() -> None:
    d = RP / "definition"
    (d / "pages").mkdir(parents=True, exist_ok=True)
    res = RP / "StaticResources" / "RegisteredResources"
    res.mkdir(parents=True, exist_ok=True)
    (res / "NorthBrewLight.json").write_text(json.dumps(THEME, indent=2), encoding="utf-8")
    (RP / "definition.pbir").write_text(json.dumps({
        "$schema": SCHEMA + "item/report/definitionProperties/2.0.0/schema.json", "version": "4.0",
        "datasetReference": {"byPath": {"path": f"../{NAME}.SemanticModel"}}}, indent=2))
    (d / "version.json").write_text(json.dumps({
        "$schema": SCHEMA + "item/report/definition/versionMetadata/1.0.0/schema.json", "version": "2.0.0"}, indent=2))
    (d / "report.json").write_text(json.dumps({
        "$schema": SCHEMA + "item/report/definition/report/3.3.0/schema.json",
        "themeCollection": {"customTheme": {"name": "NorthBrewLight.json", "reportVersionAtImport":
                                            {"visual": "2.4.0", "report": "3.0.0", "page": "2.3.0"},
                                            "type": "RegisteredResources"}},
        "resourcePackages": [{"name": "RegisteredResources", "type": "RegisteredResources",
                              "items": [{"name": "NorthBrewLight.json", "path": "NorthBrewLight.json",
                                         "type": "CustomTheme"}]}],
        "settings": {"useStylableVisualContainerHeader": True, "defaultDrillFilterOtherVisuals": True,
                     "allowChangeFilterTypes": True, "useEnhancedTooltips": True}}, indent=2))
    ps = pages()
    (d / "pages" / "pages.json").write_text(json.dumps({
        "$schema": SCHEMA + "item/report/definition/pagesMetadata/1.1.0/schema.json",
        "pageOrder": [p.name for p in ps], "activePageName": os.environ.get("PBI_ACTIVE_PAGE", ps[0].name)}, indent=2))
    for p in ps:
        pd_ = d / "pages" / p.name
        (pd_ / "visuals").mkdir(parents=True)
        page = {"$schema": SCHEMA + "item/report/definition/page/2.1.0/schema.json", "name": p.name,
                "displayName": p.display, "displayOption": "FitToPage", "height": 720, "width": 1280}
        if p.filters:
            page["filterConfig"] = year_filter(p.filters[0])
        (pd_ / "page.json").write_text(json.dumps(page, indent=2, ensure_ascii=False), encoding="utf-8")
        for v in p.visuals:
            vd = pd_ / "visuals" / v["name"]
            vd.mkdir()
            (vd / "visual.json").write_text(json.dumps(v, indent=2, ensure_ascii=False), encoding="utf-8")


def export_readable() -> None:
    """Plain-text copies of every DAX measure and M query, for reading on GitHub."""
    dax = ["// DAX measures of the RGM Simulator semantic model (generated by build_pbip.py)", ""]
    for table, ms in MEASURES.items():
        for name, expr, fmt, folder in ms:
            dax += [f"// [{folder}] format: {fmt}", f"{table}[{name}] =", f"    {expr}", ""]
    for t, (expr, _) in CALC_TABLES.items():
        dax += [f"// calculated table", f"{t} =", f"    {expr}", ""]
    (OUT / "dax").mkdir(exist_ok=True)
    (OUT / "dax" / "measures.dax").write_text("\n".join(dax), encoding="utf-8")
    mdir = OUT / "m"
    mdir.mkdir(exist_ok=True)
    for t, spec in TABLES.items():
        (mdir / f"{t}.pq").write_text(m_query(t, spec) + "\n", encoding="utf-8")


def main() -> None:
    for p in (SM, RP):   # keep Power BI Desktop's .pbi folder (local settings + data cache)
        if p.exists():
            for child in p.iterdir():
                if child.name != ".pbi":
                    shutil.rmtree(child) if child.is_dir() else child.unlink()
    build_semantic_model()
    build_report()
    (OUT / f"{NAME}.pbip").write_text(json.dumps({
        "$schema": SCHEMA + "pbip/pbipProperties/1.0.0/schema.json", "version": "1.0",
        "artifacts": [{"report": {"path": f"{NAME}.Report"}}], "settings": {"enableAutoRecovery": True}}, indent=2))
    export_readable()
    n_measures = sum(len(v) for v in MEASURES.values())
    print(f"built {NAME}.pbip: {len(TABLES) + len(CALC_TABLES)} tables, {len(RELATIONSHIPS)} relationships, "
          f"{n_measures} measures, {sum(len(p.visuals) for p in pages())} visuals on 3 pages")


if __name__ == "__main__":
    main()
