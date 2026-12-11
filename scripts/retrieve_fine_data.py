#!/usr/bin/env python3
"""Retrieve actual 5-minute CoinGecko on-chain OHLCV for eligible assets.

The existing hourly files are never overwritten. Responses are cached through
the existing CoinGecko client, and only OHLCV data plus a sanitized manifest are
written outside the cache. The API key is loaded with python-dotenv and is
never printed or serialized.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from retrieve_data import CoinGeckoClient  # noqa: E402
from config import get_coingecko_api_key  # noqa: E402


NETWORK = "solana"
INTERVAL = "5m"
AGGREGATE = 5
PERIOD_DAYS = 90


def read_recent_window() -> tuple[datetime, datetime]:
    manifest = json.loads((DATA_DIR / "retrieval_manifest.json").read_text())
    end = datetime.fromisoformat(manifest["requested_end_utc"].replace("Z", "+00:00"))
    start = datetime.fromisoformat(manifest["requested_start_utc"].replace("Z", "+00:00"))
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)


def load_eligible_assets() -> list[dict[str, Any]]:
    universe = json.loads((DATA_DIR / "asset_universe.json").read_text())
    assets = [row for row in universe if row.get("source") == "onchain_token" and row.get("network") == NETWORK and row.get("token_address")]
    probe_path = DATA_DIR / "granularity_probe.json"
    probe = json.loads(probe_path.read_text()) if probe_path.exists() else {}
    pool_by_asset = {row.get("asset"): row for row in probe.get("discovery", [])}
    eligible: list[dict[str, Any]] = []
    for asset in assets:
        pool = pool_by_asset.get(asset["label"], {})
        if not pool.get("pool_address"):
            continue
        eligible.append({**asset, "pool_address": pool["pool_address"], "pool_name": pool.get("pool_name", ""), "dex_id": pool.get("dex_id", "")})
    return eligible


def period_windows(recent_start: datetime, recent_end: datetime) -> list[tuple[str, datetime, datetime]]:
    previous_end = recent_start - timedelta(seconds=1)
    previous_start = previous_end - timedelta(days=PERIOD_DAYS)
    return [
        ("recent_90d", recent_start, recent_end),
        ("prior_90d", previous_start, previous_end),
    ]


def fetch_ohlcv(
    client: CoinGeckoClient,
    path: str,
    cache_prefix: str,
    start: datetime,
    end: datetime,
) -> pd.DataFrame:
    rows: list[list[Any]] = []
    before = int(end.timestamp())
    start_epoch = int(start.timestamp())
    page = 0
    while before >= start_epoch:
        payload = client.get(
            path,
            {
                "aggregate": AGGREGATE,
                "before_timestamp": before,
                "limit": 1000,
                "currency": "usd",
                "include_empty_intervals": "true",
            },
            cache_name=f"{cache_prefix}_page_{page:03d}.json",
        )
        candles = (((payload or {}).get("data") or {}).get("attributes") or {}).get("ohlcv_list") or []
        valid = [row for row in candles if isinstance(row, list) and len(row) >= 6]
        if not valid:
            break
        rows.extend(valid)
        oldest = min(int(row[0]) for row in valid)
        if oldest <= start_epoch or oldest >= before:
            break
        before = oldest - 1
        page += 1

    frame = pd.DataFrame(rows, columns=["timestamp_s", "open", "high", "low", "close", "volume"])
    if frame.empty:
        return frame
    frame["timestamp"] = pd.to_datetime(frame["timestamp_s"], unit="s", utc=True)
    for column in ["open", "high", "low", "close", "volume"]:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame = frame[(frame["timestamp"] >= pd.Timestamp(start)) & (frame["timestamp"] <= pd.Timestamp(end))]
    frame = frame.dropna(subset=["timestamp", "open", "high", "low", "close"]).drop_duplicates("timestamp")
    return frame.sort_values("timestamp").reset_index(drop=True)[["timestamp", "open", "high", "low", "close", "volume"]]


def main() -> None:
    recent_start, recent_end = read_recent_window()
    windows = period_windows(recent_start, recent_end)
    assets = load_eligible_assets()
    client = CoinGeckoClient(get_coingecko_api_key(), DATA_DIR / "cache", min_interval_seconds=1.05)
    results: list[dict[str, Any]] = []

    for asset in assets:
        asset_dir = DATA_DIR / "raw" / asset["asset_id"] / "fine"
        asset_dir.mkdir(parents=True, exist_ok=True)
        endpoints = {
            "token": f"/onchain/networks/{NETWORK}/tokens/{asset['token_address']}/ohlcv/minute",
            "pool": f"/onchain/networks/{NETWORK}/pools/{asset['pool_address']}/ohlcv/minute",
        }
        for period_label, start, end in windows:
            for source_kind, path in endpoints.items():
                cache_prefix = f"{asset['asset_id']}_{source_kind}_ohlcv_{INTERVAL}_{period_label}"
                try:
                    frame = fetch_ohlcv(client, path, cache_prefix, start, end)
                except Exception as exc:
                    results.append(
                        {
                            "asset": asset["label"],
                            "asset_id": asset["asset_id"],
                            "source_kind": source_kind,
                            "period": period_label,
                            "status": "failed",
                            "rows": 0,
                            "error_type": type(exc).__name__,
                        }
                    )
                    print(f"Failed {asset['label']} {source_kind} {period_label}: {type(exc).__name__}")
                    continue
                output = asset_dir / f"{source_kind}_ohlcv_{INTERVAL}_{period_label}.csv"
                frame.to_csv(output, index=False)
                results.append(
                    {
                        "asset": asset["label"],
                        "asset_id": asset["asset_id"],
                        "source_kind": source_kind,
                        "network": NETWORK,
                        "token_address": asset["token_address"],
                        "pool_address": asset["pool_address"],
                        "pool_name": asset["pool_name"],
                        "dex_id": asset["dex_id"],
                        "period": period_label,
                        "start_utc": start.isoformat(),
                        "end_utc": end.isoformat(),
                        "interval": INTERVAL,
                        "aggregate_minutes": AGGREGATE,
                        "status": "ok" if not frame.empty else "empty",
                        "rows": len(frame),
                        "data_path": str(output.relative_to(PROJECT_ROOT)),
                        "error_type": None,
                    }
                )
                print(f"Retrieved {asset['label']} {source_kind} {period_label}: {len(frame)} 5m rows")

    manifest = {
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "historical_source": "CoinGecko Analyst/Pro on-chain OHLCV",
        "interval": INTERVAL,
        "aggregate_minutes": AGGREGATE,
        "period_days": PERIOD_DAYS,
        "assets": results,
    }
    (DATA_DIR / "fine_retrieval_manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True))
    pd.DataFrame(results).to_csv(DATA_DIR / "fine_retrieval_manifest.csv", index=False)
    print(f"Fine-data manifest: {DATA_DIR / 'fine_retrieval_manifest.csv'}")


if __name__ == "__main__":
    main()
