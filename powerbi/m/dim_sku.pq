let
    Source = PostgreSQL.Database(pServer, pDatabase),
    Data = Source{[Schema="bi",Item="dim_sku"]}[Data],
    Selected = Table.SelectColumns(Data, {"sku_id", "sku_name", "brand", "tier", "pack_type", "pack_family", "hl_per_unit", "list_price", "cogs_per_unit", "lead_time_days_mean", "lead_time_days_sd"}),
    Typed = Table.TransformColumnTypes(Selected, {{"sku_id", Int64.Type}, {"sku_name", type text}, {"brand", type text}, {"tier", type text}, {"pack_type", type text}, {"pack_family", type text}, {"hl_per_unit", type number}, {"list_price", type number}, {"cogs_per_unit", type number}, {"lead_time_days_mean", type number}, {"lead_time_days_sd", type number}})
in
    Typed
