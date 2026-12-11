#!/usr/bin/env python3
"""Run the RangeFuel range-only feasibility experiments.

The primary analysis deliberately does not use moving averages or entry
signals. It evaluates historical range predictability, developing-range
exhaustion, directional projected-boundary usefulness, and fixed versus
rolling range references. The optional crossover experiment is gated behind
independent range evidence and is never used for the feasibility decision.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any, Iterable

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
RESULTS_DIR = DATA_DIR / "results"
CHARTS_DIR = RESULTS_DIR / "charts"

TIMEFRAMES = {"1h": "1h", "4h": "4h", "1D": "1D"}
EXHAUSTION_TIMEFRAMES = ("4h", "1D")
UNAVAILABLE_LOWER_TIMEFRAMES = ("15m", "30m")
LOOKBACK_DAYS = (3, 7, 14)
REFERENCES = ("3d", "7d", "14d", "min", "max")
THRESHOLDS = (30, 50, 70, 80, 90, 100, 120)
PULLBACKS = (0.10, 0.20, 0.30)
EXHAUSTION_HORIZON_HOURS = 24.0
RNG = np.random.default_rng(20261211)


def load_manifest() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    manifest = json.loads((DATA_DIR / "retrieval_manifest.json").read_text())
    assets = [row for row in manifest.get("assets", []) if row.get("rows_ohlc", 0) > 0 and row.get("data_path")]
    return assets, manifest


def load_asset(asset: dict[str, Any]) -> pd.DataFrame:
    frame = pd.read_csv(PROJECT_ROOT / asset["data_path"])
    frame["timestamp"] = pd.to_datetime(frame["timestamp"], utc=True)
    for column in ("open", "high", "low", "close", "volume"):
        if column not in frame:
            frame[column] = np.nan
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame = frame.dropna(subset=["timestamp", "open", "high", "low", "close"])
    frame = frame[(frame[["open", "high", "low", "close"]] > 0).all(axis=1)]
    return frame.drop_duplicates("timestamp", keep="last").sort_values("timestamp").reset_index(drop=True)


def cutoff_for(frame: pd.DataFrame) -> pd.Timestamp:
    values = frame["timestamp"].sort_values().reset_index(drop=True)
    return values.iloc[max(0, int(math.floor(len(values) * 0.70)) - 1)]


def split_label(timestamp: pd.Timestamp, cutoff: pd.Timestamp) -> str:
    return "exploration" if timestamp <= cutoff else "validation"


def timeframe_hours(timeframe: str) -> float:
    return {"1h": 1.0, "4h": 4.0, "1D": 24.0}[timeframe]


def resample_bars(source: pd.DataFrame, timeframe: str) -> pd.DataFrame:
    indexed = source.set_index("timestamp")
    periods_per_bar = max(1, int(round(timeframe_hours(timeframe))))
    bars = indexed.resample(TIMEFRAMES[timeframe], label="left", closed="left").agg(
        open=("open", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        volume=("volume", lambda values: values.sum(min_count=1)),
        source_rows=("close", "count"),
    )
    bars = bars.dropna(subset=["open", "high", "low", "close"])
    # Fixed ranges and their historical references use complete source bars;
    # partial first/last buckets are not treated as full sessions.
    bars = bars[bars["source_rows"] >= periods_per_bar].reset_index()
    bars["range"] = bars["high"] - bars["low"]
    previous_close = bars["close"].shift(1)
    bars["true_range"] = pd.concat(
        [
            bars["high"] - bars["low"],
            (bars["high"] - previous_close).abs(),
            (bars["low"] - previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    bars["return_pct"] = bars["close"].pct_change() * 100.0
    periods_per_day = max(1, int(round(24.0 / timeframe_hours(timeframe))))
    for days in LOOKBACK_DAYS:
        periods = days * periods_per_day
        bars[f"avg_range_{days}d"] = bars["range"].shift(1).rolling(periods, min_periods=periods).mean()
        bars[f"atr_{days}d"] = bars["true_range"].shift(1).rolling(periods, min_periods=periods).mean()
    average_columns = [f"avg_range_{days}d" for days in LOOKBACK_DAYS]
    bars["avg_range_min"] = bars[average_columns].min(axis=1, skipna=False)
    bars["avg_range_max"] = bars[average_columns].max(axis=1, skipna=False)
    return bars


def add_recent_volatility(source: pd.DataFrame, cutoff: pd.Timestamp) -> pd.DataFrame:
    frame = source.copy()
    rolling_high = frame["high"].shift(1).rolling(24, min_periods=24).max()
    rolling_low = frame["low"].shift(1).rolling(24, min_periods=24).min()
    frame["recent_24h_range"] = rolling_high - rolling_low
    frame["recent_volatility_pct"] = frame["recent_24h_range"] / frame["close"] * 100.0
    training = frame.loc[(frame["timestamp"] <= cutoff) & frame["recent_volatility_pct"].notna(), "recent_volatility_pct"]
    if len(training) >= 10:
        q1, q2 = training.quantile([1 / 3, 2 / 3]).tolist()
    else:
        q1 = q2 = np.nan
    values = frame["recent_volatility_pct"]
    frame["volatility_bucket"] = np.select([values <= q1, values <= q2], ["low", "medium"], default="high")
    frame.loc[values.isna() | ~np.isfinite(values), "volatility_bucket"] = "unknown"
    return frame


def robust_spike_rate(frame: pd.DataFrame) -> float:
    returns = frame["close"].pct_change().abs().dropna() * 100.0
    if returns.empty:
        return float("nan")
    median = float(returns.median())
    mad = float((returns - median).abs().median())
    threshold = max(5.0, median + 10.0 * mad)
    return float((returns > threshold).mean() * 100.0)


def data_quality_row(asset: dict[str, Any], source: pd.DataFrame) -> dict[str, Any]:
    deltas = source["timestamp"].diff().dropna().dt.total_seconds() / 3600.0
    expected = ((source["timestamp"].iloc[-1] - source["timestamp"].iloc[0]).total_seconds() / 3600.0) + 1.0
    return {
        "asset": asset["label"],
        "asset_id": asset["asset_id"],
        "category": asset.get("category", "crypto"),
        "source": asset.get("source", "coin"),
        "start_utc": source["timestamp"].iloc[0].isoformat(),
        "end_utc": source["timestamp"].iloc[-1].isoformat(),
        "rows": len(source),
        "expected_hourly_rows": round(expected, 2),
        "completeness_pct": round(len(source) / expected * 100.0, 3) if expected else np.nan,
        "median_spacing_hours": round(float(deltas.median()), 3) if not deltas.empty else np.nan,
        "max_gap_hours": round(float(deltas.max()), 3) if not deltas.empty else np.nan,
        "volume_available_pct": round(float(source["volume"].notna().mean() * 100.0), 3),
        "median_reported_volume": float(source["volume"].median()) if source["volume"].notna().any() else np.nan,
        "extreme_spike_frequency_pct": round(robust_spike_rate(source), 4),
    }


def market_chart_quality(asset: dict[str, Any]) -> dict[str, Any]:
    if asset.get("source") != "coin":
        return {"median_24h_volume_usd": np.nan, "market_chart_rows": 0}
    chart_path = DATA_DIR / "raw" / asset["asset_id"] / "market_chart.csv"
    if not chart_path.exists():
        return {"median_24h_volume_usd": np.nan, "market_chart_rows": 0}
    chart = pd.read_csv(chart_path)
    volume = pd.to_numeric(chart.loc[chart["series"] == "total_volume_24h", "value"], errors="coerce").dropna()
    return {
        "median_24h_volume_usd": float(volume.median()) if not volume.empty else np.nan,
        "market_chart_rows": int(len(chart)),
    }


def reference_column(reference: str) -> str:
    return {"3d": "avg_range_3d", "7d": "avg_range_7d", "14d": "avg_range_14d", "min": "avg_range_min", "max": "avg_range_max"}[reference]


def wilson_interval(successes: int, trials: int, z: float = 1.959963984540054) -> tuple[float, float]:
    if trials <= 0:
        return np.nan, np.nan
    p = successes / trials
    denominator = 1.0 + z * z / trials
    centre = (p + z * z / (2.0 * trials)) / denominator
    margin = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * trials)) / trials) / denominator
    return (centre - margin) * 100.0, (centre + margin) * 100.0


def bootstrap_interval(values: Iterable[float], iterations: int = 1000) -> tuple[float, float]:
    values = np.asarray(list(values), dtype=float)
    values = values[np.isfinite(values)]
    if len(values) < 5:
        return np.nan, np.nan
    samples = RNG.choice(values, size=(iterations, len(values)), replace=True).mean(axis=1)
    return tuple(np.quantile(samples, [0.025, 0.975]).tolist())


def range_consistency(source: pd.DataFrame, asset: dict[str, Any], cutoff: pd.Timestamp, timeframe: str) -> list[dict[str, Any]]:
    bars = resample_bars(source, timeframe)
    results: list[dict[str, Any]] = []
    for reference in REFERENCES:
        column = reference_column(reference)
        valid = bars[bars[column].notna() & (bars[column] > 0) & (bars["close"] > 0)].copy()
        for split, split_frame in [("all", valid), ("exploration", valid[valid["timestamp"] <= cutoff]), ("validation", valid[valid["timestamp"] > cutoff])]:
            if split_frame.empty:
                continue
            split_ratio = split_frame["range"] / split_frame[column]
            split_error = (split_frame["range"] - split_frame[column]).abs() / split_frame[column] * 100.0
            results.append(
                {
                    "asset": asset["label"],
                    "asset_id": asset["asset_id"],
                    "category": asset.get("category", "crypto"),
                    "timeframe": timeframe,
                    "reference": reference,
                    "sample_size": len(split_frame),
                    "exploration_sample": int((split_frame["timestamp"] <= cutoff).sum()),
                    "validation_sample": int((split_frame["timestamp"] > cutoff).sum()),
                    "mean_range_pct_price": float((split_frame["range"] / split_frame["close"] * 100.0).mean()),
                    "median_range_pct_price": float((split_frame["range"] / split_frame["close"] * 100.0).median()),
                    "mean_absolute_forecast_error_pct": float(split_error.mean()),
                    "median_absolute_forecast_error_pct": float(split_error.median()),
                    "forecast_bias_pct": float(((split_frame["range"] - split_frame[column]) / split_frame[column] * 100.0).mean()),
                    "within_70_130_pct": float(((split_ratio >= 0.70) & (split_ratio <= 1.30)).mean() * 100.0),
                    "exceeds_150_pct": float((split_ratio > 1.50).mean() * 100.0),
                    "exceeds_200_pct": float((split_ratio > 2.00).mean() * 100.0),
                    "split": split,
                }
            )
    return results


def elapsed_bucket(position: int, length: int) -> str:
    fraction = position / max(1, length - 1)
    if fraction < 0.25:
        return "0-25%"
    if fraction < 0.50:
        return "25-50%"
    if fraction < 0.75:
        return "50-75%"
    return "75-100%"


def event_metrics(
    source: pd.DataFrame,
    group: pd.DataFrame,
    position: int,
    historical_range: float,
    direction: str,
    threshold_pct: float,
    threshold_label: str,
    sample_type: str,
    asset: dict[str, Any],
    timeframe: str,
    reference: str,
    cutoff: pd.Timestamp,
) -> dict[str, Any] | None:
    if position >= len(group) or not np.isfinite(historical_range) or historical_range <= 0:
        return None
    current = group.iloc[position]
    current_timestamp = current["timestamp"]
    horizon_end = current_timestamp + pd.Timedelta(hours=EXHAUSTION_HORIZON_HOURS)
    future = source[(source["timestamp"] > current_timestamp) & (source["timestamp"] <= horizon_end)].copy()
    if future.empty:
        return None
    current_price = float(current["close"])
    observed_low = float(group.iloc[: position + 1]["low"].min())
    observed_high = float(group.iloc[: position + 1]["high"].max())
    observed_range = observed_high - observed_low
    projected_upper = observed_low + historical_range
    projected_lower = observed_high - historical_range
    long_target_distance = projected_upper - current_price
    short_target_distance = current_price - projected_lower
    target = projected_upper if direction == "long" else projected_lower
    target_distance = long_target_distance if direction == "long" else short_target_distance
    target_eligible = bool(target_distance > 0)
    target_hits = future["high"] >= target if direction == "long" else future["low"] <= target
    target_hit = bool(target_eligible and target_hits.any())
    target_index = int(np.flatnonzero(target_hits.to_numpy())[0]) if target_hit else None
    target_time = float((future.iloc[target_index]["timestamp"] - current_timestamp).total_seconds() / 3600.0) if target_index is not None else np.nan

    if direction == "long":
        favorable = float(future["high"].max() - current_price)
        adverse = float(current_price - future["low"].min())
    else:
        favorable = float(current_price - future["low"].min())
        adverse = float(future["high"].max() - current_price)

    pullback_times: dict[float, float] = {}
    pullback_before_target: dict[float, bool] = {}
    best = current_price
    for index, row in future.reset_index(drop=True).iterrows():
        if direction == "long":
            reached_target = target_eligible and float(row["high"]) >= target
            pullback_seen = lambda fraction: float(row["low"]) <= best - fraction * historical_range
            best = max(best, float(row["high"]))
        else:
            reached_target = target_eligible and float(row["low"]) <= target
            pullback_seen = lambda fraction: float(row["high"]) >= best + fraction * historical_range
            best = min(best, float(row["low"]))
        for pullback in PULLBACKS:
            if pullback in pullback_times:
                continue
            if pullback_seen(pullback):
                pullback_times[pullback] = float((row["timestamp"] - current_timestamp).total_seconds() / 3600.0)
                pullback_before_target[pullback] = target_index is None or index < target_index
        if reached_target and target_index is None:
            target_index = index

    future_high = float(future["high"].max())
    future_low = float(future["low"].min())
    combined_high = max(observed_high, future_high)
    combined_low = min(observed_low, future_low)
    expansion_any = combined_high - combined_low > observed_range + 1e-12
    expansion_10 = combined_high - combined_low >= observed_range + 0.10 * historical_range
    expansion_50 = combined_high - combined_low >= observed_range + 0.50 * historical_range
    recent_volatility = float(current.get("recent_volatility_pct", np.nan))
    values: dict[str, Any] = {
        "asset": asset["label"],
        "asset_id": asset["asset_id"],
        "category": asset.get("category", "crypto"),
        "timeframe": timeframe,
        "reference": reference,
        "event_timestamp": current_timestamp,
        "period_start": group["timestamp"].iloc[0],
        "threshold_pct": threshold_pct,
        "threshold_label": threshold_label,
        "sample_type": sample_type,
        "direction": direction,
        "elapsed_fraction": position / max(1, len(group) - 1),
        "elapsed_bucket": elapsed_bucket(position, len(group)),
        "recent_volatility_pct": recent_volatility,
        "volatility_bucket": current.get("volatility_bucket", "unknown"),
        "historical_avg_range": historical_range,
        "historical_avg_range_pct_price": historical_range / current_price * 100.0,
        "current_price": current_price,
        "observed_high": observed_high,
        "observed_low": observed_low,
        "observed_range": observed_range,
        "range_consumption_pct": observed_range / historical_range * 100.0,
        "remaining_range_allowance": historical_range - observed_range,
        "projected_upper_boundary": projected_upper,
        "projected_lower_boundary": projected_lower,
        "long_target_distance": long_target_distance,
        "short_target_distance": short_target_distance,
        "directional_target_distance": target_distance,
        "target_eligible": target_eligible,
        "target_exhausted": not target_eligible,
        "target_hit": target_hit,
        "target_time_hours": target_time,
        "favorable_move": favorable,
        "favorable_move_pct_price": favorable / current_price * 100.0,
        "favorable_move_pct_range": favorable / historical_range * 100.0,
        "adverse_move": adverse,
        "adverse_move_pct_price": adverse / current_price * 100.0,
        "adverse_move_pct_range": adverse / historical_range * 100.0,
        "range_expansion_any": expansion_any,
        "range_expansion_10pct": expansion_10,
        "range_expansion_50pct": expansion_50,
        "split": split_label(current_timestamp, cutoff),
    }
    for pullback in PULLBACKS:
        suffix = int(pullback * 100)
        values[f"pullback_{suffix}pct"] = pullback in pullback_times
        values[f"pullback_{suffix}pct_before_target"] = pullback_before_target.get(pullback, False)
        values[f"time_to_pullback_{suffix}pct_hours"] = pullback_times.get(pullback, np.nan)
    return values


def range_exhaustion(
    source: pd.DataFrame,
    asset: dict[str, Any],
    cutoff: pd.Timestamp,
    timeframe: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    bars = resample_bars(source, timeframe)
    prior = bars.set_index("timestamp")
    rule = TIMEFRAMES[timeframe]
    grouped = source.groupby(source["timestamp"].dt.floor(rule), sort=True)
    events: list[dict[str, Any]] = []
    baselines: list[dict[str, Any]] = []
    for period_start, raw_group in grouped:
        group = raw_group.reset_index(drop=True)
        if period_start not in prior.index or len(group) < 2:
            continue
        row = prior.loc[period_start]
        for reference in REFERENCES:
            historical_range = row.get(reference_column(reference), np.nan)
            if not np.isfinite(historical_range) or historical_range <= 0:
                continue
            for position in range(len(group) - 1):
                current = group.iloc[position]
                direction = "long" if current["close"] >= current["open"] else "short"
                baseline = event_metrics(source, group, position, float(historical_range), direction, np.nan, "matched_baseline", "baseline", asset, timeframe, reference, cutoff)
                if baseline:
                    baselines.append(baseline)
            running_high = group["high"].cummax()
            running_low = group["low"].cummin()
            consumption = (running_high - running_low) / historical_range * 100.0
            for threshold in THRESHOLDS:
                crossed = consumption >= threshold
                previous = consumption.shift(1, fill_value=0) < threshold
                candidates = np.flatnonzero((crossed & previous).to_numpy())
                if not len(candidates):
                    continue
                position = int(candidates[0])
                current = group.iloc[position]
                direction = "long" if current["close"] >= current["open"] else "short"
                event = event_metrics(source, group, position, float(historical_range), direction, threshold, f"{threshold}%", "threshold_event", asset, timeframe, reference, cutoff)
                if event:
                    events.append(event)
    return events, baselines


def _rate(frame: pd.DataFrame, outcome: str, eligible: str | None = None) -> float:
    if eligible:
        frame = frame[frame[eligible].astype(bool)]
    if frame.empty:
        return np.nan
    return float(frame[outcome].astype(bool).mean() * 100.0)


def summarize_exhaustion(events: pd.DataFrame, baselines: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    if events.empty:
        return pd.DataFrame(), pd.DataFrame()
    control_keys = ["asset", "asset_id", "timeframe", "reference", "direction", "elapsed_bucket", "volatility_bucket", "split"]
    baseline_rows: list[dict[str, Any]] = []
    for keys, group in baselines.groupby(control_keys, dropna=False):
        values = dict(zip(control_keys, keys))
        eligible = group[group["target_eligible"].astype(bool)]
        low, high = wilson_interval(int(eligible["target_hit"].sum()), len(eligible))
        values.update(
            {
                "baseline_events": len(group),
                "baseline_target_eligible": len(eligible),
                "baseline_target_hit_rate_pct": _rate(group, "target_hit", "target_eligible"),
                "baseline_target_hit_ci_low_pct": low,
                "baseline_target_hit_ci_high_pct": high,
                "baseline_pullback_20pct_before_target_pct": _rate(group, "pullback_20pct_before_target", "target_eligible"),
                "baseline_range_expansion_pct": _rate(group, "range_expansion_10pct"),
            }
        )
        baseline_rows.append(values)
    baseline_summary = pd.DataFrame(baseline_rows)
    # Validation events must use baseline rates learned from exploration only.
    # This keeps the outcome comparator out-of-sample even though the event
    # outcomes themselves are measured prospectively after each timestamp.
    exploration_lookup = baseline_summary[baseline_summary["split"] == "exploration"].copy()
    validation_lookup = exploration_lookup.copy()
    if not validation_lookup.empty:
        validation_lookup["split"] = "validation"
    baseline_lookup = pd.concat([exploration_lookup, validation_lookup], ignore_index=True)
    enriched = events.merge(baseline_lookup, on=control_keys, how="left")
    group_keys = ["asset", "asset_id", "category", "timeframe", "reference", "threshold_pct", "threshold_label", "split"]
    rows: list[dict[str, Any]] = []
    for keys, group in enriched.groupby(group_keys, dropna=False):
        values = dict(zip(group_keys, keys))
        eligible = group[group["target_eligible"].astype(bool)]
        target_low, target_high = wilson_interval(int(eligible["target_hit"].sum()), len(eligible))
        deltas = eligible["target_hit"].astype(float) - eligible["baseline_target_hit_rate_pct"].fillna(np.nan) / 100.0
        delta_low, delta_high = bootstrap_interval(deltas.dropna().tolist())
        values.update(
            {
                "events": len(group),
                "target_eligible": len(eligible),
                "target_eligible_pct": float(group["target_eligible"].mean() * 100.0),
                "target_hit_rate_pct": _rate(group, "target_hit", "target_eligible"),
                "target_hit_ci_low_pct": target_low,
                "target_hit_ci_high_pct": target_high,
                "target_exhausted_pct": float((~group["target_eligible"].astype(bool)).mean() * 100.0),
                "pullback_10pct_before_target_pct": _rate(group, "pullback_10pct_before_target", "target_eligible"),
                "pullback_20pct_before_target_pct": _rate(group, "pullback_20pct_before_target", "target_eligible"),
                "pullback_30pct_before_target_pct": _rate(group, "pullback_30pct_before_target", "target_eligible"),
                "favorable_move_pct_price": float(group["favorable_move_pct_price"].mean()),
                "adverse_move_pct_price": float(group["adverse_move_pct_price"].mean()),
                "favorable_move_pct_range": float(group["favorable_move_pct_range"].mean()),
                "adverse_move_pct_range": float(group["adverse_move_pct_range"].mean()),
                "range_expansion_any_pct": float(group["range_expansion_any"].mean() * 100.0),
                "range_expansion_10pct_pct": float(group["range_expansion_10pct"].mean() * 100.0),
                "range_expansion_50pct_pct": float(group["range_expansion_50pct"].mean() * 100.0),
                "median_time_to_target_hours": float(eligible["target_time_hours"].median()) if not eligible["target_time_hours"].dropna().empty else np.nan,
                "median_time_to_pullback_20pct_hours": float(group["time_to_pullback_20pct_hours"].median()) if not group["time_to_pullback_20pct_hours"].dropna().empty else np.nan,
                "matched_baseline_target_hit_rate_pct": float(eligible["baseline_target_hit_rate_pct"].mean()) if not eligible["baseline_target_hit_rate_pct"].dropna().empty else np.nan,
                "delta_target_hit_rate_pp": float(deltas.mean() * 100.0) if not deltas.dropna().empty else np.nan,
                "delta_target_hit_ci_low_pp": float(delta_low * 100.0) if np.isfinite(delta_low) else np.nan,
                "delta_target_hit_ci_high_pp": float(delta_high * 100.0) if np.isfinite(delta_high) else np.nan,
            }
        )
        rows.append(values)
    return pd.DataFrame(rows), baseline_summary


def forward_method_row(
    source: pd.DataFrame,
    asset: dict[str, Any],
    method: str,
    window_label: str,
    horizon_hours: float,
    evaluation_timestamp: pd.Timestamp,
    current_price: float,
    direction: str,
    expected_range: float,
    cutoff: pd.Timestamp,
) -> dict[str, Any] | None:
    future = source[(source["timestamp"] > evaluation_timestamp) & (source["timestamp"] <= evaluation_timestamp + pd.Timedelta(hours=horizon_hours))]
    if future.empty or not np.isfinite(expected_range) or expected_range <= 0:
        return None
    target = current_price + expected_range if direction == "long" else current_price - expected_range
    hits = future["high"] >= target if direction == "long" else future["low"] <= target
    target_hit = bool(hits.any())
    target_time = np.nan
    if target_hit:
        index = hits[hits].index[0]
        target_time = float((future.loc[index, "timestamp"] - evaluation_timestamp).total_seconds() / 3600.0)
    if direction == "long":
        favorable = float(future["high"].max() - current_price)
        adverse = float(current_price - future["low"].min())
    else:
        favorable = float(current_price - future["low"].min())
        adverse = float(future["high"].max() - current_price)
    realized_range = float(future["high"].max() - future["low"].min())
    return {
        "asset": asset["label"],
        "asset_id": asset["asset_id"],
        "category": asset.get("category", "crypto"),
        "method": method,
        "window": window_label,
        "horizon_hours": horizon_hours,
        "evaluation_timestamp": evaluation_timestamp,
        "direction": direction,
        "expected_range": expected_range,
        "current_price": current_price,
        "target_distance": expected_range,
        "target_hit": target_hit,
        "target_time_hours": target_time,
        "favorable_move_pct_expected_range": favorable / expected_range * 100.0,
        "adverse_move_pct_expected_range": adverse / expected_range * 100.0,
        "realized_forward_range": realized_range,
        "absolute_range_forecast_error_pct": abs(realized_range - expected_range) / expected_range * 100.0,
        "split": split_label(evaluation_timestamp, cutoff),
    }


def range_method_comparison(source: pd.DataFrame, asset: dict[str, Any], cutoff: pd.Timestamp) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    supported_windows = {"1h": 1, "4h": 4, "24h": 24}
    for window_label, periods in supported_windows.items():
        rolling_high = source["high"].shift(1).rolling(periods, min_periods=periods).max()
        rolling_low = source["low"].shift(1).rolling(periods, min_periods=periods).min()
        rolling_range = rolling_high - rolling_low
        for index in range(periods, len(source)):
            current = source.iloc[index]
            direction = "long" if current["close"] >= current["open"] else "short"
            row = forward_method_row(source, asset, "rolling_preceding", window_label, float(periods), current["timestamp"], float(current["close"]), direction, float(rolling_range.iloc[index]), cutoff)
            if row:
                rows.append(row)
        fixed_rule = {"1h": "1h", "4h": "4h", "24h": "1D"}[window_label]
        fixed = source.set_index("timestamp").resample(fixed_rule, label="left", closed="left").agg(
            open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"), source_rows=("close", "count")
        ).dropna(subset=["open", "high", "low", "close"]).reset_index()
        fixed["range"] = fixed["high"] - fixed["low"]
        for _, current in fixed[fixed["source_rows"] >= periods].iterrows():
            evaluation_timestamp = current["timestamp"] + pd.Timedelta(hours=periods)
            direction = "long" if current["close"] >= current["open"] else "short"
            row = forward_method_row(source, asset, "fixed_completed_candle", window_label, float(periods), evaluation_timestamp, float(current["close"]), direction, float(current["range"]), cutoff)
            if row:
                rows.append(row)
    return rows


def summarize_methods(methods: pd.DataFrame) -> pd.DataFrame:
    if methods.empty:
        return pd.DataFrame()
    rows: list[dict[str, Any]] = []
    keys = ["asset", "asset_id", "category", "method", "window", "horizon_hours", "split"]
    for values, group in methods.groupby(keys, dropna=False):
        row = dict(zip(keys, values))
        low, high = wilson_interval(int(group["target_hit"].sum()), len(group))
        row.update(
            {
                "sample_size": len(group),
                "target_hit_rate_pct": float(group["target_hit"].mean() * 100.0),
                "target_hit_ci_low_pct": low,
                "target_hit_ci_high_pct": high,
                "mean_favorable_move_pct_expected_range": float(group["favorable_move_pct_expected_range"].mean()),
                "mean_adverse_move_pct_expected_range": float(group["adverse_move_pct_expected_range"].mean()),
                "mean_absolute_range_forecast_error_pct": float(group["absolute_range_forecast_error_pct"].mean()),
                "median_time_to_target_hours": float(group["target_time_hours"].median()) if not group["target_time_hours"].dropna().empty else np.nan,
            }
        )
        rows.append(row)
    return pd.DataFrame(rows)


def reference_usefulness(consistency: pd.DataFrame, exhaustion: pd.DataFrame) -> pd.DataFrame:
    if exhaustion.empty:
        return pd.DataFrame()
    validation = exhaustion[(exhaustion["split"] == "validation") & exhaustion["threshold_pct"].isin([70, 80, 90, 100, 120])]
    if validation.empty:
        return pd.DataFrame()
    rows = []
    for reference, group in validation.groupby("reference"):
        robust = group[(group["target_eligible"] >= 20) & (group["delta_target_hit_ci_low_pp"] > 0)]
        consistency_group = consistency[(consistency["split"] == "validation") & (consistency["reference"] == reference)]
        weights = group["target_eligible"].fillna(0)
        rows.append(
            {
                "reference": reference,
                "validation_event_rows": int(group["events"].sum()),
                "mean_target_hit_rate_pct": float(np.average(group["target_hit_rate_pct"].fillna(0), weights=weights)) if weights.sum() else np.nan,
                "mean_matched_baseline_target_hit_rate_pct": float(group["matched_baseline_target_hit_rate_pct"].mean()),
                "mean_delta_target_hit_rate_pp": float(group["delta_target_hit_rate_pp"].mean()),
                "best_delta_ci_low_pp": float(group["delta_target_hit_ci_low_pp"].max()),
                "robust_positive_cells": len(robust),
                "mean_range_forecast_error_pct": float(consistency_group["mean_absolute_forecast_error_pct"].mean()) if not consistency_group.empty else np.nan,
                "mean_within_70_130_pct": float(consistency_group["within_70_130_pct"].mean()) if not consistency_group.empty else np.nan,
            }
        )
    return pd.DataFrame(rows).sort_values(["robust_positive_cells", "mean_delta_target_hit_rate_pp"], ascending=False)


def independent_range_gate(exhaustion_summary: pd.DataFrame) -> tuple[bool, str]:
    if exhaustion_summary.empty:
        return False, "No independent exhaustion observations were available."
    validation = exhaustion_summary[(exhaustion_summary["split"] == "validation") & exhaustion_summary["threshold_pct"].isin([70, 80, 90, 100, 120])]
    robust = validation[(validation["target_eligible"] >= 30) & (validation["delta_target_hit_ci_low_pp"] > 0)]
    assets = robust["asset"].nunique()
    if assets >= 2:
        return True, f"{assets} assets have at least one validation cell with 30+ eligible events and a positive bootstrap lower confidence bound."
    return False, "The validation cells do not show robust positive matched-baseline evidence across at least two assets."


def lwma(series: pd.Series, period: int = 5) -> pd.Series:
    weights = np.arange(1, period + 1, dtype=float)
    return series.rolling(period, min_periods=period).apply(lambda values: float(np.dot(values, weights) / weights.sum()), raw=True)


def optional_lwma_sma_backtest(source: pd.DataFrame, asset: dict[str, Any], timeframe: str, cutoff: pd.Timestamp) -> list[dict[str, Any]]:
    """Optional only: a 5-LWMA/5-SMA crossover paired with a range target."""
    bars = resample_bars(source, timeframe)
    bars["lwma5"] = lwma(bars["close"], 5)
    bars["sma5"] = bars["close"].rolling(5, min_periods=5).mean()
    records: list[dict[str, Any]] = []
    for index in range(1, len(bars) - 1):
        previous = bars.iloc[index - 1]
        signal = bars.iloc[index]
        if not np.isfinite(signal["lwma5"]) or not np.isfinite(signal["sma5"]):
            continue
        long_cross = signal["lwma5"] > signal["sma5"] and previous["lwma5"] <= previous["sma5"]
        short_cross = signal["lwma5"] < signal["sma5"] and previous["lwma5"] >= previous["sma5"]
        if not (long_cross or short_cross) or not np.isfinite(signal["avg_range_min"]):
            continue
        direction = "long" if long_cross else "short"
        entry = float(bars.iloc[index + 1]["open"])
        risk = float(signal["avg_range_min"])
        target = entry + risk if direction == "long" else entry - risk
        stop = entry - risk if direction == "long" else entry + risk
        exit_price = float(bars.iloc[-1]["close"])
        exit_timestamp = bars.iloc[-1]["timestamp"]
        reason = "end_of_data"
        for forward_index in range(index + 1, len(bars)):
            row = bars.iloc[forward_index]
            stop_hit = row["low"] <= stop if direction == "long" else row["high"] >= stop
            target_hit = row["high"] >= target if direction == "long" else row["low"] <= target
            if stop_hit:
                exit_price, exit_timestamp, reason = stop, row["timestamp"], "stop"
                break
            if target_hit:
                exit_price, exit_timestamp, reason = target, row["timestamp"], "target"
                break
        gross = (exit_price - entry) / entry * 100.0 if direction == "long" else (entry - exit_price) / entry * 100.0
        records.append(
            {
                "asset": asset["label"],
                "asset_id": asset["asset_id"],
                "timeframe": timeframe,
                "entry_timestamp": bars.iloc[index + 1]["timestamp"],
                "exit_timestamp": exit_timestamp,
                "direction": direction,
                "entry_price": entry,
                "exit_price": exit_price,
                "exit_reason": reason,
                "net_pnl_pct_before_costs": gross,
                "split": split_label(signal["timestamp"], cutoff),
            }
        )
    return records


def summarize_optional_trades(records: pd.DataFrame, fee_bps: float, slippage_bps: float) -> pd.DataFrame:
    if records.empty:
        return pd.DataFrame([{"status": "not_run_or_no_signals", "reason": "No optional crossover records were produced.", "fee_bps": fee_bps, "slippage_bps": slippage_bps}])
    rows = []
    for keys, group in records.groupby(["asset", "asset_id", "timeframe", "split"], dropna=False):
        pnl = group["net_pnl_pct_before_costs"].astype(float)
        cost_pct = 2.0 * (fee_bps + slippage_bps) / 100.0
        net = pnl - cost_pct
        rows.append(
            {
                "status": "run",
                "asset": keys[0],
                "asset_id": keys[1],
                "timeframe": keys[2],
                "split": keys[3],
                "trades": len(group),
                "win_rate_pct": float((net > 0).mean() * 100.0),
                "mean_net_pnl_pct": float(net.mean()),
                "net_pnl_sum_pct": float(net.sum()),
                "fee_bps": fee_bps,
                "slippage_bps": slippage_bps,
                "method": "5-period LWMA / 5-period SMA crossover; optional only",
            }
        )
    return pd.DataFrame(rows)


def make_charts(consistency: pd.DataFrame, exhaustion: pd.DataFrame, methods: pd.DataFrame) -> None:
    CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    if not consistency.empty:
        frame = consistency[consistency["split"] == "validation"]
        if not frame.empty:
            pivot = frame.pivot_table(index="reference", columns="timeframe", values="mean_absolute_forecast_error_pct", aggfunc="mean")
            pivot.plot(kind="bar", figsize=(10, 5), title="Validation range forecast error by reference")
            plt.ylabel("Mean absolute error (%)")
            plt.tight_layout()
            plt.savefig(CHARTS_DIR / "range_predictability_validation.png", dpi=150)
            plt.close()
    if not exhaustion.empty:
        frame = exhaustion[(exhaustion["split"] == "validation") & exhaustion["threshold_pct"].isin([70, 90, 100, 120])]
        if not frame.empty:
            pivot = frame.pivot_table(index="threshold_pct", columns="reference", values="delta_target_hit_rate_pp", aggfunc="mean")
            pivot.plot(marker="o", figsize=(10, 5), title="Matched-baseline target-hit delta")
            plt.axhline(0, color="black", linewidth=0.8)
            plt.xlabel("Range consumption threshold (%)")
            plt.ylabel("Target-hit delta (percentage points)")
            plt.tight_layout()
            plt.savefig(CHARTS_DIR / "range_exhaustion_validation.png", dpi=150)
            plt.close()
    if not methods.empty:
        frame = methods[methods["split"] == "validation"]
        if not frame.empty:
            pivot = frame.pivot_table(index="window", columns="method", values="target_hit_rate_pct", aggfunc="mean")
            pivot.plot(kind="bar", figsize=(10, 5), title="Fixed versus rolling directional target-hit rate")
            plt.ylabel("Target-hit rate (%)")
            plt.tight_layout()
            plt.savefig(CHARTS_DIR / "fixed_vs_rolling_validation.png", dpi=150)
            plt.close()


def read_granularity_probe() -> tuple[pd.DataFrame, pd.DataFrame]:
    path = DATA_DIR / "granularity_probe.json"
    if not path.exists():
        return pd.DataFrame(), pd.DataFrame()
    payload = json.loads(path.read_text())
    return pd.DataFrame(payload.get("discovery", [])), pd.DataFrame(payload.get("probes", []))


def table(frame: pd.DataFrame, columns: list[str], rows: int = 20) -> str:
    if frame.empty:
        return "No rows were produced."
    selected = frame[[column for column in columns if column in frame.columns]].head(rows)
    return selected.to_markdown(index=False)


def write_report(
    assets: list[dict[str, Any]],
    manifest: dict[str, Any],
    quality: pd.DataFrame,
    consistency: pd.DataFrame,
    exhaustion: pd.DataFrame,
    method_summary: pd.DataFrame,
    usefulness: pd.DataFrame,
    optional_summary: pd.DataFrame,
    unavailable: pd.DataFrame,
    decision: str,
    gate_reason: str,
) -> None:
    _, probe = read_granularity_probe()
    validation_consistency = consistency[consistency["split"] == "validation"] if not consistency.empty else pd.DataFrame()
    validation_exhaustion = exhaustion[exhaustion["split"] == "validation"] if not exhaustion.empty else pd.DataFrame()
    validation_methods = method_summary[method_summary["split"] == "validation"] if not method_summary.empty else pd.DataFrame()
    probe_display = probe[["asset", "kind", "aggregate_minutes", "status", "http_status", "api_error_code", "rows", "oldest_utc", "newest_utc"]].copy() if not probe.empty else pd.DataFrame()
    lines = [
        "# RangeFuel Revised Feasibility Report",
        "",
        f"**Primary range-method decision: {decision}**",
        "",
        "The primary decision is based only on range predictability, range-exhaustion outcomes, projected-boundary usefulness, and fixed-versus-rolling comparisons. No moving average or entry signal is used in that decision.",
        "",
        "## Scope and chronology",
        "",
        f"- Assets analyzed: {len(assets)}; retrieval window: `{manifest.get('requested_start_utc')}` to `{manifest.get('requested_end_utc')}` UTC.",
        "- Each asset uses a chronological approximately 70% exploration / 30% validation split. Historical averages, volatility buckets, and thresholds are computed without using future candles at the event timestamp.",
        "- Developing exhaustion is tested only where the hourly source contains multiple candles inside the period: 4-hour and 1-day periods. A developing 1-hour range cannot be reconstructed from an hourly candle and is marked untested.",
        "- Future observations use candles strictly after the event/evaluation timestamp. Exhaustion outcomes use a consistent 24-hour forward observation horizon; fixed/rolling method outcomes use a horizon equal to the method window.",
        "",
        "## CoinGecko source and granularity",
        "",
        "The conventional coin OHLC source and the on-chain token/pool OHLCV sources are analyzed as separate data families. Existing hourly datasets were retained; no hourly values were interpolated into 15-minute or 30-minute candles.",
        "",
        "The on-chain token endpoint returns data from the most liquid pool for the token, while the pool endpoint addresses a specific API-discovered pool. Both endpoints document `minute` aggregates of 1, 5, and 15 minutes. The probe below reports actual key/API responses without writing the key or response bodies.",
        "",
        "Official references: [authentication](https://docs.coingecko.com/reference/authentication), [coin OHLC range](https://docs.coingecko.com/reference/coins-id-ohlc-range), [historical chart range](https://docs.coingecko.com/reference/coins-id-market-chart-range), [top pools by token](https://docs.coingecko.com/reference/top-pools-contract-address), [token OHLCV](https://docs.coingecko.com/reference/token-ohlcv-token-address), and [pool OHLCV](https://docs.coingecko.com/reference/pool-ohlcv-contract-address).",
        "",
        "### Sanitized on-chain granularity probe",
        "",
        table(probe_display, ["asset", "kind", "aggregate_minutes", "status", "http_status", "api_error_code", "rows", "oldest_utc", "newest_utc"], 30),
        "",
        "A supported probe result means HTTP 200 with at least one returned OHLCV row. It establishes endpoint/key access, not a guarantee of continuous history or sufficient liquidity for a feasibility conclusion.",
        "",
        "## Data quality and limitations",
        "",
        table(quality, ["asset", "source", "rows", "completeness_pct", "median_spacing_hours", "max_gap_hours", "volume_available_pct", "median_reported_volume", "median_24h_volume_usd"], 20),
        "",
        "Coin OHLC candles do not provide per-candle traded volume; their 24-hour volume series is retained only as a separate liquidity proxy. On-chain token OHLCV includes volume, but tokenized-asset liquidity and pool selection remain limitations. Unsupported lower timeframes are not treated as negative price evidence.",
        "",
        "## Range predictability",
        "",
        "For each completed 1-hour, 4-hour, and daily bar, the forecast is the simple average of preceding completed high-minus-low ranges over 3 days, 7 days, and 14 days. `min` and `max` are the minimum and maximum of those three readings. The validation table reports out-of-sample forecast error and overshoot frequency.",
        "",
        table(validation_consistency.sort_values("mean_absolute_forecast_error_pct"), ["asset", "timeframe", "reference", "sample_size", "mean_absolute_forecast_error_pct", "within_70_130_pct", "exceeds_150_pct", "forecast_bias_pct"], 30),
        "",
        "## Range exhaustion evidence",
        "",
        "At 30%, 50%, 70%, 80%, 90%, 100%, and 120% consumption, the experiment records subsequent favorable movement, adverse movement, projected-boundary target eligibility and hit rate, pullback-before-target frequency, further range expansion, and time to target/pullback. Baselines are matched on asset, timeframe, reference, direction, elapsed-period bucket, recent-volatility bucket, and chronological split.",
        "",
        table(validation_exhaustion.sort_values(["delta_target_hit_ci_low_pp", "target_eligible"], ascending=False), ["asset", "timeframe", "reference", "threshold_pct", "events", "target_eligible", "target_hit_rate_pct", "target_hit_ci_low_pct", "target_hit_ci_high_pct", "matched_baseline_target_hit_rate_pct", "delta_target_hit_rate_pp", "delta_target_hit_ci_low_pp", "delta_target_hit_ci_high_pp", "pullback_20pct_before_target_pct", "range_expansion_10pct_pct", "median_time_to_target_hours", "median_time_to_pullback_20pct_hours"], 35),
        "",
        "### Reference usefulness",
        "",
        table(usefulness, ["reference", "validation_event_rows", "mean_target_hit_rate_pct", "mean_matched_baseline_target_hit_rate_pct", "mean_delta_target_hit_rate_pp", "best_delta_ci_low_pp", "robust_positive_cells", "mean_range_forecast_error_pct"], 10),
        "",
        "Projected upper/lower boundaries are planning references, not guaranteed limits. A target is counted as eligible only when the projected directional boundary remains beyond current price at the event timestamp; already-consumed boundaries are reported separately as target-exhausted.",
        "",
        "## Fixed versus rolling ranges",
        "",
        "Fixed methods use the just-completed 1-hour, 4-hour, or 24-hour candle/session range. Rolling methods use the high-minus-low range over the preceding 1, 4, or 24 hourly candles, shifted so the current candle is excluded. Each method is evaluated over its own equal-length forward horizon.",
        "",
        table(validation_methods.sort_values("target_hit_rate_pct", ascending=False), ["asset", "method", "window", "horizon_hours", "sample_size", "target_hit_rate_pct", "target_hit_ci_low_pct", "target_hit_ci_high_pct", "mean_favorable_move_pct_expected_range", "mean_adverse_move_pct_expected_range", "mean_absolute_range_forecast_error_pct", "median_time_to_target_hours"], 30),
        "",
        "15-minute and 30-minute fixed/rolling comparisons are untested when only hourly historical files are available. They are not manufactured by resampling or interpolation.",
        "",
        "## Optional trading strategy performance",
        "",
        "The optional entry overlay is gated behind independent range evidence and is excluded from the primary decision. If run, it uses a 5-period linearly weighted moving average (LWMA) / 5-period simple moving average (SMA) crossover with a range-derived target. It does not use the former moving-average setup, and its profitability cannot convert a negative or inconclusive range finding into a positive feasibility decision.",
        "",
        table(optional_summary, ["status", "asset", "timeframe", "split", "trades", "win_rate_pct", "mean_net_pnl_pct", "net_pnl_sum_pct", "method", "reason"], 20),
        "",
        f"Optional-strategy gate: {gate_reason}",
        "",
        "## Untested dimensions and uncertainty",
        "",
        table(unavailable, ["asset", "dimension", "status", "reason"], 30),
        "",
        "Uncertainty is reported with Wilson intervals for binomial hit rates and bootstrap intervals for matched target-hit deltas. No formal multiple-comparisons correction is applied across assets, references, thresholds, and timeframes, so the GO result is a preliminary research finding rather than production evidence. Results remain observational and are sensitive to sparse event cells, coarse hourly candles, pool liquidity, path ambiguity within a candle, and the limited historical window.",
        "",
        "## Conclusion",
        "",
        f"The independent range-method result is **{decision}**. This conclusion is intentionally independent of optional crossover profitability. The retained datasets and revised CSV outputs are under `data/`; the API key remains only in the local `.env` file.",
        "",
    ]
    (RESULTS_DIR / "feasibility_report.md").write_text("\n".join(lines))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fee-bps", type=float, default=10.0)
    parser.add_argument("--slippage-bps", type=float, default=5.0)
    args = parser.parse_args()
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    assets, manifest = load_manifest()
    quality_rows: list[dict[str, Any]] = []
    consistency_rows: list[dict[str, Any]] = []
    exhaustion_rows: list[dict[str, Any]] = []
    baseline_rows: list[dict[str, Any]] = []
    method_rows: list[dict[str, Any]] = []
    unavailable_rows: list[dict[str, Any]] = []

    for asset in assets:
        raw_source = load_asset(asset)
        cutoff = cutoff_for(raw_source)
        source = add_recent_volatility(raw_source, cutoff)
        quality_rows.append({**data_quality_row(asset, source), **market_chart_quality(asset)})
        for timeframe in TIMEFRAMES:
            consistency_rows.extend(range_consistency(source, asset, cutoff, timeframe))
        for timeframe in EXHAUSTION_TIMEFRAMES:
            events, baselines = range_exhaustion(source, asset, cutoff, timeframe)
            exhaustion_rows.extend(events)
            baseline_rows.extend(baselines)
        method_rows.extend(range_method_comparison(source, asset, cutoff))
        for timeframe in UNAVAILABLE_LOWER_TIMEFRAMES:
            unavailable_rows.append({"asset": asset["label"], "dimension": f"{timeframe} fixed/rolling historical comparison", "status": "untested", "reason": "Existing downloaded source is hourly; lower-timeframe candles were not available for this analysis and were not interpolated."})
        unavailable_rows.append({"asset": asset["label"], "dimension": "1h developing range exhaustion", "status": "untested", "reason": "An hourly source candle is already the complete 1-hour interval; developing 1-hour consumption cannot be reconstructed honestly."})

    quality = pd.DataFrame(quality_rows)
    consistency = pd.DataFrame(consistency_rows)
    exhaustion_events = pd.DataFrame(exhaustion_rows)
    baselines = pd.DataFrame(baseline_rows)
    methods = pd.DataFrame(method_rows)
    unavailable = pd.DataFrame(unavailable_rows)
    exhaustion_summary, baseline_summary = summarize_exhaustion(exhaustion_events, baselines)
    method_summary = summarize_methods(methods)
    usefulness = reference_usefulness(consistency, exhaustion_summary)
    gate, gate_reason = independent_range_gate(exhaustion_summary)

    optional_records: list[dict[str, Any]] = []
    if gate:
        for asset in assets:
            source = load_asset(asset)
            cutoff = cutoff_for(source)
            for timeframe in TIMEFRAMES:
                optional_records.extend(optional_lwma_sma_backtest(source, asset, timeframe, cutoff))
        optional_results = pd.DataFrame(optional_records)
        optional_summary = summarize_optional_trades(optional_results, args.fee_bps, args.slippage_bps)
    else:
        optional_results = pd.DataFrame()
        optional_summary = pd.DataFrame([{"status": "not_run", "reason": gate_reason, "fee_bps": args.fee_bps, "slippage_bps": args.slippage_bps, "method": "5-period LWMA / 5-period SMA crossover; optional only"}])

    validation = exhaustion_summary[exhaustion_summary["split"] == "validation"] if not exhaustion_summary.empty else pd.DataFrame()
    robust_cells = validation[(validation["target_eligible"] >= 30) & (validation["delta_target_hit_ci_low_pp"] > 0)] if not validation.empty else pd.DataFrame()
    if len(robust_cells) >= 2 and robust_cells["asset"].nunique() >= 2:
        decision = "GO"
    elif not validation.empty and int(validation["target_eligible"].sum()) >= 100 and robust_cells.empty:
        decision = "NO-GO"
    else:
        decision = "INCONCLUSIVE"

    quality.to_csv(RESULTS_DIR / "data_quality.csv", index=False)
    consistency.to_csv(RESULTS_DIR / "range_consistency.csv", index=False)
    consistency.to_csv(RESULTS_DIR / "range_predictability.csv", index=False)
    exhaustion_events.to_csv(RESULTS_DIR / "range_exhaustion_events.csv", index=False)
    exhaustion_summary.to_csv(RESULTS_DIR / "range_exhaustion_summary.csv", index=False)
    baselines.to_csv(RESULTS_DIR / "range_exhaustion_baseline_observations.csv", index=False)
    baseline_summary.to_csv(RESULTS_DIR / "range_exhaustion_baseline_summary.csv", index=False)
    methods.to_csv(RESULTS_DIR / "fixed_vs_rolling_events.csv", index=False)
    method_summary.to_csv(RESULTS_DIR / "fixed_vs_rolling_summary.csv", index=False)
    usefulness.to_csv(RESULTS_DIR / "range_reference_usefulness.csv", index=False)
    usefulness.to_csv(RESULTS_DIR / "ranked_comparison.csv", index=False)
    optional_results.to_csv(RESULTS_DIR / "optional_lwma_sma_results.csv", index=False)
    optional_summary.to_csv(RESULTS_DIR / "optional_lwma_sma_summary.csv", index=False)
    optional_results.to_csv(RESULTS_DIR / "trade_results.csv", index=False)
    optional_summary.to_csv(RESULTS_DIR / "trade_summary.csv", index=False)
    unavailable.to_csv(RESULTS_DIR / "unsupported_timeframes.csv", index=False)
    make_charts(consistency, exhaustion_summary, method_summary)
    write_report(assets, manifest, quality, consistency, exhaustion_summary, method_summary, usefulness, optional_summary, unavailable, decision, gate_reason)

    print(f"Assets analyzed: {len(assets)}")
    print(f"Hourly source rows: {int(quality['rows'].sum()) if not quality.empty else 0}")
    print(f"Exhaustion events: {len(exhaustion_events)}")
    print(f"Matched baseline observations: {len(baselines)}")
    print(f"Fixed/rolling observations: {len(methods)}")
    print(f"Primary range-method decision: {decision}")
    print(f"Report: {RESULTS_DIR / 'feasibility_report.md'}")


if __name__ == "__main__":
    main()
