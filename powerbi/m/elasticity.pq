let
    Source = PostgreSQL.Database(pServer, pDatabase),
    Data = Source{[Schema="bi",Item="elasticity"]}[Data],
    Selected = Table.SelectColumns(Data, {"tier", "elasticity", "ci_low", "ci_high", "true_elasticity", "promo_lift_pct", "true_promo_lift_pct", "n_obs", "r2"}),
    Typed = Table.TransformColumnTypes(Selected, {{"tier", type text}, {"elasticity", type number}, {"ci_low", type number}, {"ci_high", type number}, {"true_elasticity", type number}, {"promo_lift_pct", type number}, {"true_promo_lift_pct", type number}, {"n_obs", Int64.Type}, {"r2", type number}})
in
    Typed
