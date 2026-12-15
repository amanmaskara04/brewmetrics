let
    Source = PostgreSQL.Database(pServer, pDatabase),
    Data = Source{[Schema="bi",Item="model_metrics"]}[Data],
    Selected = Table.SelectColumns(Data, {"model", "roc_auc", "pr_auc", "lift_top10", "capture_top10", "base_rate", "n"}),
    Typed = Table.TransformColumnTypes(Selected, {{"model", type text}, {"roc_auc", type number}, {"pr_auc", type number}, {"lift_top10", type number}, {"capture_top10", type number}, {"base_rate", type number}, {"n", Int64.Type}})
in
    Typed
