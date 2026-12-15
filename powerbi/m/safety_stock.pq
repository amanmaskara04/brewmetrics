let
    Source = PostgreSQL.Database(pServer, pDatabase),
    Data = Source{[Schema="bi",Item="safety_stock"]}[Data],
    Selected = Table.SelectColumns(Data, {"warehouse_id", "sku_id", "warehouse_name", "tier", "avg_daily_demand", "sd_daily_demand", "lead_time_days_mean", "z", "ss_units", "ss_combined_units", "rop_units"}),
    Typed = Table.TransformColumnTypes(Selected, {{"warehouse_id", Int64.Type}, {"sku_id", Int64.Type}, {"warehouse_name", type text}, {"tier", type text}, {"avg_daily_demand", type number}, {"sd_daily_demand", type number}, {"lead_time_days_mean", type number}, {"z", type number}, {"ss_units", type number}, {"ss_combined_units", type number}, {"rop_units", type number}})
in
    Typed
