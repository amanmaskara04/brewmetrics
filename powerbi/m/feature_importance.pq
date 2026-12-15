let
    Source = PostgreSQL.Database(pServer, pDatabase),
    Data = Source{[Schema="bi",Item="feature_importance"]}[Data],
    Selected = Table.SelectColumns(Data, {"feature", "label", "mean_abs_shap"}),
    Top = Table.FirstN(Table.Sort(Selected, {{"mean_abs_shap", Order.Descending}}), 10),
    Typed = Table.TransformColumnTypes(Top, {{"feature", type text}, {"label", type text}, {"mean_abs_shap", type number}})
in
    Typed
