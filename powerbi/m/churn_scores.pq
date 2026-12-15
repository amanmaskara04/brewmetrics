let
    Source = PostgreSQL.Database(pServer, pDatabase),
    Data = Source{[Schema="bi",Item="churn_latest"]}[Data],
    Selected = Table.SelectColumns(Data, {"outlet_id", "outlet_name", "channel", "region", "sales_rep", "snapshot_date", "churn_prob", "risk_band", "value_band", "priority_flag", "nr_90", "nr_at_risk", "recency_days", "driver_1", "driver_2", "driver_3"}),
    Typed = Table.TransformColumnTypes(Selected, {{"outlet_id", Int64.Type}, {"outlet_name", type text}, {"channel", type text}, {"region", type text}, {"sales_rep", type text}, {"snapshot_date", type date}, {"churn_prob", type number}, {"risk_band", type text}, {"value_band", type text}, {"priority_flag", type logical}, {"nr_90", type number}, {"nr_at_risk", type number}, {"recency_days", Int64.Type}, {"driver_1", type text}, {"driver_2", type text}, {"driver_3", type text}})
in
    Typed
