import json
from pathlib import Path

import pytest

from app import app


DEMO_PATH = Path(__file__).parents[1] / "data" / "demo_scenarios.json"


def _definitions():
    return json.loads(DEMO_PATH.read_text())["scenarios"]


def test_demo_contains_six_unique_cached_scenarios():
    scenarios = _definitions()
    assert len(scenarios) == 6
    assert len({scenario["id"] for scenario in scenarios}) == 6
    assert all("Existing cached CoinGecko" in scenario["source"] for scenario in scenarios)


def test_demo_scenario_outcomes_match_their_story_types():
    scenarios = {scenario["id"]: scenario for scenario in _definitions()}

    late_buy = scenarios["late-buy-sp500"]
    assert late_buy["direction"] == "buy"
    assert late_buy["threshold_pct"] == 90
    assert late_buy["outcome"]["original_take_profit"]["reached"] is False
    assert late_buy["outcome"]["typical_target"]["reached"] is True
    assert late_buy["outcome"]["typical_target"]["timestamp"] < late_buy["outcome"]["stop"]["timestamp"]
    assert late_buy["outcome"]["stop"]["reached"] is True
    assert late_buy["outcome"]["max_adverse_move"] > 0

    late_sell = scenarios["late-sell-sp500"]
    assert late_sell["direction"] == "sell"
    assert late_sell["threshold_pct"] == 80
    assert late_sell["outcome"]["original_take_profit"]["reached"] is False
    assert late_sell["outcome"]["typical_target"]["reached"] is False
    assert late_sell["outcome"]["stop"]["reached"] is True
    assert late_sell["outcome"]["max_adverse_move"] > 0

    take_profit = scenarios["take-profit-before-reversal-gold"]["outcome"]
    assert take_profit["original_take_profit"]["reached"] is False
    assert take_profit["typical_target"]["reached"] is True
    assert take_profit["typical_target"]["timestamp"] < take_profit["stop"]["timestamp"]
    assert take_profit["reversal_after_typical_target"]["reached"] is True

    reward_risk = scenarios["reward-risk-sp500"]["outcome"]
    assert scenarios["reward-risk-sp500"]["plan"]["target_multiple"] == pytest.approx(1.0)
    assert len(reward_risk["plan_outcomes"]) == 2
    assert all(plan["take_profit"]["reached"] is False for plan in reward_risk["plan_outcomes"])
    assert all(plan["stop"]["reached"] is True for plan in reward_risk["plan_outcomes"])
    assert reward_risk["stop"]["reached"] is True
    assert reward_risk["original_take_profit"]["reached"] is False

    plenty = scenarios["enough-fuel-sp500"]["outcome"]
    assert plenty["original_take_profit"]["reached"] is True
    assert plenty["original_take_profit"]["timestamp"] < plenty["stop"]["timestamp"]

    beyond = scenarios["beyond-100-gold"]["outcome"]
    assert beyond["target_120"]["reached"] is True
    assert beyond["session_range_expansion_after_observation"] > 0


def test_demo_plan_context_is_decision_point_only():
    scenarios = {scenario["id"]: scenario for scenario in _definitions()}
    client = app.test_client()
    hidden = client.get("/api/demo/scenarios/reward-risk-sp500").get_json()
    plan = hidden["demo"]["plan"]
    rangefuel = hidden["demo"]["rangefuel"]
    assert hidden["demo"]["outcome"] is None
    assert "lesson" not in hidden["demo"]
    assert plan["planned_reward_risk"] == pytest.approx(2.0)
    assert len(hidden["demo"]["plan_options"]) == 2
    assert rangefuel["original_target_required_pct"] == pytest.approx(100.0)
    assert rangefuel["extended_target_distance"] > 0
    assert hidden["demo"]["verification"] is None
    assert scenarios["reward-risk-sp500"]["source"].startswith("Existing cached CoinGecko")


def test_demo_api_hides_outcomes_until_reveal():
    client = app.test_client()
    index_response = client.get("/api/demo/scenarios")
    assert index_response.status_code == 200
    scenarios = index_response.get_json()["scenarios"]
    assert len(scenarios) == 6

    scenario_id = scenarios[0]["id"]
    hidden_response = client.get(f"/api/demo/scenarios/{scenario_id}")
    assert hidden_response.status_code == 200
    hidden = hidden_response.get_json()
    assert hidden["is_demo"] is True
    assert hidden["demo"]["revealed"] is False
    assert hidden["demo"]["outcome"] is None
    assert len(hidden["targets"]) == 5

    revealed_response = client.get(f"/api/demo/scenarios/{scenario_id}?reveal=1")
    assert revealed_response.status_code == 200
    revealed = revealed_response.get_json()
    assert revealed["demo"]["revealed"] is True
    assert revealed["demo"]["outcome"] is not None
    assert "lesson" in revealed["demo"]
    assert len(revealed["demo"]["outcome"]["future_candles"]) == 288
    assert revealed["demo"]["verification"]["token_address"]


def test_demo_copy_does_not_reveal_selected_outcomes_before_reveal():
    scenarios = {scenario["id"]: scenario for scenario in _definitions()}
    assert "next reversal comes soon after" not in scenarios["take-profit-before-reversal-gold"]["description"].lower()
    assert "exceptional moves can continue" not in scenarios["beyond-100-gold"]["description"].lower()

    client = app.test_client()
    for scenario_id in scenarios:
        hidden = client.get(f"/api/demo/scenarios/{scenario_id}").get_json()["demo"]
        assert hidden["outcome"] is None
        assert "lesson" not in hidden
