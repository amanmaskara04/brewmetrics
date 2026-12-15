let
    Source = PostgreSQL.Database(pServer, pDatabase),
    Data = Source{[Schema="bi",Item="dim_outlet"]}[Data],
    Selected = Table.SelectColumns(Data, {"outlet_id", "outlet_name", "channel", "premise_type", "region", "warehouse_id", "outlet_size", "sales_rep", "onboard_date"}),
    Typed = Table.TransformColumnTypes(Selected, {{"outlet_id", Int64.Type}, {"outlet_name", type text}, {"channel", type text}, {"premise_type", type text}, {"region", type text}, {"warehouse_id", Int64.Type}, {"outlet_size", type text}, {"sales_rep", type text}, {"onboard_date", type date}})
in
    Typed
