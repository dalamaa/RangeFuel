#!/usr/bin/env python3
"""Optional, post-gate LWMA/SMA overlay on the selected fine-data configuration."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from run_fine_experiments import complete_bars, load_fine_frame

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RESULTS = DATA / "results"


def weighted_average(series: pd.Series, period: int = 5) -> pd.Series:
    weights = np.arange(1, period + 1, dtype=float)
    return series.rolling(period, min_periods=period).apply(lambda values: float(np.dot(values, weights) / weights.sum()), raw=True)


def load_selected_sources() -> tuple[dict[str, pd.DataFrame], pd.Timestamp]:
    manifest = json.loads((DATA / "fine_retrieval_manifest.json").read_text())
    selected = [row for row in manifest["assets"] if row["source_kind"] == "token"]
    by_asset: dict[str, list[pd.DataFrame]] = {}
    recent_starts = []
    for row in selected:
        frame = load_fine_frame(row)
        by_asset.setdefault(row["asset"], []).append(frame)
        if row["period"] == "recent_90d":
            recent_starts.append(frame["timestamp"].min())
    combined = {asset: pd.concat(frames, ignore_index=True).drop_duplicates("timestamp").sort_values("timestamp").reset_index(drop=True) for asset, frames in by_asset.items()}
    return combined, min(recent_starts)


def backtest(asset: str, frame: pd.DataFrame, cutoff: pd.Timestamp) -> list[dict[str, object]]:
    bars = complete_bars(frame, "1D")
    bars["lwma5"] = weighted_average(bars["close"], 5)
    bars["sma5"] = bars["close"].rolling(5, min_periods=5).mean()
    bars["split"] = np.where(bars["timestamp"] < cutoff, "prior_90d", "recent_90d")
    records: list[dict[str, object]] = []
    for index in range(1, len(bars) - 1):
        previous = bars.iloc[index - 1]
        signal = bars.iloc[index]
        entry_bar = bars.iloc[index + 1]
        if signal["split"] != entry_bar["split"]:
            continue
        if not np.isfinite(signal["lwma5"]) or not np.isfinite(signal["sma5"]) or not np.isfinite(signal["atr_avg_7d"]):
            continue
        long_cross = signal["lwma5"] > signal["sma5"] and previous["lwma5"] <= previous["sma5"]
        short_cross = signal["lwma5"] < signal["sma5"] and previous["lwma5"] >= previous["sma5"]
        if not (long_cross or short_cross):
            continue
        direction = "long" if long_cross else "short"
        entry = float(entry_bar["open"])
        range_reference = float(signal["atr_avg_7d"])
        target = entry + range_reference if direction == "long" else entry - range_reference
        stop = entry - range_reference if direction == "long" else entry + range_reference
        exit_price = float(bars.iloc[-1]["close"])
        exit_timestamp = bars.iloc[-1]["timestamp"]
        reason = "end_of_period"
        for forward_index in range(index + 1, len(bars)):
            row = bars.iloc[forward_index]
            if row["split"] != signal["split"]:
                break
            stop_hit = row["low"] <= stop if direction == "long" else row["high"] >= stop
            target_hit = row["high"] >= target if direction == "long" else row["low"] <= target
            if stop_hit:
                exit_price, exit_timestamp, reason = stop, row["timestamp"], "stop"
                break
            if target_hit:
                exit_price, exit_timestamp, reason = target, row["timestamp"], "target"
                break
        gross = (exit_price - entry) / entry * 100.0 if direction == "long" else (entry - exit_price) / entry * 100.0
        net = gross - 2.0 * (10.0 + 5.0) / 100.0
        records.append({
            "asset": asset, "timeframe": "1D", "split": signal["split"], "signal_timestamp": signal["timestamp"],
            "entry_timestamp": entry_bar["timestamp"], "exit_timestamp": exit_timestamp, "direction": direction,
            "entry_price": entry, "range_reference": range_reference, "exit_price": exit_price, "exit_reason": reason,
            "gross_pnl_pct": gross, "net_pnl_pct": net,
        })
    return records


def main() -> None:
    sources, cutoff = load_selected_sources()
    records = []
    for asset, frame in sources.items():
        records.extend(backtest(asset, frame, cutoff))
    results = pd.DataFrame(records)
    if results.empty:
        summary = pd.DataFrame([{"status": "not_run_or_no_signals", "method": "5-period LWMA / 5-period SMA crossover; optional only"}])
    else:
        summary = results.groupby(["asset", "timeframe", "split"], as_index=False).agg(
            trades=("net_pnl_pct", "size"),
            win_rate_pct=("net_pnl_pct", lambda values: float((values > 0).mean() * 100.0)),
            mean_net_pnl_pct=("net_pnl_pct", "mean"),
            median_net_pnl_pct=("net_pnl_pct", "median"),
            net_pnl_sum_pct=("net_pnl_pct", "sum"),
        )
        summary["status"] = "run"
        summary["fee_bps"] = 10.0
        summary["slippage_bps"] = 5.0
        summary["method"] = "5-period LWMA / 5-period SMA crossover; optional only"
    results.to_csv(RESULTS / "fine_optional_lwma5_sma5_results.csv", index=False)
    summary.to_csv(RESULTS / "fine_optional_lwma5_sma5_summary.csv", index=False)
    print(summary.to_string(index=False))


if __name__ == "__main__":
    main()
