"""Analyze daily OHLCV data with the book's moving-average and price-volume rules.

Input: a CSV containing date, open, high, low, close, volume. Chinese headers
日期/开盘/最高/最低/收盘/成交量 are also accepted. Use one consistent adjusted
price series (normally forward-adjusted) and do not mix adjusted and raw prices.
Output: JSON evidence, not a buy/sell instruction.
"""

import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

COLUMN_MAP = {
    "日期": "date", "交易日期": "date", "时间": "date",
    "开盘": "open", "开盘价": "open",
    "最高": "high", "最高价": "high",
    "最低": "low", "最低价": "low",
    "收盘": "close", "收盘价": "close",
    "成交量": "volume", "成交额": "amount",
}
REQUIRED = ["date", "open", "high", "low", "close", "volume"]


def number(value, digits=4):
    if value is None or pd.isna(value) or not math.isfinite(float(value)):
        return None
    return round(float(value), digits)


def load_data(path):
    df = pd.read_csv(path)
    df = df.rename(columns={c: COLUMN_MAP.get(c.strip(), c.strip().lower()) for c in df.columns})
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(missing))
    df["date"] = pd.to_datetime(df["date"], errors="raise")
    if df["date"].duplicated().any():
        raise ValueError("Duplicate trading dates found; keep one row per date")
    for col in ["open", "high", "low", "close", "volume"]:
        df[col] = pd.to_numeric(df[col], errors="raise")
    df = df.sort_values("date").reset_index(drop=True)
    if len(df) < 30:
        raise ValueError("At least 30 daily rows are required; 100 or more are recommended")
    if (df[["open", "high", "low", "close"]] <= 0).any().any() or (df["volume"] < 0).any():
        raise ValueError("Prices must be positive and volume must be non-negative")
    if (df["high"] < df[["open", "close", "low"]].max(axis=1)).any():
        raise ValueError("Invalid OHLC rows: high is below open/close/low")
    if (df["low"] > df[["open", "close", "high"]].min(axis=1)).any():
        raise ValueError("Invalid OHLC rows: low is above open/close/high")
    return df


def add_indicators(df):
    for window in (5, 10, 20, 30, 60, 75, 120):
        df[f"ma{window}"] = df["close"].rolling(window).mean()
    df["vol_ma20_prev"] = df["volume"].shift(1).rolling(20).mean()
    df["vol_ratio20"] = df["volume"] / df["vol_ma20_prev"].replace(0, np.nan)
    df["pct_change"] = df["close"].pct_change() * 100
    df["prev_high20"] = df["high"].shift(1).rolling(20).max()
    df["prev_low20"] = df["low"].shift(1).rolling(20).min()
    df["prev_high60"] = df["high"].shift(1).rolling(60).max()
    df["low10"] = df["low"].rolling(10).min()
    df["ma20_slope5"] = (df["ma20"] / df["ma20"].shift(5) - 1) * 100
    df["ma75_slope5"] = (df["ma75"] / df["ma75"].shift(5) - 1) * 100
    df["cross_5_20_up"] = (df["ma5"] > df["ma20"]) & (df["ma5"].shift(1) <= df["ma20"].shift(1))
    df["cross_5_20_down"] = (df["ma5"] < df["ma20"]) & (df["ma5"].shift(1) >= df["ma20"].shift(1))
    return df


def classify_trend(row):
    if any(pd.isna(row[c]) for c in ["ma5", "ma10", "ma20", "ma20_slope5"]):
        return "数据不足"
    if abs(row["ma20_slope5"]) < 0.10:
        return "20日线附近震荡"
    if row["close"] > row["ma20"] and row["ma20_slope5"] > 0 and row["ma5"] >= row["ma10"]:
        return "上升趋势"
    if row["close"] < row["ma20"] and row["ma20_slope5"] < 0 and row["ma5"] <= row["ma10"]:
        return "下降趋势"
    if row["close"] >= row["ma20"] and row["ma20_slope5"] > 0:
        return "上升途中的分歧或回踩"
    if row["close"] <= row["ma20"] and row["ma20_slope5"] < 0:
        return "下降途中的反抽或弱势整理"
    return "趋势转换观察期"


def latest_evidence(df):
    row = df.iloc[-1]
    prev = df.iloc[-2]
    day_range = row["high"] - row["low"]
    upper_shadow = (row["high"] - max(row["open"], row["close"])) / day_range if day_range else 0
    lower_shadow = (min(row["open"], row["close"]) - row["low"]) / day_range if day_range else 0
    close_position = (row["close"] - row["low"]) / day_range if day_range else 0.5
    prior60_drawdown = (row["close"] / row["prev_high60"] - 1) * 100 if row["prev_high60"] else None

    signals = []
    def add(code, condition, evidence):
        if bool(condition):
            signals.append({"code": code, "evidence": evidence})

    add("ma20_rising", row["ma20_slope5"] > 0, f"20日线近5日变化 {number(row['ma20_slope5'])}%")
    add("ma75_rising", pd.notna(row["ma75_slope5"]) and row["ma75_slope5"] > 0, f"75日线近5日变化 {number(row['ma75_slope5'])}%")
    add("golden_cross_5_20", row["cross_5_20_up"], "5日线上穿20日线")
    add("golden_cross_5_20_valid_context", row["cross_5_20_up"] and row["ma20"] >= prev["ma20"], "金叉且20日线走平或向上；仍需次日收阳并高于金叉日收盘")
    add("confirmed_520_golden_cross", prev["cross_5_20_up"] and row["ma20"] >= prev["ma20"] and row["close"] > row["open"] and row["close"] > prev["close"], "次日收阳且收盘高于金叉日，20日线未向下")
    add("death_cross_5_20", row["cross_5_20_down"], "5日线下穿20日线")
    cross_5_10_up = row["ma5"] > row["ma10"] and prev["ma5"] <= prev["ma10"]
    carp_jump = row["low"] > prev["high"] and row["close"] > row["ma30"] and row["ma30"] >= prev["ma30"] and cross_5_10_up and row["vol_ratio20"] >= 2.5
    add("carp_jump_dragon_gate_candidate", carp_jump, "向上缺口、5/10日金叉、收上30日线且20日量能比>=2.5；仍须核对低位缠绕、真实量比与次日承接")
    add("breakout_20d_high", row["close"] > row["prev_high20"], f"收盘突破前20日最高价 {number(row['prev_high20'])}")
    add("volume_expansion", row["vol_ratio20"] >= 1.5, f"量能为此前20日均量 {number(row['vol_ratio20'])} 倍")
    add("moderate_volume_breakout", row["close"] > row["prev_high20"] and 1.5 <= row["vol_ratio20"] <= 2.5 and close_position >= 0.7, "放量突破且收盘靠近日内高位")
    add("box_breakout_candidate", row["close"] > row["prev_high20"] and row["vol_ratio20"] >= 2.0 and close_position >= 0.7, "突破前20日高点且量能>=2倍；仍须核对横盘缩量、箱体下沿/60日线和次日回踩")
    add("shrink_volume_pullback", row["close"] >= row["ma20"] and row["low"] <= max(row["ma10"], row["ma20"]) and row["vol_ratio20"] < 0.8, "回踩10/20日线区域且量能低于此前20日均量0.8倍")
    bullish_engulfing = row["close"] > row["open"] and prev["close"] < prev["open"] and row["close"] >= prev["open"] and row["open"] <= prev["close"]
    near_ma20_or_60 = (row["low"] <= row["ma20"] and row["close"] >= row["ma20"]) or (row["low"] <= row["ma60"] and row["close"] >= row["ma60"])
    add("ma_pullback_bullish_engulfing_candidate", bullish_engulfing and near_ma20_or_60 and row["volume"] > prev["volume"], "20/60日线附近放量阳包阴；仍须核对前期上升趋势、此前缩量回调和60/120日多头结构")
    add("high_volume_stall", row["vol_ratio20"] >= 1.5 and abs(row["pct_change"]) < 1.0, "放量但当日涨幅绝对值不足1%")
    add("long_upper_shadow", upper_shadow >= 0.5, f"上影线占全日振幅 {number(upper_shadow * 100)}%")
    add("long_lower_shadow", lower_shadow >= 0.5, f"下影线占全日振幅 {number(lower_shadow * 100)}%")
    b_point_prerequisites = (
        pd.notna(prior60_drawdown) and -30 <= prior60_drawdown <= -15
        and pd.notna(row["vol_ratio20"]) and row["vol_ratio20"] < 0.8
        and (row["close"] >= row["open"] or lower_shadow >= 0.5)
    )
    add("b_point_daily_prerequisites", b_point_prerequisites, "回撤15%～30%、缩量且日线出现止跌迹象；仍须人工确认支撑、分时承接和次日反包")
    add("break_below_ma20", row["close"] < row["ma20"] and prev["close"] >= prev["ma20"], "收盘价由此前20日线上方转至下方")
    add("weak_close", close_position <= 0.25, f"收盘位于全日振幅下方 {number(close_position * 100)}% 区域")

    warnings = []
    if len(df) < 65:
        warnings.append("不足65个交易日，60日线不可用或不可靠")
    if len(df) < 80:
        warnings.append("不足80个交易日，75日线及其斜率不可靠")
    if len(df) < 125:
        warnings.append("不足125个交易日，120日线不可用或不可靠")
    if pd.isna(row["vol_ratio20"]):
        warnings.append("此前20日平均量不可用，量能信号需人工复核")
    if day_range == 0:
        warnings.append("当日最高价等于最低价，影线与收盘位置指标不可用")
    return row, signals, warnings, upper_shadow, lower_shadow, close_position, prior60_drawdown


def analyze(df):
    df = add_indicators(df.copy())
    row, signals, warnings, upper_shadow, lower_shadow, close_position, prior60_drawdown = latest_evidence(df)
    latest = {
        "date": row["date"].strftime("%Y-%m-%d"),
        "close": number(row["close"]),
        "pct_change": number(row["pct_change"]),
        "ma5": number(row["ma5"]), "ma10": number(row["ma10"]),
        "ma20": number(row["ma20"]), "ma30": number(row["ma30"]),
        "ma60": number(row["ma60"]), "ma75": number(row["ma75"]), "ma120": number(row["ma120"]),
        "ma20_slope_5d_pct": number(row["ma20_slope5"]),
        "ma75_slope_5d_pct": number(row["ma75_slope5"]),
        "volume_ratio_20d": number(row["vol_ratio20"]),
        "prior_20d_high": number(row["prev_high20"]),
        "prior_20d_low": number(row["prev_low20"]),
        "prior_20d_range_pct": number((row["prev_high20"] / row["prev_low20"] - 1) * 100),
        "recent_10d_low": number(row["low10"]),
        "drawdown_from_prior_60d_high_pct": number(prior60_drawdown),
        "upper_shadow_share_pct": number(upper_shadow * 100),
        "lower_shadow_share_pct": number(lower_shadow * 100),
        "close_position_in_day_pct": number(close_position * 100),
    }
    anchors = {
        "ma5": number(row["ma5"]), "ma10": number(row["ma10"]),
        "ma20": number(row["ma20"]), "ma30": number(row["ma30"]),
        "ma60": number(row["ma60"]), "recent_10d_low": number(row["low10"]),
    }
    return {
        "trend_state": classify_trend(row),
        "latest": latest,
        "matched_signals": signals,
        "reference_anchors_not_auto_stops": anchors,
        "data_quality": {"rows": len(df), "warnings": warnings},
        "calculation_assumptions": {
            "book_thresholds": "温和放量1.5～2.5倍；B点回撤15%～30%",
            "script_heuristics": "20日线5日斜率绝对值<0.10%视为震荡；缩量<此前20日均量0.8倍；长影线>=全日振幅50%；鲤鱼跃龙门以20日量能比>=2.5近似筛选（不等于书中盘中量比）；这些仅用于筛选，不是书中完整定义",
        },
        "interpretation_note": "信号只描述技术状态；仍须核对情绪周期、主线板块、个股地位、公告与大盘环境。锚点不是自动止损指令。",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", help="Daily OHLCV CSV")
    parser.add_argument("-o", "--output", help="Write JSON to this path")
    args = parser.parse_args()
    result = analyze(load_data(args.csv))
    text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
