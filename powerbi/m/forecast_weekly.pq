let
    Source = PostgreSQL.Database(pServer, pDatabase),
    Data = Source{[Schema="bi",Item="forecast_weekly"]}[Data],
    Selected = Table.SelectColumns(Data, {"warehouse_id", "sku_id", "week", "actual_units", "forecast_units", "naive_units"}),
    Typed = Table.TransformColumnTypes(Selected, {{"warehouse_id", Int64.Type}, {"sku_id", Int64.Type}, {"week", type date}, {"actual_units", type number}, {"forecast_units", type number}, {"naive_units", type number}})
in
    Typed
