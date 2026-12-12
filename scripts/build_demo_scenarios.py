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
        "event_timestamp": "2026-11-23T14:00:00Z",
        "threshold_pct": 90,
        "description": "The market had already covered almost a full typical move before this Buy decision.",
        "lesson": "The standard upside reference was only a few cents above the historical price. RangeFuel makes that limited distance visible before treating a late entry as ordinary.",
        "entry_label": "Illustrative Buy entry",
        "stop_policy": None,
        "story_key": "late_buy",
    },
    {
        "id": "late-sell-sp500",
        "title": "Late sell",
        "tab_label": "Late sell",
        "asset": "sp500",
        "research_asset": "tokenized_sp500",
        "direction": "sell",
        "event_timestamp": "2026-09-23T14:10:00Z",
        "threshold_pct": 90,
        "description": "The price was already sitting at the session low after nearly a full typical move down.",
        "lesson": "The standard downside reference was only a few cents below the historical price. A late Sell can have little reference distance even when the session looks dramatic.",
        "entry_label": "Illustrative Sell entry",
        "stop_policy": None,
        "story_key": "late_sell",
    },
    {
        "id": "profit-target-sp500",
        "title": "Profit target",
        "tab_label": "Profit target",
        "asset": "sp500",
        "research_asset": "tokenized_sp500",
        "direction": "buy",
        "event_timestamp": "2026-10-21T00:00:00Z",
        "threshold_pct": 30,
        "description": "An early Buy decision had room to a typical target and a still-farther 120% reference.",
        "lesson": "Within the following 24 hours, the typical 100% reference was reached while the more ambitious 120% reference was not. That is a planning comparison, not a promise that the trade was profitable.",
        "entry_label": "Illustrative Buy entry",
        "stop_policy": None,
        "story_key": "profit_target",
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
        "description": "The standard Buy target was barely above the historical price, so a wide illustrative stop created very little reward for the risk.",
        "lesson": "The target distance was about $1.33 against an illustrative risk of about $84.36. The stop was reached within five minutes and the target was not reached in the following 24 hours.",
        "entry_label": "Illustrative Buy entry",
        "stop_policy": {"kind": "half_typical_move", "label": "Stop set half a typical move below entry"},
        "story_key": "reward_risk",
    },
    {
        "id": "early-move-gold",
        "title": "Early move",
        "tab_label": "Early move",
        "asset": "gold",
        "research_asset": "tokenized_gold",
        "direction": "buy",
        "event_timestamp": "2026-12-07T01:55:00Z",
        "threshold_pct": 30,
        "description": "Only about one-third of the typical move had been covered at this early-session Buy decision.",
        "lesson": "A large amount of range allowance remained, but the historical target was not reached within the following 24 hours. Room left is context, not a forecast.",
        "entry_label": "Illustrative Buy entry",
        "stop_policy": None,
        "story_key": "early_move",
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
        "description": "The session had already exceeded its typical daily move, and the range expanded further after this historical observation.",
        "lesson": "The typical move is not a hard ceiling. The session added more range after crossing 100%, while the target and adverse path still had to be evaluated separately.",
        "entry_label": "Illustrative Sell entry",
        "stop_policy": None,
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

    stop = None
    stop_policy = definition.get("stop_policy")
    if isinstance(stop_policy, dict) and stop_policy.get("kind") == "half_typical_move":
        stop = current_price - analysis["historical_atr"] / 2 if direction == "buy" else current_price + analysis["historical_atr"] / 2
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

    stop_hit = None
    if stop is not None:
        stop_hits = future["low"] <= stop if direction == "buy" else future["high"] >= stop
        if bool(stop_hits.any()):
            first_index = stop_hits[stop_hits].index[0]
            stop_timestamp = pd.Timestamp(future.loc[first_index, "timestamp"])
            stop_hit = {
                "price": float(stop),
                "reached": True,
                "timestamp": _iso(stop_timestamp),
                "hours": float((stop_timestamp - observation).total_seconds() / 3600.0),
            }
        else:
            stop_hit = {"price": float(stop), "reached": False, "timestamp": None, "hours": None}

    outcome = {
        "window": "The following 24 hours after the decision point",
        "target_100": _hit_details(future, direction=direction, target=float(target_100["target_price"]), observation=observation),
        "target_120": _hit_details(future, direction=direction, target=float(target_120["target_price"]), observation=observation),
        "stop": stop_hit,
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
        "lesson": definition["lesson"],
        "entry_label": definition["entry_label"],
        "stop_policy": stop_policy,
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
