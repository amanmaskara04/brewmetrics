let
    Source = PostgreSQL.Database(pServer, pDatabase),
    Data = Source{[Schema="bi",Item="dim_promo"]}[Data],
    Selected = Table.SelectColumns(Data, {"promo_id", "promo_name", "promo_type", "discount_pct", "start_date", "end_date", "eligible_tier", "eligible_channel", "eligible_region"}),
    Typed = Table.TransformColumnTypes(Selected, {{"promo_id", Int64.Type}, {"promo_name", type text}, {"promo_type", type text}, {"discount_pct", type number}, {"start_date", type date}, {"end_date", type date}, {"eligible_tier", type text}, {"eligible_channel", type text}, {"eligible_region", type text}})
in
    Typed
