"""Transparent calculations used by the RangeFuel MVP.

The live dashboard deliberately shares the same daily UTC session and simple
true-range averaging used by the validated experiment.  This module contains
no entry logic and no moving-average signals: it turns completed daily candles
plus the developing session into range-planning geometry.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


LOOKBACKS = (3, 7, 14)
UTC_DAY_SECONDS = 24 * 60 * 60


def _finite(value: Any) -> float | None:
    """Return a JSON-friendly float or ``None``."""

    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if np.isfinite(number) else None


def _daily_bars(frame: pd.DataFrame) -> pd.DataFrame:
    """Aggregate 5-minute OHLCV rows into UTC daily sessions."""

    required = {"timestamp", "open", "high", "low", "close"}
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError(f"Missing OHLCV columns: {', '.join(sorted(missing))}")

    rows = frame.copy()
    rows["timestamp"] = pd.to_datetime(rows["timestamp"], utc=True, errors="coerce")
    for column in ("open", "high", "low", "close"):
        rows[column] = pd.to_numeric(rows[column], errors="coerce")
    if "volume" in rows.columns:
        rows["volume"] = pd.to_numeric(rows["volume"], errors="coerce")
    rows = rows.dropna(subset=["timestamp", "open", "high", "low", "close"])
    rows = rows[(rows[["open", "high", "low", "close"]] > 0).all(axis=1)]
    rows = rows.drop_duplicates("timestamp").sort_values("timestamp")
    if rows.empty:
        return pd.DataFrame(
            columns=[
                "open", "high", "low", "close", "volume", "candle_count",
                "expected_candles", "coverage_complete", "range", "true_range",
            ]
        )

    positive_deltas = rows["timestamp"].diff().dt.total_seconds().dropna()
    positive_deltas = positive_deltas[positive_deltas > 0]
    typical_interval_seconds = float(positive_deltas.median()) if not positive_deltas.empty else float(UTC_DAY_SECONDS)
    expected_candles = max(1, int(round(UTC_DAY_SECONDS / typical_interval_seconds)))
    rows["_source_timestamp"] = rows["timestamp"]
    aggregation: dict[str, tuple[str, str]] = {
        "open": ("open", "first"),
        "high": ("high", "max"),
        "low": ("low", "min"),
        "close": ("close", "last"),
        "candle_count": ("close", "count"),
        "first_timestamp": ("_source_timestamp", "min"),
        "last_timestamp": ("_source_timestamp", "max"),
    }
    if "volume" in rows.columns:
        aggregation["volume"] = ("volume", "sum")

    daily = (
        rows.set_index("timestamp")
        .resample("1D", label="left", closed="left")
        .agg(**aggregation)
        .dropna(subset=["open", "high", "low", "close"])
    )
    daily["expected_candles"] = expected_candles
    daily["coverage_complete"] = daily["candle_count"] >= expected_candles
    daily["volume_known"] = "volume" in rows.columns
    daily["range"] = daily["high"] - daily["low"]
    previous_close = daily["close"].shift(1)
    daily["true_range"] = pd.concat(
        [
            daily["high"] - daily["low"],
            (daily["high"] - previous_close).abs(),
            (daily["low"] - previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return daily


def _eligible_reference_sessions(completed_daily: pd.DataFrame) -> tuple[pd.DataFrame, list[dict[str, str]]]:
    """Keep complete, active UTC sessions for historical references.

    Empty CoinGecko intervals can form a complete flat day with zero volume.
    Those sessions are not low-volatility observations. Positive-volume
    sessions remain eligible even when their range is small or zero. Incomplete
    sessions are excluded because their high and low do not cover a full UTC
    day.
    """

    if completed_daily.empty:
        return completed_daily.copy(), []

    eligible_mask = pd.Series(True, index=completed_daily.index)
    excluded: list[dict[str, str]] = []
    for session, row in completed_daily.iterrows():
        if not bool(row.get("coverage_complete", True)):
            eligible_mask.loc[session] = False
            excluded.append({"date": session.date().isoformat(), "reason": "incomplete UTC session"})
            continue

        volume_known = bool(row.get("volume_known", False))
        volume = row.get("volume")
        inactive = volume_known and pd.notna(volume) and float(row["range"]) == 0.0 and float(volume) <= 0.0
        if inactive:
            eligible_mask.loc[session] = False
            excluded.append({"date": session.date().isoformat(), "reason": "zero-volume, zero-range session"})

    eligible = completed_daily.loc[eligible_mask].copy()
    previous_close = eligible["close"].shift(1)
    eligible["true_range"] = pd.concat(
        [
            eligible["high"] - eligible["low"],
            (eligible["high"] - previous_close).abs(),
            (eligible["low"] - previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return eligible, excluded


def _reference_values(completed_daily: pd.DataFrame) -> dict[str, float | None]:
    """Calculate the validated high-low and ATR reference families."""

    values: dict[str, float | None] = {}
    for days in LOOKBACKS:
        high_low = completed_daily["range"].tail(days)
        true_range = completed_daily["true_range"].tail(days)
        values[f"hl_{days}d"] = _finite(high_low.mean()) if len(high_low) >= days else None
        values[f"atr_{days}d"] = _finite(true_range.mean()) if len(true_range) >= days else None

    hl_values = [values[f"hl_{days}d"] for days in LOOKBACKS]
    atr_values = [values[f"atr_{days}d"] for days in LOOKBACKS]
    values["hl_min"] = _finite(min(hl_values)) if all(value is not None for value in hl_values) else None
    values["hl_max"] = _finite(max(hl_values)) if all(value is not None for value in hl_values) else None
    values["atr_min"] = _finite(min(atr_values)) if all(value is not None for value in atr_values) else None
    values["atr_max"] = _finite(max(atr_values)) if all(value is not None for value in atr_values) else None
    return values


def analyze_daily_session(
    frame: pd.DataFrame,
    *,
    current_price: float | None = None,
    as_of: pd.Timestamp | str | None = None,
    reference_days: int = 7,
) -> dict[str, Any]:
    """Return current range geometry using only prior completed daily candles.

    The standard reference is ATR-7d.  ``atr_min`` and ``atr_max`` are exposed
    for the conservative and extended target references.  The current session
    is never used to calculate the historical references.
    """

    rows = frame.copy()
    rows["timestamp"] = pd.to_datetime(rows["timestamp"], utc=True, errors="coerce")
    rows = rows.dropna(subset=["timestamp"]).sort_values("timestamp")
    if rows.empty:
        raise ValueError("No valid OHLCV rows available")

    if as_of is None:
        as_of_ts = rows["timestamp"].max()
    else:
        as_of_ts = pd.Timestamp(as_of)
        if as_of_ts.tzinfo is None:
            as_of_ts = as_of_ts.tz_localize("UTC")
        else:
            as_of_ts = as_of_ts.tz_convert("UTC")

    visible = rows[rows["timestamp"] <= as_of_ts].copy()
    if visible.empty:
        raise ValueError("No candles at or before the requested timestamp")

    session_start = as_of_ts.floor("D")
    daily = _daily_bars(visible)
    completed = daily[daily.index < session_start].copy()
    completed, excluded_sessions = _eligible_reference_sessions(completed)
    references = _reference_values(completed)
    if reference_days not in {3, 7}:
        raise ValueError("reference_days must be 3 or 7")
    standard = references.get(f"atr_{reference_days}d")
    if standard is None or standard <= 0:
        raise ValueError("At least 14 complete active UTC sessions are required")

    current_rows = visible[visible["timestamp"] >= session_start]
    if current_rows.empty:
        # This is possible in the historical replay when the requested session
        # begins after the last stored candle. It is intentionally a zero-range
        # developing session, not a manufactured candle.
        last_close = float(visible.iloc[-1]["close"])
        session_high = last_close
        session_low = last_close
    else:
        session_high = float(current_rows["high"].max())
        session_low = float(current_rows["low"].min())
    if current_price is None:
        price = float(visible.iloc[-1]["close"])
    else:
        price = float(current_price)
    if not np.isfinite(price) or price <= 0:
        raise ValueError("Current price must be positive")
    session_high = max(session_high, price)
    session_low = min(session_low, price)

    observed_range = session_high - session_low
    remaining_allowance = standard - observed_range
    projected_upper = session_low + standard
    projected_lower = session_high - standard
    long_distance = projected_upper - price
    short_distance = price - projected_lower

    directional_fuel = {
        "buy": {
            "target_price": projected_upper,
            "target_distance": long_distance,
            "remaining_distance": max(0.0, long_distance),
            "fuel_remaining_pct": max(0.0, long_distance / standard * 100.0),
            "target_reached": bool(long_distance <= 0),
        },
        "sell": {
            "target_price": projected_lower,
            "target_distance": short_distance,
            "remaining_distance": max(0.0, short_distance),
            "fuel_remaining_pct": max(0.0, short_distance / standard * 100.0),
            "target_reached": bool(short_distance <= 0),
        },
    }

    references["hl_min"] = references.get("hl_min")
    references["hl_max"] = references.get("hl_max")
    references["atr_min"] = references.get("atr_min")
    references["atr_max"] = references.get("atr_max")

    return {
        "session_start": session_start.isoformat(),
        "as_of": as_of_ts.isoformat(),
        "current_price": price,
        "session_high": session_high,
        "session_low": session_low,
        "observed_range": observed_range,
        "range_consumption_pct": observed_range / standard * 100.0,
        "historical_atr": standard,
        # Keep the 7-day key for existing integrations while exposing the
        # selected reference explicitly to the dashboard.
        "historical_atr_7d": references.get("atr_7d"),
        "historical_reference_days": reference_days,
        "remaining_range_allowance": remaining_allowance,
        "projected_upper_boundary": projected_upper,
        "projected_lower_boundary": projected_lower,
        "long_target_distance": long_distance,
        "short_target_distance": short_distance,
        "directional_fuel": directional_fuel,
        "references": references,
        "completed_daily_candles": int(len(completed)),
        "history_start": completed.index.min().isoformat() if not completed.empty else None,
        "history_end": completed.index.max().isoformat() if not completed.empty else None,
        "reference_session_policy": "Most recent complete active UTC sessions; zero-volume, zero-range sessions and incomplete sessions are omitted.",
        "excluded_reference_sessions": excluded_sessions,
        "reference_sessions": {
            f"{days}d": [session.date().isoformat() for session in completed.tail(days).index]
            for days in LOOKBACKS
        },
    }


def target_rows(analysis: dict[str, Any], direction: str, entry: float, stop: float | None = None) -> list[dict[str, Any]]:
    """Build five range-reference rows from the selected historical ATR."""

    if direction not in {"buy", "sell"}:
        raise ValueError("direction must be buy or sell")
    entry = float(entry)
    if not np.isfinite(entry) or entry <= 0:
        raise ValueError("Entry must be positive")
    if stop is not None:
        stop = float(stop)
        if not np.isfinite(stop) or stop <= 0:
            stop = None

    reference = analysis.get("historical_atr") or analysis.get("historical_atr_7d")
    if reference is None or reference <= 0:
        return []
    names = (("80%", 0.80), ("90%", 0.90), ("100%", 1.00), ("110%", 1.10), ("120%", 1.20))
    session_low = float(analysis["session_low"])
    session_high = float(analysis["session_high"])
    price = float(analysis["current_price"])
    rows: list[dict[str, Any]] = []
    for label, multiplier in names:
        target_distance = float(reference) * multiplier
        target_price = session_low + target_distance if direction == "buy" else session_high - target_distance
        directional_distance = target_price - entry if direction == "buy" else entry - target_price
        movement_pct = directional_distance / entry * 100.0
        reward_risk = None
        risk_distance = None
        if stop is not None:
            risk_distance = entry - stop if direction == "buy" else stop - entry
            if risk_distance > 0 and directional_distance > 0:
                reward_risk = directional_distance / risk_distance
        rows.append(
            {
                "label": label,
                "reference_key": f"range_{int(multiplier * 100)}pct",
                "range_pct": int(multiplier * 100),
                "reference_range": target_distance,
                "target_price": float(target_price),
                "directional_distance": float(directional_distance),
                "movement_pct": float(movement_pct),
                "target_ahead": bool(directional_distance > 0),
                "already_exceeded": bool(directional_distance <= 0),
                "reward_risk": _finite(reward_risk),
                "risk_distance": _finite(risk_distance),
                "from_current_price": float(target_price - price if direction == "buy" else price - target_price),
            }
        )
    return rows


def validate_stop(direction: str, entry: float, stop: float | None) -> str | None:
    """Return a plain-language stop validation message, if invalid."""

    if stop is None or stop == "":
        return None
    try:
        entry_value = float(entry)
        stop_value = float(stop)
    except (TypeError, ValueError):
        return "Enter a valid stop-loss price."
    if direction == "buy" and stop_value >= entry_value:
        return "For a Buy, the stop-loss must be below the entry price."
    if direction == "sell" and stop_value <= entry_value:
        return "For a Sell, the stop-loss must be above the entry price."
    return None
