# RangeFuel

## Before you trade, know how much room the market has left.

[Open the live application](https://rangefuel.vercel.app/app) · [How it works](https://rangefuel.vercel.app/#how-it-works) · [Try the interactive demo](https://rangefuel.vercel.app/demo) · [Read the methodology](https://rangefuel.vercel.app/methodology)

RangeFuel helps traders avoid unnecessary losses, set realistic profit targets and determine whether a trading opportunity is worth the risk. By assessing how much further the market could typically move, RangeFuel supports better-informed entry, risk management and profit-taking decisions. Powered by CoinGecko market data for tokenized gold and S&P 500 assets on Solana.

RangeFuel is useful whether the session has just opened or a large portion of the typical move has already occurred: a target can be too ambitious whenever it exceeds the typical directional distance from entry.

![RangeFuel dashboard showing the fuel gauge and directional profit targets](docs/assets/rangefuel-dashboard.png)

The dashboard shows the selected Solana asset, today's UTC move, overall market fuel used, and two directional gauges for the Buy and Sell distance to RangeFuel's typical target. Take-profit targets are measured from the current or planned entry.

## The problem: you can get the direction right and still lose money

Many trading signals identify when to enter without accounting for how far the market could typically move from the planned entry. A familiar take-profit can be unrealistic at any stage of the session, even when the entry signal itself remains valid.

### A simple example

Example Buy trade: your strategy gives a valid Buy signal and your stop-loss is 60 points away. You therefore need a 60-point profit target for a 1:1 reward-to-risk ratio. But what if RangeFuel's typical target is only 20 points away?

Your intended target is 60 points away, but RangeFuel's typical target is only 20 points away. At that target, the available reward-to-risk ratio is 20 ÷ 60 = **0.33:1**. The market could move 35 points in your favour, reverse and eventually hit the stop-loss.

The directional target distance is measured from the intended entry. It is different from remaining daily range allowance, which is only a range-size reference. Neither is a guaranteed price limit. This example is illustrative, not a record of an executed trade.

## How RangeFuel helps

1. Select an asset.
2. See how much of today's typical move has been covered and how much Buy or Sell fuel remains.
3. Choose Buy or Sell.
4. Review the directional target distance and the Conservative, Typical and Ambitious take-profit targets.
5. Optionally enter a price and stop-loss to compare the planned reward-to-risk ratio with the reward available at a typical target.

The live dashboard uses actual CoinGecko 5-minute token candles grouped into UTC daily sessions. Current price data remains separate from the historical reference. Buy fuel is the distance from the current price to today's low plus the selected typical move; Sell fuel is the distance from the current price to today's high minus that move. A retracement can replenish directional fuel without a new daily high or low. The 3-day and 7-day references use the most recent complete active UTC sessions; zero-volume flat sessions and incomplete sessions are skipped without removing genuine low-volatility sessions or price spikes.

## One tool. Multiple ways to trade smarter.

- Set realistic profit targets.
- Filter out unattractive trades.
- Protect potential profits through closer targets, partial profits or trailing-stop planning.
- Make better-informed risk and position-sizing decisions.

These are applications of existing information, not automated features.

## Built for traders who already have a strategy.

RangeFuel is designed for set-and-forget traders, intraday traders, rule-based traders with reward-to-risk requirements and active traders managing open positions.

## What makes RangeFuel different

- Separate Buy and Sell fuel gauges based on the same directional target geometry.
- A planning layer that complements the trader's existing strategy.
- Directional target distance and reward-to-risk references instead of only a range number.
- An interactive historical replay where the visitor assesses the plan before revealing the outcome.
- Historical research with matched baseline comparisons, day-block bootstrap uncertainty estimates and transparent limitations.
- Initial specialization in tokenized traditional financial assets on Solana.

## See RangeFuel in action

The [guided historical demo](https://rangefuel.vercel.app/demo) uses six selected examples from real historical CoinGecko 5-minute market data. Before the reveal, it shows only information available at the historical decision point. After the reveal, it shows actual subsequent candles, target and stop crossings, elapsed times, favorable/adverse movement and supporting evidence.

The plan is hypothetical; the candles and outcomes are historical. These examples are educational, not representative strategy performance or proof of trading profitability. When multiple levels fall within one 5-minute candle, their intrabar order is unknown.

Three practical examples:

- **Take profit before the reversal:** Tokenized gold Sell, 82.9% of the typical move covered. RangeFuel's typical target was reached, price reversed through entry and the illustrative stop was crossed, while the original 2:1 target was missed within 24 hours.
- **Is the reward worth the risk?:** Tokenized S&P 500 Sell. The same stop-loss left both hypothetical reward plans beyond the Typical and Ambitious targets.
- **Avoid a late buy:** Tokenized S&amp;P 500 Buy, 90% covered. RangeFuel's typical target was reached in about 25 minutes, but the original 1:1 target was missed and the illustrative stop was crossed in about 55 minutes.

[Explore all six historical scenarios](https://rangefuel.vercel.app/demo)

![Historical demo comparing an original plan with RangeFuel references](docs/assets/rangefuel-demo-outcome.png)

This example shows the comparison cards and the reveal flow: the original plan stays separate from the historical RangeFuel context, and the actual price path remains hidden until requested.

![RangeFuel reward-versus-risk planning panel](docs/assets/rangefuel-risk-planning.png)

The risk panel is optional and progressive: a trader can enter an entry price and stop-loss to compare the original plan with the typical directional reference.

## Research and validation

The final direction-agnostic correction evaluated both long and short boundaries independently after the same range-consumption observation. It used the two supported assets, cached 5-minute token histories, 3-day and 7-day ATR references, 30%–120% thresholds, same-session and following-24-hour horizons, matched baselines and UTC-day block-bootstrap uncertainty estimates.

Our historical research found **5,364 directional observation rows** and **4,890 eligible direction rows**. In the application evidence scope—7-day ATR, 70%–100% consumption, both directions, the session-open continuation proxy and the following 24 hours—target-reference reachability was **58.0%–83.3%** for tokenized gold versus **17.7%–28.9%** matched baselines, and **35.0%–89.5%** for tokenized S&P 500 versus **13.9%–30.3%**. The lower ends of the day-block bootstrap improvement intervals were **14.5–49.5** percentage points for gold and **8.5–48.9** points for S&P 500.

These are historical target-reachability results, not trading win rates or profitability. The continuation/reversal labels are session-open directional proxies, not trading signals. Trigger rows overlap and share future price paths. Matched controls use asset, cached period, direction, elapsed-session bucket, recent-volatility bucket and target location where enough controls exist; target distance in ATR units was not continuously matched, so closer eligible targets may mechanically be easier to reach.

The validation outputs above used a 95% daily coverage rule but did not apply the live dashboard's later zero-volume, zero-range active-session exclusion. They remain reachability evidence for the cached periods and should not be presented as a validation of that newer active-session filtering methodology.

The fine-resolution configuration search used the non-overlapping `prior_90d` period for selection and `recent_90d` for confirmation. The later direction-agnostic correction reused both existing cached periods to correct the evaluation definition; it was not a new untouched holdout for a newly optimized configuration.

Read the supporting material:

- [Final direction-agnostic validation report](data/results/direction_agnostic_daily_validation_report.md)
- [Final validation focus summary](data/results/direction_agnostic_daily_validation_focus_summary.csv)
- [Direction-agnostic event data](data/results/direction_agnostic_daily_validation_events.csv)
- [3-day/7-day agreement summary](data/results/direction_agnostic_daily_validation_agreement_aggregate.csv)
- [Fine-resolution configuration decision report](data/results/fine_configuration_decision_report.md)
- [Preserved research reports and charts](data/results/)
- [Methodology page](https://rangefuel.vercel.app/methodology)

## Powered by CoinGecko. Built for Solana.

CoinGecko is central to RangeFuel. The server loads the Analyst API key with `python-dotenv`, requests onchain Solana market data, performs the calculations server-side and sends only the values needed by the browser. The API key is never included in frontend code or repository files.

CoinGecko powers RangeFuel's entire market analysis engine, helping traders make better-informed decisions across Solana's tokenized financial markets.

| Endpoint | Retrieved data | RangeFuel use | User benefit |
| --- | --- | --- | --- |
| `GET /api/v3/onchain/networks/solana/tokens/{token_address}?include=top_pools` | Verified token identity and current USD price | Live dashboard asset identity and current price | A current planning surface for the selected asset |
| `GET /api/v3/onchain/networks/solana/tokens/{token_address}/ohlcv/minute?aggregate=5&before_timestamp=...&limit=1000&currency=usd&include_empty_intervals=true` | Actual 5-minute token OHLCV candles | UTC session range, fuel percentage and target geometry; live candles are merged with the bundled history | Range context based on observed market data rather than fabricated lower-timeframe candles |

The research phase also retrieved token and specific-pool OHLCV separately. The deployed live dashboard uses the verified token endpoint above; the bundled token histories power the demo, replay and clearly labeled stored-data fallback. CoinGecko remains essential to the live planning surface and to the market-data provenance behind the historical experience.

### How Solana is used

RangeFuel uses real CoinGecko onchain market data for two Solana tokenized assets:

| Asset | Symbol | Solana token address |
| --- | --- | --- |
| Tokenized gold | PAXG | `5GgRAEmv8ZxF2PR5hY72Qs5x1bnQ6UK2RbTPoqJ3wSwW` |
| Tokenized S&P 500 | SPYX | `XsoCS1TfEyfFhfvj8EtZ528L3CaKBDBRqRapnBbDF2W` |

RangeFuel does not execute transactions, deploy smart contracts or connect a wallet. Solana is the network carrying the onchain market data used by the planning surface.

## Two assets today. A much larger market tomorrow.

RangeFuel currently focuses on tokenized gold and S&P 500 assets. The methodology could potentially be extended to additional cryptocurrencies, tokenized real-world assets and long-tail markets. CoinGecko's broader market-data coverage could support historical evaluation of additional assets and help determine which ones are suitable for the methodology.

This is future potential, not implemented functionality. Expansion should be driven by historical research rather than adding assets indiscriminately.

## Methodology and limitations

RangeFuel's formulas distinguish the observed range, remaining range allowance and directional target distance:

- Observed range = today's high − today's low.
- Remaining range allowance = historical average range − observed range.
- Projected upper reference = observed low + historical average range.
- Projected lower reference = observed high − historical average range.
- Buy target distance = projected upper reference − current price or planned entry.
- Sell target distance = current price or planned entry − projected lower reference.
- Buy fuel remaining = max(0, Buy target distance) ÷ selected typical move × 100.
- Sell fuel remaining = max(0, Sell target distance) ÷ selected typical move × 100.

Historical ranges are planning references, not price limits, predictions or trading signals. Directional fuel is target distance, not an independent reserve of volatility; it can replenish during a retracement. OHLCV candles do not establish intrabar order. Events overlap, market regimes change, liquidity and slippage vary, and the study covers only two assets and selected cached periods. The research measures reachability of a defined reference, not whether a trader could execute profitably.

The [methodology page](https://rangefuel.vercel.app/methodology) contains the endpoint details, ATR terminology, period definitions, matched-baseline construction and uncertainty notes.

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

Open <http://127.0.0.1:5000> for the landing page, <http://127.0.0.1:5000/app> for the live application, or <http://127.0.0.1:5000/demo> for the historical demo.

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

The main routes are `/`, `/demo`, `/methodology`, `/healthz`, `/api/dashboard`, and the read-only `/api/demo/scenarios` endpoints. The server owns credentials, live requests, caching and calculations. The Vercel filesystem is read-only, so the app uses a per-instance `/tmp` cache when possible; bundled histories remain available for replay.

### Vercel deployment

Import `dalamaa/RangeFuel` into Vercel with:

- Framework Preset: `Flask`
- Root Directory: repository root (`.`)
- Build Command: default/blank
- Install Command: default/blank
- Output Directory: default/blank
- Production Branch: `main`

Add `COINGECKO_API_KEY` as an encrypted Vercel environment variable. Do not upload `.env`. Deployment configuration is in [`vercel.json`](vercel.json).

The repository preserves the raw token histories, retrieval manifests, experiment scripts, reports, summary tables and charts under [`data/`](data/) and [`scripts/`](scripts/). The application does not modify research outputs.
