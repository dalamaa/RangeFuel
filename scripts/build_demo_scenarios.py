"""Build the small, static historical demo from existing cached evidence."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from mvp_calculations import analyze_daily_session, target_rows


PROJECT_ROOT = Path(__file__).resolve().parents[1]
EVENTS_PATH = PROJECT_ROOT / "data" / "results" / "direction_agnostic_daily_validation_events.csv"
OUTPUT_PATH = PROJECT_ROOT / "data" / "demo_scenarios.json"

SCENARIOS = (
    {
        "id": "late-buy-sp500",
        "title": "Avoid a late buy",
        "tab_label": "Avoid late Buy",
        "asset": "sp500",
        "research_asset": "tokenized_sp500",
        "direction": "buy",
        "event_timestamp": "2026-10-21T18:15:00Z",
        "threshold_pct": 90,
        "description": "Your strategy gives a Buy signal after the market has already covered most of its typical move. A normal 1:1 plan would need much more movement than the nearby RangeFuel target.",
        "entry_label": "Illustrative Buy entry",
        "plan": {"target_multiple": 0.5, "stop_multiple": 0.5, "label": "1:1 plan"},
        "story_key": "late_buy",
        "takeaway": "RangeFuel could have exposed the small target distance before this late Buy was placed.",
    },
    {
        "id": "late-sell-sp500",
        "title": "Avoid a late sell",
        "tab_label": "Avoid late Sell",
        "asset": "sp500",
        "research_asset": "tokenized_sp500",
        "direction": "sell",
        "event_timestamp": "2026-10-22T09:00:00Z",
        "threshold_pct": 80,
        "description": "Your strategy gives a Sell signal after a large downward move. The remaining directional target is small compared with a normal 1:1 plan.",
        "entry_label": "Illustrative Sell entry",
        "plan": {"target_multiple": 0.5, "stop_multiple": 0.5, "label": "1:1 plan"},
        "story_key": "late_sell",
        "takeaway": "RangeFuel could have shown that chasing the falling market left little room for the original Sell plan.",
    },
    {
        "id": "take-profit-before-reversal-gold",
        "title": "Take profit before the reversal",
        "tab_label": "Take profit first",
        "asset": "gold",
        "research_asset": "tokenized_gold",
        "direction": "sell",
        "event_timestamp": "2026-09-23T11:30:00Z",
        "threshold_pct": 80,
        "description": "Your normal 2:1 Sell plan asks for a larger move than the fuel left in the session. A typical RangeFuel target is closer and the next reversal comes soon after.",
        "entry_label": "Illustrative Sell entry",
        "plan": {"target_multiple": 1.0, "stop_multiple": 0.5, "label": "2:1 plan"},
        "story_key": "take_profit_before_reversal",
        "takeaway": "A closer, historically informed target was reached before the illustrative stop, while the original 2:1 target was not.",
    },
    {
        "id": "reward-risk-sp500",
        "title": "Is the reward worth the risk?",
        "tab_label": "Reward vs. risk",
        "asset": "sp500",
        "research_asset": "tokenized_sp500",
        "direction": "sell",
        "event_timestamp": "2026-10-07T15:05:00Z",
        "threshold_pct": 80,
        "description": "Two familiar Sell plans look reasonable before the range is considered. RangeFuel shows that both targets sit beyond the typical and extended references.",
        "entry_label": "Illustrative Sell entry",
        "plan": {"target_multiple": 1.0, "stop_multiple": 0.5, "label": "2:1 plan"},
        "plan_options": [
            {"id": "one-to-one", "label": "1:1 plan", "target_multiple": 0.5, "stop_multiple": 0.5},
            {"id": "two-to-one", "label": "2:1 plan", "target_multiple": 1.0, "stop_multiple": 0.5}
        ],
        "story_key": "reward_risk",
        "takeaway": "The same stop-loss did not make either reward plan realistic after the market had already used most of its typical move.",
    },
    {
        "id": "enough-fuel-sp500",
        "title": "Enter when there is enough fuel",
        "tab_label": "Enough fuel",
        "asset": "sp500",
        "research_asset": "tokenized_sp500",
        "direction": "buy",
        "event_timestamp": "2026-10-30T00:20:00Z",
        "threshold_pct": 30,
        "description": "Your strategy gives a Buy signal while less than half of the typical move is covered. The normal 1:1 target fits within the available directional reference.",
        "entry_label": "Illustrative Buy entry",
        "plan": {"target_multiple": 0.5, "stop_multiple": 0.5, "label": "1:1 plan"},
        "story_key": "enough_fuel",
        "takeaway": "RangeFuel is also useful when the plan fits: this 1:1 target was reached before the illustrative stop.",
    },
    {
        "id": "beyond-100-gold",
        "title": "Beyond 100%",
        "tab_label": "Beyond 100%",
        "asset": "gold",
        "research_asset": "tokenized_gold",
        "direction": "sell",
        "event_timestamp": "2026-09-28T05:40:00Z",
        "threshold_pct": 100,
        "description": "The market has just moved beyond its typical range. This example keeps the warning honest: exceptional moves can continue.",
        "entry_label": "Illustrative Sell entry",
        "plan": {"target_multiple": 1.2, "stop_multiple": 0.5, "label": "2.4:1 plan"},
        "story_key": "beyond_100",
        "takeaway": "Exceeding the typical move did not stop price from moving farther; historical ranges are references, not hard limits.",
    },
)


ASSET_FILES = {
    "tokenized_gold": PROJECT_ROOT / "data" / "raw" / "pax-gold" / "fine" / "token_ohlcv_5m_recent_90d.csv",
    "tokenized_sp500": PROJECT_ROOT / "data" / "raw" / "sp500-xstock" / "fine" / "token_ohlcv_5m_recent_90d.csv",
}

ASSET_TOKENS = {
    "tokenized_gold": "5GgRAEmv8ZxF2PR5hY72Qs5x1bnQ6UK2RbTPoqJ3wSwW",
    "tokenized_sp500": "XsoCS1TfEyfFhfvj8EtZ528L3CaKBDBRqRapnBbDF2W",
}


def _iso(timestamp: pd.Timestamp | None) -> str | None:
    return timestamp.isoformat().replace("+00:00", "Z") if timestamp is not None else None


def _hit_details(future: pd.DataFrame, *, direction: str, target: float, observation: pd.Timestamp) -> dict[str, object]:
    hits = future["high"] >= target if direction == "buy" else future["low"] <= target
    if not bool(hits.any()):
        return {"price": float(target), "reached": False, "timestamp": None, "hours": None}
    first_index = hits[hits].index[0]
    timestamp = pd.Timestamp(future.loc[first_index, "timestamp"])
    return {
        "price": float(target),
        "reached": True,
        "timestamp": _iso(timestamp),
        "hours": float((timestamp - observation).total_seconds() / 3600.0),
    }


def _stop_details(future: pd.DataFrame, *, direction: str, stop: float, observation: pd.Timestamp) -> dict[str, object]:
    crossed = future["low"] <= stop if direction == "buy" else future["high"] >= stop
    if not bool(crossed.any()):
        return {"price": float(stop), "reached": False, "timestamp": None, "hours": None}
    first_index = crossed[crossed].index[0]
    timestamp = pd.Timestamp(future.loc[first_index, "timestamp"])
    return {
        "price": float(stop),
        "reached": True,
        "timestamp": _iso(timestamp),
        "hours": float((timestamp - observation).total_seconds() / 3600.0),
    }


def _entry_cross_details(
    future: pd.DataFrame,
    *,
    direction: str,
    entry: float,
    observation: pd.Timestamp,
    after: pd.Timestamp | None = None,
) -> dict[str, object] | None:
    if after is not None:
        future = future[future["timestamp"] > after]
    if future.empty:
        return None
    crossed = future["low"] <= entry if direction == "buy" else future["high"] >= entry
    if not bool(crossed.any()):
        return {"reached": False, "timestamp": None, "hours": None, "price": float(entry)}
    first_index = crossed[crossed].index[0]
    timestamp = pd.Timestamp(future.loc[first_index, "timestamp"])
    return {
        "reached": True,
        "timestamp": _iso(timestamp),
        "hours": float((timestamp - observation).total_seconds() / 3600.0),
        "price": float(entry),
    }


def _ambiguous_events(events: dict[str, dict[str, object] | None]) -> list[str]:
    by_timestamp: dict[str, list[str]] = {}
    for label, result in events.items():
        timestamp = result.get("timestamp") if result else None
        if timestamp:
            by_timestamp.setdefault(str(timestamp), []).append(label)
    return [" + ".join(labels) for labels in by_timestamp.values() if len(labels) > 1]


def _candle_payload(frame: pd.DataFrame) -> list[dict[str, object]]:
    return [
        {
            "timestamp": _iso(pd.Timestamp(row.timestamp)),
            "open": float(row.open),
            "high": float(row.high),
            "low": float(row.low),
            "close": float(row.close),
        }
        for row in frame.itertuples(index=False)
    ]


def _plan_outcome(
    future: pd.DataFrame,
    *,
    direction: str,
    current_price: float,
    atr: float,
    plan: dict[str, object],
    observation: pd.Timestamp,
) -> dict[str, object]:
    target_multiple = float(plan["target_multiple"])
    stop_multiple = float(plan["stop_multiple"])
    stop = current_price - atr * stop_multiple if direction == "buy" else current_price + atr * stop_multiple
    target = current_price + atr * target_multiple if direction == "buy" else current_price - atr * target_multiple
    risk_distance = abs(current_price - stop)
    reward_distance = abs(target - current_price)
    target_hit = _hit_details(future, direction=direction, target=target, observation=observation)
    stop_hit = _stop_details(future, direction=direction, stop=stop, observation=observation)
    return {
        "id": plan.get("id"),
        "label": plan.get("label") or f"{target_multiple / stop_multiple:.1f}:1 plan",
        "target_multiple": target_multiple,
        "stop_multiple": stop_multiple,
        "intended_take_profit": float(target),
        "intended_stop_loss": float(stop),
        "planned_reward_distance": reward_distance,
        "planned_risk_distance": risk_distance,
        "planned_reward_risk": reward_distance / risk_distance if risk_distance > 0 else None,
        "take_profit": target_hit,
        "stop": stop_hit,
    }


def _build_scenario(definition: dict[str, object], events: pd.DataFrame, raw: dict[str, pd.DataFrame]) -> dict[str, object]:
    observation = pd.Timestamp(str(definition["event_timestamp"]), tz="UTC")
    direction = str(definition["direction"])
    research_asset = str(definition["research_asset"])
    event_rows = events[
        (events["asset"] == research_asset)
        & (events["event_timestamp"] == observation)
        & (events["direction"] == ("long" if direction == "buy" else "short"))
        & (events["trigger_threshold_pct"] == int(definition["threshold_pct"]))
    ]
    if len(event_rows) != 1:
        raise ValueError(f"Expected one validated event for {definition['id']}, found {len(event_rows)}")
    event = event_rows.iloc[0]

    frame = raw[research_asset]
    visible = frame[frame["timestamp"] <= observation].copy()
    future = frame[(frame["timestamp"] > observation) & (frame["timestamp"] <= observation + pd.Timedelta(hours=24))].copy()
    if visible.empty or future.empty:
        raise ValueError(f"Missing visible or future candles for {definition['id']}")

    current_price = float(visible.iloc[-1]["close"])
    if abs(current_price - float(event["current_price"])) > 1e-6:
        raise ValueError(f"Cached event price does not match OHLCV for {definition['id']}")
    analysis = analyze_daily_session(visible, current_price=current_price, as_of=observation, reference_days=7)

    plan = dict(definition["plan"])
    plan_options = [dict(item) for item in definition.get("plan_options", [plan])]
    atr = float(analysis["historical_atr"])
    primary_plan = _plan_outcome(
        future,
        direction=direction,
        current_price=current_price,
        atr=atr,
        plan=plan,
        observation=observation,
    )
    plan_outcomes = [
        _plan_outcome(
            future,
            direction=direction,
            current_price=current_price,
            atr=atr,
            plan=option,
            observation=observation,
        )
        for option in plan_options
    ]
    stop = float(primary_plan["intended_stop_loss"])
    original_take_profit = float(primary_plan["intended_take_profit"])
    targets = target_rows(analysis, direction, current_price, stop)
    target_100 = next(target for target in targets if target["range_pct"] == 100)
    target_120 = next(target for target in targets if target["range_pct"] == 120)

    if direction == "buy":
        favorable = float(future["high"].max() - current_price)
        adverse = float(current_price - future["low"].min())
        same_session = frame[frame["timestamp"].dt.date == observation.date()]
        session_expansion = float(max(0.0, same_session["high"].max() - analysis["session_high"]))
    else:
        favorable = float(current_price - future["low"].min())
        adverse = float(future["high"].max() - current_price)
        same_session = frame[frame["timestamp"].dt.date == observation.date()]
        session_expansion = float(max(0.0, analysis["session_low"] - same_session["low"].min()))

    original_hit = _hit_details(future, direction=direction, target=float(original_take_profit), observation=observation)
    typical_hit = _hit_details(future, direction=direction, target=float(target_100["target_price"]), observation=observation)
    stop_hit = _stop_details(future, direction=direction, stop=float(stop), observation=observation)
    reversal = _entry_cross_details(
        future,
        direction=direction,
        entry=current_price,
        observation=observation,
        after=pd.Timestamp(typical_hit["timestamp"]) if typical_hit["reached"] else None,
    ) if typical_hit["reached"] else None
    ambiguous = _ambiguous_events(
        {
            "Original take-profit": original_hit,
            "Typical target": typical_hit,
            "Stop-loss": stop_hit,
        }
    )

    outcome = {
        "window": "The following 24 hours after the decision point",
        "original_take_profit": primary_plan["take_profit"],
        "typical_target": typical_hit,
        "target_100": _hit_details(future, direction=direction, target=float(target_100["target_price"]), observation=observation),
        "target_120": _hit_details(future, direction=direction, target=float(target_120["target_price"]), observation=observation),
        "stop": stop_hit,
        "plan_outcomes": plan_outcomes,
        "reversal_after_typical_target": reversal,
        "ambiguous_events": ambiguous,
        "max_favorable_move": favorable,
        "max_adverse_move": adverse,
        "session_range_expansion_after_observation": session_expansion,
        "future_high": float(future["high"].max()),
        "future_low": float(future["low"].min()),
        "future_candles": _candle_payload(future),
    }

    crossing_labels = {
        "Typical target": typical_hit,
        "Extended target": outcome["target_120"],
        "Original take-profit": primary_plan["take_profit"],
        "Stop-loss": stop_hit,
    }
    crossing_times = {str(result["timestamp"]) for result in crossing_labels.values() if result.get("timestamp")}
    crossing_candles = future[future["timestamp"].map(_iso).isin(crossing_times)]
    crossing_events = []
    for label, result in crossing_labels.items():
        timestamp = result.get("timestamp")
        if not timestamp:
            continue
        candle = future[future["timestamp"].map(_iso) == timestamp].head(1)
        crossing_events.append(
            {
                "label": label,
                "price": result["price"],
                "timestamp": timestamp,
                "candle": _candle_payload(candle)[0] if not candle.empty else None,
            }
        )
    verification = {
        "token_address": ASSET_TOKENS[research_asset],
        "endpoint": f"/onchain/networks/solana/tokens/{ASSET_TOKENS[research_asset]}/ohlcv/minute?aggregate=5",
        "decision_candle": _candle_payload(visible[visible["timestamp"] == observation].tail(1)),
        "historical_reference": {
            "name": "ATR-7d",
            "value": float(analysis["historical_atr"]),
            "references": analysis["references"],
            "completed_daily_candles": int(analysis["completed_daily_candles"]),
            "history_start": analysis["history_start"],
            "history_end": analysis["history_end"],
        },
        "crossing_candles": _candle_payload(crossing_candles),
        "crossing_events": crossing_events,
    }

    return {
        "id": definition["id"],
        "title": definition["title"],
        "tab_label": definition["tab_label"],
        "asset": definition["asset"],
        "research_asset": research_asset,
        "direction": direction,
        "event_timestamp": _iso(observation),
        "threshold_pct": int(definition["threshold_pct"]),
        "description": definition["description"],
        "entry_label": definition["entry_label"],
        "plan": plan,
        "plan_options": plan_options,
        "story_key": definition["story_key"],
        "takeaway": definition["takeaway"],
        "outcome": outcome,
        "verification": verification,
        "source": "Existing cached CoinGecko token OHLCV and direction-agnostic validation event",
    }


def main() -> None:
    events = pd.read_csv(EVENTS_PATH)
    events["event_timestamp"] = pd.to_datetime(events["event_timestamp"], utc=True)
    events = events[
        (events["source_kind"] == "token")
        & (events["period"] == "recent_90d")
        & (events["timeframe"] == "1D")
        & (events["reference"] == "atr_7d")
        & (events["sample_type"] == "event")
    ]
    raw = {}
    for asset, path in ASSET_FILES.items():
        frame = pd.read_csv(path)
        frame["timestamp"] = pd.to_datetime(frame["timestamp"], utc=True)
        raw[asset] = frame.sort_values("timestamp").reset_index(drop=True)

    scenarios = [_build_scenario(definition, events, raw) for definition in SCENARIOS]
    OUTPUT_PATH.write_text(json.dumps({"version": 1, "scenarios": scenarios}, indent=2) + "\n")
    print(f"Wrote {len(scenarios)} historical demo scenarios to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
