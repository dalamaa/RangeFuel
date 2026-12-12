# RangeFuel

## How much fuel is left in today's move?

[Open the live application](https://rangefuel.vercel.app/) · [Try the historical demo](https://rangefuel.vercel.app/demo)

Your strategy tells you when to buy or sell. RangeFuel shows you how much room is left in today's typical move.

Check if a trade still makes sense, whether the reward is worth the risk, and where to set realistic profit targets.

See how RangeFuel could have helped you avoid losing trades and take profit before a reversal.

Explore real historical market situations using CoinGecko data.

Powered by CoinGecko.

RangeFuel is a trade-planning tool for tokenized gold and tokenized S&P 500 assets on Solana. It does not generate entry signals, execute trades, predict prices, or claim that a strategy is profitable.

## The problem

Your strategy says Buy near today's high. The market typically moves 150 points a day and has already moved 130. Your usual take-profit is 50 points away, but there's only 20 points to the typical upside target.

That example is illustrative. RangeFuel helps a trader check this context before treating a familiar take-profit as realistic: how much of the typical move has already happened, what directional target references remain, and whether the planned reward still makes sense relative to the risk.

## Three practical checks

- See how much of today's typical move has already been covered.
- Compare Buy and Sell profit-target references from the current price or planned entry.
- Enter an entry price and stop-loss to compare the original reward-to-risk plan with the reward available at a typical target.

## Who it is for

RangeFuel is for traders of tokenized gold and tokenized S&P 500 assets on Solana, including traditional-market traders moving to onchain assets.

## How it works

1. Select an asset.
2. See how much of today's typical move has been covered.
3. Choose Buy or Sell.
4. Explore directional profit-target references.
5. Optionally enter an entry price and stop-loss to compare reward against risk.

The live dashboard uses today's UTC session, actual 5-minute token candles, and a historical daily reference. The current price is kept separate from the historical reference.

### A simple example

Suppose the typical daily move is 160 points, today's low is 1,000, today's high is 1,140, and the current price is 1,110.

- Today's move so far = 1,140 − 1,000 = **140 points**.
- Room left as a range-size reference = 160 − 140 = **20 points**.
- Projected upper reference = 1,000 + 160 = **1,160**.
- Projected lower reference = 1,140 − 160 = **980**.
- Buy target distance = 1,160 − 1,110 = **50 points**.
- Sell target distance = 1,110 − 980 = **130 points**.

The 20-point room-left figure is not the same as the 50-point or 130-point directional distance. None of these references is a guaranteed limit.

## Historical demo

The [guided historical demo](https://rangefuel.vercel.app/demo) compares a hypothetical Buy or Sell plan with what RangeFuel showed at the historical decision point. It uses six selected examples from cached CoinGecko 5-minute candles:

- Late Buy
- Late Sell
- Take profit before a reversal
- Reward versus risk
- Plenty of fuel
- Beyond the typical move

Before the reveal, the demo shows only information available at that timestamp: the typical daily move, amount covered, fuel used and remaining, directional target distances, and the hypothetical plan's reward versus risk. After **Reveal what happened**, it shows the subsequent candles, target and stop outcomes, price path, favorable and adverse movement, and the evidence behind the example.

These are selected educational examples, not representative strategy performance or proof that RangeFuel predicts direction. The plan is hypothetical; the candles and outcomes are historical. When two levels fall within the same 5-minute candle, their intrabar order is unknown.

## How CoinGecko powers RangeFuel

CoinGecko is essential to the product. The Flask server loads the Analyst API key with `python-dotenv`, calls CoinGecko's onchain endpoints, and sends only sanitized prices, calculations, and historical demo data to the browser. The credential never appears in frontend code or repository files.

### Current token identity and price

```text
GET https://pro-api.coingecko.com/api/v3/onchain/networks/solana/tokens/{token_address}?include=top_pools
```

This provides the token identity and current USD price used by the live dashboard.

### Historical token OHLCV

```text
GET https://pro-api.coingecko.com/api/v3/onchain/networks/solana/tokens/{token_address}/ohlcv/minute
    ?aggregate=5&before_timestamp={unix_timestamp}&limit=1000&currency=usd&include_empty_intervals=true
```

This supplies actual 5-minute token candles. RangeFuel groups them into UTC daily sessions; it does not interpolate hourly data to manufacture lower-timeframe candles. Bundled 90-day token histories support replay and a clearly labeled stored-data fallback when live access is unavailable.

## Solana assets

RangeFuel uses CoinGecko onchain market data for two Solana tokenized assets:

| Asset | Token | Solana token address |
| --- | --- | --- |
| Tokenized gold | PAX Gold (`PAXG`) | `5GgRAEmv8ZxF2PR5hY72Qs5x1bnQ6UK2RbTPoqJ3wSwW` |
| Tokenized S&P 500 | SP500 xStock (`SPYX`) | `XsoCS1TfEyfFhfvj8EtZ528L3CaKBDBRqRapnBbDF2W` |

RangeFuel does not execute Solana transactions, deploy smart contracts, or connect a wallet. Solana is the network for the onchain market data used by the planning surface.

## Research and validation

The final corrected validation evaluated long and short target references independently after the same range-consumption observation. It used the two supported assets, cached 5-minute token histories, 3-day and 7-day ATR references, 30%–120% consumption thresholds, same-session and following-24-hour horizons, matched baselines, and UTC-day block-bootstrap uncertainty estimates. The 3-day/7-day agreement check was reported separately and was not assumed to add useful context.

Across all thresholds and both directions, the correction contains **5,364 directional observation rows** and **4,890 eligible direction rows**. For the concise application evidence scope—7-day ATR, 70%–100% thresholds, both directions, the session-open continuation proxy, and the following 24 hours—target-hit rates were **58.0%–83.3%** for tokenized gold versus matched baselines of **17.7%–28.9%**, and **35.0%–89.5%** for tokenized S&P 500 versus **13.9%–30.3%**. The corresponding raw improvements ranged from **34.4–63.9 percentage points** for gold and **21.1–67.3 percentage points** for S&P 500; the lower ends of the day-block bootstrap improvement intervals were **14.5–49.5** and **8.5–48.9** points.

These trigger rows overlap and are not independent. The continuation/reversal labels are session-open directional proxies, not trading signals. The results measure historical target-reference reachability, not trading profitability, and do not prove that late entries generally lose.

The 3-day reference was evaluated on the same observations. In the agreement summary, 7-day-only next-24-hour rates were 75.4% for gold (59 eligible) and 68.6% for S&P 500 (35 eligible), compared with 42.7% (520 observable) and 46.1% (657 observable) where both references were eligible. Because the 7-day-only cells are small and the results are mixed, the final report does not treat agreement as additional evidence.

Read the supporting material:

- [Final direction-agnostic validation report](data/results/direction_agnostic_daily_validation_report.md)
- [Final validation focus summary](data/results/direction_agnostic_daily_validation_focus_summary.csv)
- [Direction-agnostic event data](data/results/direction_agnostic_daily_validation_events.csv)
- [3-day/7-day agreement summary](data/results/direction_agnostic_daily_validation_agreement_aggregate.csv)
- [Preserved research reports and charts](data/results/)
- [Methodology page](https://rangefuel.vercel.app/methodology)

The final correction reuses the existing `prior_90d` and `recent_90d` cached periods. It corrects the validation definition; it is not untouched validation for a newly optimized configuration. Earlier selection reports remain in `data/results/` for transparency and are not the source of the application evidence table.

## Limitations

- Historical ranges are planning references, not price limits, predictions, or trading signals.
- OHLCV candles show that a high and low occurred, but not their order inside one candle.
- Observations overlap within UTC days and can share future price paths. Block bootstrap reduces overconfidence from daily clustering but does not make events independent.
- Some targets are inside the established range while others require additional range expansion.
- Tokenized assets can have uneven liquidity, pool-specific pricing, spread, slippage, sparse observations, and changing market regimes.
- The research covers two assets and selected cached periods; it does not establish behavior for every asset, market, or future regime.
- If CoinGecko is unavailable, the app labels stored data as replay or stale rather than presenting it as live.

## Run locally

From this directory:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Add your CoinGecko Analyst API key to .env
python app.py
```

Open <http://127.0.0.1:5000> or <http://127.0.0.1:5000/demo>.

The required environment variable is:

```text
COINGECKO_API_KEY=
```

`.env.example` contains the empty variable only. Keep the real value in a local or deployment environment and never commit `.env`.

## Technical details and deployment

Run the tests with:

```bash
python -m pytest -q
```

Run the production server with:

```bash
gunicorn --bind 0.0.0.0:${PORT:-5000} app:app
```

The main routes are `/`, `/demo`, `/methodology`, `/healthz`, `/api/dashboard`, and the read-only `/api/demo/scenarios` endpoints. The server owns API credentials, live requests, caching, and calculations. The Vercel filesystem is read-only, so the app uses a per-instance `/tmp` cache when needed; bundled token histories remain available for replay.

### Vercel deployment

Import `dalamaa/RangeFuel` into Vercel with:

- Framework Preset: `Flask`
- Root Directory: repository root (`.`)
- Build Command: default/blank
- Install Command: default/blank
- Output Directory: default/blank
- Production Branch: `main`

Add `COINGECKO_API_KEY` as an encrypted Vercel environment variable. Do not upload `.env`. Deployment configuration is in [`vercel.json`](vercel.json); it includes templates, static assets, bundled histories, and the evidence files required by the Flask function.

The repository preserves raw token histories, retrieval manifests, experiment scripts, reports, summary tables, and charts under [`data/`](data/) and [`scripts/`](scripts/). The application does not modify research outputs.
