let
    Source = PostgreSQL.Database(pServer, pDatabase),
    Data = Source{[Schema="bi",Item="dim_warehouse"]}[Data],
    Selected = Table.SelectColumns(Data, {"warehouse_id", "warehouse_name"}),
    Typed = Table.TransformColumnTypes(Selected, {{"warehouse_id", Int64.Type}, {"warehouse_name", type text}})
in
    Typed
