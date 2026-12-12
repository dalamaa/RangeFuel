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
    assert late_buy["threshold_pct"] == 80
    assert late_buy["outcome"]["original_take_profit"]["reached"] is False
    assert late_buy["outcome"]["max_adverse_move"] > 0

    late_sell = scenarios["late-sell-sp500"]
    assert late_sell["direction"] == "sell"
    assert late_sell["threshold_pct"] == 80
    assert late_sell["outcome"]["original_take_profit"]["reached"] is False
    assert late_sell["outcome"]["max_adverse_move"] > 0

    unrealistic = scenarios["unrealistic-take-profit-gold"]["outcome"]
    assert unrealistic["original_take_profit"]["reached"] is False
    assert unrealistic["typical_target"]["reached"] is True
    assert unrealistic["reversal_after_typical_target"]["reached"] is True

    reward_risk = scenarios["reward-risk-gold"]["outcome"]
    assert scenarios["reward-risk-gold"]["plan"]["target_multiple"] == pytest.approx(1.0)
    assert reward_risk["stop"]["reached"] is True
    assert reward_risk["original_take_profit"]["reached"] is False

    plenty = scenarios["plenty-of-fuel-gold"]["outcome"]
    assert plenty["original_take_profit"]["reached"] is True
    assert plenty["stop"]["reached"] is False

    beyond = scenarios["beyond-100-gold"]["outcome"]
    assert beyond["target_120"]["reached"] is True
    assert beyond["session_range_expansion_after_observation"] > 0


def test_demo_plan_context_is_decision_point_only():
    scenarios = {scenario["id"]: scenario for scenario in _definitions()}
    client = app.test_client()
    hidden = client.get("/api/demo/scenarios/unrealistic-take-profit-gold").get_json()
    plan = hidden["demo"]["plan"]
    rangefuel = hidden["demo"]["rangefuel"]
    assert hidden["demo"]["outcome"] is None
    assert "lesson" not in hidden["demo"]
    assert plan["planned_reward_risk"] == pytest.approx(3.0)
    assert rangefuel["original_target_required_pct"] == pytest.approx(150.0)
    assert scenarios["unrealistic-take-profit-gold"]["source"].startswith("Existing cached CoinGecko")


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
