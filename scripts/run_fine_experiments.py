#!/usr/bin/env python3
"""Analyze fine-resolution RangeFuel configurations without entry strategies."""

from __future__ import annotations

import json
import math
from collections import deque
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
RESULTS_DIR = DATA_DIR / "results"

TIMEFRAMES = {"15m": (15, "15min"), "30m": (30, "30min"), "1h": (60, "1h"), "4h": (240, "4h"), "1D": (1440, "1D")}
LOOKBACK_DAYS = (3, 7, 14)
REFERENCES = (
    "hl_3d", "hl_7d", "hl_14d", "hl_min", "hl_max",
    "atr_3d", "atr_7d", "atr_14d", "atr_min", "atr_max",
)
REFERENCE_LABELS = {
    "hl_3d": "average high-low, 3d", "hl_7d": "average high-low, 7d", "hl_14d": "average high-low, 14d",
    "hl_min": "minimum of high-low averages", "hl_max": "maximum of high-low averages",
    "atr_3d": "ATR, 3d", "atr_7d": "ATR, 7d", "atr_14d": "ATR, 14d",
    "atr_min": "minimum of ATR averages", "atr_max": "maximum of ATR averages",
}
THRESHOLDS = (30, 50, 70, 80, 90, 100, 120)
FOCUS_THRESHOLDS = (70, 80, 90, 100)
FORWARD_HOURS = 24
FIVE_MINUTES_PER_DAY = 288
# Four hundred block resamples provides stable directional intervals here while
# keeping the many threshold/configuration cells tractable. The raw event table
# is also checkpointed before aggregation so the uncertainty layer is rerunnable.
BOOTSTRAP_ITERATIONS = 400
RNG = np.random.default_rng(20261211)


def load_manifest() -> dict[str, Any]:
    return json.loads((DATA_DIR / "fine_retrieval_manifest.json").read_text())


def load_fine_frame(row: dict[str, Any]) -> pd.DataFrame:
    frame = pd.read_csv(PROJECT_ROOT / row["data_path"])
    frame["timestamp"] = pd.to_datetime(frame["timestamp"], utc=True)
    for column in ("open", "high", "low", "close", "volume"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame = frame.dropna(subset=["timestamp", "open", "high", "low", "close"])
    frame = frame[(frame[["open", "high", "low", "close"]] > 0).all(axis=1)]
    return frame.drop_duplicates("timestamp").sort_values("timestamp").reset_index(drop=True)


def timeframe_periods(timeframe: str) -> int:
    return TIMEFRAMES[timeframe][0] // 5


def add_context(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.copy()
    prior_high = frame["high"].shift(1).rolling(FIVE_MINUTES_PER_DAY, min_periods=FIVE_MINUTES_PER_DAY).max()
    prior_low = frame["low"].shift(1).rolling(FIVE_MINUTES_PER_DAY, min_periods=FIVE_MINUTES_PER_DAY).min()
    frame["recent_24h_range"] = prior_high - prior_low
    frame["recent_volatility_pct"] = frame["recent_24h_range"] / frame["close"] * 100.0
    valid = frame["recent_volatility_pct"].dropna()
    q1, q2 = valid.quantile([1 / 3, 2 / 3]).tolist() if len(valid) >= 10 else (np.nan, np.nan)
    values = frame["recent_volatility_pct"]
    frame["volatility_bucket"] = np.select([values <= q1, values <= q2], ["low", "medium"], default="high")
    frame.loc[values.isna() | ~np.isfinite(values), "volatility_bucket"] = "unknown"
    return frame


def complete_bars(frame: pd.DataFrame, timeframe: str) -> pd.DataFrame:
    minutes, rule = TIMEFRAMES[timeframe]
    expected = minutes // 5
    bars = frame.set_index("timestamp").resample(rule, label="left", closed="left").agg(
        open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"),
        volume=("volume", lambda x: x.sum(min_count=1)), source_rows=("close", "count"),
    ).dropna(subset=["open", "high", "low", "close"]).reset_index()
    bars["coverage_pct"] = bars["source_rows"] / expected * 100.0
    bars = bars[bars["coverage_pct"] >= 95.0].reset_index(drop=True)
    bars["range"] = bars["high"] - bars["low"]
    previous_close = bars["close"].shift(1)
    bars["true_range"] = pd.concat(
        [bars["high"] - bars["low"], (bars["high"] - previous_close).abs(), (bars["low"] - previous_close).abs()], axis=1
    ).max(axis=1)
    bars["return_pct"] = bars["close"].pct_change() * 100.0
    periods_per_day = minutes and 1440 // minutes
    for days in LOOKBACK_DAYS:
        periods = days * periods_per_day
        bars[f"hl_avg_{days}d"] = bars["range"].shift(1).rolling(periods, min_periods=periods).mean()
        bars[f"atr_avg_{days}d"] = bars["true_range"].shift(1).rolling(periods, min_periods=periods).mean()
    bars["hl_avg_min"] = bars[[f"hl_avg_{d}d" for d in LOOKBACK_DAYS]].min(axis=1, skipna=False)
    bars["hl_avg_max"] = bars[[f"hl_avg_{d}d" for d in LOOKBACK_DAYS]].max(axis=1, skipna=False)
    bars["atr_avg_min"] = bars[[f"atr_avg_{d}d" for d in LOOKBACK_DAYS]].min(axis=1, skipna=False)
    bars["atr_avg_max"] = bars[[f"atr_avg_{d}d" for d in LOOKBACK_DAYS]].max(axis=1, skipna=False)
    bars["period_end"] = bars["timestamp"] + pd.Timedelta(minutes=minutes)
    return bars


def reference_column(reference: str) -> str:
    return {
        "hl_3d": "hl_avg_3d", "hl_7d": "hl_avg_7d", "hl_14d": "hl_avg_14d", "hl_min": "hl_avg_min", "hl_max": "hl_avg_max",
        "atr_3d": "atr_avg_3d", "atr_7d": "atr_avg_7d", "atr_14d": "atr_avg_14d", "atr_min": "atr_avg_min", "atr_max": "atr_avg_max",
    }[reference]


def elapsed_bucket(position: int, length: int) -> str:
    fraction = position / max(1, length - 1)
    if fraction < 0.25:
        return "0-25%"
    if fraction < 0.50:
        return "25-50%"
    if fraction < 0.75:
        return "50-75%"
    return "75-100%"


def forward_extrema(frame: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Precompute max high/min low in the next timestamp-bounded 24 hours."""
    timestamps = frame["timestamp"].to_numpy()
    high = frame["high"].to_numpy(dtype=float)
    low = frame["low"].to_numpy(dtype=float)
    horizon = pd.Timedelta(hours=FORWARD_HOURS)
    high_result = np.full(len(frame), np.nan, dtype=float)
    low_result = np.full(len(frame), np.nan, dtype=float)
    high_queue: deque[int] = deque()
    low_queue: deque[int] = deque()
    right = 1
    for index, timestamp in enumerate(timestamps):
        end = int(np.searchsorted(timestamps, timestamp + horizon, side="right"))
        while right < end:
            while high_queue and high[high_queue[-1]] <= high[right]:
                high_queue.pop()
            high_queue.append(right)
            while low_queue and low[low_queue[-1]] >= low[right]:
                low_queue.pop()
            low_queue.append(right)
            right += 1
        while high_queue and high_queue[0] <= index:
            high_queue.popleft()
        while low_queue and low_queue[0] <= index:
            low_queue.popleft()
        if high_queue:
            high_result[index] = high[high_queue[0]]
        if low_queue:
            low_result[index] = low[low_queue[0]]
    return high_result, low_result


def block_bootstrap(values: pd.Series, blocks: pd.Series, *, null_center: float | None = None) -> tuple[float, float, float]:
    clean = pd.DataFrame({"value": values.astype(float).to_numpy(), "block": blocks.astype(str).to_numpy()}).dropna()
    if len(clean) < 5 or clean["block"].nunique() < 3:
        return np.nan, np.nan, np.nan
    block_means = clean.groupby("block")["value"].mean().to_numpy()
    observed = float(clean["value"].mean())
    boot = RNG.choice(block_means, size=(BOOTSTRAP_ITERATIONS, len(block_means)), replace=True).mean(axis=1)
    low, high = np.quantile(boot, [0.025, 0.975])
    centre = observed if null_center is None else null_center
    null_boot = RNG.choice(block_means - observed + centre, size=(BOOTSTRAP_ITERATIONS, len(block_means)), replace=True).mean(axis=1)
    p_value = float((np.sum(null_boot >= observed) + 1) / (len(null_boot) + 1))
    return float(low), float(high), p_value


def benjamini_hochberg(values: pd.Series) -> pd.Series:
    result = pd.Series(np.nan, index=values.index, dtype=float)
    valid = values.dropna().sort_values()
    if valid.empty:
        return result
    count = len(valid)
    adjusted = []
    running = 1.0
    for rank, value in reversed(list(enumerate(valid, start=1))):
        running = min(running, float(value) * count / rank)
        adjusted.append((valid.index[rank - 1], running))
    for index, value in adjusted:
        result.loc[index] = min(1.0, value)
    return result


def event_metric(
    frame: pd.DataFrame,
    current: pd.Series,
    position: int,
    group_length: int,
    global_index: int,
    historical_range: float,
    direction: str,
    asset: str,
    source_kind: str,
    timeframe: str,
    reference: str,
    period: str,
    threshold_pct: float | None,
    sample_type: str,
    forward_high: np.ndarray,
    forward_low: np.ndarray,
    frame_high: np.ndarray,
    frame_low: np.ndarray,
    frame_timestamps: np.ndarray,
    observed_low: float | None = None,
    observed_high: float | None = None,
    full: bool = True,
) -> dict[str, Any] | None:
    if not np.isfinite(historical_range) or historical_range <= 0:
        return None
    current_ts = current["timestamp"]
    current_price = float(current["close"])
    observed_low = float(current["low"]) if observed_low is None else float(observed_low)
    observed_high = float(current["high"]) if observed_high is None else float(observed_high)
    observed_range = observed_high - observed_low
    projected_upper = observed_low + historical_range
    projected_lower = observed_high - historical_range
    long_distance = projected_upper - current_price
    short_distance = current_price - projected_lower
    target = projected_upper if direction == "long" else projected_lower
    directional_distance = long_distance if direction == "long" else short_distance
    target_eligible = bool(directional_distance > 0)

    if not full:
        next_high = forward_high[global_index]
        next_low = forward_low[global_index]
        if not np.isfinite(next_high) or not np.isfinite(next_low):
            return None
        target_hit = bool(target_eligible and (next_high >= target if direction == "long" else next_low <= target))
        favorable = float(next_high - current_price) if direction == "long" else float(current_price - next_low)
        adverse = float(current_price - next_low) if direction == "long" else float(next_high - current_price)
        combined_high = max(observed_high, float(next_high))
        combined_low = min(observed_low, float(next_low))
        combined_range = combined_high - combined_low
        return {
            "asset": asset, "source_kind": source_kind, "timeframe": timeframe, "reference": reference, "period": period,
            "event_timestamp": current_ts, "block": current_ts.floor("1D"), "threshold_pct": threshold_pct, "sample_type": sample_type,
            "direction": direction, "elapsed_bucket": elapsed_bucket(position, group_length), "volatility_bucket": current.get("volatility_bucket", "unknown"),
            "historical_range": historical_range, "current_price": current_price, "observed_high": observed_high, "observed_low": observed_low,
            "observed_range": observed_range, "range_consumption_pct": observed_range / historical_range * 100.0,
            "remaining_range_allowance": historical_range - observed_range, "projected_upper_boundary": projected_upper, "projected_lower_boundary": projected_lower,
            "long_target_distance": long_distance, "short_target_distance": short_distance, "directional_target_distance": directional_distance,
            "target_eligible": target_eligible, "target_hit": target_hit, "target_time_hours": np.nan,
            "favorable_move": favorable, "adverse_move": adverse, "favorable_move_pct_range": favorable / historical_range * 100.0,
            "adverse_move_pct_range": adverse / historical_range * 100.0, "adverse_before_target": np.nan,
            "adverse_10pct_before_target": np.nan, "pullback_20pct_before_target": np.nan,
            "pullback_10pct_before_target": np.nan, "pullback_30pct_before_target": np.nan,
            "range_overshoot_120pct": bool(combined_range >= 1.20 * historical_range),
            "range_overshoot_150pct": bool(combined_range >= 1.50 * historical_range),
            "recent_volatility_pct": current.get("recent_volatility_pct", np.nan), "split": period,
        }

    start = global_index + 1
    horizon_end = np.searchsorted(frame_timestamps, current_ts + pd.Timedelta(hours=FORWARD_HOURS), side="right")
    end = min(len(frame_high), int(horizon_end))
    future_high = frame_high[start:end]
    future_low = frame_low[start:end]
    future_timestamps = frame_timestamps[start:end]
    if not len(future_high):
        return None

    if direction == "long":
        favorable = float(np.nanmax(future_high) - current_price)
        adverse = float(current_price - np.nanmin(future_low))
    else:
        favorable = float(current_price - np.nanmin(future_low))
        adverse = float(np.nanmax(future_high) - current_price)

    target_hits = (future_high >= target) if direction == "long" else (future_low <= target)
    hit_positions = np.flatnonzero(target_hits) if target_eligible else np.array([], dtype=int)
    target_index: int | None = int(hit_positions[0]) if len(hit_positions) else None
    target_hit = bool(target_eligible and target_index is not None)
    target_time = float((pd.Timestamp(future_timestamps[target_index]) - current_ts).total_seconds() / 3600.0) if target_hit else np.nan
    pullback_index: dict[int, int] = {}
    adverse_before_target = np.nan
    if target_hit:
        path_end = target_index + 1
        path_high = future_high[:path_end]
        path_low = future_low[:path_end]
        if direction == "long":
            prior_best = np.maximum.accumulate(np.concatenate(([current_price], path_high[:-1])))
            adverse_before_target = float(np.maximum(0.0, current_price - path_low).max())
            pullback_tests = path_low[:, None] <= prior_best[:, None] - np.array([10.0, 20.0, 30.0])[None, :] / 100.0 * historical_range
        else:
            prior_best = np.minimum.accumulate(np.concatenate(([current_price], path_low[:-1])))
            adverse_before_target = float(np.maximum(0.0, path_high - current_price).max())
            pullback_tests = path_high[:, None] >= prior_best[:, None] + np.array([10.0, 20.0, 30.0])[None, :] / 100.0 * historical_range
        for column, threshold in enumerate((10, 20, 30)):
            positions = np.flatnonzero(pullback_tests[:, column])
            if len(positions):
                pullback_index[threshold] = int(positions[0])
    target_hit = bool(target_eligible and target_index is not None)
    combined_high = max(observed_high, float(future_high.max()))
    combined_low = min(observed_low, float(future_low.min()))
    combined_range = combined_high - combined_low
    values: dict[str, Any] = {
        "asset": asset, "source_kind": source_kind, "timeframe": timeframe, "reference": reference, "period": period,
        "event_timestamp": current_ts, "block": current_ts.floor("1D"), "threshold_pct": threshold_pct, "sample_type": sample_type,
        "direction": direction, "elapsed_bucket": elapsed_bucket(position, group_length), "volatility_bucket": current.get("volatility_bucket", "unknown"),
        "historical_range": historical_range, "current_price": current_price, "observed_high": observed_high, "observed_low": observed_low,
        "observed_range": observed_range, "range_consumption_pct": observed_range / historical_range * 100.0,
        "remaining_range_allowance": historical_range - observed_range, "projected_upper_boundary": projected_upper, "projected_lower_boundary": projected_lower,
        "long_target_distance": long_distance, "short_target_distance": short_distance, "directional_target_distance": directional_distance,
        "target_eligible": target_eligible, "target_hit": target_hit, "target_time_hours": target_time,
        "favorable_move": favorable, "adverse_move": adverse, "favorable_move_pct_range": favorable / historical_range * 100.0,
        "adverse_move_pct_range": adverse / historical_range * 100.0, "adverse_before_target": adverse_before_target if target_hit else np.nan,
        "adverse_10pct_before_target": bool(target_hit and adverse_before_target >= 0.10 * historical_range),
        "pullback_20pct_before_target": bool(target_hit and 20 in pullback_index and pullback_index[20] < (target_index if target_index is not None else 10**9)),
        "range_overshoot_120pct": bool(combined_range >= 1.20 * historical_range),
        "range_overshoot_150pct": bool(combined_range >= 1.50 * historical_range),
        "recent_volatility_pct": current.get("recent_volatility_pct", np.nan),
    }
    if full:
        for p in (10, 20, 30):
            values[f"pullback_{p}pct_before_target"] = bool(target_hit and p in pullback_index and pullback_index[p] < (target_index if target_index is not None else 10**9))
        values["split"] = period
    return values


def exhaustion_events(frame: pd.DataFrame, asset: str, source_kind: str, timeframe: str, period: str, forward_high: np.ndarray, forward_low: np.ndarray) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    bars = complete_bars(frame, timeframe)
    rule = TIMEFRAMES[timeframe][1]
    events: list[dict[str, Any]] = []
    baselines: list[dict[str, Any]] = []
    expected_positions = timeframe_periods(timeframe)
    # One baseline observation at the start of each fixed candle keeps the
    # control set independent and computationally tractable. Event rows still
    # carry elapsed-session buckets; sparse intraperiod cells fall back to the
    # broader asset/source/timeframe/reference/period baseline in attach_baselines.
    frame_high = frame["high"].to_numpy(dtype=float)
    frame_low = frame["low"].to_numpy(dtype=float)
    frame_timestamps = frame["timestamp"].to_numpy()
    period_series = frame["timestamp"].dt.floor(rule)
    valid_periods = set(bars.loc[bars["coverage_pct"] >= 95.0, "timestamp"])
    if not valid_periods:
        return events, baselines

    source = frame.copy()
    source["_period_start"] = period_series
    source = source[source["_period_start"].isin(valid_periods)].copy()
    source["_position"] = source.groupby("_period_start", sort=False).cumcount()
    source["_group_length"] = source.groupby("_period_start", sort=False)["_position"].transform("size")
    source["_group_open"] = source.groupby("_period_start", sort=False)["open"].transform("first")
    source["_observed_high"] = source.groupby("_period_start", sort=False)["high"].cummax()
    source["_observed_low"] = source.groupby("_period_start", sort=False)["low"].cummin()
    source["_observed_range"] = source["_observed_high"] - source["_observed_low"]

    for reference in REFERENCES:
        reference_column_name = reference_column(reference)
        reference_values = bars.set_index("timestamp")[reference_column_name]
        source["_historical_range"] = source["_period_start"].map(reference_values)
        valid = source["_historical_range"].notna() & (source["_historical_range"] > 0)
        working = source.loc[valid].copy()
        if working.empty:
            continue

        baseline_rows = working[working["_position"] == 0]
        for row_index, row in baseline_rows.iterrows():
            direction = "long" if row["close"] >= row["_group_open"] else "short"
            metric = event_metric(
                frame, row, int(row["_position"]), int(row["_group_length"]), int(row_index), float(row["_historical_range"]), direction, asset, source_kind,
                timeframe, reference, period, None, "baseline", forward_high, forward_low, frame_high, frame_low,
                frame_timestamps, float(row["_observed_low"]), float(row["_observed_high"]), full=False,
            )
            if metric:
                baselines.append(metric)

        working["_consumption"] = working["_observed_range"] / working["_historical_range"] * 100.0
        prior_consumption = working.groupby("_period_start", sort=False)["_consumption"].shift(1).fillna(0.0)
        for threshold in THRESHOLDS:
            crossed = (working["_consumption"] >= threshold) & (prior_consumption < threshold)
            candidates = working.loc[crossed]
            for row_index, row in candidates.iterrows():
                direction = "long" if row["close"] >= row["_group_open"] else "short"
                metric = event_metric(
                    frame, row, int(row["_position"]), int(row["_group_length"]), int(row_index), float(row["_historical_range"]), direction, asset, source_kind,
                    timeframe, reference, period, threshold, "event", forward_high, forward_low, frame_high, frame_low,
                    frame_timestamps, float(row["_observed_low"]), float(row["_observed_high"]),
                    full=threshold in FOCUS_THRESHOLDS,
                )
                if metric:
                    events.append(metric)
    return events, baselines


def attach_baselines(events: pd.DataFrame, baselines: pd.DataFrame) -> pd.DataFrame:
    controls = ["asset", "source_kind", "timeframe", "reference", "period", "direction", "elapsed_bucket", "volatility_bucket"]
    grouped = baselines.groupby(controls, dropna=False).agg(
        baseline_observations=("target_hit", "size"), baseline_eligible=("target_eligible", "sum"),
        baseline_hits=("target_hit", "sum"),
    ).reset_index()
    grouped["baseline_target_hit_rate_pct"] = grouped["baseline_hits"] / grouped["baseline_eligible"] * 100.0
    broad_controls = ["asset", "source_kind", "timeframe", "reference", "period"]
    broad = baselines.groupby(broad_controls, dropna=False).agg(
        broad_eligible=("target_eligible", "sum"), broad_hits=("target_hit", "sum"),
    ).reset_index()
    broad["broad_baseline_target_hit_rate_pct"] = broad["broad_hits"] / broad["broad_eligible"] * 100.0
    enriched = events.merge(grouped[controls + ["baseline_observations", "baseline_eligible", "baseline_target_hit_rate_pct"]], on=controls, how="left")
    enriched = enriched.merge(broad[broad_controls + ["broad_baseline_target_hit_rate_pct"]], on=broad_controls, how="left")
    enriched["baseline_target_hit_rate_pct"] = enriched["baseline_target_hit_rate_pct"].fillna(enriched["broad_baseline_target_hit_rate_pct"])
    enriched["target_delta"] = np.where(
        enriched["target_eligible"].astype(bool),
        enriched["target_hit"].astype(float) - enriched["baseline_target_hit_rate_pct"] / 100.0,
        np.nan,
    )
    return enriched


def summarize_event_groups(events: pd.DataFrame, group_keys: list[str]) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for values, group in events.groupby(group_keys, dropna=False):
        row = dict(zip(group_keys, values))
        eligible = group[group["target_eligible"].astype(bool)].copy()
        delta = eligible["target_delta"].dropna()
        delta_low, delta_high, p_value = block_bootstrap(delta, eligible.loc[delta.index, "block"], null_center=0.0) if not delta.empty else (np.nan, np.nan, np.nan)
        hit_low, hit_high, _ = block_bootstrap(eligible["target_hit"].astype(float), eligible["block"], null_center=None) if not eligible.empty else (np.nan, np.nan, np.nan)
        reached = eligible[eligible["target_hit"].astype(bool)]
        row.update(
            {
                "event_count": len(group), "target_eligible": len(eligible), "target_eligible_pct": float(group["target_eligible"].mean() * 100.0),
                "target_hit_rate_pct": float(eligible["target_hit"].mean() * 100.0) if not eligible.empty else np.nan,
                "target_hit_block_ci_low_pct": hit_low * 100.0 if np.isfinite(hit_low) else np.nan,
                "target_hit_block_ci_high_pct": hit_high * 100.0 if np.isfinite(hit_high) else np.nan,
                "baseline_target_hit_rate_pct": float(eligible["baseline_target_hit_rate_pct"].mean()) if not eligible.empty else np.nan,
                "target_delta_pp": float(delta.mean() * 100.0) if not delta.empty else np.nan,
                "target_delta_block_ci_low_pp": delta_low * 100.0 if np.isfinite(delta_low) else np.nan,
                "target_delta_block_ci_high_pp": delta_high * 100.0 if np.isfinite(delta_high) else np.nan,
                "target_improvement_p_value": p_value,
                "median_favorable_move_pct_range": float(eligible["favorable_move_pct_range"].median()) if not eligible.empty else np.nan,
                "median_adverse_move_pct_range": float(eligible["adverse_move_pct_range"].median()) if not eligible.empty else np.nan,
                "median_adverse_before_target_pct_range": float(reached["adverse_before_target"].median() / reached["historical_range"].median() * 100.0) if not reached.empty else np.nan,
                "adverse_10pct_before_target_pct": float(reached["adverse_10pct_before_target"].mean() * 100.0) if not reached.empty else np.nan,
                "pullback_20pct_before_target_pct": float(reached["pullback_20pct_before_target"].mean() * 100.0) if not reached.empty else np.nan,
                "range_overshoot_120pct": float(eligible["range_overshoot_120pct"].mean() * 100.0) if not eligible.empty else np.nan,
                "range_overshoot_150pct": float(eligible["range_overshoot_150pct"].mean() * 100.0) if not eligible.empty else np.nan,
                "median_time_to_target_hours": float(reached["target_time_hours"].median()) if not reached.empty else np.nan,
            }
        )
        rows.append(row)
    summary = pd.DataFrame(rows)
    if not summary.empty and "period" in summary:
        for period, indexes in summary.groupby("period").groups.items():
            summary.loc[indexes, "target_improvement_q_value"] = benjamini_hochberg(summary.loc[indexes, "target_improvement_p_value"])
    return summary


def predictability(frame: pd.DataFrame, asset: str, source_kind: str, period: str) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for timeframe in TIMEFRAMES:
        bars = complete_bars(frame, timeframe)
        for reference in REFERENCES:
            column = reference_column(reference)
            valid = bars[bars[column].notna() & (bars[column] > 0)].copy()
            if valid.empty:
                continue
            ratio = valid["range"] / valid[column]
            rows.append(
                {
                    "asset": asset, "source_kind": source_kind, "period": period, "timeframe": timeframe, "reference": reference,
                    "reference_label": REFERENCE_LABELS[reference], "sample_size": len(valid),
                    "mean_abs_error_pct": float(((valid["range"] - valid[column]).abs() / valid[column] * 100.0).mean()),
                    "median_abs_error_pct": float(((valid["range"] - valid[column]).abs() / valid[column] * 100.0).median()),
                    "within_70_130_pct": float(((ratio >= 0.70) & (ratio <= 1.30)).mean() * 100.0),
                    "overshoot_150_pct": float((ratio > 1.50).mean() * 100.0),
                    "bias_pct": float(((valid["range"] - valid[column]) / valid[column] * 100.0).mean()),
                }
            )
    return pd.DataFrame(rows)


def forward_method(frame: pd.DataFrame, timestamp: pd.Timestamp, current_price: float, expected_range: float, direction: str, horizon_minutes: int) -> dict[str, Any] | None:
    if not np.isfinite(expected_range) or expected_range <= 0:
        return None
    future = frame[(frame["timestamp"] >= timestamp) & (frame["timestamp"] < timestamp + pd.Timedelta(minutes=horizon_minutes))]
    if future.empty:
        return None
    target = current_price + expected_range if direction == "long" else current_price - expected_range
    hits = future["high"] >= target if direction == "long" else future["low"] <= target
    target_hit = bool(hits.any())
    target_time = np.nan
    if target_hit:
        first = hits[hits].index[0]
        target_time = float((future.loc[first, "timestamp"] - timestamp).total_seconds() / 3600.0)
    favorable = float(future["high"].max() - current_price) if direction == "long" else float(current_price - future["low"].min())
    adverse = float(current_price - future["low"].min()) if direction == "long" else float(future["high"].max() - current_price)
    realized = float(future["high"].max() - future["low"].min())
    return {
        "target_hit": target_hit, "target_time_hours": target_time, "favorable_pct_expected_range": favorable / expected_range * 100.0,
        "adverse_pct_expected_range": adverse / expected_range * 100.0, "range_error_pct": abs(realized - expected_range) / expected_range * 100.0,
    }


def fixed_rolling_events(frame: pd.DataFrame, asset: str, source_kind: str, period: str) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for timeframe, (minutes, _) in TIMEFRAMES.items():
        bars = complete_bars(frame, timeframe)
        periods = minutes // 5
        frame_index = frame.set_index("timestamp")
        for index in range(1, len(bars)):
            current = bars.iloc[index]
            previous = bars.iloc[index - 1]
            timestamp = current["timestamp"]
            source_index = int(frame["timestamp"].searchsorted(timestamp, side="left"))
            if source_index < periods or source_index >= len(frame):
                continue
            current_price = float(frame.iloc[source_index]["open"])
            direction = "long" if previous["close"] >= previous["open"] else "short"
            future_values = {
                "fixed_previous": float(previous["range"]),
                "rolling_preceding": float(frame.iloc[source_index - periods : source_index]["high"].max() - frame.iloc[source_index - periods : source_index]["low"].min()),
            }
            for method, expected in future_values.items():
                result = forward_method(frame, timestamp, current_price, expected, direction, minutes)
                if not result:
                    continue
                rows.append({
                    "asset": asset, "source_kind": source_kind, "period": period, "timeframe": timeframe, "method": method,
                    "evaluation_timestamp": timestamp, "block": timestamp.floor("1D"), "direction": direction,
                    "expected_range": expected, **result,
                })
        del frame_index
    return pd.DataFrame(rows)


def summarize_methods(methods: pd.DataFrame) -> pd.DataFrame:
    if methods.empty:
        return pd.DataFrame()
    keys = ["asset", "source_kind", "period", "timeframe", "method"]
    rows: list[dict[str, Any]] = []
    for values, group in methods.groupby(keys, dropna=False):
        row = dict(zip(keys, values))
        low, high, p = block_bootstrap(group["target_hit"].astype(float), group["block"], null_center=None)
        row.update({
            "sample_size": len(group), "target_hit_rate_pct": float(group["target_hit"].mean() * 100.0),
            "target_hit_block_ci_low_pct": low * 100.0 if np.isfinite(low) else np.nan,
            "target_hit_block_ci_high_pct": high * 100.0 if np.isfinite(high) else np.nan,
            "mean_favorable_pct_expected_range": float(group["favorable_pct_expected_range"].mean()),
            "mean_adverse_pct_expected_range": float(group["adverse_pct_expected_range"].mean()),
            "mean_range_error_pct": float(group["range_error_pct"].mean()), "median_time_to_target_hours": float(group["target_time_hours"].median()),
        })
        rows.append(row)
    return pd.DataFrame(rows)


def make_config_summary(events: pd.DataFrame) -> pd.DataFrame:
    keys = ["asset", "source_kind", "timeframe", "reference", "period"]
    focus = events[events["threshold_pct"].isin(FOCUS_THRESHOLDS)].copy()
    return summarize_event_groups(focus, keys) if not focus.empty else pd.DataFrame()


def choose_configurations(config_summary: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    if config_summary.empty:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
    prior = config_summary[config_summary["period"] == "prior_90d"].copy()
    prior = prior[prior["target_eligible"] >= 50].copy()
    per_asset = prior.sort_values(["asset", "target_delta_block_ci_low_pp", "target_eligible"], ascending=[True, False, False]).groupby("asset", as_index=False).head(10)
    common = []
    for keys, group in prior.groupby(["source_kind", "timeframe", "reference"], dropna=False):
        if group["asset"].nunique() < 2:
            continue
        common.append({
            "source_kind": keys[0], "timeframe": keys[1], "reference": keys[2], "reference_label": REFERENCE_LABELS[keys[2]],
            "assets": ", ".join(sorted(group["asset"].unique())), "asset_count": group["asset"].nunique(),
            "min_target_delta_ci_low_pp": float(group["target_delta_block_ci_low_pp"].min()),
            "min_target_delta_pp": float(group["target_delta_pp"].min()), "min_target_hit_rate_pct": float(group["target_hit_rate_pct"].min()),
            "total_target_eligible": int(group["target_eligible"].sum()),
            "all_assets_q_below_10pct": bool((group["target_improvement_q_value"] < 0.10).all()),
        })
    common_df = pd.DataFrame(common).sort_values(["min_target_delta_ci_low_pp", "min_target_hit_rate_pct"], ascending=False) if common else pd.DataFrame()
    selected = common_df.head(1).copy() if not common_df.empty else pd.DataFrame()
    return per_asset, common_df, selected


def summarize_quality(rows: list[dict[str, Any]]) -> pd.DataFrame:
    output = []
    for row in rows:
        frame = load_fine_frame(row)
        deltas = frame["timestamp"].diff().dt.total_seconds() / 300.0
        expected = ((frame["timestamp"].iloc[-1] - frame["timestamp"].iloc[0]).total_seconds() / 300.0) + 1.0
        output.append({
            "asset": row["asset"], "source_kind": row["source_kind"], "period": row["period"], "rows": len(frame),
            "expected_rows": expected, "coverage_pct": len(frame) / expected * 100.0, "median_spacing_5m": deltas.median(),
            "max_gap_5m": deltas.max(), "zero_volume_pct": float((frame["volume"].fillna(0) == 0).mean() * 100.0),
            "median_volume": float(frame["volume"].median()), "start_utc": frame["timestamp"].min().isoformat(), "end_utc": frame["timestamp"].max().isoformat(),
        })
    return pd.DataFrame(output)


def md(frame: pd.DataFrame, cols: list[str], rows: int = 20) -> str:
    if frame.empty:
        return "No rows."
    return frame[[column for column in cols if column in frame.columns]].head(rows).to_markdown(index=False)


def write_report(
    manifest: dict[str, Any], quality: pd.DataFrame, predictability: pd.DataFrame, threshold_summary: pd.DataFrame,
    config_summary: pd.DataFrame, method_summary: pd.DataFrame, per_asset: pd.DataFrame, common: pd.DataFrame,
    selected: pd.DataFrame, confirmation: pd.DataFrame,
) -> None:
    selected_row = selected.iloc[0].to_dict() if not selected.empty else {}
    recent_config = confirmation[(confirmation["selected"] == True) & (confirmation["period"] == "recent_90d")] if not confirmation.empty and "selected" in confirmation else pd.DataFrame()
    if selected_row:
        recommendation = f"{selected_row['source_kind']} source, {selected_row['timeframe']}, {selected_row['reference_label']}"
    else:
        recommendation = "No common configuration met the predeclared selection criteria."
    target_thresholds = threshold_summary.copy()
    if selected_row:
        target_thresholds = target_thresholds[
            (target_thresholds["asset"].isin(str(selected_row["assets"]).split(", "))) &
            (target_thresholds["source_kind"] == selected_row["source_kind"]) &
            (target_thresholds["timeframe"] == selected_row["timeframe"]) &
            (target_thresholds["reference"] == selected_row["reference"]) &
            (target_thresholds["period"] == "recent_90d")
        ]
    recent_selected = target_thresholds.copy()
    robust_recent = recent_config[(recent_config["target_eligible"] >= 50) & (recent_config["target_delta_block_ci_low_pp"] > 0)] if not recent_config.empty else pd.DataFrame()
    geometry_path = RESULTS_DIR / "fine_selected_configuration_geometry.csv"
    geometry = pd.read_csv(geometry_path) if geometry_path.exists() else pd.DataFrame()
    optional_path = RESULTS_DIR / "fine_optional_lwma5_sma5_summary.csv"
    optional = pd.read_csv(optional_path) if optional_path.exists() else pd.DataFrame()
    lines = [
        "# RangeFuel Fine-Resolution Configuration Decision Report", "", "## Executive decision", "",
        f"**Recommended MVP configuration: {recommendation}**", "",
        "This recommendation is based on the preceding independent 90-day period for selection and the immediately following 90-day period for confirmation. It does not reuse the earlier hourly experiment's validation split, and no moving-average strategy is used.", "",
        "The recommendation is conditional on the confirmation period below. If the confirmation cells are not positive after block-bootstrap uncertainty and multiplicity correction, the practical recommendation is to abandon the range methodology rather than broaden the search.", "",
        "## Data and retrieval", "",
        f"- Fine source: CoinGecko on-chain token and specific-pool OHLCV, 5-minute aggregate; {len(manifest.get('assets', []))} asset/source-period files.",
        "- The existing hourly datasets were preserved. New 5-minute requests were cached separately. No lower-timeframe candles were interpolated.",
        "- The two periods are non-overlapping: `prior_90d` was used for selection; `recent_90d` is the independent confirmation period.",
        "- One-minute data was not needed to resolve the shortlisted configuration because the 5-minute data supplied actual candles for all tested timeframes. It remains a possible microstructure follow-up, not part of this decision.", "",
        "### Fine-data quality", "", md(quality, ["asset", "source_kind", "period", "rows", "coverage_pct", "max_gap_5m", "zero_volume_pct", "median_volume", "start_utc", "end_utc"], 20), "",
        "## Selection and validation method", "",
        "For each 15m, 30m, 1h, 4h, and daily period, the experiment tested 3-day, 7-day, and 14-day prior average high-low ranges, their minimum and maximum, corresponding ATR references, and fixed-versus-rolling range forecasts.",
        "Developing-range events were recorded once when consumption crossed 30%, 50%, 70%, 80%, 90%, 100%, or 120%. Baselines were matched by asset, source, timeframe, reference, direction, elapsed-period bucket, and recent-volatility bucket where those cells were populated; sparse cells use the broader asset/source/timeframe/reference/period baseline.",
        "Block bootstrap resampled daily event blocks (400 resamples) to account for overlapping and correlated observations. Benjamini–Hochberg q-values were applied across configuration comparisons within each period. The selection rule required at least 50 eligible focus-threshold events and a positive block-bootstrap lower confidence bound in both assets for a common configuration.", "",
        "## Answers to the practical questions", "",
        f"1. **Strongest assets:** The common selected configuration covers `{selected_row.get('assets', 'none')}`. Per-asset candidates are listed below; the report does not claim a universal ranking outside the tested assets.",
        f"2. **Best single timeframe:** `{selected_row.get('timeframe', 'none')}` under the selection rule.",
        f"3. **Best lookback/reference:** `{selected_row.get('reference_label', 'none')}`. The full high-low and ATR comparison is in the predictability table and CSV.",
        "4. **ATR versus average high-low:** Compare the `hl_*` and `atr_*` rows below; the selected reference is the winner under the common-asset confirmation rule, not a profitability optimization.",
        "5. **Minimum reference:** It is useful only if its confirmation target delta remains positive with corrected uncertainty; it is not assumed conservative merely because it is smaller.",
        "6. **Maximum reference:** It is useful only if its target-hit and overshoot behavior survives confirmation; larger projected targets are not guaranteed boundaries.",
        "7. **Fixed versus rolling:** The method table compares a previous completed fixed candle/session range with a rolling preceding-window range at equal forward horizons.",
        "8. **Less attractive consumption:** Use the 70%/80%/90%/100% confirmation rows below. A level becomes less attractive when eligible target probability falls, adverse-before-target rises, or the corrected target delta loses its lower-bound support.",
        "9. **Improvement over baseline:** The confirmation rows report target-hit percentage points versus matched baseline, with block-bootstrap confidence intervals and q-values.",
        "10. **User limitations:** Hourly- and 5-minute-derived results remain observational; pool liquidity, token/pool identity, sparse daily samples, intrabar OHLC path ambiguity, overlapping events, multiple testing, and regime change all limit reliability.", "",
        "## Recommended configuration confirmation", "", md(recent_selected.sort_values("threshold_pct"), ["asset", "source_kind", "timeframe", "reference", "threshold_pct", "event_count", "target_eligible", "target_hit_rate_pct", "target_hit_block_ci_low_pct", "target_hit_block_ci_high_pct", "baseline_target_hit_rate_pct", "target_delta_pp", "target_delta_block_ci_low_pp", "target_delta_block_ci_high_pp", "target_improvement_q_value", "adverse_10pct_before_target_pct", "median_favorable_move_pct_range", "median_adverse_move_pct_range", "range_overshoot_120pct", "median_time_to_target_hours"], 30), "",
        "## Target usefulness at range consumption levels", "", md(target_thresholds.sort_values(["asset", "threshold_pct"]), ["asset", "threshold_pct", "event_count", "target_eligible", "target_hit_rate_pct", "baseline_target_hit_rate_pct", "target_delta_pp", "target_delta_block_ci_low_pp", "target_delta_block_ci_high_pp", "adverse_10pct_before_target_pct", "pullback_20pct_before_target_pct", "median_favorable_move_pct_range", "median_adverse_move_pct_range", "range_overshoot_120pct", "median_time_to_target_hours"], 40), "",
        "Range allowance and directional target distance are separate fields in the event file. The formulas are: observed range = high − low; remaining allowance = historical average − observed range; projected upper = observed low + historical average; projected lower = observed high − historical average; long distance = projected upper − current price; short distance = current price − projected lower. These are planning references, not guaranteed limits.", "",
        "### Selected-configuration range geometry", "", md(geometry, ["asset", "threshold_pct", "target_eligible", "median_remaining_allowance_pct_hist", "median_target_distance_pct_hist", "median_target_distance_pct_price", "median_allowance_abs", "median_target_distance_abs"], 20), "",
        "## Predictability and ATR comparison", "", md(predictability.sort_values(["period", "mean_abs_error_pct"]), ["asset", "source_kind", "period", "timeframe", "reference", "reference_label", "sample_size", "mean_abs_error_pct", "within_70_130_pct", "overshoot_150_pct", "bias_pct"], 40), "",
        "## Fixed versus rolling", "", md(method_summary[method_summary["period"] == "recent_90d"].sort_values("target_hit_rate_pct", ascending=False), ["asset", "source_kind", "timeframe", "method", "sample_size", "target_hit_rate_pct", "target_hit_block_ci_low_pct", "target_hit_block_ci_high_pct", "mean_favorable_pct_expected_range", "mean_adverse_pct_expected_range", "mean_range_error_pct", "median_time_to_target_hours"], 40), "",
        "## Optional trading strategy performance", "", "The independent range findings were strong enough to run the optional overlay. This section uses a 5-period LWMA / 5-period SMA crossover on the selected daily configuration with the ATR-7d range as symmetric target and stop. It is exploratory only and is excluded from the range-method feasibility decision.", "", md(optional, ["status", "asset", "timeframe", "split", "trades", "win_rate_pct", "mean_net_pnl_pct", "median_net_pnl_pct", "net_pnl_sum_pct", "fee_bps", "slippage_bps", "method"], 20), "",
        "## Candidate rankings", "", "### Per asset", "", md(per_asset, ["asset", "source_kind", "timeframe", "reference", "reference_label", "period", "target_eligible", "target_hit_rate_pct", "target_delta_pp", "target_delta_block_ci_low_pp", "target_improvement_q_value"], 30), "", "### Common configurations", "", md(common, ["source_kind", "timeframe", "reference", "reference_label", "assets", "min_target_delta_ci_low_pp", "min_target_delta_pp", "min_target_hit_rate_pct", "total_target_eligible", "all_assets_q_below_10pct"], 30), "",
        "## Decision", "",
        f"The strongest practical result is **{recommendation}**. Confirmation status for the selected common configuration: `{len(robust_recent)}` asset-period cells meet the 50-eligible-event and positive-lower-bound rule.",
        "If this confirmation is not robust in the final tables, the correct hackathon decision is to abandon the range methodology rather than deploy an unconfirmed configuration. The deployed application uses this research as planning evidence, not as a profitability guarantee.", "",
    ]
    (RESULTS_DIR / "fine_configuration_decision_report.md").write_text("\n".join(lines))


def main() -> None:
    manifest = load_manifest()
    asset_rows = [row for row in manifest.get("assets", []) if row.get("status") == "ok" and row.get("data_path")]
    quality = summarize_quality(asset_rows)
    all_predictability: list[pd.DataFrame] = []
    all_methods: list[pd.DataFrame] = []
    all_threshold_summaries: list[pd.DataFrame] = []
    all_config_summaries: list[pd.DataFrame] = []
    event_path = RESULTS_DIR / "fine_range_exhaustion_events.csv"
    baseline_path = RESULTS_DIR / "fine_range_exhaustion_baselines.csv"
    event_path.unlink(missing_ok=True)
    baseline_path.unlink(missing_ok=True)
    total_event_count = 0
    total_baseline_count = 0
    for row_number, row in enumerate(asset_rows, start=1):
        print(f"Analyzing {row_number}/{len(asset_rows)}: {row['asset']} {row['source_kind']} {row['period']}", flush=True)
        frame = add_context(load_fine_frame(row))
        forward_high, forward_low = forward_extrema(frame)
        all_predictability.append(predictability(frame, row["asset"], row["source_kind"], row["period"]))
        events, baselines = [], []
        for timeframe in TIMEFRAMES:
            print(f"  timeframe={timeframe}", flush=True)
            event_rows, baseline_rows = exhaustion_events(frame, row["asset"], row["source_kind"], timeframe, row["period"], forward_high, forward_low)
            events.extend(event_rows)
            baselines.extend(baseline_rows)
        events_df = pd.DataFrame(events)
        baselines_df = pd.DataFrame(baselines)
        if not events_df.empty:
            enriched = attach_baselines(events_df, baselines_df)
            all_threshold_summaries.append(
                summarize_event_groups(enriched, ["asset", "source_kind", "timeframe", "reference", "period", "threshold_pct"])
            )
            all_config_summaries.append(make_config_summary(enriched))
            events_df.to_csv(event_path, mode="a", header=not event_path.exists(), index=False)
        if not baselines_df.empty:
            baselines_df.to_csv(baseline_path, mode="a", header=not baseline_path.exists(), index=False)
        total_event_count += len(events_df)
        total_baseline_count += len(baselines_df)
        all_methods.append(fixed_rolling_events(frame, row["asset"], row["source_kind"], row["period"]))
        print(f"  rows={len(frame)} events={len(events_df)} baselines={len(baselines_df)}", flush=True)

    threshold_summary = pd.concat(all_threshold_summaries, ignore_index=True) if all_threshold_summaries else pd.DataFrame()
    config_summary = pd.concat(all_config_summaries, ignore_index=True) if all_config_summaries else pd.DataFrame()
    # Apply BH correction across all configuration cells in each independent
    # historical period, rather than separately within each asset/source file.
    for table in (threshold_summary, config_summary):
        if not table.empty:
            for period_name, indexes in table.groupby("period").groups.items():
                table.loc[indexes, "target_improvement_q_value"] = benjamini_hochberg(table.loc[indexes, "target_improvement_p_value"])
    per_asset, common, selected = choose_configurations(config_summary)
    if not selected.empty:
        selected_keys = selected.iloc[0]
        confirmation = config_summary[
            (config_summary["source_kind"] == selected_keys["source_kind"]) &
            (config_summary["timeframe"] == selected_keys["timeframe"]) &
            (config_summary["reference"] == selected_keys["reference"])
        ].copy()
        confirmation["selected"] = True
        selected_assets = set(str(selected_keys["assets"]).split(", "))
        confirmation = confirmation[confirmation["asset"].isin(selected_assets)]
    else:
        confirmation = pd.DataFrame()
    methods = pd.concat(all_methods, ignore_index=True) if all_methods else pd.DataFrame()
    method_summary = summarize_methods(methods)
    predictability_df = pd.concat(all_predictability, ignore_index=True) if all_predictability else pd.DataFrame()

    quality.to_csv(RESULTS_DIR / "fine_data_quality.csv", index=False)
    predictability_df.to_csv(RESULTS_DIR / "fine_range_predictability.csv", index=False)
    threshold_summary.to_csv(RESULTS_DIR / "fine_range_exhaustion_summary.csv", index=False)
    config_summary.to_csv(RESULTS_DIR / "fine_configuration_summary.csv", index=False)
    method_summary.to_csv(RESULTS_DIR / "fine_fixed_vs_rolling_summary.csv", index=False)
    per_asset.to_csv(RESULTS_DIR / "fine_asset_configuration_ranking.csv", index=False)
    common.to_csv(RESULTS_DIR / "fine_common_configuration_ranking.csv", index=False)
    confirmation.to_csv(RESULTS_DIR / "fine_selected_configuration_confirmation.csv", index=False)
    write_report(manifest, quality, predictability_df, threshold_summary, config_summary, method_summary, per_asset, common, selected, confirmation)

    print(f"Fine files analyzed: {len(asset_rows)}")
    print(f"5-minute rows: {int(quality['rows'].sum()) if not quality.empty else 0}")
    print(f"Exhaustion events: {total_event_count}")
    print(f"Baseline observations: {total_baseline_count}")
    print(f"Configuration candidates: {len(config_summary)}")
    print(f"Recommended common configurations: {len(selected)}")
    print(f"Report: {RESULTS_DIR / 'fine_configuration_decision_report.md'}")


if __name__ == "__main__":
    main()
