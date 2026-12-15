let
    Source = PostgreSQL.Database(pServer, pDatabase),
    Data = Source{[Schema="bi",Item="dim_date"]}[Data],
    Selected = Table.SelectColumns(Data, {"date_key", "date", "year", "quarter", "month", "month_name", "iso_week", "day_of_week", "day_name", "is_weekend", "is_holiday", "season", "week_start"}),
    Typed = Table.TransformColumnTypes(Selected, {{"date_key", Int64.Type}, {"date", type date}, {"year", Int64.Type}, {"quarter", Int64.Type}, {"month", Int64.Type}, {"month_name", type text}, {"iso_week", Int64.Type}, {"day_of_week", Int64.Type}, {"day_name", type text}, {"is_weekend", type logical}, {"is_holiday", type logical}, {"season", type text}, {"week_start", type date}})
in
    Typed
