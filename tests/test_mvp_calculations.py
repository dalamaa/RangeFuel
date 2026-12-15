from __future__ import annotations

import pandas as pd
import pytest

from src.mvp_calculations import analyze_daily_session, target_rows, validate_stop


def synthetic_candles() -> pd.DataFrame:
    rows = []
    for day in range(17):
        date = pd.Timestamp("2026-01-01", tz="UTC") + pd.Timedelta(days=day)
        base = 100 + day
        rows.append({"timestamp": date + pd.Timedelta(hours=12), "open": base, "high": base + 10, "low": base - 5, "close": base + 3, "volume": 1})
    # The developing session has a wider observed range and a current price
    # inside it; its range must not alter the prior ATR references.
    current = pd.Timestamp("2026-01-18", tz="UTC")
    rows.extend([
        {"timestamp": current + pd.Timedelta(hours=9), "open": 117, "high": 120, "low": 110, "close": 116, "volume": 1},
        {"timestamp": current + pd.Timedelta(hours=10), "open": 116, "high": 125, "low": 105, "close": 118, "volume": 1},
    ])
    return pd.DataFrame(rows)


def test_daily_references_exclude_developing_session() -> None:
    frame = synthetic_candles()
    result = analyze_daily_session(frame, current_price=118, as_of="2026-01-18T11:00:00Z")

    assert result["session_high"] == 125
    assert result["session_low"] == 105
    assert result["observed_range"] == 20
    assert result["historical_atr_7d"] == 15
    assert result["remaining_range_allowance"] == -5
    assert result["projected_upper_boundary"] == 120
    assert result["projected_lower_boundary"] == 110
    assert result["long_target_distance"] == 2
    assert result["short_target_distance"] == 8
    assert result["directional_fuel"]["buy"] == {
        "target_price": 120,
        "target_distance": 2,
        "remaining_distance": 2,
        "fuel_remaining_pct": pytest.approx(2 / 15 * 100),
        "target_reached": False,
    }
    assert result["directional_fuel"]["sell"] == {
        "target_price": 110,
        "target_distance": 8,
        "remaining_distance": 8,
        "fuel_remaining_pct": pytest.approx(8 / 15 * 100),
        "target_reached": False,
    }
    assert result["range_consumption_pct"] == 20 / 15 * 100


def test_buy_targets_cover_all_reference_levels() -> None:
    result = analyze_daily_session(synthetic_candles(), current_price=118, as_of="2026-01-18T11:00:00Z")
    targets = target_rows(result, "buy", entry=118, stop=110)

    assert [row["label"] for row in targets] == ["80%", "90%", "100%", "110%", "120%"]
    assert [row["reference_range"] for row in targets] == pytest.approx([12, 13.5, 15, 16.5, 18])
    assert [row["target_price"] for row in targets] == pytest.approx([117, 118.5, 120, 121.5, 123])
    assert [row["directional_distance"] for row in targets] == pytest.approx([-1, 0.5, 2, 3.5, 5])
    assert [row["from_current_price"] for row in targets] == pytest.approx([-1, 0.5, 2, 3.5, 5])
    assert [row["target_ahead"] for row in targets] == [False, True, True, True, True]
    assert targets[0]["reward_risk"] is None
    assert [row["reward_risk"] for row in targets[1:]] == pytest.approx([0.0625, 0.25, 0.4375, 0.625])
    assert [row["movement_pct"] for row in targets] == pytest.approx([(-1 / 118) * 100, (0.5 / 118) * 100, (2 / 118) * 100, (3.5 / 118) * 100, (5 / 118) * 100])


def test_directional_fuel_replenishes_without_new_session_extreme() -> None:
    frame = synthetic_candles()
    moved_up = analyze_daily_session(frame, current_price=124, as_of="2026-01-18T11:00:00Z")
    retraced = analyze_daily_session(frame, current_price=106, as_of="2026-01-18T11:00:00Z")

    assert moved_up["session_high"] == retraced["session_high"] == 125
    assert moved_up["session_low"] == retraced["session_low"] == 105
    assert moved_up["directional_fuel"]["buy"]["target_price"] == retraced["directional_fuel"]["buy"]["target_price"] == 120
    assert moved_up["directional_fuel"]["buy"]["target_reached"] is True
    assert moved_up["directional_fuel"]["buy"]["fuel_remaining_pct"] == 0
    assert retraced["directional_fuel"]["buy"]["fuel_remaining_pct"] == pytest.approx(14 / 15 * 100)


def test_sell_targets_cover_all_reference_levels_and_validate_stop() -> None:
    result = analyze_daily_session(synthetic_candles(), current_price=118, as_of="2026-01-18T11:00:00Z")
    targets = target_rows(result, "sell", entry=118, stop=125)

    assert validate_stop("buy", 118, 120) is not None
    assert validate_stop("sell", 118, 110) is not None
    assert validate_stop("sell", 118, 125) is None
    assert [row["label"] for row in targets] == ["80%", "90%", "100%", "110%", "120%"]
    assert [row["target_price"] for row in targets] == pytest.approx([113, 111.5, 110, 108.5, 107])
    assert [row["directional_distance"] for row in targets] == pytest.approx([5, 6.5, 8, 9.5, 11])
    assert [row["from_current_price"] for row in targets] == pytest.approx([5, 6.5, 8, 9.5, 11])
    assert all(row["target_ahead"] for row in targets)
    assert [row["reward_risk"] for row in targets] == pytest.approx([5 / 7, 6.5 / 7, 8 / 7, 9.5 / 7, 11 / 7])


def test_no_future_candle_lookahead() -> None:
    frame = synthetic_candles()
    before = analyze_daily_session(frame, current_price=118, as_of="2026-01-18T11:00:00Z")
    future = pd.concat([
        frame,
        pd.DataFrame([{
            "timestamp": pd.Timestamp("2026-01-18T15:00:00Z"), "open": 118, "high": 500, "low": 1, "close": 200, "volume": 1,
        }]),
    ], ignore_index=True)
    after = analyze_daily_session(future, current_price=118, as_of="2026-01-18T11:00:00Z")

    assert before["historical_atr_7d"] == after["historical_atr_7d"]
    assert before["projected_upper_boundary"] == after["projected_upper_boundary"]


def test_inactive_and_incomplete_sessions_are_not_used_as_references() -> None:
    rows = []
    for day in range(17):
        date = pd.Timestamp("2026-02-01", tz="UTC") + pd.Timedelta(days=day)
        for candle in range(288):
            timestamp = date + pd.Timedelta(minutes=candle * 5)
            price = 100 + day + (10 if candle == 1 else 0)
            rows.append(
                {
                    "timestamp": timestamp,
                    "open": price,
                    "high": price,
                    "low": price,
                    "close": price,
                    "volume": 1,
                }
            )

    inactive_date = pd.Timestamp("2026-02-15", tz="UTC")
    flat_active_date = pd.Timestamp("2026-02-14", tz="UTC")
    incomplete_date = pd.Timestamp("2026-02-16", tz="UTC")
    for row in rows:
        if row["timestamp"].floor("D") == flat_active_date:
            row.update({"open": 114, "high": 114, "low": 114, "close": 114, "volume": 5})
        if row["timestamp"].floor("D") == inactive_date:
            row.update({"open": 115, "high": 115, "low": 115, "close": 115, "volume": 0})
    rows = [row for row in rows if row["timestamp"].floor("D") != incomplete_date or row["timestamp"].minute < 10]
    current = pd.Timestamp("2026-02-18", tz="UTC")
    rows.extend(
        [
            {"timestamp": current, "open": 120, "high": 122, "low": 120, "close": 121, "volume": 1},
            {"timestamp": current + pd.Timedelta(minutes=5), "open": 121, "high": 123, "low": 119, "close": 122, "volume": 1},
        ]
    )

    result = analyze_daily_session(pd.DataFrame(rows), current_price=122, as_of="2026-02-18T00:10:00Z")

    assert result["reference_sessions"]["3d"] == ["2026-02-13", "2026-02-14", "2026-02-17"]
    excluded = {row["date"]: row["reason"] for row in result["excluded_reference_sessions"]}
    assert "2026-02-14" not in excluded
    assert excluded["2026-02-15"] == "zero-volume, zero-range session"
    assert excluded["2026-02-16"] == "incomplete UTC session"
