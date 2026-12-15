"""Synthetic B2B beverage distribution generator (NorthBrew Co. â€” fictional).

Simulates 2 years of daily outlet ordering with *planted ground truth*:
  * constant price elasticities and promo lift per tier (for the OLS model to recover)
  * a latent churn process (decline phase / abrupt stop / recovery / pauses / reactivation)
  * warehouse inventory with stochastic lead times -> short-shipments that raise churn hazard

Shapes of noise are calibrated from dunnhumby (config/calibration.json).
Run:  python -m src.generate.generator
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from src.common import CONFIG, SYN, load_yaml, safe_mode

TIERS = ["Core", "Premium", "Zero-Alcohol"]
DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


# ----------------------------------------------------------------------------- calibration
def apply_calibration(cfg: dict) -> dict:
    """Override (cal) knobs with values derived from dunnhumby; return a log of what was used."""
    path = CONFIG / "calibration.json"
    if not path.exists():
        return {"used": False}
    cal = json.loads(path.read_text())
    sd, beer = cal["pricing"]["soft_drinks"], cal["pricing"]["beer"]
    cd = cal["churn_dynamics"]
    vis2 = cd["visit_rate_vs_baseline_by_week_before_silence"]["wk-2"]
    spd2 = cd["spend_vs_baseline_by_week_before_silence"]["wk-2"]
    derived = {
        "cadence_cv": round(cal["cadence"]["household_gap_cv"]["p50"] * 0.5, 3),
        "outlet_volume_sigma": round(cal["basket"]["log_basket_sd_between_households"] * 0.7, 3),
        "weekly_price_wobble_cv": round((sd["off_promo_shelf_price_cv_top30"]["p50"]
                                         + beer["off_promo_shelf_price_cv_top30"]["p50"]) / 2, 4),
        "promo_depth_range": [round(max(0.03, sd["promo_depth"]["p10"] * 0.5), 3),
                              round(min(0.30, sd["promo_depth"]["p90"] * 0.5), 3)],
        "abrupt_share": round(min(0.45, cd["abrupt_stop_share"] * 0.85), 3),
        "decline_gap_mult_end": round(min(3.0, 1 / max(vis2, 0.2)), 3),
        "decline_basket_mult_end": round(max(0.45, spd2 / max(vis2, 0.05)), 3),
    }
    cfg["outlets"]["cadence_cv"] = derived["cadence_cv"]
    cfg["outlets"]["outlet_volume_sigma"] = derived["outlet_volume_sigma"]
    cfg["skus"]["weekly_price_wobble_cv"] = derived["weekly_price_wobble_cv"]
    cfg["promotions"]["depth_range"] = derived["promo_depth_range"]
    cfg["churn"]["abrupt_share"] = derived["abrupt_share"]
    cfg["churn"]["decline_gap_mult_end"] = derived["decline_gap_mult_end"]
    cfg["churn"]["decline_basket_mult_end"] = derived["decline_basket_mult_end"]
    return {"used": True, "derived": derived,
            "raw_basket_shrink_ratio_dunnhumby": round(spd2 / max(vis2, 0.05), 3),
            "note": "B2B basket shrink floored at 0.45; reactivation NOT taken from dunnhumby (survivor bias)."}


# ----------------------------------------------------------------------------- dimensions
def build_dates(cfg: dict) -> pd.DataFrame:
    d = pd.date_range(cfg["start_date"], cfg["end_date"], freq="D")
    hol = set(pd.to_datetime(cfg["demand"]["holidays"]))
    season = np.select([d.month.isin([12, 1, 2]), d.month.isin([3, 4, 5]), d.month.isin([6, 7, 8])],
                       ["Winter", "Spring", "Summer"], "Autumn")
    iso = d.isocalendar()
    return pd.DataFrame({
        "date_key": d.strftime("%Y%m%d").astype(int), "date": d.date,
        "year": d.year, "quarter": d.quarter, "month": d.month, "month_name": d.strftime("%b"),
        "iso_year": iso.year.values, "iso_week": iso.week.values, "day_of_week": d.day_of_week + 1,
        "day_name": d.strftime("%a"), "is_weekend": d.day_of_week >= 5,
        "is_holiday": d.isin(hol), "season": season,
        "week_start": (d - pd.to_timedelta(d.day_of_week, unit="D")).date,
    })


def build_skus(cfg: dict, start: pd.Timestamp) -> pd.DataFrame:
    rows, sid = [], 101
    for tier in TIERS:
        t = cfg["skus"]["tiers"][tier]
        for brand in cfg["skus"]["brands"][tier]:
            for pack, p in cfg["skus"]["packs"].items():
                litres = p.get("litres_by_tier", {}).get(tier, p["litres"])
                pack_name = f"Keg {int(litres)}L" if pack == "Keg" else pack
                price = float(p["prices"][tier])
                rows.append({
                    "sku_id": sid, "sku_name": f"{brand} {pack_name}", "brand": brand, "tier": tier,
                    "pack_type": pack_name, "pack_family": "Keg" if pack == "Keg" else pack.split()[0],
                    "units_per_case": p["units_per_case"], "litres_per_unit": litres,
                    "hl_per_unit": round(litres / 100, 5), "list_price": price,
                    "cogs_per_unit": round(price * t["cogs_ratio"], 2),
                    "lead_time_days_mean": t["lead_time_mean"], "lead_time_days_sd": t["lead_time_sd"],
                    "on_premise": p["on_premise"], "off_premise": p["off_premise"], "base_qty": p["base_qty"],
                    "launch_date": (start - pd.Timedelta(days=365 * 3)).date(),
                })
                sid += 1
    return pd.DataFrame(rows)


ADJ = ["Copper", "Red", "Golden", "Old", "Crooked", "Silver", "Iron", "Blue", "Brass", "Green", "Black",
       "Wandering", "Rusty", "Lucky", "Hidden", "Northern", "Quiet", "Merry", "Salty", "Tall"]
NOUN = ["Tap", "Anchor", "Lantern", "Fox", "Crown", "Barrel", "Stag", "Kettle", "Owl", "Harbor", "Mill",
        "Bell", "Oak", "Heron", "Compass", "Hearth"]


def outlet_name(channel: str, i: int, rng: np.random.Generator) -> str:
    a, n = rng.choice(ADJ), rng.choice(NOUN)
    if channel == "Bar/Pub":
        return f"The {a} {n}"
    if channel == "Restaurant":
        return f"{a} {n} {rng.choice(['Bistro', 'Kitchen', 'Grill', 'Eatery'])}"
    if channel == "Supermarket":
        return f"{rng.choice(['FreshWay', 'ValuMart', 'GreenBasket', 'DailyFare'])} Market #{i % 97 + 1}"
    if channel == "Convenience":
        return f"{rng.choice(['QuickStop', 'Corner Mart', 'EasyGo', 'Hop-In'])} #{i % 211 + 1}"
    return f"{n} {rng.choice(['Wine & Spirits', 'Liquors', 'Bottle Shop', 'Cellars'])}"


def build_outlets(cfg: dict, rng: np.random.Generator, n_days: int, start: pd.Timestamp) -> pd.DataFrame:
    oc = cfg["outlets"]
    n = oc["n"]
    chans = list(oc["channels"])
    ch = rng.choice(len(chans), n, p=[oc["channels"][c]["share"] for c in chans])
    sizes = list(oc["sizes"])
    sz = rng.choice(len(sizes), n, p=[oc["sizes"][s]["share"] for s in sizes])
    regions = list(oc["regions"])
    rg = rng.integers(0, len(regions), n)
    new = rng.random(n) < oc["share_onboarded_during_period"]
    onboard_day = np.where(new, rng.integers(1, n_days - 60, n), -rng.integers(180, 365 * 5, n))
    rep = np.array([rg_i * oc["reps_per_region"] + rng.integers(0, oc["reps_per_region"]) + 1 for rg_i in rg])
    df = pd.DataFrame({
        "outlet_id": np.arange(10001, 10001 + n),
        "channel": [chans[i] for i in ch],
        "premise_type": [oc["channels"][chans[i]]["premise"] for i in ch],
        "region": [regions[i] for i in rg],
        "warehouse_id": [oc["regions"][regions[i]] for i in rg],
        "outlet_size": [sizes[i] for i in sz],
        "sales_rep_id": rep,
        "onboard_day": onboard_day,
    })
    df["outlet_name"] = [outlet_name(c, i, rng) for i, c in enumerate(df.channel)]
    df["onboard_date"] = (start + pd.to_timedelta(df.onboard_day, unit="D")).dt.date
    return df


def build_promotions(cfg: dict, rng: np.random.Generator, dates: pd.DataFrame, outlets: pd.DataFrame) -> pd.DataFrame:
    pc = cfg["promotions"]
    n_days = len(dates)
    types, tw = list(pc["types"]), list(pc["types"].values())
    tiers, trw = list(pc["tier_weights"]), list(pc["tier_weights"].values())
    chans, regs = sorted(outlets.channel.unique()), sorted(outlets.region.unique())
    rows = []
    for pid in range(1, pc["n"] + 1):
        weeks = int(rng.integers(pc["duration_weeks"][0], pc["duration_weeks"][1] + 1))
        s = int(rng.integers(0, n_days - weeks * 7))
        start = dates.date.iloc[s]
        ptype = rng.choice(types, p=tw)
        tier = rng.choice(tiers, p=trw)
        depth = float(np.round(rng.uniform(*pc["depth_range"]), 3))
        ch = rng.choice(chans) if rng.random() < pc["p_channel_specific"] else None
        rg = rng.choice(regs) if rng.random() < pc["p_region_specific"] else None
        label = {"TPR": "Price Drop", "Volume Deal": "Stock-Up Deal", "Bundle": "Bundle Offer"}[ptype]
        rows.append({"promo_id": pid,
                     "promo_name": f"{tier} {label} {pd.Timestamp(start):%b %Y}" + (f" Â· {ch}" if ch else "")
                     + (f" Â· {rg}" if rg else ""),
                     "promo_type": ptype, "discount_pct": depth, "start_day": s, "end_day": s + weeks * 7 - 1,
                     "start_date": start, "end_date": dates.date.iloc[s + weeks * 7 - 1],
                     "eligible_tier": tier, "eligible_channel": ch, "eligible_region": rg})
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------- simulation
def simulate(cfg: dict, seed: int = 42) -> dict:
    rng = np.random.default_rng(seed)
    start = pd.Timestamp(cfg["start_date"])
    dates = build_dates(cfg)
    D = len(dates)
    skus = build_skus(cfg, start)
    outlets = build_outlets(cfg, rng, D, start)
    promos = build_promotions(cfg, rng, dates, outlets)
    S, N = len(skus), len(outlets)

    oc, dc, cc, ic = cfg["outlets"], cfg["demand"], cfg["churn"], cfg["inventory"]
    tier_idx = skus.tier.map({t: i for i, t in enumerate(TIERS)}).to_numpy()
    beta = np.array([dc["elasticity"][t] for t in TIERS])[tier_idx]
    gamma = np.log1p(np.array([dc["promo_lift"][t] for t in TIERS]))[tier_idx]
    chans = sorted(outlets.channel.unique())
    regs = sorted(outlets.region.unique())
    o_ch = outlets.channel.map({c: i for i, c in enumerate(chans)}).to_numpy()
    o_rg = outlets.region.map({r: i for i, r in enumerate(regs)}).to_numpy()
    o_wh = outlets.warehouse_id.to_numpy() - 1
    W = int(o_wh.max()) + 1

    # --- calendar multipliers (day x tier) --------------------------------------------------
    month, dow = dates.month.to_numpy(), dates.day_of_week.to_numpy() - 1
    years_from_start = (pd.to_datetime(dates.date) - start).dt.days.to_numpy() / 365.0
    seas = np.ones((D, 3))
    s_cfg = dc["seasonality"]
    summer = np.select([np.isin(month, [6, 7, 8]), np.isin(month, [5, 9])], [s_cfg["summer_peak"], s_cfg["summer_peak"] * 0.4], 0)
    seas += summer[:, None]
    seas[month == 12] += s_cfg["december_peak"]
    seas[month == 1, 2] += s_cfg["dry_january_zero_boost"]
    hol_idx = np.flatnonzero(dates.is_holiday.to_numpy())
    pre_hol = np.zeros(D, bool)
    for h in hol_idx:
        pre_hol[max(0, h - 3):h] = True
    seas[pre_hol] += s_cfg["pre_holiday_boost"]
    trend = np.stack([(1 + cfg["skus"]["tiers"][t]["trend_per_year"]) ** years_from_start for t in TIERS], 1)
    day_tier_mult = seas * trend                                     # D x 3
    wd = np.array([dc["weekday_mult"][d] for d in DOW])

    # --- prices (day x sku): annual increase + weekly exogenous wobble ----------------------
    base_price = skus.list_price.to_numpy()
    year2 = (dates.year.to_numpy() == start.year + 1)
    inc = np.array([cfg["skus"]["tiers"][t]["price_increase_2025"] for t in TIERS])[tier_idx]
    week_idx = np.arange(D) // 7
    wob = np.clip(rng.normal(1, cfg["skus"]["weekly_price_wobble_cv"], (week_idx.max() + 1, S)), 0.9, 1.1)
    list_price = np.round(base_price[None, :] * (1 + np.outer(year2, inc)) * wob[week_idx], 2)   # D x S

    # --- promo lookup (day x sku x channel x region) -> best discount & promo id ------------
    pdisc = np.zeros((D, S, len(chans), len(regs)), np.float32)
    pid = np.zeros((D, S, len(chans), len(regs)), np.int32)
    for p in promos.itertuples():
        s_idx = np.flatnonzero((skus.tier == p.eligible_tier).to_numpy())
        c_sel = [chans.index(p.eligible_channel)] if isinstance(p.eligible_channel, str) else range(len(chans))
        r_sel = [regs.index(p.eligible_region)] if isinstance(p.eligible_region, str) else range(len(regs))
        t = slice(p.start_day, p.end_day + 1)
        for c in c_sel:
            for r in r_sel:
                cur_d, cur_i = pdisc[t, s_idx, c, r], pid[t, s_idx, c, r]      # (days, skus) copies
                better = p.discount_pct > cur_d                                 # deepest promo wins
                pdisc[t, s_idx, c, r] = np.where(better, p.discount_pct, cur_d)
                pid[t, s_idx, c, r] = np.where(better, p.promo_id, cur_i)

    # --- assortment & base demand rates ------------------------------------------------------
    pop = np.array([cfg["skus"]["tiers"][t]["popularity"] for t in TIERS])[tier_idx]
    on_ok, off_ok = skus.on_premise.to_numpy(), skus.off_premise.to_numpy()
    A = np.zeros((N, S), bool)
    size_cfg = oc["sizes"]
    for i, o in enumerate(outlets.itertuples()):
        on = o.premise_type == "On"
        elig = np.flatnonzero(on_ok if on else off_ok)
        k = size_cfg[o.outlet_size]["n_skus_on" if on else "n_skus_off"]
        w = pop[elig] / pop[elig].sum()
        A[i, rng.choice(elig, size=min(k, len(elig)), replace=False, p=w)] = True
    size_mult = outlets.outlet_size.map({s: v["mult"] for s, v in size_cfg.items()}).to_numpy()
    ch_mult = outlets.channel.map({c: v["volume_mult"] for c, v in oc["channels"].items()}).to_numpy()
    outlet_f = rng.lognormal(0, oc["outlet_volume_sigma"], N)
    L = (size_mult * ch_mult * outlet_f)[:, None] * skus.base_qty.to_numpy()[None, :] * np.sqrt(pop)[None, :] \
        * rng.lognormal(0, 0.3, (N, S))
    L = np.where(A, L, 0.0)
    cadence = outlets.channel.map({c: v["cadence_days"] for c, v in oc["channels"].items()}).to_numpy()
    shape_k = 1 / oc["cadence_cv"] ** 2

    # --- churn hazard (daily) ------------------------------------------------------------------
    hm = cc["hazard_mult"]
    static_h = (outlets.outlet_size.map(hm["size"]).to_numpy() * outlets.channel.map(hm["channel"]).to_numpy())
    to_daily = lambda m: 1 - (1 - m) ** (1 / 30)
    base_daily = to_daily(cc["base_monthly_hazard"])
    pause_daily = to_daily(cc["monthly_pause_prob"])

    # --- inventory setup ---------------------------------------------------------------------
    p_line = oc["p_line"]
    exp_daily = np.zeros((W, S))
    active0 = outlets.onboard_day.to_numpy() <= 0
    for w_ in range(W):
        m = (o_wh == w_) & active0
        exp_daily[w_] = (L[m] * p_line / cadence[m, None]).sum(0) * 1.1
    exp_daily = np.maximum(exp_daily, 0.05)
    lt_mean, lt_sd = skus.lead_time_days_mean.to_numpy(), skus.lead_time_days_sd.to_numpy()
    rop = exp_daily * lt_mean + ic["sim_reorder_z"] * 0.6 * exp_daily * np.sqrt(lt_mean)
    order_q = np.ceil(exp_daily * ic["order_cover_days"])
    on_hand = np.ceil(exp_daily * ic["initial_cover_days"])
    on_order = np.zeros((W, S))
    arrivals: dict[int, list] = {}

    # --- state ---------------------------------------------------------------------------------
    PEND, ACT, DEC, PAUSE, CHURN = 0, 1, 2, 3, 4
    onboard = outlets.onboard_day.to_numpy()
    status = np.where(onboard <= 0, ACT, PEND)
    next_order = np.where(onboard <= 0, rng.uniform(0, cadence), np.inf)
    dec_start = np.zeros(N); dec_len = np.ones(N); dec_recover = np.zeros(N, bool)
    pause_until = np.zeros(N); react_day = np.full(N, -1)
    short_cnt = np.zeros(N); short_log: dict[int, np.ndarray] = {}
    events = []

    out = {k: [] for k in ["order_id", "day", "outlet", "sku", "promo", "qty", "dlv", "price", "disc"]}
    inv_rows = []
    next_oid = 5_000_001
    t0 = time.perf_counter()

    for d in range(D):
        # age-out short-ship events older than 60 days
        if d - 60 in short_log:
            np.subtract.at(short_cnt, short_log.pop(d - 60), 1)
        # receive inbound
        for (w_, s_, q_) in arrivals.pop(d, []):
            on_hand[w_, s_] += q_; on_order[w_, s_] -= q_
        inbound_today = np.zeros((W, S))

        # ---- state transitions
        new_on = (status == PEND) & (onboard == d)
        status[new_on] = ACT; next_order[new_on] = d + rng.uniform(0, cadence[new_on])
        back = (status == PAUSE) & (pause_until <= d)
        status[back] = ACT; next_order[back] = d
        react = (status == CHURN) & (react_day == d)
        status[react] = ACT; next_order[react] = d
        for i in np.flatnonzero(react):
            events.append((i, "reactivated", d))

        act = status == ACT
        tenure_new = (d - onboard) < 30 * hm["new_outlet_months"]
        h = base_daily * static_h * np.where(tenure_new, hm["new_outlet"], 1.0) \
            * np.minimum(hm.get("short_ship_cap", 3.0), 1 + hm["per_short_ship_60d"] * short_cnt)
        hit = act & (rng.random(N) < h)
        abrupt = hit & (rng.random(N) < cc["abrupt_share"])
        decl = hit & ~abrupt
        status[abrupt] = CHURN
        for i in np.flatnonzero(abrupt):
            events.append((i, "churn_abrupt", d))
            if rng.random() < cc["reactivation_share"]:
                react_day[i] = d + rng.integers(*cc["reactivation_after_days"])
        status[decl] = DEC; dec_start[decl] = d
        dec_len[decl] = rng.integers(cc["decline_days"][0], cc["decline_days"][1] + 1, decl.sum())
        dec_recover[decl] = rng.random(decl.sum()) < cc["recover_share"]
        for i in np.flatnonzero(decl):
            events.append((i, "decline_start", d))
        pz = (status == ACT) & ~hit & (rng.random(N) < pause_daily)
        status[pz] = PAUSE; pause_until[pz] = d + rng.integers(cc["pause_days"][0], cc["pause_days"][1] + 1, pz.sum())
        for i in np.flatnonzero(pz):
            events.append((i, "pause", d))

        prog = np.where(status == DEC, (d - dec_start) / dec_len, 0.0)
        done = (status == DEC) & (prog >= 1)
        rec = done & dec_recover
        status[rec] = ACT
        for i in np.flatnonzero(rec):
            events.append((i, "recovered", d))
        ch_ = done & ~dec_recover
        status[ch_] = CHURN
        for i in np.flatnonzero(ch_):
            events.append((i, "churn_after_decline", d))
            if rng.random() < cc["reactivation_share"]:
                react_day[i] = d + rng.integers(*cc["reactivation_after_days"])
        prog = np.where(status == DEC, prog, 0.0)

        # ---- ordering (no Sunday deliveries)
        if dow[d] != 6:
            ordering = np.flatnonzero(((status == ACT) | (status == DEC)) & (next_order <= d))
        else:
            ordering = np.array([], int)
        if len(ordering):
            pg = prog[ordering]
            gap_mult = 1 + (cc["decline_gap_mult_end"] - 1) * pg
            basket_mult = 1 + (cc["decline_basket_mult_end"] - 1) * pg
            breadth = 1 + (cc["decline_breadth_mult_end"] - 1) * pg
            mean_gap = cadence[ordering] * gap_mult
            next_order[ordering] = d + np.maximum(1, rng.gamma(shape_k, mean_gap / shape_k))

            oi, si = np.nonzero(A[ordering])
            o = ordering[oi]
            disc = pdisc[d, si, o_ch[o], o_rg[o]]
            prm = pid[d, si, o_ch[o], o_rg[o]]
            on_promo = disc > 0
            p_inc = p_line * breadth[oi] * np.where(on_promo, 1.0, 1 - cc["decline_promo_only_strength"] * pg[oi])
            keep = rng.random(len(o)) < p_inc
            o, si, oi, disc, prm, on_promo = o[keep], si[keep], oi[keep], disc[keep], prm[keep], on_promo[keep]
            price = list_price[d, si]
            net = price * (1 - disc)
            lam = (L[o, si] * day_tier_mult[d, tier_idx[si]] * wd[dow[d]]
                   * (net / base_price[si]) ** beta[si] * np.exp(gamma[si] * on_promo) * basket_mult[oi])
            qty = rng.poisson(lam)
            nz = qty > 0
            o, si, disc, prm, price, qty = o[nz], si[nz], disc[nz], prm[nz], price[nz], qty[nz]

            # ---- fulfilment from warehouse stock (pro-rata when short)
            wh = o_wh[o]
            dem = np.zeros((W, S)); np.add.at(dem, (wh, si), qty)
            ratio = np.where(dem > 0, np.minimum(1.0, on_hand / np.maximum(dem, 1e-9)), 1.0)
            dlv = np.floor(qty * ratio[wh, si]).astype(int)
            shipped = np.zeros((W, S)); np.add.at(shipped, (wh, si), dlv)
            on_hand -= shipped
            short_outlets = np.unique(o[dlv < qty])
            if len(short_outlets):
                short_cnt[short_outlets] += 1
                short_log[d] = short_outlets

            # order ids: one per ordering outlet with >=1 line
            uo, inv = np.unique(o, return_inverse=True)
            oid = next_oid + inv; next_oid += len(uo)
            for k, v in zip(["order_id", "day", "outlet", "sku", "promo", "qty", "dlv", "price", "disc"],
                            [oid, np.full(len(o), d), o, si, prm, qty, dlv, price, disc]):
                out[k].append(v)

        # ---- replenishment (simulated planner, under-buffered for seasonality)
        need = (on_hand + on_order) < rop
        for w_, s_ in zip(*np.nonzero(need)):
            lt = max(1, int(round(rng.normal(lt_mean[s_], lt_sd[s_]))))
            arrivals.setdefault(d + lt, []).append((w_, s_, order_q[w_, s_]))
            on_order[w_, s_] += order_q[w_, s_]
        for (w_, s_, q_) in arrivals.get(d + 1, []):
            inbound_today[w_, s_] += q_
        inv_rows.append(np.stack([np.full(W * S, d), np.repeat(np.arange(W), S), np.tile(np.arange(S), W),
                                  on_hand.ravel(), inbound_today.ravel(), on_order.ravel()], 1))

    print(f"  simulated {D} days in {time.perf_counter() - t0:.1f}s")

    # ----------------------------------------------------------------------------- assemble
    cat = {k: np.concatenate(v) for k, v in out.items()}
    dk = dates.date_key.to_numpy()
    fo = pd.DataFrame({
        "order_id": cat["order_id"], "date_key": dk[cat["day"]],
        "outlet_id": outlets.outlet_id.to_numpy()[cat["outlet"]], "sku_id": skus.sku_id.to_numpy()[cat["sku"]],
        "promo_id": pd.array(np.where(cat["promo"] > 0, cat["promo"], 0), dtype="Int64"),
        "qty_ordered": cat["qty"], "qty_delivered": cat["dlv"], "list_price": cat["price"],
    })
    fo.loc[fo.promo_id == 0, "promo_id"] = pd.NA
    disc = cat["disc"].astype(float)
    hl = skus.hl_per_unit.to_numpy()[cat["sku"]]
    cogs = skus.cogs_per_unit.to_numpy()[cat["sku"]]
    fo["gross_revenue"] = np.round(fo.qty_delivered * fo.list_price, 2)
    fo["discount_amt"] = np.round(fo.gross_revenue * disc, 2)
    fo["net_revenue"] = fo.gross_revenue - fo.discount_amt
    fo["cogs"] = np.round(fo.qty_delivered * cogs, 2)
    fo["volume_hl"] = np.round(fo.qty_delivered * hl, 5)
    fo = fo.sort_values(["date_key", "order_id", "sku_id"]).reset_index(drop=True)
    fo.insert(0, "order_line_id", np.arange(1, len(fo) + 1))

    inv = pd.DataFrame(np.concatenate(inv_rows), columns=["day", "w", "s", "on_hand_units", "inbound_units", "on_order_units"])
    inv = pd.DataFrame({"date_key": dk[inv.day.astype(int)], "warehouse_id": inv.w.astype(int) + 1,
                        "sku_id": skus.sku_id.to_numpy()[inv.s.astype(int)],
                        "on_hand_units": inv.on_hand_units.astype(int), "inbound_units": inv.inbound_units.astype(int),
                        "on_order_units": inv.on_order_units.astype(int)})

    ev = pd.DataFrame(events, columns=["i", "event", "day"])
    ev["outlet_id"] = outlets.outlet_id.to_numpy()[ev.i]
    ev["event_date"] = pd.to_datetime(dates.date.to_numpy()[ev.day])
    ev = ev[["outlet_id", "event", "event_date"]]

    wh = pd.DataFrame([{"warehouse_id": int(k), "warehouse_name": v} for k, v in ic["warehouses"].items()])
    return {"dates": dates, "skus": skus, "outlets": outlets, "promos": promos, "fact": fo,
            "inventory": inv, "events": ev, "warehouses": wh}


def main() -> None:
    safe_mode()
    cfg = load_yaml("generator.yaml")
    cal_log = apply_calibration(cfg)
    t0 = time.perf_counter()
    res = simulate(cfg, cfg["seed"])
    SYN.mkdir(parents=True, exist_ok=True)

    res["dates"].to_csv(SYN / "dim_date.csv", index=False)
    res["skus"].drop(columns=["base_qty", "on_premise", "off_premise"]).to_csv(SYN / "dim_skus.csv", index=False)
    res["outlets"].drop(columns=["onboard_day"]).to_csv(SYN / "dim_outlets.csv", index=False)
    res["promos"].drop(columns=["start_day", "end_day"]).to_csv(SYN / "dim_promotions.csv", index=False)
    res["warehouses"].to_csv(SYN / "dim_warehouses.csv", index=False)
    res["fact"].to_csv(SYN / "fact_orders.csv", index=False)
    res["inventory"].to_csv(SYN / "fact_inventory_daily.csv", index=False)
    res["events"].to_csv(SYN / "gt_churn_events.csv", index=False)

    fo = res["fact"]
    gt = {
        "description": "PLANTED ground truth - for validation only, never a model input.",
        "elasticity": cfg["demand"]["elasticity"],
        "promo_lift": cfg["demand"]["promo_lift"],
        "promo_coef_gamma": {t: round(float(np.log1p(v)), 4) for t, v in cfg["demand"]["promo_lift"].items()},
        "price_increase_2025": {t: cfg["skus"]["tiers"][t]["price_increase_2025"] for t in TIERS},
        "volume_trend_per_year": {t: cfg["skus"]["tiers"][t]["trend_per_year"] for t in TIERS},
        "churn_process": cfg["churn"],
        "calibration": cal_log,
        "event_counts": res["events"].event.value_counts().to_dict(),
        "summary": {
            "order_lines": int(len(fo)), "orders": int(fo.order_id.nunique()),
            "outlets_with_orders": int(fo.outlet_id.nunique()),
            "net_revenue": round(float(fo.net_revenue.sum()), 2), "volume_hl": round(float(fo.volume_hl.sum()), 1),
            "fill_rate": round(float(fo.qty_delivered.sum() / fo.qty_ordered.sum()), 4),
            "promo_line_share": round(float(fo.promo_id.notna().mean()), 4),
        },
    }
    (SYN / "ground_truth.json").write_text(json.dumps(gt, indent=2, default=str))
    print(json.dumps(gt["summary"], indent=2), "\nevents:", gt["event_counts"])
    print(f"done in {time.perf_counter() - t0:.1f}s -> {SYN}")


if __name__ == "__main__":
    main()
