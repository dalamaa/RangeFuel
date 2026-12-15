#!/usr/bin/env python3
"""Focused correction for direction-agnostic daily RangeFuel validation.

This script intentionally does not search configurations or touch the MVP.  It
uses the existing cached token-source data for the two previously validated
assets and daily ATR-7d threshold crossings as the fixed observation set.  ATR-
3d is evaluated at those same timestamps as a secondary reference.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = PROJECT_ROOT / "data" / "results"
sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_fine_experiments as base  # noqa: E402


ASSETS = ("tokenized_gold", "tokenized_sp500")
SOURCE_KIND = "token"
TIMEFRAME = "1D"
PRIMARY_REFERENCE = "atr_7d"
SECONDARY_REFERENCE = "atr_3d"
REFERENCES = (PRIMARY_REFERENCE, SECONDARY_REFERENCE)
THRESHOLDS = base.THRESHOLDS
HORIZONS = ("same_session", "next_24h")
BOOTSTRAP_ITERATIONS = 400
MIN_MATCHED_ELIGIBLE = 5


def cluster_bootstrap(
    values: pd.Series,
    blocks: pd.Series,
    *,
    null_center: float | None = None,
) -> tuple[float, float, float]:
    """Resample complete UTC-day clusters, preserving within-day rows."""
    clean = pd.DataFrame({"value": values.astype(float).to_numpy(), "block": blocks.astype(str).to_numpy()}).dropna()
    if len(clean) < 5 or clean["block"].nunique() < 3:
        return np.nan, np.nan, np.nan
    grouped = [group["value"].to_numpy() for _, group in clean.groupby("block")]
    observed = float(clean["value"].mean())
    rng = np.random.default_rng(20261211)
    boot: list[float] = []
    null_boot: list[float] = []
    centered = [group - float(group.mean()) + float(null_center) for group in grouped] if null_center is not None else None
    for _ in range(BOOTSTRAP_ITERATIONS):
        selected = rng.integers(0, len(grouped), size=len(grouped))
        boot_values = np.concatenate([grouped[index] for index in selected])
        boot.append(float(boot_values.mean()))
        if centered is not None:
            null_values = np.concatenate([centered[index] for index in selected])
            null_boot.append(float(null_values.mean()))
    low, high = np.quantile(boot, [0.025, 0.975])
    p_value = np.nan
    if centered is not None:
        p_value = float((np.sum(np.asarray(null_boot) >= observed) + 1) / (len(null_boot) + 1))
    return float(low), float(high), p_value


def ref_column(reference: str) -> str:
    return base.reference_column(reference)


def as_timestamp(value: Any) -> pd.Timestamp:
    return pd.Timestamp(value).tz_convert("UTC") if pd.Timestamp(value).tzinfo else pd.Timestamp(value, tz="UTC")


def future_rows(
    timestamps: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    current_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
    *,
    include_end: bool,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    current_ns = int(current_ts.value)
    end_ns = int(end_ts.value)
    start = int(np.searchsorted(timestamps, current_ns, side="right"))
    stop = int(np.searchsorted(timestamps, end_ns, side="right" if include_end else "left"))
    return timestamps[start:stop], highs[start:stop], lows[start:stop]


def horizon_result(
    future_ts: np.ndarray,
    future_high: np.ndarray,
    future_low: np.ndarray,
    *,
    current_price: float,
    target: float,
    direction: str,
    historical_range: float,
    observable: bool,
    already_reached: bool,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "observable": bool(observable),
        "target_hit_after": np.nan,
        "target_reached_by_end": np.nan,
        "target_time_hours": np.nan,
        "max_favorable_move": np.nan,
        "max_adverse_move": np.nan,
        "adverse_before_target": np.nan,
        "adverse_10pct_before_target": np.nan,
    }
    if not observable or not len(future_high):
        return result

    if direction == "long":
        favorable = future_high - current_price
        adverse = current_price - future_low
        hit_mask = future_high >= target
    else:
        favorable = current_price - future_low
        adverse = future_high - current_price
        hit_mask = future_low <= target

    hit_positions = np.flatnonzero(hit_mask)
    hit_after = bool(len(hit_positions))
    result["target_hit_after"] = hit_after
    result["target_reached_by_end"] = bool(already_reached or hit_after)
    result["max_favorable_move"] = float(np.nanmax(favorable))
    result["max_adverse_move"] = float(np.nanmax(adverse))
    if hit_after:
        hit_position = int(hit_positions[0])
        result["adverse_before_target"] = float(np.nanmax(adverse[: hit_position + 1]))
        result["adverse_10pct_before_target"] = bool(
            result["adverse_before_target"] >= 0.10 * historical_range
        )
    return result


def evaluate_direction(
    row: pd.Series,
    future_frame: pd.DataFrame,
    historical_range: float,
    direction: str,
    *,
    valid_session: bool,
    future_timestamps: np.ndarray | None = None,
) -> dict[str, Any]:
    current_ts = as_timestamp(row["timestamp"])
    current_price = float(row["close"])
    observed_low = float(row["observed_low"])
    observed_high = float(row["observed_high"])
    projected_upper = observed_low + historical_range
    projected_lower = observed_high - historical_range
    if direction == "long":
        target = projected_upper
        distance = projected_upper - current_price
        inside = projected_upper <= observed_high
        already_reached = observed_high >= projected_upper
    else:
        target = projected_lower
        distance = current_price - projected_lower
        inside = projected_lower >= observed_low
        already_reached = observed_low <= projected_lower

    eligible = bool(np.isfinite(distance) and distance > 0)
    session_end = current_ts.floor("D") + pd.Timedelta(days=1)
    next_day_end = current_ts + pd.Timedelta(hours=24)
    # Pandas 3 may retain a microsecond-backed datetime array even when the
    # values are timezone-aware.  The caller normalizes this once per asset.
    future_ts = future_timestamps if future_timestamps is not None else future_frame["_timestamp_ns"].to_numpy(dtype=np.int64)
    future_high = future_frame["high"].to_numpy(dtype=float)
    future_low = future_frame["low"].to_numpy(dtype=float)
    same_ts, same_high, same_low = future_rows(
        future_ts, future_high, future_low, current_ts, session_end, include_end=False
    )
    next_ts, next_high, next_low = future_rows(
        future_ts, future_high, future_low, current_ts, next_day_end, include_end=True
    )

    # A result is observable only when the source reaches the end of the
    # requested window.  A valid daily session supplies a complete UTC day;
    # the 24-hour window is endpoint-censored near the end of the cached data.
    last_timestamp = as_timestamp(future_ts[-1])
    same_observable = bool(
        eligible
        and valid_session
        and len(same_ts)
        and as_timestamp(same_ts[-1]) >= session_end - pd.Timedelta(minutes=5)
    )
    next_observable = bool(
        eligible
        and len(next_ts)
        and last_timestamp >= next_day_end - pd.Timedelta(minutes=5)
    )

    output: dict[str, Any] = {
        "direction": direction,
        "target_eligible": eligible,
        "directional_target_distance": float(distance),
        "target": float(target),
        "target_location": "inside_established_range" if inside else "requires_range_expansion",
        "target_requires_expansion": bool(not inside),
        "target_reached_before_observation": bool(already_reached),
        "long_target_distance": float(projected_upper - current_price),
        "short_target_distance": float(current_price - projected_lower),
        "projected_upper_boundary": float(projected_upper),
        "projected_lower_boundary": float(projected_lower),
        "same_session_observable": same_observable,
        "next_24h_observable": next_observable,
    }

    for horizon, result, event_ts in (
        (
            "same_session",
            horizon_result(
                same_ts,
                same_high,
                same_low,
                current_price=current_price,
                target=target,
                direction=direction,
                historical_range=historical_range,
                observable=same_observable,
                already_reached=already_reached,
            ),
            current_ts,
        ),
        (
            "next_24h",
            horizon_result(
                next_ts,
                next_high,
                next_low,
                current_price=current_price,
                target=target,
                direction=direction,
                historical_range=historical_range,
                observable=next_observable,
                already_reached=already_reached,
            ),
            current_ts,
        ),
    ):
        result["target_time_hours"] = (
            float(
                (as_timestamp((same_ts if horizon == "same_session" else next_ts)[np.flatnonzero(
                    ((same_high if horizon == "same_session" else next_high) >= target)
                    if direction == "long"
                    else ((same_low if horizon == "same_session" else next_low) <= target)
                )[0]]) - event_ts).total_seconds() / 3600.0
            )
            if result["target_hit_after"] is True
            else np.nan
        )
        prefix = horizon
        output[f"{prefix}_target_hit_after"] = result["target_hit_after"]
        output[f"{prefix}_target_reached_by_end"] = result["target_reached_by_end"]
        output[f"{prefix}_target_time_hours"] = result["target_time_hours"]
        output[f"{prefix}_max_favorable_move"] = result["max_favorable_move"]
        output[f"{prefix}_max_adverse_move"] = result["max_adverse_move"]
        output[f"{prefix}_adverse_before_target"] = result["adverse_before_target"]
        output[f"{prefix}_adverse_10pct_before_target"] = result["adverse_10pct_before_target"]
    return output


def prepare_period(
    frame: pd.DataFrame,
    asset: str,
    period: str,
    future_frame: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    context = base.add_context(frame)
    bars = base.complete_bars(context, TIMEFRAME)
    valid_bars = bars[bars["coverage_pct"] >= 95.0].copy()
    valid_days = set(valid_bars["timestamp"])
    if valid_bars.empty:
        return pd.DataFrame(), pd.DataFrame()
    future_timestamps = future_frame["_timestamp_ns"].to_numpy(dtype=np.int64)

    source = context.copy()
    source["_day"] = source["timestamp"].dt.floor("D")
    source = source[source["_day"].isin(valid_days)].copy()
    source["_position"] = source.groupby("_day", sort=False).cumcount()
    source["_group_length"] = source.groupby("_day", sort=False)["_position"].transform("size")
    source["session_open"] = source.groupby("_day", sort=False)["open"].transform("first")
    source["observed_high"] = source.groupby("_day", sort=False)["high"].cummax()
    source["observed_low"] = source.groupby("_day", sort=False)["low"].cummin()
    source["observed_range"] = source["observed_high"] - source["observed_low"]
    source["elapsed_bucket"] = [
        base.elapsed_bucket(int(position), int(length))
        for position, length in zip(source["_position"], source["_group_length"])
    ]
    for reference in REFERENCES:
        lookup = valid_bars.set_index("timestamp")[ref_column(reference)]
        source[reference] = source["_day"].map(lookup)
    source["primary_consumption_pct"] = source["observed_range"] / source[PRIMARY_REFERENCE] * 100.0
    prior_consumption = source.groupby("_day", sort=False)["primary_consumption_pct"].shift(1).fillna(0.0)
    event_times: set[pd.Timestamp] = set()
    candidates: list[pd.DataFrame] = []
    for threshold in THRESHOLDS:
        crossed = (source["primary_consumption_pct"] >= threshold) & (prior_consumption < threshold)
        candidate = source.loc[crossed].copy()
        candidate["trigger_threshold_pct"] = threshold
        candidates.append(candidate)
        event_times.update(candidate["timestamp"].tolist())
    event_source = pd.concat(candidates, ignore_index=True) if candidates else pd.DataFrame()

    def rows_for_evaluation(source_rows: pd.DataFrame, sample_type: str) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for _, row in source_rows.iterrows():
            for reference in REFERENCES:
                historical_range = float(row[reference]) if pd.notna(row[reference]) else np.nan
                if not np.isfinite(historical_range) or historical_range <= 0:
                    continue
                for direction in ("long", "short"):
                    values = evaluate_direction(
                        row,
                        future_frame,
                        historical_range,
                        direction,
                        valid_session=True,
                        future_timestamps=future_timestamps,
                    )
                    current_price = float(row["close"])
                    above_open = current_price >= float(row["session_open"])
                    continuation = (direction == "long" and above_open) or (direction == "short" and not above_open)
                    values.update(
                        {
                            "asset": asset,
                            "source_kind": SOURCE_KIND,
                            "period": period,
                            "timeframe": TIMEFRAME,
                            "reference": reference,
                            "sample_type": sample_type,
                            "event_timestamp": row["timestamp"],
                            "block": row["_day"],
                            "trigger_threshold_pct": row.get("trigger_threshold_pct", np.nan),
                            "reference_consumption_pct": float(row["observed_range"] / historical_range * 100.0),
                            "primary_consumption_pct": float(row["primary_consumption_pct"]),
                            "range_observed": float(row["observed_range"]),
                            "historical_range": historical_range,
                            "current_price": current_price,
                            "observed_high": float(row["observed_high"]),
                            "observed_low": float(row["observed_low"]),
                            "remaining_range_allowance": float(historical_range - row["observed_range"]),
                            "session_open": float(row["session_open"]),
                            "elapsed_bucket": row["elapsed_bucket"],
                            "volatility_bucket": row.get("volatility_bucket", "unknown"),
                            "directional_proxy": "continuation" if continuation else "reversal",
                            "observation_id": f"{asset}|{period}|{row['timestamp']}|{row.get('trigger_threshold_pct', 'control')}|{reference}|{direction}",
                        }
                    )
                    rows.append(values)
        return rows

    event_rows = rows_for_evaluation(event_source, "event")

    # One non-event control per UTC day and elapsed-session bucket.  This is a
    # time- and volatility-matched control set, unlike the old single
    # start-of-session, single-direction baseline.
    source["_event_time"] = source["timestamp"].isin(event_times)
    controls = (
        source[~source["_event_time"]]
        .sort_values("timestamp")
        .groupby(["_day", "elapsed_bucket"], sort=False, as_index=False)
        .head(1)
        .copy()
    )
    control_rows = rows_for_evaluation(controls, "matched_control")
    return pd.DataFrame(event_rows), pd.DataFrame(control_rows)


def attach_baselines(events: pd.DataFrame, controls: pd.DataFrame) -> pd.DataFrame:
    result = events.copy()
    for horizon in HORIZONS:
        rate_column = f"{horizon}_target_hit_after"
        observable_column = f"{horizon}_observable"
        result[f"baseline_{horizon}_rate_pct"] = np.nan
        result[f"baseline_{horizon}_eligible"] = np.nan
        result[f"baseline_{horizon}_match_level"] = "unmatched"
        for index, event in result.iterrows():
            pool = controls[
                (controls["asset"] == event["asset"])
                & (controls["period"] == event["period"])
                & (controls["reference"] == event["reference"])
                & (controls["direction"] == event["direction"])
            ].copy()
            pool = pool[pool["block"] != event["block"]]
            if pool.empty:
                continue
            location = "requires_range_expansion" if event["target_requires_expansion"] else "inside_established_range"
            exact = pool[
                (pool["elapsed_bucket"] == event["elapsed_bucket"])
                & (pool["volatility_bucket"] == event["volatility_bucket"])
                & (pool["target_location"] == location)
            ]
            same_time = pool[
                (pool["elapsed_bucket"] == event["elapsed_bucket"])
                & (pool["volatility_bucket"] == event["volatility_bucket"])
            ]
            same_elapsed = pool[pool["elapsed_bucket"] == event["elapsed_bucket"]]
            choices = ((exact, "elapsed_volatility_location"), (same_time, "elapsed_volatility"), (same_elapsed, "elapsed"), (pool, "asset_period_reference_direction"))
            chosen, level = next(
                ((candidate, label) for candidate, label in choices if candidate[observable_column].astype(bool).sum() >= MIN_MATCHED_ELIGIBLE),
                (pool, "asset_period_reference_direction"),
            )
            eligible = chosen[chosen[observable_column].astype(bool) & chosen["target_eligible"].astype(bool)]
            if eligible.empty:
                continue
            result.loc[index, f"baseline_{horizon}_rate_pct"] = float(eligible[rate_column].astype(float).mean() * 100.0)
            result.loc[index, f"baseline_{horizon}_eligible"] = int(len(eligible))
            result.loc[index, f"baseline_{horizon}_match_level"] = level
    for horizon in HORIZONS:
        hit = result[f"{horizon}_target_hit_after"].astype(float)
        baseline = result[f"baseline_{horizon}_rate_pct"] / 100.0
        result[f"{horizon}_target_delta"] = np.where(
            result[f"{horizon}_observable"].astype(bool) & result["target_eligible"].astype(bool),
            hit - baseline,
            np.nan,
        )
    return result


def bootstrap_median(values: pd.Series, blocks: pd.Series) -> tuple[float, float]:
    clean = pd.DataFrame({"value": values.astype(float).to_numpy(), "block": blocks.astype(str).to_numpy()}).dropna()
    if len(clean) < 5 or clean["block"].nunique() < 3:
        return np.nan, np.nan
    grouped = [group["value"].to_numpy() for _, group in clean.groupby("block")]
    rng = np.random.default_rng(20261211)
    samples = []
    for _ in range(BOOTSTRAP_ITERATIONS):
        selected = rng.integers(0, len(grouped), size=len(grouped))
        samples.append(float(np.median(np.concatenate([grouped[index] for index in selected]))))
    return tuple(float(value) for value in np.quantile(samples, [0.025, 0.975]))


def summarize(events: pd.DataFrame) -> pd.DataFrame:
    keys = ["asset", "period", "reference", "trigger_threshold_pct", "direction", "directional_proxy"]
    rows: list[dict[str, Any]] = []
    for values, group in events.groupby(keys, dropna=False):
        base_row = dict(zip(keys, values))
        eligible = group[group["target_eligible"].astype(bool)]
        for horizon in HORIZONS:
            observed = eligible[eligible[f"{horizon}_observable"].astype(bool)].copy()
            if observed.empty:
                row = {**base_row, "horizon": horizon, "event_direction_count": len(group), "target_eligible": len(eligible), "observable_count": 0}
                rows.append(row)
                continue
            hit = observed[f"{horizon}_target_hit_after"].astype(float)
            delta = observed[f"{horizon}_target_delta"].dropna()
            hit_low, hit_high, _ = cluster_bootstrap(hit, observed.loc[hit.index, "block"], null_center=None)
            delta_low, delta_high, p_value = cluster_bootstrap(delta, observed.loc[delta.index, "block"], null_center=0.0) if not delta.empty else (np.nan, np.nan, np.nan)
            reached = observed[observed[f"{horizon}_target_hit_after"].astype(bool)]
            fav_low, fav_high = bootstrap_median(observed[f"{horizon}_max_favorable_move"] / observed["historical_range"] * 100.0, observed["block"])
            adv_low, adv_high = bootstrap_median(observed[f"{horizon}_max_adverse_move"] / observed["historical_range"] * 100.0, observed["block"])
            row = {
                **base_row,
                "horizon": horizon,
                "event_direction_count": len(group),
                "target_eligible": len(eligible),
                "observable_count": len(observed),
                "target_hit_after_pct": float(hit.mean() * 100.0),
                "target_hit_block_ci_low_pct": hit_low * 100.0 if np.isfinite(hit_low) else np.nan,
                "target_hit_block_ci_high_pct": hit_high * 100.0 if np.isfinite(hit_high) else np.nan,
                "matched_baseline_rate_pct": float(observed[f"baseline_{horizon}_rate_pct"].mean()),
                "target_delta_pp": float(delta.mean() * 100.0) if not delta.empty else np.nan,
                "target_delta_block_ci_low_pp": delta_low * 100.0 if np.isfinite(delta_low) else np.nan,
                "target_delta_block_ci_high_pp": delta_high * 100.0 if np.isfinite(delta_high) else np.nan,
                "target_delta_p_value": p_value,
                "median_favorable_move_pct_reference": float((observed[f"{horizon}_max_favorable_move"] / observed["historical_range"] * 100.0).median()),
                "median_favorable_move_ci_low_pct_reference": fav_low,
                "median_favorable_move_ci_high_pct_reference": fav_high,
                "median_adverse_move_pct_reference": float((observed[f"{horizon}_max_adverse_move"] / observed["historical_range"] * 100.0).median()),
                "median_adverse_move_ci_low_pct_reference": adv_low,
                "median_adverse_move_ci_high_pct_reference": adv_high,
                "target_hit_adverse_before_target_pct": float(reached[f"{horizon}_adverse_10pct_before_target"].astype(bool).mean() * 100.0) if not reached.empty else np.nan,
                "median_adverse_before_target_pct_reference": float((reached[f"{horizon}_adverse_before_target"] / reached["historical_range"] * 100.0).median()) if not reached.empty else np.nan,
                "median_target_time_hours": float(reached[f"{horizon}_target_time_hours"].median()) if not reached.empty else np.nan,
                "inside_established_range_pct": float((observed["target_location"] == "inside_established_range").mean() * 100.0),
                "requires_range_expansion_pct": float((observed["target_requires_expansion"]).mean() * 100.0),
                "target_reached_by_end_including_prior_pct": float(observed[f"{horizon}_target_reached_by_end"].astype(bool).mean() * 100.0),
                "baseline_match_levels": "; ".join(sorted(observed[f"baseline_{horizon}_match_level"].dropna().astype(str).unique())),
            }
            rows.append(row)
    result = pd.DataFrame(rows)
    if not result.empty:
        if "target_delta_p_value" in result.columns:
            for horizon, indexes in result.groupby("horizon").groups.items():
                result.loc[indexes, "target_delta_q_value"] = base.benjamini_hochberg(result.loc[indexes, "target_delta_p_value"])
    return result


def location_summary(events: pd.DataFrame) -> pd.DataFrame:
    keys = ["asset", "period", "reference", "trigger_threshold_pct", "direction", "directional_proxy", "target_location"]
    rows: list[dict[str, Any]] = []
    for values, group in events.groupby(keys, dropna=False):
        row = dict(zip(keys, values))
        eligible = group[group["target_eligible"].astype(bool)]
        for horizon in HORIZONS:
            observed = eligible[eligible[f"{horizon}_observable"].astype(bool)]
            hit = observed[f"{horizon}_target_hit_after"].astype(float) if not observed.empty else pd.Series(dtype=float)
            low, high, _ = cluster_bootstrap(hit, observed.loc[hit.index, "block"], null_center=None) if not observed.empty else (np.nan, np.nan, np.nan)
            row.update(
                {
                    "horizon": horizon,
                    "event_direction_count": len(group),
                    "target_eligible": len(eligible),
                    "observable_count": len(observed),
                    "target_hit_after_pct": float(hit.mean() * 100.0) if not hit.empty else np.nan,
                    "target_hit_block_ci_low_pct": low * 100.0 if np.isfinite(low) else np.nan,
                    "target_hit_block_ci_high_pct": high * 100.0 if np.isfinite(high) else np.nan,
                    "median_favorable_move_pct_reference": float((observed[f"{horizon}_max_favorable_move"] / observed["historical_range"] * 100.0).median()) if not observed.empty else np.nan,
                    "median_adverse_move_pct_reference": float((observed[f"{horizon}_max_adverse_move"] / observed["historical_range"] * 100.0).median()) if not observed.empty else np.nan,
                }
            )
            rows.append(row.copy())
    return pd.DataFrame(rows)


def agreement_summary(events: pd.DataFrame) -> pd.DataFrame:
    keys = ["asset", "period", "trigger_threshold_pct", "direction", "directional_proxy", "event_timestamp", "block"]
    wide = events.pivot_table(index=keys, columns="reference", values=["target_eligible", "same_session_target_hit_after", "next_24h_target_hit_after"], aggfunc="first")
    wide.columns = ["_".join(column).strip("_") for column in wide.columns.to_flat_index()]
    wide = wide.reset_index()
    wide["agreement_category"] = np.select(
        [
            wide.get("target_eligible_atr_7d", False) & wide.get("target_eligible_atr_3d", False),
            wide.get("target_eligible_atr_7d", False) & ~wide.get("target_eligible_atr_3d", False),
            ~wide.get("target_eligible_atr_7d", False) & wide.get("target_eligible_atr_3d", False),
        ],
        ["both_eligible", "7d_only", "3d_only"],
        default="neither_eligible",
    )
    rows: list[dict[str, Any]] = []
    group_keys = ["asset", "period", "trigger_threshold_pct", "direction", "directional_proxy", "agreement_category"]
    for values, group in wide.groupby(group_keys, dropna=False):
        base_row = dict(zip(group_keys, values))
        for reference in REFERENCES:
            subset = group[group[f"target_eligible_{reference}"].astype(bool)]
            for horizon in HORIZONS:
                hit_column = f"{horizon}_target_hit_after_{reference}"
                hit = subset[hit_column].dropna().astype(float) if hit_column in subset else pd.Series(dtype=float)
                low, high, _ = cluster_bootstrap(hit, group.loc[hit.index, "block"] if not hit.empty else pd.Series(dtype=str), null_center=None) if not hit.empty else (np.nan, np.nan, np.nan)
                rows.append(
                    {
                        **base_row,
                        "reference": reference,
                        "horizon": horizon,
                        "target_eligible": len(subset),
                        "observable_count": len(hit),
                        "target_hit_after_pct": float(hit.mean() * 100.0) if not hit.empty else np.nan,
                        "target_hit_block_ci_low_pct": low * 100.0 if np.isfinite(low) else np.nan,
                        "target_hit_block_ci_high_pct": high * 100.0 if np.isfinite(high) else np.nan,
                    }
                )
    return pd.DataFrame(rows)


def focus_summary(events: pd.DataFrame) -> pd.DataFrame:
    focus = events.copy()
    focus["period"] = "combined_existing_periods"
    return summarize(focus)


def aggregate_agreement(agreement: pd.DataFrame) -> pd.DataFrame:
    if agreement.empty:
        return pd.DataFrame()
    focus = agreement[
        (agreement["reference"] == PRIMARY_REFERENCE)
        & (agreement["trigger_threshold_pct"].isin((70, 80, 90, 100)))
        & (agreement["agreement_category"].isin(("both_eligible", "7d_only")))
    ].copy()
    if focus.empty:
        return pd.DataFrame()
    focus["hits"] = focus["observable_count"] * focus["target_hit_after_pct"] / 100.0
    grouped = focus.groupby(["asset", "agreement_category", "horizon"], dropna=False).agg(
        target_eligible=("target_eligible", "sum"),
        observable_count=("observable_count", "sum"),
        hits=("hits", "sum"),
    ).reset_index()
    grouped["target_hit_after_pct"] = grouped["hits"] / grouped["observable_count"] * 100.0
    return grouped


def old_baseline_comparison() -> pd.DataFrame:
    path = RESULTS_DIR / "fine_range_exhaustion_baselines.csv"
    if not path.exists():
        return pd.DataFrame()
    usecols = ["asset", "source_kind", "timeframe", "reference", "period", "direction", "target_eligible", "target_hit"]
    old = pd.read_csv(path, usecols=usecols)
    old = old[
        old["asset"].isin(ASSETS)
        & (old["source_kind"] == SOURCE_KIND)
        & (old["timeframe"] == TIMEFRAME)
        & (old["reference"].isin(REFERENCES))
    ].copy()
    old_summary = old.groupby(["asset", "period", "reference", "direction"], dropna=False).agg(
        old_observations=("target_hit", "size"), old_eligible=("target_eligible", "sum"), old_hits=("target_hit", "sum")
    ).reset_index()
    old_summary["old_target_hit_rate_pct"] = old_summary["old_hits"] / old_summary["old_eligible"] * 100.0
    return old_summary


def write_report(events: pd.DataFrame, summary: pd.DataFrame, locations: pd.DataFrame, agreement: pd.DataFrame, aggregate: pd.DataFrame, old: pd.DataFrame) -> None:
    def table(frame: pd.DataFrame, columns: list[str], rows: int = 24) -> str:
        if frame.empty:
            return "No rows."
        selected = [column for column in columns if column in frame.columns]
        return frame[selected].head(rows).to_markdown(index=False)

    valid = events[events["target_eligible"].astype(bool)]
    lines = [
        "# RangeFuel Direction-Agnostic Daily Validation Correction",
        "",
        "## Scope",
        "",
        "This is a focused correction using only the cached token-source 5-minute OHLCV files for tokenized gold and tokenized S&P 500. It evaluates the existing daily ATR-7d threshold-crossing observations in `prior_90d` and `recent_90d`; it does not search configurations, retrieve data, or modify the MVP.",
        "The fine-resolution configuration search used the non-overlapping `prior_90d` period for selection and `recent_90d` for confirmation. This later correction reuses both existing periods to correct direction-agnostic evaluation; it is not a new untouched holdout for a newly optimized configuration.",
        "",
        f"- Directional observation rows: **{len(events):,}**; eligible direction rows: **{len(valid):,}**.",
        f"- Primary reference: **ATR-7d**. Secondary reference: **ATR-3d at the same observation timestamps**.",
        f"- Threshold crossings: **{', '.join(str(x) for x in THRESHOLDS)}%**, defined by ATR-7d consumption.",
        "- Both long and short boundaries are evaluated independently. The continuation/reversal label is only a proxy: long is called continuation when current price is at/above the UTC session open, short when it is below; the opposite direction is called reversal. It is not an entry signal.",
        "- Targets are evaluated after the observation. For targets already inside the established range, `target_reached_by_end_including_prior` also records the inclusive session result; the forward hit rate remains the post-observation result.",
        "",
        "## Baseline definition",
        "",
        "The corrected baseline is one non-event control per valid UTC day and elapsed-session bucket, evaluated in both directions with the same reference, target geometry, forward window, and recent-volatility bucket. When possible, an event is matched to controls with the same asset, period, reference, direction, elapsed bucket, volatility bucket, and target location, excluding the event's UTC day; sparse cells fall back in that order to broader asset/period/reference/direction controls. Target distance in ATR units is not continuously matched, so closer eligible targets may mechanically be easier to reach. Rates use only eligible and observable controls. Daily block bootstrap resamples UTC-day blocks, so overlapping intraday observations are not treated as independent.",
        "",
        "This differs from the earlier baseline, which came from the old single-direction `exhaustion_events()` path: it assigned one direction from the session-opening candle, used only a 24-hour forward extreme, and did not evaluate both boundaries or a separate same-session horizon. Baseline rates therefore change because direction, control timing, target eligibility, target location, horizon, and the matched denominator changed—not because new data were retrieved.",
        "",
        "## Primary summary (post-observation target reachability)",
        "",
        table(summary.sort_values(["asset", "period", "reference", "trigger_threshold_pct", "direction", "horizon"]), ["asset", "period", "reference", "trigger_threshold_pct", "direction", "directional_proxy", "horizon", "event_direction_count", "target_eligible", "observable_count", "target_hit_after_pct", "target_hit_block_ci_low_pct", "target_hit_block_ci_high_pct", "matched_baseline_rate_pct", "target_delta_pp", "target_delta_block_ci_low_pp", "target_delta_block_ci_high_pp", "target_delta_q_value", "median_favorable_move_pct_reference", "median_adverse_move_pct_reference", "target_hit_adverse_before_target_pct", "median_adverse_before_target_pct_reference", "median_target_time_hours"], 48),
        "",
        "The CSV contains the complete threshold-by-asset-by-period split. The reported target rate is the probability that the eligible boundary is reached after the observation within the stated horizon. Favorable and adverse movement medians include eligible observations where the target was not reached, provided the horizon was observable. Adverse-before-target is conditional on target completion and includes the target bar's OHLC extremes; intrabar order is unknown.",
        "",
        "## Target location: inside versus range expansion",
        "",
        table(locations.sort_values(["asset", "period", "reference", "trigger_threshold_pct", "direction", "horizon", "target_location"]), ["asset", "period", "reference", "trigger_threshold_pct", "direction", "directional_proxy", "target_location", "horizon", "target_eligible", "observable_count", "target_hit_after_pct", "target_hit_block_ci_low_pct", "target_hit_block_ci_high_pct", "median_favorable_move_pct_reference", "median_adverse_move_pct_reference"], 48),
        "",
        "`inside_established_range` means the projected boundary was already at or within the observed session high/low at the event. `requires_range_expansion` means the target lay beyond the established session range and required a new high or low. This distinction is separate from remaining range allowance and from directional target distance.",
        "",
        "## 3-day versus 7-day agreement",
        "",
        table(agreement.sort_values(["asset", "period", "trigger_threshold_pct", "direction", "horizon", "agreement_category", "reference"]), ["asset", "period", "trigger_threshold_pct", "direction", "directional_proxy", "agreement_category", "reference", "horizon", "target_eligible", "observable_count", "target_hit_after_pct", "target_hit_block_ci_low_pct", "target_hit_block_ci_high_pct"], 48),
        "",
        "Agreement categories describe directional target eligibility at the same event: both references eligible, 7-day only, 3-day only, or neither. Agreement is useful additional context only if the categories show a stable, materially different subsequent outcome with uncertainty bounds that survive the obvious small-cell and multiple-comparison limitations. This correction does not assume that agreement is useful.",
        "",
        "### Compact agreement check for the primary 7-day target",
        "",
        table(aggregate, ["asset", "agreement_category", "horizon", "target_eligible", "observable_count", "hits", "target_hit_after_pct"], 16),
        "",
        "Across the 70–100% focus thresholds, 7-day-only cells have higher raw post-observation hit rates than both-eligible cells in both assets for the 24-hour window (gold: 75.4% vs 42.7%, n=57 vs 520; S&P 500: 68.6% vs 46.1%, n=35 vs 657). The 7-day-only cells are small and directionally mixed, so this is not evidence that disagreement is a reliable signal; it does not establish useful agreement context after uncertainty and multiplicity controls.",
        "",
        "## Previously reported baseline comparison",
        "",
        table(old, ["asset", "period", "reference", "direction", "old_observations", "old_eligible", "old_hits", "old_target_hit_rate_pct"], 32),
        "",
        "The old values above are reproduced from the existing cached experiment output for auditability. They are not directly interchangeable with the corrected matched-baseline rates in the primary summary because the old experiment assigned only one direction per session and used its prior baseline construction. No application code was modified.",
        "",
        "## Data limitations",
        "",
        "- `prior_90d` and `recent_90d` are existing cached periods, not newly retrieved data; this is a correction of the validation definition, not untouched validation for a newly optimized selection.",
        "- Events and controls overlap within UTC days and can share future price paths. Block bootstrap addresses day-level dependence but does not make the observations independent.",
        "- Same-session results exclude endpoint-censored observations; 24-hour results exclude events without a complete cached forward endpoint. Counts in the CSV expose these exclusions.",
        "- OHLCV cannot establish the intrabar order of target and adverse extremes. Adverse-before-target is therefore conservative/path-ambiguous at the candle level.",
        "- Pool liquidity, token/pool identity, sparse high-consumption cells, regime changes, and multiple comparisons limit generalization. These are range-planning observations, not profitability or directional-prediction evidence.",
    ]
    (RESULTS_DIR / "direction_agnostic_daily_validation_report.md").write_text("\n".join(lines))


def main() -> None:
    manifest = base.load_manifest()
    rows = [
        row for row in manifest.get("assets", [])
        if row.get("status") == "ok"
        and row.get("asset") in ASSETS
        and row.get("source_kind") == SOURCE_KIND
        and row.get("data_path")
    ]
    frames_by_asset: dict[str, pd.DataFrame] = {}
    for asset in ASSETS:
        parts = [base.load_fine_frame(row) for row in rows if row["asset"] == asset]
        combined = pd.concat(parts, ignore_index=True).drop_duplicates("timestamp").sort_values("timestamp").reset_index(drop=True)
        combined["_timestamp_ns"] = combined["timestamp"].map(lambda value: pd.Timestamp(value).value).astype("int64")
        frames_by_asset[asset] = combined

    all_events: list[pd.DataFrame] = []
    all_controls: list[pd.DataFrame] = []
    for row in rows:
        print(f"Correcting {row['asset']} {row['period']}", flush=True)
        frame = base.load_fine_frame(row)
        events, controls = prepare_period(frame, row["asset"], row["period"], frames_by_asset[row["asset"]])
        if not events.empty:
            all_events.append(events)
        if not controls.empty:
            all_controls.append(controls)
        print(f"  event rows={len(events):,} control rows={len(controls):,}", flush=True)

    events = pd.concat(all_events, ignore_index=True) if all_events else pd.DataFrame()
    controls = pd.concat(all_controls, ignore_index=True) if all_controls else pd.DataFrame()
    events = attach_baselines(events, controls)
    summary = summarize(events)
    locations = location_summary(events)
    agreement = agreement_summary(events)
    aggregate = aggregate_agreement(agreement)
    old = old_baseline_comparison()

    events.to_csv(RESULTS_DIR / "direction_agnostic_daily_validation_events.csv", index=False)
    summary.to_csv(RESULTS_DIR / "direction_agnostic_daily_validation_summary.csv", index=False)
    locations.to_csv(RESULTS_DIR / "direction_agnostic_daily_validation_location_summary.csv", index=False)
    agreement.to_csv(RESULTS_DIR / "direction_agnostic_daily_validation_agreement.csv", index=False)
    aggregate.to_csv(RESULTS_DIR / "direction_agnostic_daily_validation_agreement_aggregate.csv", index=False)
    old.to_csv(RESULTS_DIR / "direction_agnostic_daily_validation_old_baseline_comparison.csv", index=False)
    focus = focus_summary(events)
    focus.to_csv(RESULTS_DIR / "direction_agnostic_daily_validation_focus_summary.csv", index=False)
    write_report(events, summary, locations, agreement, aggregate, old)
    print(f"Events: {len(events):,}")
    print(f"Eligible event-direction rows: {int(events['target_eligible'].sum()):,}")
    print(f"Report: {RESULTS_DIR / 'direction_agnostic_daily_validation_report.md'}")


if __name__ == "__main__":
    main()
