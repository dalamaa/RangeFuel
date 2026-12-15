# RangeFuel

## Before you trade, know how much room the market has left.

RangeFuel helps traders avoid unnecessary losses, set realistic profit targets and determine whether a trading opportunity is worth the risk. It compares a trader's intended plan with how much further the market could typically move, without requiring a change to the trader's existing strategy.

RangeFuel is useful at any point in a session. A target can be too ambitious just after the market opens, or after much of the typical move has already happened. The product is a trade-planning tool, not a Buy/Sell signal generator.

### Submission links

- **Live application:** [rangefuel.vercel.app](https://rangefuel.vercel.app/)
- **Interactive historical demonstrations:** [rangefuel.vercel.app/demo](https://rangefuel.vercel.app/demo)
- **Live dashboard:** [rangefuel.vercel.app/app](https://rangefuel.vercel.app/app)
- **Demo video:** [YouTube](https://youtu.be/GwzNNfrYd4U)
- **X announcement:** [@Versatilepen](https://x.com/Versatilepen/status/2132853571645256127)
- **Public repository:** [github.com/dalamaa/RangeFuel](https://github.com/dalamaa/RangeFuel)
- **Hackathon:** [CoinGecko × Solana Long Tail Hackathon](https://superteam.fun/earn/listing/long-tail-trading-and-financial-markets-with-coingecko-data/)
- **Track:** Trading & Financial Markets · **Submission:** Individual

## The trading problem

You can get the direction right and still lose money. A Buy or Sell signal may work, and the trade may become profitable, but the market can reverse before an ambitious take-profit is reached. A fixed target or reward-to-risk rule does not automatically account for how much directional room remains from the entry.

RangeFuel adds that missing context. It helps a trader compare the intended take-profit with a historical typical target, review the reward available for the planned risk, and decide whether to keep, adjust, manage or skip the plan.

## Who it is for

RangeFuel is built for traders of tokenized gold and S&P 500 assets on Solana, including traditional-market traders moving to onchain assets. It complements existing discretionary, intraday, rule-based and set-and-forget strategies.

## How it works

1. Select tokenized gold or tokenized S&P 500.
2. See today's UTC range and how much of the typical move has been covered.
3. Choose Buy or Sell. The selected direction controls the displayed directional fuel gauge and target references.
4. Compare your intended take-profit with Conservative, Typical and Ambitious target references.
5. Optionally enter an entry price and stop-loss to compare your planned reward-to-risk with the reward available at the Typical target.

The dashboard shows one selected-direction fuel gauge. It is separate from the overall daily range covered: directional fuel measures the distance from the current or planned entry to that direction's Typical target, while daily range covered measures the size of today's high-low move against the selected historical reference.

### Simple example

Suppose a Buy plan has a 60-point stop-loss and a 60-point intended take-profit. The plan is 1:1. If RangeFuel's Typical target is 20 points from the planned entry, the reward available at that target is 20 ÷ 60 = **0.33:1**. The trader may keep the plan, move the target closer, take partial profits, use a trailing stop or skip the trade. The example is illustrative, not an executed trade.

## What makes RangeFuel different

Conventional trading tools often provide a signal, an indicator or a market range without comparing that information with the trader's actual profit plan. RangeFuel keeps the trader's strategy and direction, then adds a practical range check:

- a selected-direction fuel gauge rather than a generic market dashboard;
- target distances measured from the current or planned entry;
- Conservative, Typical and Ambitious take-profit references;
- optional reward-to-risk planning with the same stop-loss;
- an interactive historical demo that hides the outcome until the visitor reveals it;
- real CoinGecko market data and preserved research evidence rather than fabricated lower-timeframe candles.

## Screenshots

These are genuine 1920×1080 captures of the submitted application used in the demo production package.

![RangeFuel homepage showing the primary value proposition and historical gold Sell example](docs/assets/rangefuel-home.png)

*Homepage: the problem, the three practical benefits and the historical chart are visible together.*

![RangeFuel live dashboard showing the directional fuel gauge and Conservative, Typical and Ambitious targets](docs/assets/rangefuel-dashboard.png)

*Live dashboard: the Buy fuel gauge and take-profit targets update from the selected asset and reference period.*

![RangeFuel gold historical scenario after revealing the outcome](docs/assets/rangefuel-demo-outcome.png)

*Gold Sell example: the Typical target was reached before the market reversed, while the original target was not reached in the observation window.*

![RangeFuel late Buy scenario before the outcome reveal, showing reward-to-risk implications](docs/assets/rangefuel-risk-planning.png)

*Late Buy example: 99.0% of directional Buy fuel was consumed and the Typical target was only $0.15 away, reducing the planned 1:1 reward-to-risk to 0.02:1 at that reference.*

## The historical demo

The [guided historical demo](https://rangefuel.vercel.app/demo) contains six selected examples built from real CoinGecko 5-minute token OHLCV data. Before the reveal, it shows only information available at the historical decision point. After the reveal, it shows the stored future candles, target and stop crossings, elapsed times, favorable/adverse movement and supporting evidence.

The trade plans are examples applied to historical market data, not executed trades. The outcomes are educational examples, not representative strategy performance or proof of profitability. When more than one level falls inside a single 5-minute candle, the exact intrabar order cannot be established.

### Two examples that show the product's value

- **Gold Sell: take profit before the reversal.** At the 23 September 2026 decision point, the entry was **$4,291.26**. The example's original 2:1 take-profit was **$102.94 away** at **$4,188.32**. RangeFuel's Typical target was **$21.35 away** at **$4,269.91**; the selected Sell fuel was **79.3% consumed** and the session's overall daily range was **82.9% covered**. The Typical target was reached after about **2.3 hours**, price then crossed back through entry, the stop-loss was crossed after about **2.7 hours**, and the original take-profit was not reached within 24 hours.
- **Late Buy: the reward is no longer attractive.** At the 21 October 2026 decision point, the entry was **$783.08**, with an original 1:1 plan targeting **$790.70**, **$7.62 away**, and a stop at **$775.46**. Buy fuel was **99.0% consumed**; the Typical target was only **$0.15 away** at **$783.23**, producing **0.02:1** reward-to-risk at that reference. The Typical target was reached after about **25 minutes**, the original target was not reached, and the stop-loss was crossed after about **55 minutes**.

These examples show how RangeFuel can expose a target that no longer fits the available move. They do not predict what the next market will do.

## How CoinGecko API Is Used

CoinGecko powers RangeFuel's entire market analysis engine. The server loads `COINGECKO_API_KEY` with `python-dotenv`, calls CoinGecko's onchain Solana endpoints, calculates the planning values server-side and sends sanitized results to the browser. The credential is not included in frontend code or repository files.

The deployed application uses these CoinGecko Analyst API endpoints:

| Endpoint | What it provides | How RangeFuel uses it |
| --- | --- | --- |
| `GET /api/v3/onchain/networks/solana/tokens/{token_address}?include=top_pools` | Verified token identity and current USD price | Identifies the selected asset and supplies the live price for the planning view |
| `GET /api/v3/onchain/networks/solana/tokens/{token_address}/ohlcv/minute?aggregate=5&before_timestamp=...&limit=1000&currency=usd&include_empty_intervals=true` | Actual 5-minute token OHLCV candles | Merges recent candles with the bundled history, groups them into UTC daily sessions and supplies today's high, low and observed range |

The resulting data powers the overall daily-range reading, the selected Buy or Sell directional fuel gauge, target prices and target distances. The research phase also retrieved token and specific-pool OHLCV separately to test data availability. The deployed dashboard uses the verified token endpoint above; it does not depend on a pool endpoint at runtime. The bundled token histories preserve the provenance for replay and stored-data fallback.

CoinGecko is therefore not a decorative attribution or a one-time lookup. Removing it would remove the live price, live candles and the market-data foundation of the planning experience.

## How Solana Is Used

RangeFuel uses CoinGecko's onchain market data for two tokenized financial assets on Solana:

| Asset | Symbol | Solana token address |
| --- | --- | --- |
| Tokenized gold | PAXG | `5GgRAEmv8ZxF2PR5hY72Qs5x1bnQ6UK2RbTPoqJ3wSwW` |
| Tokenized S&P 500 | SPYX | `XsoCS1TfEyfFhfvj8EtZ528L3CaKBDBRqRapnBbDF2W` |

Solana is the network carrying the onchain assets and market data that RangeFuel analyzes. RangeFuel does not connect a wallet, execute trades, deploy smart contracts or submit transactions. Its current value is trade planning for tokenized traditional-market exposure on Solana.

## Research and validation

The final direction-agnostic correction used only the two supported assets and existing cached 5-minute token histories. It evaluated long and short boundaries independently, using ATR-3d and ATR-7d references, 30%–120% consumption thresholds, same-session and following-24-hour horizons, matched baselines, multiple-comparison adjustment and UTC-day block-bootstrap uncertainty estimates.

The study contains **5,364 directional observation rows** and **4,890 eligible direction rows**. In the application evidence scope—ATR-7d, 70%–100% consumption, both directions, the session-open continuation proxy and the following 24 hours—the row-level target-reachability ranges were:

- **Tokenized gold:** **58.0%–83.3%** target reachability versus **17.7%–28.9%** matched baselines; the lower ends of the day-block bootstrap improvement intervals ranged from **14.5 to 49.5 percentage points**.
- **Tokenized S&P 500:** **35.0%–89.5%** target reachability versus **13.9%–30.3%** matched baselines; the lower ends of the improvement intervals ranged from **8.5 to 48.9 percentage points**.

These are ranges across displayed threshold and direction rows, not one universal success rate. The evidence measures historical reachability of a defined reference, not trading win rate, execution quality or profitability. Trigger rows overlap and share future price paths. The continuation/reversal labels are session-open directional proxies, not signals. Matching controls use asset, cached period, direction, elapsed-session bucket, recent-volatility bucket and target location where possible, but target distance in ATR units is not continuously matched, so closer targets may be easier to reach.

The 3-day agreement check did not establish useful additional context. On the same observations, the 7-day-only next-24-hour rate was 75.4% for gold and 68.6% for S&P 500, while observations eligible for both references were 42.7% and 46.1%, respectively. These mixed cells are not presented as evidence that agreement improves planning.

The research outputs used a 95% daily coverage rule and predate the live dashboard's later zero-volume, zero-range active-session exclusion. They remain reachability evidence for the cached periods, not a validation of that newer filtering methodology. The fine-resolution search used a non-overlapping prior period for selection and a recent period for confirmation; the later directional correction reused both cached periods and was not a new untouched holdout for a newly optimized configuration.

Read the [final direction-agnostic validation report](data/results/direction_agnostic_daily_validation_report.md), [focus summary](data/results/direction_agnostic_daily_validation_focus_summary.csv), [direction-agnostic events](data/results/direction_agnostic_daily_validation_events.csv), [3-day/7-day agreement summary](data/results/direction_agnostic_daily_validation_agreement_aggregate.csv), [fine-resolution decision report](data/results/fine_configuration_decision_report.md), and the preserved [research reports and charts](data/results/). The [methodology page](https://rangefuel.vercel.app/methodology) explains the live calculation and limitations in more detail.

## Calculation and data limitations

The application uses UTC session boundaries. It calculates completed daily references from the most recent complete active UTC sessions and never uses the developing session in its own reference average. A complete session with zero volume and zero range is treated as inactive and skipped; incomplete sessions are skipped and an earlier active session is used. Positive-volume low-volatility sessions and legitimate price spikes remain eligible. There is no interpolation of hourly data into 5-minute candles.

The key references are:

- observed range = today's high − today's low;
- remaining range allowance = selected historical average range − observed range;
- projected upper reference = today's low + selected historical average range;
- projected lower reference = today's high − selected historical average range;
- Buy target distance = projected upper reference − current or planned entry;
- Sell target distance = current or planned entry − projected lower reference.

The live selector exposes the last **3** or **7** active trading days. The calculation module also retains 14-day, minimum and maximum reference families for the research and comparison work. The target table labels levels below 100% as **Conservative**, 100% as **Typical** and levels above 100% as **Ambitious**.

Historical ranges are planning references, not price limits, predictions or trading signals. A move can exceed 100% of a reference. Directional fuel is target distance, not an independent reserve of volatility; a retracement can replenish it. OHLCV candles do not establish the order of events inside one candle. Market regimes, liquidity, slippage and data coverage can change, and the evidence covers only two assets and selected cached periods.

## Development during the hackathon

The public Git history records the submitted build work during the 1–15 December 2026 hackathon window, including the CoinGecko onchain data integration, directional fuel presentation, six-scenario historical demo, validation evidence, consumer-facing positioning and Vercel deployment configuration. The repository preserves the implementation history rather than presenting an earlier project state as the submission.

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

Open <http://127.0.0.1:5000/> for the homepage, <http://127.0.0.1:5000/app> for the live dashboard, or <http://127.0.0.1:5000/demo> for the historical demo.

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

The main routes are `/`, `/app`, `/demo`, `/methodology`, `/healthz`, `/api/dashboard` and the read-only `/api/demo/scenarios` endpoints. `/how-it-works` redirects to the homepage's `/#how-it-works` section. The server owns credentials, live requests, caching and calculations. Because Vercel's filesystem is read-only, the app uses a best-effort per-instance `/tmp` cache; bundled histories remain available for replay and fallback.

Import `dalamaa/RangeFuel` into Vercel with the Flask framework preset, the repository root as the root directory, default build/install commands and `main` as the production branch. Add `COINGECKO_API_KEY` as an encrypted Vercel environment variable; do not upload `.env`. Deployment configuration is in [`vercel.json`](vercel.json).

The repository preserves raw token histories, retrieval manifests, experiment scripts, reports, summary tables and charts under [`data/`](data/) and [`scripts/`](scripts/). The application does not modify research outputs.

## Hackathon compliance checklist

- Working public application and separate live dashboard and historical demo links are provided above.
- Public GitHub repository is linked above.
- Demo video link is provided above and the local production render is under three minutes.
- Setup instructions and an empty `.env.example` are present.
- CoinGecko API use and attribution are documented explicitly.
- Solana use, supported assets and token addresses are documented explicitly.
- Four genuine application screenshots are included with descriptive captions.
- No API key is tracked in the repository; `.env` is ignored.
- Historical results are labelled as reachability evidence, not profitability claims.
- Development-period work is identified above and visible in the public Git history.
