import os
import sys
import json
from datetime import datetime, timezone
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import load_env

load_env()

MT5_DATA_PATH = os.path.join("data", "mt5_data.json")


def load_mt5_df(records):
    df = pd.DataFrame(records)
    df["time"] = pd.to_datetime(df["time"], utc=True)
    df.set_index("time", inplace=True)
    for col in ("open", "high", "low", "close"):
        df[col] = df[col].astype(float)
    df["volume"] = df["volume"].astype(int)
    return df


def compute_atr(df, period=14):
    high, low, prev_close = df["high"], df["low"], df["close"].shift(1)
    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low - prev_close).abs()
    ], axis=1).max(axis=1)
    atr = float(tr.rolling(period).mean().iloc[-1])
    if not np.isfinite(atr):
        fallback = float((high - low).tail(period).mean())
        atr = fallback if np.isfinite(fallback) else 1.0
    return atr


def find_swing_points(df, left=3, right=3):
    highs, lows, times = df["high"].values, df["low"].values, df.index
    swing_highs, swing_lows = [], []
    for i in range(left, len(df) - right):
        if np.isclose(highs[i], np.max(highs[i - left : i + right + 1])):
            swing_highs.append({"idx": i, "time": times[i], "price": round(float(highs[i]), 2)})
        if np.isclose(lows[i], np.min(lows[i - left : i + right + 1])):
            swing_lows.append({"idx": i, "time": times[i], "price": round(float(lows[i]), 2)})
    return swing_highs, swing_lows


def detect_equal_liquidity_pools(swing_highs, swing_lows, live_price, tol=3.5):
    """Nearest equal-highs pool above price and nearest equal-lows pool below price."""
    eqh_candidates, eql_candidates = [], []

    recent_highs = swing_highs[-12:]
    for i in range(len(recent_highs) - 1):
        for j in range(i + 1, len(recent_highs)):
            p1, p2 = recent_highs[i]["price"], recent_highs[j]["price"]
            if abs(p1 - p2) <= tol and max(p1, p2) > live_price:
                eqh_candidates.append(round(max(p1, p2), 2))

    recent_lows = swing_lows[-12:]
    for i in range(len(recent_lows) - 1):
        for j in range(i + 1, len(recent_lows)):
            p1, p2 = recent_lows[i]["price"], recent_lows[j]["price"]
            if abs(p1 - p2) <= tol and min(p1, p2) < live_price:
                eql_candidates.append(round(min(p1, p2), 2))

    eqh = min(eqh_candidates) if eqh_candidates else None  # closest above price
    eql = max(eql_candidates) if eql_candidates else None  # closest below price
    return eqh, eql


def analyze_structure(df, swing_highs, swing_lows):
    close_now = float(df["close"].iloc[-1])
    if len(swing_highs) < 2 or len(swing_lows) < 2:
        sh = swing_highs[-1]["price"] if swing_highs else round(float(df["high"].max()), 2)
        sl = swing_lows[-1]["price"] if swing_lows else round(float(df["low"].min()), 2)
        return f"Range (${sl} - ${sh})", "NEUTRAL", sh, sl

    last_sh, prev_sh = swing_highs[-1]["price"], swing_highs[-2]["price"]
    last_sl, prev_sl = swing_lows[-1]["price"], swing_lows[-2]["price"]

    if close_now > last_sh and last_sl > prev_sl:
        return f"Bullish BOS above ${last_sh}", "BULLISH", last_sh, last_sl
    if close_now < last_sl and last_sh < prev_sh:
        return f"Bearish BOS below ${last_sl}", "BEARISH", last_sh, last_sl
    if close_now > last_sh:
        return f"Bullish CHoCH above ${last_sh}", "BULLISH", last_sh, last_sl
    if close_now < last_sl:
        return f"Bearish CHoCH below ${last_sl}", "BEARISH", last_sh, last_sl
    if last_sh > prev_sh and last_sl > prev_sl:
        return f"Bullish Trend (HL ${last_sl})", "BULLISH", last_sh, last_sl
    if last_sh < prev_sh and last_sl < prev_sl:
        return f"Bearish Trend (LH ${last_sh})", "BEARISH", last_sh, last_sl
    return f"Consolidation (${last_sl} - ${last_sh})", "NEUTRAL", last_sh, last_sl


def find_unmitigated_fvg(df_window, live_price, min_gap=1.2):
    highs, lows = df_window["high"].values, df_window["low"].values
    n = len(df_window)
    # i is the 3rd candle of the pattern; start at the newest candle (n - 1).
    for i in range(n - 1, 1, -1):
        later_lows, later_highs = lows[i + 1 :], highs[i + 1 :]
        if lows[i] > highs[i - 2] + min_gap:
            bot, top = round(float(highs[i - 2]), 2), round(float(lows[i]), 2)
            if (later_lows.size == 0 or np.min(later_lows) > bot) and bot < live_price:
                return {"type": "BULLISH", "low": bot, "high": top}
        if lows[i - 2] > highs[i] + min_gap:
            bot, top = round(float(highs[i]), 2), round(float(lows[i - 2]), 2)
            if (later_highs.size == 0 or np.max(later_highs) < top) and top > live_price:
                return {"type": "BEARISH", "low": bot, "high": top}
    return None


def find_institutional_zones(df_window, atr, live_price):
    """Nearest *valid* supply above / demand below price.

    A zone is valid while it is un-mitigated: no later candle has CLOSED through it. Price may be
    inside the zone (that is exactly when a retest setup is live), so zones are not required to
    sit a fixed distance away from price. Nearest = smallest distance from price (0 if inside).
    """
    opens, highs, lows, closes = (
        df_window["open"].values,
        df_window["high"].values,
        df_window["low"].values,
        df_window["close"].values,
    )
    zone_w = round(max(atr * 0.85, 4.5), 2)
    n = len(df_window)

    sup_list = []
    for i in range(2, n - 2):
        if closes[i] > opens[i] and closes[i + 1] < opens[i + 1] and (opens[i + 1] - closes[i + 1]) >= atr * 0.5:
            ob_h = round(float(highs[i]), 2)
            ob_l = round(min(float(opens[i]), round(ob_h - zone_w, 2)), 2)
            ob_l = max(ob_l, round(ob_h - zone_w * 1.5, 2))  # cap zone height
            broken = float(np.max(closes[i + 2 :])) > ob_h  # a later close above = mitigated
            if ob_h > live_price + 0.5 and not broken:
                sup_list.append((ob_l, ob_h))

    synthetic = False
    if sup_list:
        sup_low, sup_high = min(sup_list, key=lambda z: (max(0.0, z[0] - live_price), z[0]))
    else:
        synthetic = True
        sup_high = max(round(float(np.max(highs)), 2), round(live_price + zone_w * 1.6, 2))
        sup_low = round(max(live_price + 1.5, sup_high - zone_w), 2)

    dem_list = []
    for i in range(2, n - 2):
        if closes[i] < opens[i] and closes[i + 1] > opens[i + 1] and (closes[i + 1] - opens[i + 1]) >= atr * 0.5:
            ob_l = round(float(lows[i]), 2)
            ob_h = round(max(float(opens[i]), round(ob_l + zone_w, 2)), 2)
            ob_h = min(ob_h, round(ob_l + zone_w * 1.5, 2))  # cap zone height
            broken = float(np.min(closes[i + 2 :])) < ob_l  # a later close below = mitigated
            if ob_l < live_price - 0.5 and not broken:
                dem_list.append((ob_l, ob_h))

    if not synthetic or sup_list:
        non_overlap = [z for z in dem_list if z[1] < sup_low]
        dem_list = non_overlap or dem_list
    if dem_list:
        dem_low, dem_high = min(dem_list, key=lambda z: (max(0.0, live_price - z[1]), -z[1]))
    else:
        synthetic = True
        dem_low = min(round(float(np.min(lows)), 2), round(live_price - zone_w * 1.6, 2))
        dem_high = round(min(live_price - 1.5, dem_low + zone_w), 2)

    return dem_low, dem_high, sup_low, sup_high, synthetic


def analyze_m5_execution(df_m5, live_price, is_bull, watch_low, watch_high, proximity):
    m5_win = df_m5.tail(36)
    atr_m5 = compute_atr(df_m5, 14)
    m5_sh, m5_sl = find_swing_points(m5_win, 2, 2)
    m5_struct, m5_dir, last_sh, last_sl = analyze_structure(m5_win, m5_sh, m5_sl)
    m5_fvg = find_unmitigated_fvg(m5_win, live_price, min_gap=max(0.6, atr_m5 * 0.25))

    # Nearest M5 swing level the market must break to confirm, measured from CURRENT price
    # (the old code used the highest/lowest swing of the last 3 h, which could lie beyond the
    # target, e.g. "wait for a close above 3791" for a long whose TP was 3784).
    if is_bull:
        above = [s["price"] for s in m5_sh if s["price"] > live_price]
        trigger_lvl = round(min(above), 2) if above else last_sh
    else:
        below = [s["price"] for s in m5_sl if s["price"] < live_price]
        trigger_lvl = round(max(below), 2) if below else last_sl

    expected_dir = "BULLISH" if is_bull else "BEARISH"
    has_fvg = m5_fvg is not None and m5_fvg["type"] == expected_dir
    price_in_zone = (watch_low - proximity) <= live_price <= (watch_high + proximity)

    if m5_dir == expected_dir and price_in_zone:
        status = (
            "CONFIRMED (5m Structure + FVG)" if has_fvg else "CONFIRMED (5m Structure Shift)"
        )
        confirmed = True
    elif not price_in_zone:
        # Price has not reached the zone yet, so a 5m trigger level is meaningless for now.
        aligned = "5m aligned, " if m5_dir == expected_dir else ""
        status = f"PENDING ({aligned}wait for price to reach ${watch_low} - ${watch_high})"
        confirmed = False
    else:
        # Inside the zone but no confirmation yet: the nearest break is the real trigger.
        word = "close above" if is_bull else "close below"
        if abs(trigger_lvl - live_price) <= proximity * 6:  # within ~3 ATR(M15): a usable level
            status = f"PENDING (in zone, wait for a 5m {word} ${trigger_lvl})"
        else:  # nearest swing is too far away to be a sensible trigger: describe it instead
            status = f"PENDING (in zone, wait for a {'bullish' if is_bull else 'bearish'} 5m structure shift)"
        confirmed = False

    return {
        "m5_structure": m5_struct,
        "m5_dir": m5_dir,
        "m5_fvg": m5_fvg,
        "m5_confirmed": confirmed,
        "m5_status": status,
        "price_in_zone": price_in_zone,
        "atr_m5": round(atr_m5, 2),
    }


def get_smc_market_data():
    with open(MT5_DATA_PATH, "r", encoding="utf-8") as f:
        raw = json.load(f)

    df_m15 = load_mt5_df(raw["xau_m15"])
    df_m5 = load_mt5_df(raw["xau_m5"])
    df_dxy = load_mt5_df(raw["dxy_m15"])
    df_h1 = load_mt5_df(raw["xau_h1"]) if raw.get("xau_h1") else None

    exported_utc = raw.get("exported_utc", "")
    # Fail CLOSED: a missing/unparseable timestamp must look stale, never fresh.
    mt5_age_mins = 9999.0
    if exported_utc:
        try:
            exp_dt = datetime.strptime(exported_utc, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
            mt5_age_mins = round((datetime.now(timezone.utc) - exp_dt).total_seconds() / 60.0, 1)
        except ValueError:
            print(f"⚠️ Unparseable exported_utc {exported_utc!r}; treating the snapshot as stale.")

    gold_ask = raw.get("gold_ask")
    gold_ask = round(float(gold_ask), 2) if gold_ask else None
    # DXY candles can lag far behind gold (illiquid symbol / feed gap); detect it.
    dxy_lag_mins = round((df_m5.index[-1] - df_dxy.index[-1]).total_seconds() / 60.0, 1)
    dxy_stale = dxy_lag_mins > 60

    live_price = round(float(raw.get("gold_bid") or df_m5["close"].iloc[-1]), 2)
    dxy_now = round(float(raw.get("dxy_bid") or df_dxy["close"].iloc[-1]), 3)

    if df_h1 is not None and len(df_h1) >= 20:
        h1_sh, h1_sl = find_swing_points(df_h1.tail(60), 3, 3)
        h1_struct_tag, h1_dir, _, _ = analyze_structure(df_h1.tail(60), h1_sh, h1_sl)
    else:
        h1_struct_tag, h1_dir = "Aligned with M15", "NEUTRAL"

    df_weekdays = df_m15[df_m15.index.dayofweek != 6]
    unique_dates = sorted(df_weekdays.index.normalize().unique())
    prev_day = df_weekdays[df_weekdays.index.normalize() == unique_dates[-2]] if len(unique_dates) >= 2 else df_m15.iloc[:-96]
    today_df = df_weekdays[df_weekdays.index.normalize() == unique_dates[-1]] if len(unique_dates) >= 2 else df_m15.tail(96)

    pdh = round(float(prev_day["high"].max()), 2)
    pdl = round(float(prev_day["low"].min()), 2)
    prev_close = float(prev_day["close"].iloc[-1])
    pct_change = round(((live_price - prev_close) / prev_close) * 100.0, 2)

    asia_df = today_df[(today_df.index.hour >= 0) & (today_df.index.hour < 7)]
    asia_high = round(float(asia_df["high"].max()), 2) if not asia_df.empty else pdh
    asia_low = round(float(asia_df["low"].min()), 2) if not asia_df.empty else pdl

    chart_df = df_m15.tail(48)
    atr_m15 = compute_atr(df_m15, 14)
    sh, sl = find_swing_points(chart_df, 3, 3)
    structure_tag, struct_dir, _, _ = analyze_structure(chart_df, sh, sl)
    eqh_pool, eql_pool = detect_equal_liquidity_pools(sh, sl, live_price, tol=max(2.5, atr_m15 * 0.45))

    dem_low, dem_high, sup_low, sup_high, zones_synthetic = find_institutional_zones(
        chart_df, atr_m15, live_price
    )
    equilibrium = round((sup_high + dem_low) / 2.0, 2)
    fvg = find_unmitigated_fvg(chart_df, live_price, min_gap=max(1.2, atr_m15 * 0.25))

    dealing_span = max(sup_high - dem_low, 8.0)
    bull_ote_high = round(sup_high - dealing_span * 0.618, 2)
    bull_ote_low = round(sup_high - dealing_span * 0.786, 2)
    bear_ote_low = round(dem_low + dealing_span * 0.618, 2)
    bear_ote_high = round(dem_low + dealing_span * 0.786, 2)

    post_asia = today_df[today_df.index.hour >= 7]  # sweeps only count after Asia closes
    r8 = post_asia.tail(32)
    swept_high = (not r8.empty) and float(r8["high"].max()) > asia_high and live_price < asia_high
    swept_low = (not r8.empty) and float(r8["low"].min()) < asia_low and live_price > asia_low
    if swept_high:
        sweep_label = f"ASIA HIGH (${int(round(asia_high))}) SWEPT"
        pa_signal = f"Swept Asian High (${asia_high}) BSL & displaced back inside range"
    elif swept_low:
        sweep_label = f"ASIA LOW (${int(round(asia_low))}) SWEPT"
        pa_signal = f"Swept Asian Low (${asia_low}) SSL & reclaimed internal structure"
    elif eqh_pool and abs(eqh_pool - live_price) <= atr_m15 * 1.4:
        sweep_label = f"EQH POOL AT ${int(round(eqh_pool))}"
        pa_signal = f"Price magnetizing toward Equal Highs (${eqh_pool}) buy-side liquidity"
    elif eql_pool and abs(eql_pool - live_price) <= atr_m15 * 1.4:
        sweep_label = f"EQL POOL AT ${int(round(eql_pool))}"
        pa_signal = f"Price magnetizing toward Equal Lows (${eql_pool}) sell-side liquidity"
    elif live_price >= equilibrium:
        sweep_label = "PREMIUM LIQUIDITY"
        pa_signal = f"Trading in Premium above ${equilibrium} 50% equilibrium"
    else:
        sweep_label = "DISCOUNT LIQUIDITY"
        pa_signal = f"Trading in Discount below ${equilibrium} 50% equilibrium"

    ema20 = round(float(df_m15["close"].ewm(span=20, adjust=False).mean().iloc[-1]), 2)
    ema50 = round(float(df_m15["close"].ewm(span=50, adjust=False).mean().iloc[-1]), 2)
    dxy_start = float(next(iter(df_dxy["close"])))
    dxy_chg = round(((dxy_now - dxy_start) / dxy_start) * 100.0, 2)
    dxy_bias = f"{dxy_now} ({'+' if dxy_chg >= 0 else ''}{dxy_chg}%)"
    if dxy_stale:
        dxy_bias = "n/a (feed stale)"  # never show unreliable DXY to viewers or the LLM

    score = 50
    score += 15 if h1_dir == "BULLISH" else (-15 if h1_dir == "BEARISH" else 0)
    score += 15 if struct_dir == "BULLISH" else (-15 if struct_dir == "BEARISH" else 0)
    score += 10 if ema20 > ema50 else -10
    if not dxy_stale:  # stale DXY candles must not move the bias
        score += 10 if dxy_chg < -0.05 else (-10 if dxy_chg > 0.05 else 0)
    if fvg:
        score += 5 if fvg["type"] == "BULLISH" else -5

    score = max(0, min(100, int(score)))
    if score >= 60:
        bias_label, is_bull = "BULLISH BIAS", True
    elif score <= 40:
        bias_label, is_bull = "BEARISH BIAS", False
    else:
        bias_label = "RANGE SETUP"
        is_bull = score >= 50

    watch_low = dem_low if is_bull else sup_low
    watch_high = dem_high if is_bull else sup_high
    m5_exec = analyze_m5_execution(
        df_m5, live_price, is_bull, watch_low, watch_high, proximity=atr_m15 * 0.5
    )
    ote_zone = f"${bull_ote_low} - ${bull_ote_high}" if is_bull else f"${bear_ote_low} - ${bear_ote_high}"
    invalidation = round(dem_low - max(atr_m15 * 0.6, 2.5), 2) if is_bull else round(sup_high + max(atr_m15 * 0.6, 2.5), 2)

    next_bull_low = round(sup_high + max(atr_m15 * 1.1, 6.0), 2)
    next_bull_high = round(next_bull_low + max(atr_m15 * 0.8, 5.0), 2)
    next_bear_high = round(dem_low - max(atr_m15 * 1.1, 6.0), 2)
    next_bear_low = round(next_bear_high - max(atr_m15 * 0.8, 5.0), 2)

    entry_p = round((watch_low + watch_high) / 2.0, 2)
    tp_p = round(sup_low if is_bull else dem_high, 2)
    risk_pts = max(abs(entry_p - invalidation), 1.5)
    min_move = risk_pts * 2.5
    tp_basis = "STRUCTURE"  # TP sits on a real opposing zone
    if (is_bull and tp_p <= entry_p) or (not is_bull and tp_p >= entry_p) or abs(tp_p - entry_p) < min_move:
        tp_basis = "RR-PROJECTED"  # no structural target gives 1:2.5, so TP is projected
        tp_p = round(entry_p + min_move, 2) if is_bull else round(entry_p - min_move, 2)
    rr_ratio = round(abs(tp_p - entry_p) / risk_pts, 1)

    last_bar_range = round(float(df_m15["high"].iloc[-1] - df_m15["low"].iloc[-1]), 2)
    volatility_alert = last_bar_range >= (atr_m15 * 1.8) or abs(pct_change) >= 1.25

    return {
        "is_weekend": False,
        "exported_utc": exported_utc,
        "mt5_age_mins": mt5_age_mins,
        "live_price": live_price,
        "gold_ask": gold_ask,
        "dxy_stale": dxy_stale,
        "dxy_lag_mins": dxy_lag_mins,
        "zones_synthetic": zones_synthetic,
        "price_in_zone": m5_exec["price_in_zone"],
        "pct_change": pct_change,
        "atr_m15": round(atr_m15, 2),
        "volatility_alert": volatility_alert,
        "h1_structure": h1_struct_tag,
        "structure_tag": structure_tag,
        "struct_dir": struct_dir,
        "m5_structure": m5_exec["m5_structure"],
        "m5_confirmed": m5_exec["m5_confirmed"],
        "m5_status": m5_exec["m5_status"],
        "m5_fvg": m5_exec["m5_fvg"],
        "pdh": pdh,
        "pdl": pdl,
        "asia_high": asia_high,
        "asia_low": asia_low,
        "eqh_pool": eqh_pool,
        "eql_pool": eql_pool,
        "ote_zone": ote_zone,
        "sweep_label": sweep_label,
        "strong_high": sup_high,
        "strong_low": dem_low,
        "equilibrium": equilibrium,
        "supply_zone": f"${sup_low} - ${sup_high}",
        "demand_zone": f"${dem_low} - ${dem_high}",
        "supply_low": sup_low,
        "supply_high": sup_high,
        "demand_low": dem_low,
        "demand_high": dem_high,
        "watch_low": watch_low,
        "watch_high": watch_high,
        "invalidation": invalidation,
        "trade_setup": {
            "direction": "LONG" if is_bull else "SHORT",
            "entry": entry_p,
            "sl": invalidation,
            "tp": tp_p,
            "rr": rr_ratio,
            "tp_basis": tp_basis,
        },
        "fvg": fvg,
        "bull_tp1": next_bull_low,
        "bull_tp2": next_bull_high,
        "next_supply_zone": f"${next_bull_low} - ${next_bull_high}",
        "bear_tp1": next_bear_high,
        "bear_tp2": next_bear_low,
        "next_demand_zone": f"${next_bear_low} - ${next_bear_high}",
        "pa_signal": pa_signal,
        "dxy_now": dxy_now,
        "dxy_bias": dxy_bias,
        "bias_label": bias_label,
        "bias_score": score,
    }
