#!/usr/bin/env python3
"""Create the compact range-allowance versus target-distance table."""

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "data" / "results"


def main() -> None:
    config = pd.read_csv(RESULTS / "fine_common_configuration_ranking.csv").iloc[0]
    usecols = [
        "asset", "source_kind", "timeframe", "reference", "period", "threshold_pct", "target_eligible",
        "remaining_range_allowance", "directional_target_distance", "historical_range", "current_price",
    ]
    parts = []
    for chunk in pd.read_csv(RESULTS / "fine_range_exhaustion_events.csv", usecols=usecols, chunksize=200_000):
        selected = chunk[
            (chunk["asset"].isin(str(config["assets"]).split(", "))) &
            (chunk["source_kind"] == config["source_kind"]) &
            (chunk["timeframe"] == config["timeframe"]) &
            (chunk["reference"] == config["reference"]) &
            (chunk["period"] == "recent_90d") &
            (chunk["threshold_pct"].isin([70, 80, 90, 100])) &
            (chunk["target_eligible"].astype(bool))
        ].copy()
        if not selected.empty:
            parts.append(selected)
    selected = pd.concat(parts, ignore_index=True)
    selected["remaining_allowance_pct_hist"] = selected["remaining_range_allowance"] / selected["historical_range"] * 100.0
    selected["target_distance_pct_hist"] = selected["directional_target_distance"] / selected["historical_range"] * 100.0
    selected["target_distance_pct_price"] = selected["directional_target_distance"] / selected["current_price"] * 100.0
    output = selected.groupby(["asset", "threshold_pct"], as_index=False).agg(
        target_eligible=("target_eligible", "size"),
        median_remaining_allowance_pct_hist=("remaining_allowance_pct_hist", "median"),
        median_target_distance_pct_hist=("target_distance_pct_hist", "median"),
        median_target_distance_pct_price=("target_distance_pct_price", "median"),
        median_allowance_abs=("remaining_range_allowance", "median"),
        median_target_distance_abs=("directional_target_distance", "median"),
    )
    output.to_csv(RESULTS / "fine_selected_configuration_geometry.csv", index=False)
    print(f"Geometry rows: {len(output)}")


if __name__ == "__main__":
    main()
