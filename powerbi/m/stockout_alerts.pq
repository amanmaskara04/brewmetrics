let
    Source = PostgreSQL.Database(pServer, pDatabase),
    Data = Source{[Schema="bi",Item="stockout_risk_latest"]}[Data],
    Selected = Table.SelectColumns(Data, {"snapshot_date", "warehouse_id", "sku_id", "warehouse_name", "sku_name", "tier", "projected_on_hand", "wkend_fcst", "ss_units", "gap_units", "actual_weekend_short"}),
    Filtered = Table.SelectRows(Selected, each [risk_flag] = true),
    Typed = Table.TransformColumnTypes(Filtered, {{"snapshot_date", type date}, {"warehouse_id", Int64.Type}, {"sku_id", Int64.Type}, {"warehouse_name", type text}, {"sku_name", type text}, {"tier", type text}, {"projected_on_hand", type number}, {"wkend_fcst", type number}, {"ss_units", type number}, {"gap_units", type number}, {"actual_weekend_short", type logical}})
in
    Typed
