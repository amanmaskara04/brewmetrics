let
    Source = PostgreSQL.Database(pServer, pDatabase),
    Data = Source{[Schema="bi",Item="promo_sim_grid"]}[Data],
    Selected = Table.SelectColumns(Data, {"tier", "discount_pct", "vol_mult", "sim_volume_hl", "sim_nr", "sim_gm", "delta_volume_pct", "delta_nr_pct", "delta_gm_pct", "gm_pct"}),
    Typed = Table.TransformColumnTypes(Selected, {{"tier", type text}, {"discount_pct", type number}, {"vol_mult", type number}, {"sim_volume_hl", type number}, {"sim_nr", type number}, {"sim_gm", type number}, {"delta_volume_pct", type number}, {"delta_nr_pct", type number}, {"delta_gm_pct", type number}, {"gm_pct", type number}})
in
    Typed
