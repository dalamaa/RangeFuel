#!/usr/bin/env python3
"""Probe CoinGecko Solana token and pool OHLCV granularities.

Only sanitized endpoint status and coverage metadata are written.  The API key
is loaded through python-dotenv and is never printed, cached, or serialized.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from config import get_coingecko_api_key  # noqa: E402
from retrieve_data import API_ROOT, CoinGeckoClient  # noqa: E402


NETWORK = "solana"
AGGREGATES = (1, 5, 15)


def load_assets() -> list[dict[str, Any]]:
    universe_path = DATA_DIR / "asset_universe.json"
    if not universe_path.exists():
        return []
    rows = json.loads(universe_path.read_text())
    return [
        row
        for row in rows
        if row.get("source") == "onchain_token"
        and row.get("network") == NETWORK
        and row.get("token_address")
    ]


def probe_request(
    client: CoinGeckoClient,
    path: str,
    params: dict[str, Any],
    *,
    kind: str,
    asset: str,
    aggregate: int | None,
    pool_address: str = "",
    pool_name: str = "",
) -> dict[str, Any]:
    """Make one request and retain no response body or secret material."""

    params = {key: value for key, value in params.items() if value is not None}
    wait = client.min_interval_seconds - (time.monotonic() - client._last_request_at)
    if wait > 0:
        time.sleep(wait)
    try:
        response = client.session.get(f"{API_ROOT}{path}", params=params, timeout=90)
        client._last_request_at = time.monotonic()
    except Exception as exc:  # requests exceptions are intentionally sanitized
        return {
            "asset": asset,
            "kind": kind,
            "aggregate_minutes": aggregate,
            "path": path,
            "pool_address": pool_address,
            "pool_name": pool_name,
            "status": "network_error",
            "http_status": None,
            "api_error_code": None,
            "rows": 0,
            "oldest_utc": None,
            "newest_utc": None,
            "error_type": type(exc).__name__,
        }

    try:
        payload = response.json()
    except ValueError:
        payload = {}
    api_error_code = ((payload.get("status") or {}).get("error_code")) if isinstance(payload, dict) else None
    candles = (((payload.get("data") or {}).get("attributes") or {}).get("ohlcv_list") or []) if isinstance(payload, dict) else []
    timestamps = [int(row[0]) for row in candles if isinstance(row, list) and row and str(row[0]).isdigit()]
    return {
        "asset": asset,
        "kind": kind,
        "aggregate_minutes": aggregate,
        "path": path,
        "pool_address": pool_address,
        "pool_name": pool_name,
        "status": "supported" if response.status_code == 200 and timestamps else "unsupported_or_empty",
        "http_status": response.status_code,
        "api_error_code": api_error_code,
        "rows": len(candles),
        "oldest_utc": pd.to_datetime(min(timestamps), unit="s", utc=True).isoformat() if timestamps else None,
        "newest_utc": pd.to_datetime(max(timestamps), unit="s", utc=True).isoformat() if timestamps else None,
        "error_type": None,
    }


def discover_pool(client: CoinGeckoClient, asset: dict[str, Any]) -> dict[str, Any]:
    path = f"/onchain/networks/{NETWORK}/tokens/{asset['token_address']}/pools"
    try:
        payload = client.get(path, {"page": 1}, cache_name=f"{asset['asset_id']}_solana_pools.json")
    except Exception as exc:
        return {
            "asset": asset["label"],
            "status": "discovery_failed",
            "http_status": getattr(exc, "status", None),
            "api_error_code": getattr(exc, "api_code", None),
            "pool_address": "",
            "pool_name": "",
            "pool_id": "",
            "dex_id": "",
        }
    rows = payload.get("data") or []
    if not rows:
        return {
            "asset": asset["label"],
            "status": "no_pool_returned",
            "http_status": 200,
            "api_error_code": None,
            "pool_address": "",
            "pool_name": "",
            "pool_id": "",
            "dex_id": "",
        }
    row = rows[0]
    attributes = row.get("attributes") or {}
    relationships = row.get("relationships") or {}
    dex = ((relationships.get("dex") or {}).get("data") or {}).get("id", "")
    return {
        "asset": asset["label"],
        "status": "pool_discovered",
        "http_status": 200,
        "api_error_code": None,
        "pool_address": str(attributes.get("address") or ""),
        "pool_name": str(attributes.get("name") or ""),
        "pool_id": str(row.get("id") or ""),
        "dex_id": str(dex),
    }


def main() -> None:
    assets = load_assets()
    client = CoinGeckoClient(get_coingecko_api_key(), DATA_DIR / "cache", min_interval_seconds=1.05)
    discovery: list[dict[str, Any]] = []
    probes: list[dict[str, Any]] = []
    for asset in assets:
        pool = discover_pool(client, asset)
        discovery.append(pool)
        before_timestamp = int(time.time())
        for aggregate in AGGREGATES:
            token_path = f"/onchain/networks/{NETWORK}/tokens/{asset['token_address']}/ohlcv/minute"
            probes.append(
                probe_request(
                    client,
                    token_path,
                    {"aggregate": aggregate, "limit": 3, "before_timestamp": before_timestamp, "currency": "usd", "include_empty_intervals": "true"},
                    kind="token_ohlcv",
                    asset=asset["label"],
                    aggregate=aggregate,
                )
            )
            if pool.get("pool_address"):
                pool_path = f"/onchain/networks/{NETWORK}/pools/{pool['pool_address']}/ohlcv/minute"
                probes.append(
                    probe_request(
                        client,
                        pool_path,
                        {"aggregate": aggregate, "limit": 3, "before_timestamp": before_timestamp, "currency": "usd", "include_empty_intervals": "true"},
                        kind="pool_ohlcv",
                        asset=asset["label"],
                        aggregate=aggregate,
                        pool_address=pool["pool_address"],
                        pool_name=pool["pool_name"],
                    )
                )

    output = {
        "retrieved_at_utc": pd.Timestamp.now(tz="UTC").isoformat(),
        "network": NETWORK,
        "tested_aggregates_minutes": list(AGGREGATES),
        "discovery": discovery,
        "probes": probes,
        "interpretation": "A supported result means HTTP 200 with at least one OHLCV row for the API-resolved Solana identity. No lower-timeframe candles were synthesized from hourly data.",
    }
    output_path = DATA_DIR / "granularity_probe.json"
    output_path.write_text(json.dumps(output, indent=2, sort_keys=True))
    supported = sum(row["status"] == "supported" for row in probes)
    print(f"Onchain granularity probe complete: {supported}/{len(probes)} supported requests")
    print(f"Sanitized results: {output_path}")


if __name__ == "__main__":
    main()
