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
        "title": "Late buy",
        "tab_label": "Late buy",
        "asset": "sp500",
        "research_asset": "tokenized_sp500",
        "direction": "buy",
        "event_timestamp": "2026-09-22T00:10:00Z",
        "threshold_pct": 80,
        "description": "A hypothetical Buy was considered after the session had already covered most of its typical move.",
        "entry_label": "Illustrative Buy entry",
        "plan": {"target_multiple": 1.5, "stop_multiple": 0.5},
        "story_key": "late_buy",
    },
    {
        "id": "late-sell-sp500",
        "title": "Late sell",
        "tab_label": "Late sell",
        "asset": "sp500",
        "research_asset": "tokenized_sp500",
        "direction": "sell",
        "event_timestamp": "2026-09-25T05:05:00Z",
        "threshold_pct": 80,
        "description": "A hypothetical Sell was considered after the session had already covered most of its typical move downward.",
        "entry_label": "Illustrative Sell entry",
        "plan": {"target_multiple": 1.5, "stop_multiple": 0.5},
        "story_key": "late_sell",
    },
    {
        "id": "unrealistic-take-profit-gold",
        "title": "Unrealistic take-profit",
        "tab_label": "Unrealistic target",
        "asset": "gold",
        "research_asset": "tokenized_gold",
        "direction": "buy",
        "event_timestamp": "2026-10-15T00:15:00Z",
        "threshold_pct": 30,
        "description": "A hypothetical Buy used a much farther take-profit than the typical directional target suggested by the session.",
        "entry_label": "Illustrative Buy entry",
        "plan": {"target_multiple": 1.5, "stop_multiple": 0.5},
        "story_key": "unrealistic_target",
    },
    {
        "id": "reward-risk-gold",
        "title": "Reward vs. risk",
        "tab_label": "Reward vs. risk",
        "asset": "gold",
        "research_asset": "tokenized_gold",
        "direction": "buy",
        "event_timestamp": "2026-11-21T06:25:00Z",
        "threshold_pct": 90,
        "description": "A hypothetical Buy used a 2:1 plan, but the typical directional target was already very close to the historical entry.",
        "entry_label": "Illustrative Buy entry",
        "plan": {"target_multiple": 1.0, "stop_multiple": 0.5},
        "story_key": "reward_risk",
    },
    {
        "id": "plenty-of-fuel-gold",
        "title": "Plenty of fuel",
        "tab_label": "Plenty of fuel",
        "asset": "gold",
        "research_asset": "tokenized_gold",
        "direction": "buy",
        "event_timestamp": "2026-10-27T06:50:00Z",
        "threshold_pct": 30,
        "description": "A hypothetical Buy was considered while only about one-third of the typical move had been covered.",
        "entry_label": "Illustrative Buy entry",
        "plan": {"target_multiple": 0.8, "stop_multiple": 0.5},
        "story_key": "plenty_of_fuel",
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
        "description": "A hypothetical Sell was considered after the session had just passed 100% of its typical move.",
        "entry_label": "Illustrative Sell entry",
        "plan": {"target_multiple": 1.2, "stop_multiple": 0.5},
        "story_key": "beyond_100",
    },
)


ASSET_FILES = {
    "tokenized_gold": PROJECT_ROOT / "data" / "raw" / "pax-gold" / "fine" / "token_ohlcv_5m_recent_90d.csv",
    "tokenized_sp500": PROJECT_ROOT / "data" / "raw" / "sp500-xstock" / "fine" / "token_ohlcv_5m_recent_90d.csv",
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
    target_multiple = float(plan["target_multiple"])
    stop_multiple = float(plan["stop_multiple"])
    stop = current_price - analysis["historical_atr"] * stop_multiple if direction == "buy" else current_price + analysis["historical_atr"] * stop_multiple
    original_take_profit = current_price + analysis["historical_atr"] * target_multiple if direction == "buy" else current_price - analysis["historical_atr"] * target_multiple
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
        "original_take_profit": original_hit,
        "typical_target": typical_hit,
        "target_100": _hit_details(future, direction=direction, target=float(target_100["target_price"]), observation=observation),
        "target_120": _hit_details(future, direction=direction, target=float(target_120["target_price"]), observation=observation),
        "stop": stop_hit,
        "reversal_after_typical_target": reversal,
        "ambiguous_events": ambiguous,
        "max_favorable_move": favorable,
        "max_adverse_move": adverse,
        "session_range_expansion_after_observation": session_expansion,
        "future_high": float(future["high"].max()),
        "future_low": float(future["low"].min()),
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
        "story_key": definition["story_key"],
        "outcome": outcome,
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
