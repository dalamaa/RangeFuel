# RangeFuel

## How much fuel is left in today's move?

RangeFuel helps traders see how far the price has moved today compared to how
far it normally moves in a day.

Check if a trade still makes sense, whether the reward is worth the risk, and
where to set realistic profit targets.

**Try the live application:** [rangefuel.vercel.app](https://rangefuel.vercel.app/)

Powered by CoinGecko.

RangeFuel is a simple planning tool for tokenized gold and tokenized S&P 500
assets on Solana. It does not execute trades, predict prices, or claim that a
strategy is profitable.

## The problem

A trade can look attractive after the price has already covered much of its
usual daily move. A profit target can also be set without asking how far the
market normally travels in a day.

RangeFuel puts that context in one place: how much of a typical move has
already happened, how much room remains as a range-size reference, and what
directional target distances look like from the current price.

## Who it is for

RangeFuel is for traders of tokenized gold and tokenized S&P 500 assets on
Solana, including traditional-market traders moving to onchain assets.

## How it works

1. Select tokenized gold or tokenized S&P 500.
2. See how much of today's typical move has already been covered.
3. Choose **Buy** or **Sell**.
4. Review directional profit-target references.
5. Optionally enter an entry price and stop-loss to compare reward against
   risk.

The dashboard uses today's UTC session, actual 5-minute token candles, and a
historical daily range reference. The current price is kept separate from the
historical reference.

### A simple example

Suppose the typical daily move is 160 points, today's low is 1,000, today's
high is 1,140, and the current price is 1,110.

- Observed range = 1,140 − 1,000 = **140 points**.
- Remaining range allowance = 160 − 140 = **20 points**.
- Projected upper reference = 1,000 + 160 = **1,160**.
- Projected lower reference = 1,140 − 160 = **980**.
- Buy target distance = 1,160 − 1,110 = **50 points**.
- Sell target distance = 1,110 − 980 = **130 points**.

The 20-point allowance describes remaining range size. It is not the same as
the 50-point or 130-point directional distance, and none of these references
is a guaranteed limit.

### Guided historical demo

Select **Try the demo** in the live app to compare a hypothetical trading plan
with the same decision viewed through RangeFuel. The five main examples show
how the tool can help a trader avoid a late Buy, avoid a late Sell, take profit
before a reversal, check whether reward is worth the risk, or recognize when a
normal target still fits. An optional sixth example shows a move continuing
beyond 100% of the typical range.

Each example uses a real cached CoinGecko 5-minute history and a clearly labeled
hypothetical plan. Before the reveal, only the historical decision-time
information is shown: fuel used, fuel remaining, directional target distances,
and the original plan's reward versus risk. After **Reveal what happened**, the
demo shows actual subsequent candles, first-crossing times, maximum favorable
and adverse movement, and the ordering of targets and stops where the candle
resolution allows it. A downloadable CSV and the source endpoint are available
under **View historical data**.

These are selected educational demonstrations, not representative strategy
performance or proof that RangeFuel predicts direction. Events inside a single
5-minute candle cannot be ordered from OHLC data alone.

## Screenshots

The repository does not yet contain fabricated or placeholder screenshots. The
hackathon submission requires 2–4 real screenshots or a GIF of the deployed
application. Capture them manually from
[rangefuel.vercel.app](https://rangefuel.vercel.app/) and save them at these
paths before submitting:

1. `docs/screenshots/01-dashboard.png` — desktop dashboard with the fuel gauge
   and Buy/Sell profit-target table visible.
2. `docs/screenshots/02-reward-risk.png` — dashboard with an entry price and
   stop-loss entered, showing the reward-versus-risk planning area.
3. `docs/screenshots/03-historical-replay.png` — the historical replay state,
   clearly labeled as replay rather than live data.
4. `docs/screenshots/04-methodology.png` — optional methodology/evidence page
   showing the supporting checks.

Use two to four of these files in the submission. Add them to this section
with normal Markdown image links after they have been captured; do not use
mockups or screenshots of unrelated pages.

## How CoinGecko API is used

CoinGecko is essential to RangeFuel. The Flask server loads the Analyst API
key with `python-dotenv`, sends it in the server-side request header, and
passes only the calculations needed by the browser.

The current application uses these exact CoinGecko Pro API endpoints:

### Current token identity and price

```text
GET https://pro-api.coingecko.com/api/v3/onchain/networks/solana/tokens/{token_address}?include=top_pools
```

This provides the token attributes used for the current USD price and token
identity. The optional `top_pools` inclusion is requested by the live client.

### Historical token OHLCV

```text
GET https://pro-api.coingecko.com/api/v3/onchain/networks/solana/tokens/{token_address}/ohlcv/minute
    ?aggregate=5
    &before_timestamp={unix_timestamp}
    &limit=1000
    &currency=usd
    &include_empty_intervals=true
```

This supplies actual 5-minute token candles. RangeFuel aggregates those
candles into UTC daily sessions; it does not interpolate hourly data to create
lower-timeframe candles. The bundled 90-day token histories support replay and
provide a labeled stale-data fallback when the live request is unavailable.

The live client uses the `x-cg-pro-api-key` request header. The key is never
placed in frontend code, logged, committed, or sent to the browser.

## How Solana is used

RangeFuel uses CoinGecko onchain market data for assets on the Solana network.
The supported token addresses in [`app.py`](app.py) are:

| Asset | Token | Solana token address |
| --- | --- | --- |
| Tokenized gold | PAX Gold (`PAXG`) | `5GgRAEmv8ZxF2PR5hY72Qs5x1bnQ6UK2RbTPoqJ3wSwW` |
| Tokenized S&P 500 | SP500 xStock (`SPYX`) | `XsoCS1TfEyfFhfvj8EtZ528L3CaKBDBRqRapnBbDF2W` |

RangeFuel does not execute Solana transactions, deploy smart contracts, or
connect a wallet. Solana's role here is the onchain market-data source for the
supported tokenized assets.

## Research and validation

The final corrected validation is direction-agnostic: each eligible
observation evaluates positive-distance long and short targets independently.
It uses cached 5-minute token histories for the two supported assets, 3-day
and 7-day ATR references, consumption thresholds from 30% through 120%, both
same-session and following-24-hour horizons, matched baseline observations,
and UTC-day block-bootstrap uncertainty estimates. The 3-day/7-day agreement
check was reported separately and was not assumed to be useful.

The correction contains **5,364 directional observation rows** and **4,890
eligible direction rows**. For orientation, at the 70%–100% thresholds under
the session-open continuation proxy, 7-day target-hit rates ranged from
58.0%–83.3% for tokenized gold and 35.0%–89.5% for tokenized S&P 500. The
matched baseline ranges were 17.7%–28.9% and 13.9%–30.3%, respectively. These
rows overlap across thresholds and are not independent; the report's block
bootstrap intervals and data limitations matter more than any single rate.
The continuation/reversal labels are directional proxies, not trading
signals.

The results measure whether a historical directional reference was reached
after an exhaustion observation. They do **not** demonstrate trading
profitability or predict which direction a trader should choose. The optional
LWMA/SMA experiment is separate and is not used for the range-method decision.

Read the detailed evidence:

- [Final direction-agnostic validation report](data/results/direction_agnostic_daily_validation_report.md)
- [Final validation focus summary](data/results/direction_agnostic_daily_validation_focus_summary.csv)
- [3-day/7-day agreement summary](data/results/direction_agnostic_daily_validation_agreement_aggregate.csv)
- [Fine configuration summary used by the dashboard evidence table](data/results/fine_configuration_summary.csv)
- [Preserved research reports and charts](data/results/)
- [Methodology page](https://rangefuel.vercel.app/methodology)

## Limitations

- Historical ranges are planning references, not price limits, predictions, or
  trading signals.
- The target and adverse-move results come from OHLCV candles. Intrabar order
  is unknown, so the data cannot prove which occurred first inside one candle.
- Observations overlap within UTC days and can share future price paths. Block
  bootstrap reduces overconfidence from daily clustering but does not make the
  events independent.
- Some target references are inside the established range while others require
  new range expansion. The final report separates those cases.
- Tokenized assets can have uneven liquidity, spread, pool-specific pricing,
  slippage, sparse observations, and changing market regimes.
- The cached research period is historical evidence, not untouched validation
  for every future configuration. The current dashboard supports two assets
  and 3-day/7-day reference selection rather than every research variant.
- If CoinGecko is unavailable, the app labels stored data as replay or stale;
  it does not present that snapshot as live.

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

Open <http://127.0.0.1:5000>.

The required environment variable is:

```text
COINGECKO_API_KEY=
```

`.env.example` contains the empty variable only. Keep the real value in a
local or deployment environment and never commit `.env`.

## Technical details

Run the tests with:

```bash
python -m pytest -q
```

Run the production server with:

```bash
gunicorn --bind 0.0.0.0:${PORT:-5000} app:app
```

The main routes are `/`, `/methodology`, `/healthz`, and `/api/dashboard`.
The server owns API credentials, live requests, best-effort caching, and range
calculations. The read-only Vercel filesystem is handled with a per-instance
`/tmp` cache fallback; bundled token histories remain available for replay.

### Vercel deployment

Import `dalamaa/RangeFuel` into Vercel with:

- Framework Preset: `Flask`
- Root Directory: repository root (`.`)
- Build Command: default/blank
- Install Command: default/blank
- Output Directory: default/blank
- Production Branch: `main`

Add `COINGECKO_API_KEY` as an encrypted Vercel environment variable. Do not
upload `.env`. The deployment configuration is in [`vercel.json`](vercel.json)
and includes the templates, static assets, bundled recent token histories, and
the compact evidence summary required by the Flask function.

### Research files

The repository preserves the raw token histories, retrieval manifests,
experiment scripts, reports, summary tables, and charts under [`data/`](data/)
and [`scripts/`](scripts/). The application does not modify research outputs.

## Hackathon build scope

The submission feature is the RangeFuel planning surface for tokenized gold and
tokenized S&P 500 on Solana, backed by CoinGecko onchain token data and a
direction-agnostic range validation workflow. The submission work includes the
5-minute token-data path, UTC range calculations, independent long/short target
geometry, replay and stale-data labeling, reward-versus-risk planning, the
Vercel deployment, and the final corrected validation report linked above.

## Demo video

Demo video link: **to be added before submission**.

The hackathon submission requires a publicly viewable video of no more than
three minutes. Do not replace this placeholder with an invented URL.

## Submission checklist

Before submitting, add the real screenshots listed above, add a public demo
video link, and confirm that the GitHub repository is public. The submission
form should link to the live app, this repository, and the video, and should
identify the separate hackathon build described in [Hackathon build
scope](#hackathon-build-scope).

The repository intentionally contains no API credential. The `.gitignore`
excludes `.env`, virtual environments, Python caches, local caches, and
temporary files.
