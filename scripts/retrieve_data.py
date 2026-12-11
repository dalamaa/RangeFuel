#!/usr/bin/env python3
"""Retrieve and cache CoinGecko data for the RangeFuel feasibility study.

The script uses the CoinGecko Analyst/Pro REST API exclusively.  API keys are
loaded with python-dotenv and sent only in the request header; they are never
written to cache files, manifests, logs, or experiment outputs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

import pandas as pd
import requests

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from config import get_coingecko_api_key  # noqa: E402


API_ROOT = "https://pro-api.coingecko.com/api/v3"
DEFAULT_ASSETS = {
    "BTC": ("bitcoin", "Bitcoin"),
    "ETH": ("ethereum", "Ethereum"),
    "SOL": ("solana", "Solana"),
    "LINK": ("chainlink", "Chainlink"),
}
PRIMARY_LABELS = set(DEFAULT_ASSETS)
RWA_SEARCH_TERMS = ("gold", "tokenized gold", "s&p 500", "sp500", "tokenized stocks")


class ApiError(RuntimeError):
    def __init__(self, status: int, path: str, api_code: Any = None):
        self.status = status
        self.path = path
        self.api_code = api_code
        suffix = f", API code {api_code}" if api_code is not None else ""
        super().__init__(f"CoinGecko request failed: HTTP {status}{suffix} at {path}")


@dataclass
class RetrievedAsset:
    label: str
    asset_id: str
    name: str
    symbol: str
    source: str = "coin"
    network: str = ""
    token_address: str = ""
    category: str = "crypto"

    def as_dict(self) -> dict[str, str]:
        return {
            "label": self.label,
            "asset_id": self.asset_id,
            "name": self.name,
            "symbol": self.symbol,
            "source": self.source,
            "network": self.network,
            "token_address": self.token_address,
            "category": self.category,
        }


class CoinGeckoClient:
    def __init__(self, api_key: str, cache_dir: Path, min_interval_seconds: float = 1.05):
        if not api_key:
            raise RuntimeError("COINGECKO_API_KEY is not configured")
        self.session = requests.Session()
        self.session.headers.update(
            {
                "accept": "application/json",
                "x-cg-pro-api-key": api_key,
            }
        )
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.min_interval_seconds = min_interval_seconds
        self._last_request_at = 0.0

    def _cache_path(self, path: str, params: dict[str, Any], name: str | None) -> Path:
        if name:
            filename = name
        else:
            query = json.dumps(params, sort_keys=True, separators=(",", ":"))
            digest = hashlib.sha256(f"{path}?{query}".encode()).hexdigest()[:20]
            filename = f"request_{digest}.json"
        return self.cache_dir / filename

    def get(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        cache_name: str | None = None,
        retries: int = 4,
    ) -> Any:
        params = {k: v for k, v in (params or {}).items() if v is not None}
        cache_path = self._cache_path(path, params, cache_name)
        if cache_path.exists():
            return json.loads(cache_path.read_text())

        url = f"{API_ROOT}{path}"
        for attempt in range(retries + 1):
            wait = self.min_interval_seconds - (time.monotonic() - self._last_request_at)
            if wait > 0:
                time.sleep(wait)
            try:
                response = self.session.get(url, params=params, timeout=90)
                self._last_request_at = time.monotonic()
            except requests.RequestException as exc:
                if attempt >= retries:
                    raise RuntimeError(f"Network failure at {path}: {type(exc).__name__}") from exc
                time.sleep(min(60.0, 2.0**attempt))
                continue

            if response.status_code == 200:
                try:
                    payload = response.json()
                except ValueError as exc:
                    raise RuntimeError(f"Non-JSON response at {path}") from exc
                cache_path.write_text(json.dumps(payload))
                return payload

            try:
                error_payload = response.json()
            except ValueError:
                error_payload = {}
            api_code = error_payload.get("status", {}).get("error_code")
            retryable = response.status_code in {408, 429, 500, 502, 503, 504}
            if retryable and attempt < retries:
                retry_after = response.headers.get("Retry-After")
                try:
                    delay = float(retry_after) if retry_after else min(60.0, 2.0**attempt)
                except ValueError:
                    delay = min(60.0, 2.0**attempt)
                time.sleep(delay)
                continue
            raise ApiError(response.status_code, path, api_code)

    def try_get(self, path: str, params: dict[str, Any] | None = None, **kwargs: Any) -> Any | None:
        try:
            return self.get(path, params, **kwargs)
        except (ApiError, RuntimeError) as exc:
            print(f"Skipped {path}: {exc}")
            return None


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True))


def resolve_primary_assets(client: CoinGeckoClient) -> list[RetrievedAsset]:
    coin_list = client.get("/coins/list", cache_name="coins_list.json")
    resolved: list[RetrievedAsset] = []
    for label, (expected_id, expected_name) in DEFAULT_ASSETS.items():
        exact = [
            row
            for row in coin_list
            if str(row.get("id", "")) == expected_id
            and str(row.get("name", "")).casefold() == expected_name.casefold()
        ]
        if not exact:
            exact = [row for row in coin_list if str(row.get("id", "")) == expected_id]
        if not exact:
            print(f"Unable to resolve {label} through /coins/list")
            continue
        row = exact[0]
        resolved.append(
            RetrievedAsset(
                label=label,
                asset_id=str(row["id"]),
                name=str(row.get("name", expected_name)),
                symbol=str(row.get("symbol", label)).upper(),
            )
        )
    return resolved


def _category_for_text(text: str) -> str | None:
    value = text.casefold()
    if "gold" in value or "xau" in value:
        return "tokenized_gold"
    if "s&p" in value or "sp500" in value or "s-p-500" in value or "500" in value:
        return "tokenized_sp500"
    return None


def discover_rwa_candidates(client: CoinGeckoClient) -> tuple[list[dict[str, Any]], list[RetrievedAsset]]:
    """Discover RWA/token identities without hardcoding token addresses."""

    searches: dict[str, dict[str, Any]] = {}
    for term in RWA_SEARCH_TERMS:
        payload = client.try_get("/search", {"query": term})
        if payload is not None:
            searches[term] = payload

    coin_candidates: dict[str, dict[str, Any]] = {}
    rwa_candidates: dict[str, dict[str, Any]] = {}
    for term, payload in searches.items():
        for coin in payload.get("coins", []):
            category = _category_for_text(f"{coin.get('name', '')} {coin.get('symbol', '')} {term}")
            if category:
                item = dict(coin)
                item["search_term"] = term
                item["category"] = category
                coin_candidates[str(coin.get("id"))] = item
        for rwa in payload.get("rwas", []):
            category = _category_for_text(f"{rwa.get('name', '')} {rwa.get('symbol', '')} {term}")
            if category:
                item = dict(rwa)
                item["search_term"] = term
                item["category"] = category
                rwa_candidates[str(rwa.get("id"))] = item

    candidate_report: list[dict[str, Any]] = []
    solana_coin_candidates: list[dict[str, Any]] = []
    for item in coin_candidates.values():
        detail = client.try_get(f"/coins/{item['id']}", {"localization": "false", "tickers": "false", "market_data": "true", "community_data": "false", "developer_data": "false", "sparkline": "false"})
        platforms = (detail or {}).get("platforms", {})
        if platforms.get("solana"):
            solana_coin_candidates.append({"item": item, "detail": detail or {}, "platforms": platforms})
        item_report = {
            "kind": "coin",
            "id": item.get("id"),
            "name": item.get("name"),
            "symbol": item.get("symbol"),
            "category": item.get("category"),
            "search_term": item.get("search_term"),
            "platforms": platforms,
            "solana_address_found": bool(platforms.get("solana")),
        }
        candidate_report.append(item_report)

    # Market volume is used only to rank already API-resolved candidates.  No
    # token address is inferred or constructed locally.
    market_by_id: dict[str, dict[str, Any]] = {}
    if solana_coin_candidates:
        ids = ",".join(str(candidate["item"]["id"]) for candidate in solana_coin_candidates)
        market_rows = client.try_get(
            "/coins/markets",
            {"vs_currency": "usd", "ids": ids, "per_page": 250, "page": 1, "sparkline": "false"},
        ) or []
        market_by_id = {str(row.get("id")): row for row in market_rows if row.get("id")}
        for candidate in solana_coin_candidates:
            item = candidate["item"]
            market = market_by_id.get(str(item["id"]), {})
            candidate_report_item = next(
                (row for row in candidate_report if row.get("kind") == "coin" and row.get("id") == item.get("id")),
                None,
            )
            if candidate_report_item is not None:
                candidate_report_item["market_cap_usd"] = market.get("market_cap")
                candidate_report_item["total_volume_24h_usd"] = market.get("total_volume")

    rwa_assets: list[RetrievedAsset] = []
    top_solana_coins: dict[str, dict[str, Any]] = {}
    for candidate in solana_coin_candidates:
        item = candidate["item"]
        category = item["category"]
        market = market_by_id.get(str(item["id"]), {})
        volume = float(market.get("total_volume") or 0.0)
        current = top_solana_coins.get(category)
        if current is None or volume > current["volume"]:
            top_solana_coins[category] = {
                "candidate": candidate,
                "volume": volume,
            }
    for category, selected in top_solana_coins.items():
        candidate = selected["candidate"]
        item = candidate["item"]
        detail = candidate["detail"]
        rwa_assets.append(
            RetrievedAsset(
                label=category,
                asset_id=str(item["id"]),
                name=str(item.get("name") or detail.get("name") or item["id"]),
                symbol=str(item.get("symbol") or "").upper(),
                source="onchain_token",
                network="solana",
                token_address=str(candidate["platforms"]["solana"]),
                category=category,
            )
        )
    for item in rwa_candidates.values():
        detail = client.try_get(f"/rwas/{item['id']}")
        if not detail:
            candidate_report.append({"kind": "rwa", **item, "status": "detail_unavailable"})
            continue
        solana_tokens = []
        for token in detail.get("tokens", []):
            address = (token.get("platforms") or {}).get("solana")
            if address:
                solana_tokens.append(
                    {
                        "id": token.get("id"),
                        "name": token.get("name"),
                        "symbol": token.get("symbol"),
                        "address": address,
                    }
                )
        tickers = client.try_get(f"/rwas/{item['id']}/tickers") or {}
        volumes = [
            float((ticker.get("converted_volume") or {}).get("usd") or 0.0)
            for ticker in tickers.get("tickers", [])
            if isinstance(ticker, dict)
        ]
        candidate_report.append(
            {
                "kind": "rwa",
                "id": item.get("id"),
                "name": detail.get("name"),
                "symbol": detail.get("symbol"),
                "category": item.get("category"),
                "search_term": item.get("search_term"),
                "solana_tokens": solana_tokens,
                "max_ticker_volume_usd": max(volumes, default=0.0),
            }
        )
        # Prefer the first token reported by CoinGecko; selection is based on
        # the API's identity and market data, never on a guessed address.
        if solana_tokens:
            token = solana_tokens[0]
            rwa_assets.append(
                RetrievedAsset(
                    label=item["category"],
                    asset_id=str(token.get("id") or item["id"]),
                    name=str(token.get("name") or detail.get("name") or item["id"]),
                    symbol=str(token.get("symbol") or detail.get("symbol") or "").upper(),
                    source="onchain_token",
                    network="solana",
                    token_address=str(token["address"]),
                    category=item["category"],
                )
            )

    # Deduplicate categories and keep at most one discovered Solana RWA per category.
    chosen: dict[str, RetrievedAsset] = {}
    for asset in rwa_assets:
        chosen.setdefault(asset.category, asset)
    return candidate_report, list(chosen.values())


def _date_chunks(start: datetime, end: datetime, days: int) -> Iterable[tuple[datetime, datetime]]:
    cursor = start
    while cursor < end:
        chunk_end = min(end, cursor + timedelta(days=days))
        yield cursor, chunk_end
        cursor = chunk_end


def _write_raw_cache(client: CoinGeckoClient, endpoint: str, params: dict[str, Any], prefix: str, index: int, payload: Any) -> None:
    # The client already caches raw API payloads by deterministic request hash.
    # This second named copy makes the dataset easy to audit and inspect.
    path = client.cache_dir / f"{prefix}_{index:03d}.json"
    if not path.exists():
        path.write_text(json.dumps(payload))


def fetch_coin_asset(
    client: CoinGeckoClient,
    asset: RetrievedAsset,
    start: datetime,
    end: datetime,
    raw_dir: Path,
) -> dict[str, Any]:
    """Fetch true hourly OHLC and the companion market-chart series."""

    asset_dir = raw_dir / asset.asset_id
    asset_dir.mkdir(parents=True, exist_ok=True)
    ohlc_rows: list[list[Any]] = []
    chart_rows: list[list[Any]] = []
    chunks = list(_date_chunks(start, end, 30))
    for index, (chunk_start, chunk_end) in enumerate(chunks):
        params = {
            "vs_currency": "usd",
            "from": int(chunk_start.timestamp()),
            "to": int(chunk_end.timestamp()),
            "interval": "hourly",
        }
        ohlc = client.get(
            f"/coins/{asset.asset_id}/ohlc/range",
            params,
            cache_name=f"{asset.asset_id}_ohlc_range_{index:03d}.json",
        )
        chart = client.get(
            f"/coins/{asset.asset_id}/market_chart/range",
            params,
            cache_name=f"{asset.asset_id}_market_chart_{index:03d}.json",
        )
        _write_raw_cache(client, "ohlc", params, f"{asset.asset_id}_ohlc_raw", index, ohlc)
        _write_raw_cache(client, "market_chart", params, f"{asset.asset_id}_market_chart_raw", index, chart)
        ohlc_rows.extend(ohlc if isinstance(ohlc, list) else [])
        chart_rows.extend(
            [
                [point[0], point[1], "price"] for point in chart.get("prices", []) if len(point) >= 2
            ]
        )
        # Preserve market cap and 24-hour volume as separate series without
        # pretending they are per-candle traded volume.
        chart_rows.extend(
            [[point[0], point[1], "market_cap"] for point in chart.get("market_caps", []) if len(point) >= 2]
        )
        chart_rows.extend(
            [[point[0], point[1], "total_volume_24h"] for point in chart.get("total_volumes", []) if len(point) >= 2]
        )

    ohlc_df = pd.DataFrame(ohlc_rows, columns=["timestamp_ms", "open", "high", "low", "close"])
    if not ohlc_df.empty:
        ohlc_df = ohlc_df.drop_duplicates("timestamp_ms").sort_values("timestamp_ms")
        ohlc_df["timestamp"] = pd.to_datetime(ohlc_df["timestamp_ms"], unit="ms", utc=True)
        ohlc_df = ohlc_df[["timestamp", "open", "high", "low", "close"]]
        ohlc_df.to_csv(asset_dir / "ohlc_hourly.csv", index=False)

    chart_df = pd.DataFrame(chart_rows, columns=["timestamp_ms", "value", "series"])
    if not chart_df.empty:
        chart_df["timestamp"] = pd.to_datetime(chart_df["timestamp_ms"], unit="ms", utc=True)
        chart_df = chart_df[["timestamp", "value", "series"]].drop_duplicates(["timestamp", "series"])
        chart_df.sort_values(["timestamp", "series"]).to_csv(asset_dir / "market_chart.csv", index=False)

    return {
        **asset.as_dict(),
        "rows_ohlc": int(len(ohlc_df)),
        "rows_market_chart": int(len(chart_df)),
        "data_path": str((asset_dir / "ohlc_hourly.csv").relative_to(PROJECT_ROOT)),
        "source_interval": "hourly",
        "requested_days": int((end - start).total_seconds() // 86400),
    }


def fetch_onchain_token_asset(
    client: CoinGeckoClient,
    asset: RetrievedAsset,
    start: datetime,
    end: datetime,
    raw_dir: Path,
) -> dict[str, Any]:
    """Page hourly OHLCV for an API-resolved onchain token identity."""

    asset_dir = raw_dir / asset.asset_id
    asset_dir.mkdir(parents=True, exist_ok=True)
    rows: list[list[Any]] = []
    before = int(end.timestamp())
    page = 0
    while before > int(start.timestamp()):
        params = {
            "aggregate": 1,
            "before_timestamp": before,
            "limit": 1000,
            "currency": "usd",
            "include_empty_intervals": "true",
        }
        payload = client.get(
            f"/onchain/networks/{asset.network}/tokens/{asset.token_address}/ohlcv/hour",
            params,
            cache_name=f"{asset.asset_id}_onchain_hour_{page:03d}.json",
        )
        candles = (((payload or {}).get("data") or {}).get("attributes") or {}).get("ohlcv_list") or []
        if not candles:
            break
        rows.extend(candles)
        oldest = min(int(candle[0]) for candle in candles if len(candle) >= 6)
        if oldest >= before:
            break
        before = oldest - 1
        page += 1

    frame = pd.DataFrame(rows, columns=["timestamp_s", "open", "high", "low", "close", "volume"])
    if not frame.empty:
        frame = frame.drop_duplicates("timestamp_s")
        frame["timestamp"] = pd.to_datetime(frame["timestamp_s"], unit="s", utc=True)
        frame = frame[frame["timestamp"] >= pd.Timestamp(start)]
        frame = frame[frame["timestamp"] <= pd.Timestamp(end)]
        frame = frame.sort_values("timestamp")
        frame[["timestamp", "open", "high", "low", "close", "volume"]].to_csv(asset_dir / "ohlc_hourly.csv", index=False)

    return {
        **asset.as_dict(),
        "rows_ohlc": int(len(frame)),
        "rows_market_chart": 0,
        "data_path": str((asset_dir / "ohlc_hourly.csv").relative_to(PROJECT_ROOT)),
        "source_interval": "hourly_onchain_ohlcv",
        "requested_days": int((end - start).total_seconds() // 86400),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=90)
    parser.add_argument("--min-interval", type=float, default=1.05)
    args = parser.parse_args()

    data_dir = PROJECT_ROOT / "data"
    cache_dir = data_dir / "cache"
    raw_dir = data_dir / "raw"
    key = get_coingecko_api_key()
    client = CoinGeckoClient(key, cache_dir, min_interval_seconds=args.min_interval)

    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    start = now - timedelta(days=args.days)
    primary = resolve_primary_assets(client)
    rwa_report, rwa_assets = discover_rwa_candidates(client)
    assets = primary + rwa_assets

    write_json(data_dir / "asset_candidates.json", rwa_report)
    write_json(data_dir / "asset_universe.json", [asset.as_dict() for asset in assets])

    manifest: list[dict[str, Any]] = []
    for asset in assets:
        try:
            if asset.source == "onchain_token":
                result = fetch_onchain_token_asset(client, asset, start, now, raw_dir)
            else:
                result = fetch_coin_asset(client, asset, start, now, raw_dir)
            manifest.append(result)
            print(f"Retrieved {asset.label}: {result['rows_ohlc']} hourly rows")
        except (ApiError, RuntimeError, ValueError) as exc:
            manifest.append({**asset.as_dict(), "status": "failed", "error": str(exc)})
            print(f"Failed {asset.label}: {exc}")

    write_json(
        data_dir / "retrieval_manifest.json",
        {
            "retrieved_at_utc": now.isoformat(),
            "requested_start_utc": start.isoformat(),
            "requested_end_utc": now.isoformat(),
            "historical_source": "CoinGecko Analyst/Pro REST API",
            "requested_source_interval": "5m where entitled; actual coin source is hourly for this key",
            "assets": manifest,
        },
    )
    pd.DataFrame(manifest).to_csv(data_dir / "retrieval_manifest.csv", index=False)
    print(f"Saved retrieval manifest: {data_dir / 'retrieval_manifest.csv'}")


if __name__ == "__main__":
    main()
