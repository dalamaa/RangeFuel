# RangeFuel MVP

RangeFuel is a one-page trade-planning tool for tokenized gold and tokenized
S&P 500 on Solana. It helps traders see how far the price has moved today
compared to how far it normally moves in a day, check if a trade still makes
sense, assess whether the reward is worth the risk, and set realistic profit
targets.

The app uses CoinGecko Analyst API data exclusively. It is not a trading
signal, an automated trader, or a profitability claim.

## Run locally

From this directory:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# add your CoinGecko Analyst API key to .env
python app.py
```

Open http://127.0.0.1:5000.

The API key is loaded with `python-dotenv`, stays server-side, and is never
sent to the browser or written to application output. The app caches the live
token response and latest 5-minute OHLCV response for 45 seconds in
`data/cache/`.

## Production / deployment

Set `COINGECKO_API_KEY` as a server environment variable or provide it in a
deployment-only `.env` file. Do not commit `.env`.

```bash
gunicorn --bind 0.0.0.0:${PORT:-5000} app:app
```

The validated recent 5-minute token histories in `data/raw/*/fine/` must be
deployed with the app. They are used as the 90-day historical context and as a
safe stale-data fallback. The larger research exports in `data/results/`
remain preserved but are not needed by the live dashboard.

## Vercel deployment

Import `dalamaa/RangeFuel` into Vercel with these settings:

- Framework Preset: `Flask`
- Root Directory: `.`
- Build Command: leave blank / use the default
- Install Command: leave blank / use the default `requirements.txt` install
- Output Directory: leave blank
- Production Branch: `main`

Add `COINGECKO_API_KEY` as an encrypted Vercel Environment Variable for the
environments you deploy. Do not upload `.env`. The repository's `vercel.json`
includes the templates, public static assets, validated recent token histories,
and evidence summary required by the Flask Function. Larger research exports
remain available in Git but are excluded from the deployment bundle.

Vercel Functions have a read-only filesystem, so live response caching is
best-effort and falls back to per-instance `/tmp` storage. The dashboard still
works without a writable cache; historical replay uses the bundled 5-minute
token histories.

## MVP behavior

- Supported assets are the exact validated Solana token addresses for PAX Gold
  and SP500 xStock.
- A UTC daily session is built from actual 5-minute token OHLCV. No hourly data
  is interpolated into lower-timeframe candles.
- Historical references are the simple average true range of the preceding
  completed 3, 7, and 14 daily candles. The MVP uses ATR-7d as standard, the
  minimum as conservative, and the maximum as extended.
- Range allowance and directional target distance are displayed separately.
- Buy and Sell planning supports optional entry and stop-loss prices. A reward
  / risk ratio is shown only for a valid stop on the correct side of entry.
- The historical replay is fixed, labeled, and never presented as live data.
- The methodology page reports the recent confirmation results from the
  completed feasibility experiment. Historical target-hit rates are separate
  from profitable trading results; the optional LWMA/SMA strategy is excluded
  from the range-method decision.

## Tests

```bash
python -m pytest -q
```

The tests cover the daily UTC session, reference calculations, boundary
geometry, direction-aware stop validation, reward / risk, and future-candle
look-ahead protection.

## Research preservation

The published repository preserves the validated raw token histories,
experiment scripts, summary tables, reports, and charts under `data/` and
`scripts/`. Local request caches and the two oversized event-level exports are
ignored because they are reproducible intermediates; the retained summaries
and reports contain the evidence used by the MVP claims. The MVP reads the
validated token source history and does not modify the research outputs.
