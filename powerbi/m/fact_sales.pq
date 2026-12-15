let
    Source = PostgreSQL.Database(pServer, pDatabase),
    Data = Source{[Schema="bi",Item="fact_sales"]}[Data],
    Selected = Table.SelectColumns(Data, {"order_line_id", "order_id", "date_key", "outlet_id", "sku_id", "promo_id", "qty_ordered", "qty_delivered", "list_price", "gross_revenue", "discount_amt", "net_revenue", "cogs", "volume_hl", "on_promo"}),
    Typed = Table.TransformColumnTypes(Selected, {{"order_line_id", Int64.Type}, {"order_id", Int64.Type}, {"date_key", Int64.Type}, {"outlet_id", Int64.Type}, {"sku_id", Int64.Type}, {"promo_id", Int64.Type}, {"qty_ordered", Int64.Type}, {"qty_delivered", Int64.Type}, {"list_price", type number}, {"gross_revenue", type number}, {"discount_amt", type number}, {"net_revenue", type number}, {"cogs", type number}, {"volume_hl", type number}, {"on_promo", type logical}})
in
    Typed
