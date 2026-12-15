"""RangeFuel MVP web application.

The app is intentionally small: Flask serves the trade-planning surface and
the server owns CoinGecko credentials, market requests, caching, and all range
calculations.  The browser only receives sanitized market and planning data.
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import requests
from flask import Flask, jsonify, render_template, request

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"
DEMO_DATA_PATH = DATA_DIR / "demo_scenarios.json"
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from config import get_coingecko_api_key  # noqa: E402
from mvp_calculations import analyze_daily_session, target_rows, validate_stop  # noqa: E402


API_ROOT = "https://pro-api.coingecko.com/api/v3"
NETWORK = "solana"
LIVE_CACHE_SECONDS = 45

ASSETS: dict[str, dict[str, str]] = {
    "gold": {
        "asset_id": "pax-gold",
        "research_key": "tokenized_gold",
        "name": "PAX Gold",
        "short_name": "Tokenized gold",
        "symbol": "PAXG",
        "token_address": "5GgRAEmv8ZxF2PR5hY72Qs5x1bnQ6UK2RbTPoqJ3wSwW",
        "pool_name": "PAXG / USDC",
    },
    "sp500": {
        "asset_id": "sp500-xstock",
        "research_key": "tokenized_sp500",
        "name": "SP500 xStock",
        "short_name": "Tokenized S&P 500",
        "symbol": "SPYX",
        "token_address": "XsoCS1TfEyfFhfvj8EtZ528L3CaKBDBRqRapnBbDF2W",
        "pool_name": "SPYx / USDC",
    },
}


class MarketDataError(RuntimeError):
    """A safe, user-facing market data error with no request secrets."""


class CoinGeckoLiveClient:
    """Small cached client for the token identity and token OHLCV endpoints."""

    def __init__(self, cache_dir: Path):
        self.api_key = get_coingecko_api_key()
        self.cache_dir: Path | None = cache_dir
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            # Vercel's deployed filesystem is read-only. Keep a best-effort
            # per-instance cache in /tmp, then continue without a cache if it
            # is unavailable.
            self.cache_dir = Path("/tmp/rangefuel-cache")
            try:
                self.cache_dir.mkdir(parents=True, exist_ok=True)
            except OSError:
                self.cache_dir = None
        self.session = requests.Session()
        self.session.headers.update({"accept": "application/json"})
        if self.api_key:
            self.session.headers.update({"x-cg-pro-api-key": self.api_key})

    def get_json(self, path: str, params: dict[str, Any], cache_name: str) -> Any:
        if not self.api_key:
            raise MarketDataError("CoinGecko API key is not configured on the server.")
        cache_path = self.cache_dir / cache_name if self.cache_dir is not None else None
        if cache_path is not None and cache_path.exists() and time.time() - cache_path.stat().st_mtime < LIVE_CACHE_SECONDS:
            try:
                return json.loads(cache_path.read_text())
            except (OSError, ValueError):
                pass
        try:
            response = self.session.get(f"{API_ROOT}{path}", params=params, timeout=20)
        except requests.RequestException as exc:
            raise MarketDataError("CoinGecko could not be reached right now.") from exc
        if response.status_code != 200:
            # Do not send response bodies or request details to the browser.
            raise MarketDataError(f"CoinGecko returned HTTP {response.status_code}.")
        try:
            payload = response.json()
        except ValueError as exc:
            raise MarketDataError("CoinGecko returned an unreadable response.") from exc
        if cache_path is not None:
            try:
                cache_path.write_text(json.dumps(payload))
            except OSError:
                # A read-only deployment can still serve the response.
                pass
        return payload


def _asset(asset_key: str) -> dict[str, str]:
    if asset_key not in ASSETS:
        raise MarketDataError("Choose one of the supported tokenized assets.")
    return ASSETS[asset_key]


def _load_history(asset: dict[str, str]) -> pd.DataFrame:
    path = DATA_DIR / "raw" / asset["asset_id"] / "fine" / "token_ohlcv_5m_recent_90d.csv"
    if not path.exists():
        raise MarketDataError("The validated 5-minute history is not available in this deployment.")
    try:
        frame = pd.read_csv(path)
    except (OSError, pd.errors.ParserError) as exc:
        raise MarketDataError("The historical market data could not be read.") from exc
    frame["timestamp"] = pd.to_datetime(frame["timestamp"], utc=True, errors="coerce")
    for column in ("open", "high", "low", "close", "volume"):
        if column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame = frame.dropna(subset=["timestamp", "open", "high", "low", "close"])
    frame = frame[(frame[["open", "high", "low", "close"]] > 0).all(axis=1)]
    return frame.drop_duplicates("timestamp").sort_values("timestamp").reset_index(drop=True)


def _load_demo_definitions() -> list[dict[str, Any]]:
    if not DEMO_DATA_PATH.exists():
        raise MarketDataError("The historical demo is not available in this deployment.")
    try:
        payload = json.loads(DEMO_DATA_PATH.read_text())
    except (OSError, ValueError) as exc:
        raise MarketDataError("The historical demo could not be read.") from exc
    scenarios = payload.get("scenarios") if isinstance(payload, dict) else None
    if not isinstance(scenarios, list) or not scenarios:
        raise MarketDataError("The historical demo has no scenarios.")
    return [scenario for scenario in scenarios if isinstance(scenario, dict)]


def _demo_definition(scenario_id: str) -> dict[str, Any]:
    for scenario in _load_demo_definitions():
        if scenario.get("id") == scenario_id:
            return scenario
    raise MarketDataError("That historical demo scenario is not available.")


def _demo_summary(scenario: dict[str, Any]) -> dict[str, Any]:
    asset = _asset(str(scenario["asset"]))
    return {
        "id": scenario["id"],
        "title": scenario["title"],
        "tab_label": scenario["tab_label"],
        "asset": scenario["asset"],
        "asset_name": asset["short_name"],
        "direction": scenario["direction"],
        "event_timestamp": scenario["event_timestamp"],
        "description": scenario["description"],
        "entry_label": scenario["entry_label"],
        "plan": scenario["plan"],
        "plan_options": scenario.get("plan_options", [scenario["plan"]]),
        "threshold_pct": scenario["threshold_pct"],
    }


def _compact_elapsed(hours: float | None) -> str:
    if hours is None:
        return ""
    minutes = max(0, round(float(hours) * 60))
    if minutes >= 60:
        return f"{minutes // 60}h {minutes % 60:02d}m"
    return f"{minutes}m"


def _hero_replay_chart() -> dict[str, Any]:
    """Prepare the compact, verified gold replay shown in the homepage hero."""

    scenario = _demo_definition("take-profit-before-reversal-gold")
    outcome = scenario["outcome"]
    source_candles = outcome.get("future_candles", [])
    stop_timestamp = pd.Timestamp(str(outcome["stop"]["timestamp"]), tz="UTC")
    candles = [
        candle
        for candle in source_candles
        if pd.Timestamp(str(candle["timestamp"]), tz="UTC") <= stop_timestamp
    ]
    if not candles:
        raise MarketDataError("The homepage historical replay is not available.")

    entry = float(candles[0]["open"])
    levels = [
        ("Stop-loss", "is-stop", float(outcome["stop"]["price"])),
        ("Sell entry", "is-entry", entry),
        ("Typical target", "is-typical", float(outcome["typical_target"]["price"])),
        ("Original take-profit", "is-original", float(outcome["original_take_profit"]["price"])),
    ]
    all_prices = [
        float(candle[key])
        for candle in candles
        for key in ("high", "low")
    ] + [level[2] for level in levels]
    price_high = max(all_prices)
    price_low = min(all_prices)
    price_span = max(price_high - price_low, 1.0)
    chart_width = 520
    chart_height = 242
    plot_left = 112
    plot_right = 510
    plot_top = 16
    plot_bottom = 184
    plot_span = price_span * 1.08
    chart_high = price_high + (plot_span - price_span) / 2
    chart_low = price_low - (plot_span - price_span) / 2

    def x_for_index(index: int) -> float:
        if len(candles) == 1:
            return float(plot_left)
        return plot_left + index * (plot_right - plot_left) / (len(candles) - 1)

    def y_for_price(price: float) -> float:
        return plot_top + (chart_high - price) * (plot_bottom - plot_top) / (chart_high - chart_low)

    chart_candles = []
    for index, candle in enumerate(candles):
        open_price = float(candle["open"])
        close_price = float(candle["close"])
        open_y = y_for_price(open_price)
        close_y = y_for_price(close_price)
        x = x_for_index(index)
        chart_candles.append(
            {
                "x": round(x, 2),
                "body_x": round(x - 3.4, 2),
                "body_y": round(min(open_y, close_y), 2),
                "body_height": round(max(abs(open_y - close_y), 2), 2),
                "high_y": round(y_for_price(float(candle["high"])), 2),
                "low_y": round(y_for_price(float(candle["low"])), 2),
                "favorable": close_price <= open_price,
            }
        )

    level_views = [
        {
            "label": label,
            "class_name": class_name,
            "price": _money(price),
            "y": round(y_for_price(price), 2),
        }
        for label, class_name, price in levels
    ]
    grid_prices = [
        chart_high,
        chart_low + (chart_high - chart_low) * 0.25,
        chart_low + (chart_high - chart_low) * 0.5,
        chart_low + (chart_high - chart_low) * 0.75,
        chart_low,
    ]
    candle_index = {
        str(pd.Timestamp(str(candle["timestamp"]), tz="UTC")): index
        for index, candle in enumerate(candles)
    }

    def event_view(kind: str, label: str, timestamp: str, hours: float | None, price: float) -> dict[str, Any]:
        event_time = pd.Timestamp(timestamp, tz="UTC")
        timestamp_key = str(event_time)
        index = candle_index.get(
            timestamp_key,
            min(
                range(len(candles)),
                key=lambda item: abs(
                    pd.Timestamp(str(candles[item]["timestamp"]), tz="UTC").value - event_time.value
                ),
            ),
        )
        return {
            "kind": kind,
            "label": label,
            "elapsed": _compact_elapsed(hours),
            "x": round(x_for_index(index), 2),
            "y": round(y_for_price(price), 2),
        }

    events = [
        event_view(
            "typical",
            "Typical target reached",
            str(outcome["typical_target"]["timestamp"]),
            outcome["typical_target"]["hours"],
            float(outcome["typical_target"]["price"]),
        ),
        event_view(
            "reversal",
            "Reversed through entry",
            str(outcome["reversal_after_typical_target"]["timestamp"]),
            outcome["reversal_after_typical_target"]["hours"],
            entry,
        ),
        event_view(
            "stop",
            "Stop crossed",
            str(outcome["stop"]["timestamp"]),
            outcome["stop"]["hours"],
            float(outcome["stop"]["price"]),
        ),
    ]
    event_date = pd.Timestamp(str(scenario["event_timestamp"]), tz="UTC")
    return {
        "asset_label": "Tokenized gold · PAXG",
        "date_label": event_date.strftime("%d %b %Y"),
        "direction": "Sell",
        "levels": level_views,
        "grid_y": [round(y_for_price(price), 2) for price in grid_prices],
        "candles": chart_candles,
        "events": events,
        "plot_left": plot_left,
        "plot_right": plot_right,
        "plot_top": plot_top,
        "plot_bottom": plot_bottom,
        "chart_width": chart_width,
        "chart_height": chart_height,
        "typical_price": _money(float(outcome["typical_target"]["price"])),
        "original_price": _money(float(outcome["original_take_profit"]["price"])),
        "entry_price": _money(entry),
    }


def _demo_lesson(demo: dict[str, Any], outcome: dict[str, Any]) -> str:
    """Explain the revealed path using the stored 5-minute observations."""

    original = outcome["original_take_profit"]
    typical = outcome["typical_target"]
    stop = outcome["stop"]
    direction_word = "Buy" if demo["direction"] == "buy" else "Sell"
    sentences = []
    if original["reached"]:
        sentences.append(f"The hypothetical {direction_word} take-profit was reached {elapsed_hours(original['hours'])} after the decision.")
    else:
        sentences.append("The hypothetical take-profit was not reached during the 24-hour observation window.")
    if typical["reached"]:
        sentences.append(f"The typical directional target was reached {elapsed_hours(typical['hours'])} after the decision.")
    else:
        sentences.append("The typical directional target was not reached during the same window.")
    if not original["reached"] and outcome.get("max_adverse_move", 0) > 0:
        sentences.append(f"Price moved against the historical entry by {_money(float(outcome['max_adverse_move']))} before the end of the observation window.")
    if stop["reached"]:
        sentences.append(f"The illustrative stop-loss was crossed {elapsed_hours(stop['hours'])} after the decision.")
    else:
        sentences.append("The illustrative stop-loss was not crossed during the same window.")
    plan_outcomes = outcome.get("plan_outcomes", [])
    if len(plan_outcomes) > 1:
        plans = "; ".join(
            f"{plan.get('label', 'Plan')}: {'reached' if plan['take_profit']['reached'] else 'not reached'}"
            for plan in plan_outcomes
        )
        sentences.append(f"Using the same stop-loss, the alternative plans ended as follows: {plans}.")
    reversal = outcome.get("reversal_after_typical_target")
    if reversal and reversal.get("reached"):
        sentences.append("After the typical target was crossed, price moved back through the historical entry before the original target was reached.")
    if outcome.get("session_range_expansion_after_observation", 0) > 0:
        sentences.append(
            f"The session also added {_money(float(outcome['session_range_expansion_after_observation']))} of range after the observation; the typical move was not a hard limit."
        )
    return " ".join(sentences)


def _demo_implication(demo: dict[str, Any]) -> str:
    plan = demo["plan"]
    rangefuel = demo["rangefuel"]
    direction_word = "upside" if demo["direction"] == "buy" else "downside"
    planned_rr = f"{float(plan['planned_reward_risk']):.2f}:1" if plan.get("planned_reward_risk") is not None else "not available"
    typical_distance = rangefuel.get("typical_target_distance")
    typical_rr = rangefuel.get("typical_reward_risk")
    required_pct = float(rangefuel["original_target_required_pct"])
    if typical_distance is None or typical_distance <= 0:
        return (
            f"The typical {direction_word} target is not ahead of the entry. "
            f"Your original {planned_rr} plan would require {required_pct:.1f}% of a typical move from entry."
        )
    typical_rr_text = f"{float(typical_rr):.2f}:1" if typical_rr is not None else "no positive reward"
    return (
        f"At the typical {direction_word} target, your planned {planned_rr} reward versus risk becomes {typical_rr_text}; the take-profit needs {required_pct:.1f}% of a typical move from entry."
    )


def elapsed_hours(hours: float | None) -> str:
    if hours is None:
        return ""
    if hours < 1:
        return f"{round(hours * 60):.0f} minutes"
    return f"{hours:.1f} hours"


def _parse_ohlcv(payload: Any) -> pd.DataFrame:
    rows = (((payload or {}).get("data") or {}).get("attributes") or {}).get("ohlcv_list") or []
    valid = [row for row in rows if isinstance(row, list) and len(row) >= 6]
    if not valid:
        return pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume"])
    frame = pd.DataFrame(valid, columns=["timestamp_s", "open", "high", "low", "close", "volume"])
    frame["timestamp"] = pd.to_datetime(pd.to_numeric(frame["timestamp_s"]), unit="s", utc=True, errors="coerce")
    for column in ("open", "high", "low", "close", "volume"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame = frame.dropna(subset=["timestamp", "open", "high", "low", "close"])
    return frame[["timestamp", "open", "high", "low", "close", "volume"]]


def _merge_frames(history: pd.DataFrame, live: pd.DataFrame) -> pd.DataFrame:
    if live.empty:
        return history
    merged = pd.concat([history, live], ignore_index=True)
    return merged.drop_duplicates("timestamp", keep="last").sort_values("timestamp").reset_index(drop=True)


def _load_evidence() -> list[dict[str, Any]]:
    """Load the final corrected, direction-agnostic evidence used in the UI.

    This is intentionally a compact summary of the existing final correction,
    not a new experiment. It reports the 7-day ATR continuation proxy over the
    70–100% trigger rows, both directions, and the following-24-hour horizon.
    The rows overlap across thresholds, so the UI presents ranges rather than
    implying one independent estimate.
    """

    path = DATA_DIR / "results" / "direction_agnostic_daily_validation_focus_summary.csv"
    if not path.exists():
        return []
    rows = pd.read_csv(path)
    rows = rows[
        (rows["period"] == "combined_existing_periods")
        & (rows["reference"] == "atr_7d")
        & (rows["directional_proxy"] == "continuation")
        & (rows["horizon"] == "next_24h")
        & (rows["trigger_threshold_pct"].isin([70, 80, 90, 100]))
    ]

    def range_label(values: pd.Series, suffix: str = "%") -> str:
        values = pd.to_numeric(values, errors="coerce").dropna()
        if values.empty:
            return "—"
        low, high = float(values.min()), float(values.max())
        return f"{low:.1f}{suffix}" if low == high else f"{low:.1f}–{high:.1f}{suffix}"

    output: list[dict[str, Any]] = []
    for asset_key, asset in (("gold", "tokenized_gold"), ("sp500", "tokenized_sp500")):
        asset_rows = rows[rows["asset"] == asset]
        if asset_rows.empty:
            continue
        output.append(
            {
                "asset_key": asset_key,
                "asset": ASSETS[asset_key]["short_name"],
                "event_count": int(pd.to_numeric(asset_rows["event_direction_count"]).sum()),
                "eligible_count": int(pd.to_numeric(asset_rows["target_eligible"]).sum()),
                "observable_count": int(pd.to_numeric(asset_rows["observable_count"]).sum()),
                "target_hit_rate_label": range_label(asset_rows["target_hit_after_pct"]),
                "baseline_label": range_label(asset_rows["matched_baseline_rate_pct"]),
                "delta_label": range_label(asset_rows["target_delta_pp"], " pp"),
                "delta_ci_low_label": range_label(asset_rows["target_delta_block_ci_low_pp"], " pp"),
            }
        )
    return output


def _replay_timestamp(frame: pd.DataFrame) -> pd.Timestamp:
    """Pick a deterministic, clearly historical replay point from stored data."""

    requested = pd.Timestamp("2026-10-15T12:00:00Z")
    eligible = frame[frame["timestamp"] <= requested]
    if eligible.empty:
        return frame["timestamp"].iloc[len(frame) // 2]
    return eligible["timestamp"].iloc[-1]


def _money(value: float | None) -> str | None:
    if value is None:
        return None
    magnitude = abs(value)
    decimals = 2 if magnitude >= 1 else 4
    return f"${value:,.{decimals}f}"


def _explanation(analysis: dict[str, Any], targets: list[dict[str, Any]], direction: str) -> str:
    consumption = analysis["range_consumption_pct"]
    standard = next((row for row in targets if row["label"] == "100%"), None)
    direction_word = "Buy" if direction == "buy" else "Sell"
    if standard is None:
        return "The standard reference is unavailable until enough completed daily candles are loaded."
    if not standard["target_ahead"]:
        return (
            f"Today's move has reached {consumption:.0f}% of its {analysis['historical_reference_days']}-day average. "
            f"The standard {direction_word} target is already behind the planned entry, so review the trade before chasing it."
        )
    return (
        f"Today's move has reached {consumption:.0f}% of its {analysis['historical_reference_days']}-day average. "
        f"The standard {direction_word} target is {_money(standard['directional_distance'])} away "
        f"({standard['movement_pct']:.2f}%). These are planning references, not guarantees."
    )


def build_dashboard(asset_key: str, mode: str, direction: str, entry_arg: str | None, stop_arg: str | None, reference_days: int = 7) -> dict[str, Any]:
    asset = _asset(asset_key)
    history = _load_history(asset)
    client = CoinGeckoLiveClient(DATA_DIR / "cache")
    stale = False
    stale_reason: str | None = None
    live_price: float | None = None
    live_candles = pd.DataFrame()
    replay_at: pd.Timestamp | None = None
    fetched_at = datetime.now(timezone.utc)

    if mode == "replay":
        replay_at = _replay_timestamp(history)
        visible = history[history["timestamp"] <= replay_at].copy()
        analysis = analyze_daily_session(visible, current_price=float(visible.iloc[-1]["close"]), as_of=replay_at, reference_days=reference_days)
        price_timestamp = replay_at
        freshness = "Historical replay"
    else:
        try:
            token_payload = client.get_json(
                f"/onchain/networks/{NETWORK}/tokens/{asset['token_address']}",
                {"include": "top_pools"},
                f"mvp_{asset_key}_token.json",
            )
            attributes = ((token_payload or {}).get("data") or {}).get("attributes") or {}
            live_price = float(attributes.get("price_usd")) if attributes.get("price_usd") is not None else None
            live_candles = _parse_ohlcv(
                client.get_json(
                    f"/onchain/networks/{NETWORK}/tokens/{asset['token_address']}/ohlcv/minute",
                    {
                        "aggregate": 5,
                        "before_timestamp": int(time.time()),
                        "limit": 1000,
                        "currency": "usd",
                        "include_empty_intervals": "true",
                    },
                    f"mvp_{asset_key}_ohlcv_5m.json",
                )
            )
            if live_price is None or live_candles.empty:
                raise MarketDataError("CoinGecko did not return a current price and candle set.")
            merged = _merge_frames(history, live_candles)
            analysis = analyze_daily_session(merged, current_price=live_price, as_of=pd.Timestamp.now(tz="UTC"), reference_days=reference_days)
            price_timestamp = live_candles["timestamp"].max()
            freshness = "Live CoinGecko data"
        except MarketDataError as exc:
            stale = True
            stale_reason = str(exc)
            replay_at = history["timestamp"].iloc[-1]
            visible = history[history["timestamp"] <= replay_at].copy()
            analysis = analyze_daily_session(visible, current_price=float(visible.iloc[-1]["close"]), as_of=replay_at, reference_days=reference_days)
            price_timestamp = replay_at
            freshness = "Stored CoinGecko snapshot"

    try:
        entry = float(entry_arg) if entry_arg not in (None, "") else float(analysis["current_price"])
    except (TypeError, ValueError):
        entry = float(analysis["current_price"])
    try:
        stop = float(stop_arg) if stop_arg not in (None, "") else None
    except (TypeError, ValueError):
        stop = None
    stop_error = validate_stop(direction, entry, stop)
    valid_stop = None if stop_error else stop
    targets = target_rows(analysis, direction, entry, valid_stop)
    consumption = float(analysis["range_consumption_pct"])

    return {
        "asset": {
            "key": asset_key,
            "name": asset["name"],
            "short_name": asset["short_name"],
            "symbol": asset["symbol"],
            "pool_name": asset["pool_name"],
        },
        "mode": mode,
        "is_replay": mode == "replay",
        "status": "stale" if stale else ("replay" if mode == "replay" else "live"),
        "stale_reason": stale_reason,
        "freshness": freshness,
        "fetched_at": fetched_at.isoformat(),
        "price_timestamp": price_timestamp.isoformat(),
        "analysis": analysis,
        "targets": targets,
        "direction": direction,
        "reference_days": reference_days,
        "entry": entry,
        "stop": valid_stop,
        "stop_error": stop_error,
        "explanation": _explanation(analysis, targets, direction),
        "warning": consumption >= 90.0,
        "coingecko": {
            "provider": "CoinGecko Analyst API",
            "network": "Solana",
            "source": "On-chain token OHLCV, 5-minute candles aggregated into UTC daily sessions",
        },
        "evidence": _load_evidence(),
    }


def build_demo_dashboard(scenario_id: str, reveal: bool = False) -> dict[str, Any]:
    """Build one historical demo view without making a live API request."""

    scenario = _demo_definition(scenario_id)
    asset = _asset(str(scenario["asset"]))
    history = _load_history(asset)
    observation = pd.Timestamp(str(scenario["event_timestamp"]), tz="UTC")
    visible = history[history["timestamp"] <= observation].copy()
    if visible.empty:
        raise MarketDataError("The historical demo candle is not available.")

    direction = str(scenario["direction"])
    current_price = float(visible.iloc[-1]["close"])
    analysis = analyze_daily_session(
        visible,
        current_price=current_price,
        as_of=observation,
        reference_days=7,
    )
    plan = scenario["plan"]
    plan_definitions = scenario.get("plan_options", [plan])
    plan_views = []
    for plan_definition in plan_definitions:
        target_multiple = float(plan_definition["target_multiple"])
        stop_multiple = float(plan_definition["stop_multiple"])
        stop = current_price - analysis["historical_atr"] * stop_multiple if direction == "buy" else current_price + analysis["historical_atr"] * stop_multiple
        original_take_profit = current_price + analysis["historical_atr"] * target_multiple if direction == "buy" else current_price - analysis["historical_atr"] * target_multiple
        risk_distance = abs(current_price - stop)
        planned_reward_distance = abs(original_take_profit - current_price)
        plan_views.append(
            {
                "id": plan_definition.get("id"),
                "label": plan_definition.get("label") or f"{planned_reward_distance / risk_distance:.1f}:1 plan",
                "entry": current_price,
                "intended_take_profit": original_take_profit,
                "intended_stop_loss": stop,
                "planned_reward_distance": planned_reward_distance,
                "planned_risk_distance": risk_distance,
                "planned_reward_risk": planned_reward_distance / risk_distance if risk_distance > 0 else None,
                "target_multiple": target_multiple,
                "stop_multiple": stop_multiple,
            }
        )
    primary = next(
        (
            view
            for view in plan_views
            if view["target_multiple"] == float(plan["target_multiple"])
            and view["stop_multiple"] == float(plan["stop_multiple"])
        ),
        plan_views[0],
    )
    stop_error = validate_stop(direction, current_price, primary["intended_stop_loss"])
    valid_stop = None if stop_error else primary["intended_stop_loss"]
    targets = target_rows(analysis, direction, current_price, valid_stop)
    typical_target = next((row for row in targets if row["range_pct"] == 100), None)
    typical_reward_risk = typical_target.get("reward_risk") if typical_target else None
    extended_target = next((row for row in targets if row["range_pct"] == 120), None)
    demo = _demo_summary(scenario)
    demo.update(
        {
            "revealed": bool(reveal),
            "window": scenario["outcome"]["window"],
            "outcome": scenario["outcome"] if reveal else None,
            "plan": {
                **primary,
                "intended_stop_loss": valid_stop,
            },
            "plan_options": plan_views,
            "rangefuel": {
                "fuel_used_pct": max(0.0, float(analysis["range_consumption_pct"])),
                "fuel_remaining_pct": max(0.0, 100.0 - float(analysis["range_consumption_pct"])),
                "typical_move": float(analysis["historical_atr"]),
                "observed_range": float(analysis["observed_range"]),
                "typical_target_price": typical_target["target_price"] if typical_target else None,
                "typical_target_distance": typical_target["directional_distance"] if typical_target else None,
                "typical_target_ahead": typical_target["target_ahead"] if typical_target else False,
                "typical_reward_risk": typical_reward_risk,
                "extended_target_price": extended_target["target_price"] if extended_target else None,
                "extended_target_distance": extended_target["directional_distance"] if extended_target else None,
                "extended_target_ahead": extended_target["target_ahead"] if extended_target else False,
                "original_target_required_pct": primary["planned_reward_distance"] / float(analysis["historical_atr"]) * 100.0,
            },
        }
    )
    demo["implication"] = _demo_implication(demo)
    if reveal:
        demo["lesson"] = _demo_lesson(demo, scenario["outcome"])
        demo["takeaway"] = scenario.get("takeaway")
        demo["verification"] = scenario.get("verification")
    else:
        demo["verification"] = None
    target_row = next((row for row in targets if row["range_pct"] == 100), None)
    return {
        "asset": {
            "key": str(scenario["asset"]),
            "name": asset["name"],
            "short_name": asset["short_name"],
            "symbol": asset["symbol"],
            "pool_name": asset["pool_name"],
        },
        "mode": "demo",
        "is_replay": True,
        "is_demo": True,
        "status": "demo",
        "stale_reason": None,
        "freshness": "Historical demo",
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "price_timestamp": observation.isoformat(),
        "analysis": analysis,
        "targets": targets,
        "direction": direction,
        "reference_days": 7,
        "entry": current_price,
        "stop": valid_stop,
        "stop_error": stop_error,
        "explanation": _explanation(analysis, targets, direction),
        "warning": float(analysis["range_consumption_pct"]) >= 90.0,
        "coingecko": {
            "provider": "CoinGecko Analyst API",
            "network": "Solana",
            "source": "Cached CoinGecko token OHLCV, 5-minute candles aggregated into UTC daily sessions",
        },
        "evidence": _load_evidence(),
        "demo": demo,
        "demo_target": target_row,
    }


app = Flask(__name__, static_folder="public/static")


@app.get("/")
def index() -> str:
    return render_template("index.html", hero_replay=_hero_replay_chart())


@app.get("/demo")
def demo_page() -> str:
    return render_template("demo.html")


@app.get("/api/demo/scenarios")
def demo_scenarios_api() -> tuple[Any, int]:
    try:
        return jsonify({"scenarios": [_demo_summary(scenario) for scenario in _load_demo_definitions()]}), 200
    except MarketDataError as exc:
        return jsonify({"error": str(exc), "status": "error"}), 503


@app.get("/api/demo/scenarios/<scenario_id>")
def demo_scenario_api(scenario_id: str) -> tuple[Any, int]:
    reveal = request.args.get("reveal", "0").lower() in {"1", "true", "yes"}
    try:
        return jsonify(build_demo_dashboard(scenario_id, reveal=reveal)), 200
    except MarketDataError as exc:
        return jsonify({"error": str(exc), "status": "error"}), 503
    except (ValueError, KeyError) as exc:
        return jsonify({"error": "The historical demo scenario is not usable right now.", "status": "error"}), 422


@app.get("/methodology")
def methodology() -> str:
    return render_template("methodology.html", evidence=_load_evidence())


@app.get("/healthz")
def healthz() -> tuple[Any, int]:
    return jsonify({"status": "ok", "service": "rangefuel"}), 200


@app.get("/favicon.ico")
def favicon() -> tuple[str, int]:
    # Avoid an irrelevant browser console 404 without adding a new asset.
    return "", 204


@app.get("/api/dashboard")
def dashboard_api() -> tuple[Any, int]:
    asset_key = request.args.get("asset", "gold")
    mode = request.args.get("mode", "live")
    direction = request.args.get("direction", "buy")
    try:
        reference_days = int(request.args.get("reference", "7"))
    except (TypeError, ValueError):
        reference_days = 7
    if reference_days not in {3, 7}:
        reference_days = 7
    if mode not in {"live", "replay"}:
        mode = "live"
    if direction not in {"buy", "sell"}:
        direction = "buy"
    try:
        return jsonify(build_dashboard(asset_key, mode, direction, request.args.get("entry"), request.args.get("stop"), reference_days))
    except MarketDataError as exc:
        return jsonify({"error": str(exc), "status": "error"}), 503
    except (ValueError, KeyError) as exc:
        return jsonify({"error": "The selected market data is not usable right now.", "status": "error"}), 422


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")), debug=False)
