let
    Source = PostgreSQL.Database(pServer, pDatabase),
    Data = Source{[Schema="bi",Item="discount_caps"]}[Data],
    Selected = Table.SelectColumns(Data, {"tier", "elasticity", "promo_lift_pct", "base_volume_hl", "list_price_hl", "cogs_hl", "base_gm", "gm_max_discount", "breakeven_discount_cap"}),
    Typed = Table.TransformColumnTypes(Selected, {{"tier", type text}, {"elasticity", type number}, {"promo_lift_pct", type number}, {"base_volume_hl", type number}, {"list_price_hl", type number}, {"cogs_hl", type number}, {"base_gm", type number}, {"gm_max_discount", type number}, {"breakeven_discount_cap", type number}})
in
    Typed
