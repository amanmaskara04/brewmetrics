let
    Source = PostgreSQL.Database(pServer, pDatabase),
    Data = Source{[Schema="bi",Item="churn_latest"]}[Data],
    Filtered = Table.SelectRows(Data, each [priority_flag] = true),
    Selected = Table.SelectColumns(Filtered, {"outlet_id", "outlet_name", "channel", "region", "sales_rep", "churn_prob", "nr_90", "nr_at_risk", "recency_days", "driver_1", "driver_2", "driver_3"}),
    Typed = Table.TransformColumnTypes(Selected, {{"outlet_id", Int64.Type}, {"outlet_name", type text}, {"channel", type text}, {"region", type text}, {"sales_rep", type text}, {"churn_prob", type number}, {"nr_90", type number}, {"nr_at_risk", type number}, {"recency_days", Int64.Type}, {"driver_1", type text}, {"driver_2", type text}, {"driver_3", type text}})
in
    Typed
