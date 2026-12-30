# Atlas unified two-month optimizer release

This package keeps the optimizer as the single backtesting workflow in the Strategy Settings area.
It evaluates twelve consecutive two-calendar-month windows over the latest available two years,
uses a fixed minimum entry score of 60, and tests six factor-weight profiles, three ATR stop
multipliers, and four R-multiple profit targets. That is 864 parameter/window simulations before
unavailable-data cases are excluded.

The first 67% of chronological windows are used to rank configurations. The final 33% are
held out for validation. Training rank is displayed separately from the holdout-only reliability
diagnostic; no optimizer result is automatically applied to the live strategy. Positions remain
open until a stop, target, or the final session of the test window. When both stop and target are
touched in one daily bar, the stop is assumed to have occurred first.

The archive is flattened: all deployable files are at the repository root so they can be uploaded
directly to the Atlas GitHub repository without creating folders.

# Atlas — Simplified Recommendations and Strategy Upgrade

This package contains the updated root-level Atlas application files for Railway.

## Included
- Simplified navigation: Recommendations, My Strategy, Cash and Strategy Settings.
- Recommendations automatically refresh on page load, with a manual Refresh recommendations button.
- My Strategy starts empty and only contains stocks the user explicitly adds from recommendations; stocks can be removed.
- Ranked recommendation cards retain quantitative scores, research reasoning, entry/stop/target levels and suggested allocation.
- Automatic historical scoring optimization on first page load per browser tab/session, and when strategy settings are saved; no optimization button.
- Strategy Settings contains only investment window, planned maximum loss and target return.
- Existing quantitative stock research, scoring, position-sizing and strategy optimization features.
- Persistent strategy cash ledger, initialized at **$10,000** on first database initialization.
- Cash deposits, withdrawals, reserve allocations and reserve releases, with a timestamped activity history.
- Separate total, available and reserved cash balances. Withdrawals and reserve movements are validated against available balances.
- Editable investment return window (5–252 trading days) in Strategy Settings. The selected horizon scales the modeled target distance; ATR stop logic remains volatility-based.
- Existing yfinance daily market-data cache and strategy/backtesting endpoints.

## Deploy
1. Back up the current GitHub repository and Railway database.
2. Replace the matching root-level files with the files in this ZIP.
3. Commit the changes to the default branch.
4. Allow Railway to rebuild and deploy.
5. Verify `GET /api/health`, `GET /api/cash`, and `GET /api/dashboard`.

Keep `DATABASE_URL` configured to the Railway PostgreSQL service. Cash balances and activity are stored in PostgreSQL when that variable points to PostgreSQL; SQLite is only the local fallback.

## Recommendation and strategy behavior
The strategy-selected stock list is stored in the database. The recommendations screen is separate and does not automatically add any candidate to My Strategy. The initial automatic optimizer needs at least 170 saved daily SPY observations and four complete forward periods; if data is insufficient, Atlas retains its current scoring profile and still attempts to display recommendations. A page load automatically requests a screen; if Yahoo data is still queued or rate-limited, the user can refresh after the queue completes.

## Cash ledger behavior
The first database initialization creates a $10,000 opening cash balance. It does not reset balances on later deployments. Deposits increase total cash. Withdrawals decrease total cash only when enough unreserved cash is available. Reserving cash moves it from available to reserved; releasing a reserve moves it back. Every movement is recorded.

**Important:** This upgrade implements cash deposits, withdrawals and reserves. It does not yet implement broker reconciliation or a complete purchased-position/sale ledger. Do not mark actual trades as recorded in Atlas until that feature is added. Cash reserve records are not broker cash and do not place trades.

## Market-data limitations
Yahoo Finance through yfinance is an unofficial daily data source. It may be delayed, incomplete or rate-limited and is not an intraday execution feed. Atlas does not execute trades. Stop-loss prices are not guaranteed exit prices; overnight gaps can cause larger losses.

## Strategy horizon
The return window is saved with each strategy version. Current target-distance calculation scales from the 42-trading-day baseline using the square root of the selected horizon, bounded to avoid extreme modeled targets. This is a heuristic, not a forecast or guarantee. Re-screening is needed to recalculate candidate levels; already-held positions are not silently modified.

## Build
The Dockerfile installs Node dependencies, runs the Vite build, then serves the frontend from FastAPI. `npm run build` is the frontend build command.


## v0.5.0 display and diversification correction
- Restores Backtesting, Strategy Lab, and Watchlist navigation; their existing historical analysis panels remain available.
- Displays the latest available daily Yahoo Finance price on recommendation cards and selected strategy stocks, including quote date. This is not an intraday real-time quote.
- Adds a hard 20% model-capital cap per recommended stock to prevent one name dominating suggested allocations.
- Adds explicit candidate rejection counts (missing/stale history, liquidity, volatility, price, and score filters) to explain why fewer stocks qualify.
- Existing portfolio and cash data remain stored in PostgreSQL; no stock is automatically added to My Strategy.

## Free universe discovery

The Watchlist tab includes **Auto-build your universe**, which calls `GET /api/universe/discover`. It first uses Nasdaq's publicly accessible stock screener endpoint and falls back to Yahoo Finance's public predefined screeners if Nasdaq is unavailable. Both are accessed without an API key or paid subscription. Candidates are preliminary U.S.-listed stock candidates meeting minimum price, market-cap and trading-volume thresholds. Users select which symbols to add to the draft strategy universe, then save the strategy and run Atlas screening. Discovery is not a buy signal. Atlas's existing momentum, relative-strength, volatility and risk rules remain the qualification step. The public Nasdaq endpoint may change, throttle requests or become temporarily unavailable; the UI reports source errors rather than fabricating candidates.


## Daily market-data refresh and strategy purchase history

- Atlas queues the configured strategy universe plus all tickers in My Strategy for one daily Yahoo Finance historical-data refresh.
- The daily refresh is started by the backend scheduler while the Railway service is running. The browser's initial-load request is idempotent and will not queue a second daily run.
- Yahoo Finance requests remain serialized: one ticker per request with 15 seconds between requests. Data is stored in the database cache.
- Recommendations are recalculated on page initial load and on an explicit manual refresh. Moving between workspace tabs does not trigger a screen or market-data refresh.
- My Strategy positions and purchase records are fetched on page initial load and remain in client state while moving between tabs.
- Each stock exposes its purchase records with date, whole shares, purchase price, and total. The row-level Sell action opens a sale form; Remove reverses that purchase and restores cash when the transaction history permits. A purchase with dependent later sales cannot be removed, to preserve ledger integrity.


## On-demand price refresh

- My Strategy includes a **Refresh Prices** button. It queues the tickers currently in My Strategy and updates the displayed current prices, market values, and unrealized P/L as each download completes.
- The Recommendations **Refresh** button queues SPY plus the strategy universe, waits for the serial market-data queue to finish (up to 20 minutes), then rebuilds the ranked opportunities using the refreshed cached prices.
- Yahoo Finance requests remain serialized with the existing 15-second spacing. Refresh completion depends on Yahoo availability and may report failed tickers.
- Price data comes from yfinance daily bars and is the latest available daily close, not a guaranteed real-time/intraday quote. Outside market hours or when Yahoo has not published a new daily bar, the displayed price may remain unchanged.


## Scoped on-demand refresh behavior

- **My Strategy → Refresh Prices** queues only tickers currently saved in My Strategy.
- **Recommendations → Refresh Prices** queues only tickers currently visible in the ranked opportunities lists (primary, alternates, and speculative).
- Recommendations refresh updates the current-price, quote-date, upside, and downside fields on the existing cards. It does not screen the full universe, fetch SPY, or rerank/reselect stocks.
- Both controls use the existing serial yfinance daily-price queue (about 15 seconds between requests). The data is latest available daily data, not guaranteed intraday/live quotes.


## My Strategy refresh timestamp

The My Strategy header now shows the local date and time when the most recent on-demand price refresh completed. If a refresh is still running in the background, the completion timestamp is not advanced until a later completed refresh. The timestamp records when Atlas completed its price refresh request; it does not mean the Yahoo Finance quote itself is an intraday/live quote.


## My Strategy mobile header layout repair

The My Strategy section header now uses a dedicated responsive grid. On mobile, the eyebrow/title/description occupy the full panel width and the Refresh Prices button plus last-refreshed timestamp sit below the copy. This prevents the refresh control from compressing the text into a narrow vertical column or overlapping the header.


## YFinance sync improvements

- Daily history downloads are now batched (default 5 symbols per request) rather than one request per ticker. The batch size and request spacing can be tuned with `YF_BATCH_SIZE` (1–20, default 5) and `YF_BATCH_REQUEST_INTERVAL_SECONDS` (default 15).
- Each successful batch also requests the latest available 15-minute bars for the same symbols, including pre/post-market bars, and stores the latest quote separately from the daily historical cache.
- My Strategy and Recommendations current-price lookups prefer a recent 15-minute quote fetched within the last 18 hours; otherwise they fall back to the latest daily close. Daily history remains the source for technical indicators and backtests.
- The 15-minute history window is limited by Yahoo's intraday retention; this implementation requests only the last five days.
- Yahoo rate-limit responses now trigger a persisted provider cooldown (default 300 seconds) instead of immediately looping/retrying. Configure with `YF_RATE_LIMIT_COOLDOWN_SECONDS`. A later refresh request or scheduled worker wake can resume pending work.
- This remains an unofficial Yahoo Finance/yfinance integration. Quotes can be delayed, missing, or rate-limited; they are not guaranteed real-time exchange data.


## Full universe scoring and manual strategy additions

- Strategy Settings now includes a **Universe** subtab with a list of every configured ticker, not only recommendation-qualified candidates.
- Each row shows Atlas score, latest available current price, upside to target, downside to stop, qualification status and the reason it was filtered.
- Sorting and status filters are available. Rows filtered out of recommendations remain eligible for manual addition to My Strategy.
- Adding a filtered or manually selected ticker to My Strategy does not change its score, bypass the strategy filters, or label it as a recommendation.
- The `/api/universe/score` endpoint calculates the score for every configured ticker using cached daily history and recent 15-minute quotes where available. Missing history is shown as missing data, not a zero score.
- Refresh Universe queues the configured universe in chunks and uses the batched Yahoo download pipeline. The full universe list is not truncated to the ranked recommendation list.


## Universe tab visibility correction

The Strategy navigation now explicitly includes a fourth subtab named **Universe** beside Settings, Backtesting and Strategy Lab. It is rendered under the Strategy navigation item and displays the full-universe score list. This correction also adds the `/api/universe/score` backend endpoint required by the page.


## Universe score list location

The full-universe score and price-potential list is located in the **Watchlist** bottom-navigation tab, below Auto-build your universe and above the Current Universe ticker list. It is no longer a subtab under Strategy Settings. The list retains score, current price, upside, downside, qualification status, sorting/filtering, refresh, and Add to My Strategy actions.


## Atlas prediction tracking and scoring validation

This update adds a historical feedback loop for recommendations:

- Each successful `/api/screen` run stores the exact primary and alternate recommendation snapshot: ticker, signal date, reference price, score, factor values, effective weights, market regime, and strategy version.
- `/api/learning/analytics` evaluates saved snapshots at 21-, 42-, and 63-trading-session horizons using subsequent cached daily closes. The Learning section displays mature sample counts, average returns, win rates, and 42-session score buckets.
- Repeated screens with the same ticker, signal date, score, and weights are deduplicated to reduce inflated sample counts.
- The scoring optimizer now trains on earlier historical folds and reports a separate later holdout comparison against the currently configured weights. Atlas only auto-applies optimized weights when the holdout contains at least two valid periods and the holdout total return beats the baseline.
- Quality and valuation remain excluded from optimization because Atlas does not currently have a dependable fundamentals data source.

Important interpretation notes:
- Prediction tracking starts with screens run after this version is deployed; it does not reconstruct historical recommendations.
- A forward horizon is counted only when the corresponding subsequent cached trading-session closes are available.
- Current performance analytics are raw close-to-close returns, not benchmark-relative or cost-adjusted returns.
- Holdout validation reduces, but does not eliminate, overfitting. Small samples and market-regime changes can make results unstable.

### PostgreSQL startup migration fix

This build runs each optional `strategy_position_trades` column migration inside a database savepoint and checks existing columns first. On PostgreSQL, a duplicate-column error otherwise aborts the whole transaction even when the exception is caught, causing later startup queries (including the strategy cash-state query) to fail with `InFailedSqlTransaction`. This fix rolls back only the failed optional migration and allows initialization to continue. Existing trade, position, and cash records are not deleted or reset.


## GitHub flat-root upload
This package intentionally contains no directories. Upload every file directly to the repository root.
The PWA manifest and icon PNG files are root-level files. `vite.config.ts` copies those root-level assets
into the build output so the deployed app can serve `/manifest.webmanifest`, `/apple-touch-icon.png`,
`/favicon-32.png`, and `/atlas-icon-512.png` without a `public/` folder.

## Backtest diagnostics update

The Backtesting results now include descriptive diagnostics for the selected run:
- Realized trade performance by ticker and exit reason.
- Rebalance exit count and share of closed trades.
- Post-stop 20-session price-path review (diagnostic only; not proof a stop was wrong).
- Chronological 70% development / 30% holdout performance using unchanged settings. This is a holdout report, not an optimizer or proof of predictive edge.

The diagnostics use the same cached daily Yahoo Finance history as the portfolio simulation. They do not correct for survivorship bias, unavailable point-in-time fundamentals, dividends, slippage, taxes, or commissions. No strategy settings are automatically changed.


## Atlas Model V2

The historical backtest now uses a price-only V2 scoring model:
- 20-day and 60-day momentum blend
- Relative strength versus the selected benchmark
- Trend quality from price versus 50-day and 50-day versus 200-day averages
- Volatility and liquidity ranks
- Relative-volume confirmation

Market regime is derived from the benchmark's 50-day and 200-day moving averages using prior-day data. The default backtest enables the regime filter and adaptive sizing: bearish regimes suppress new candidate entries and neutral regimes reduce position sizing. These are research settings, not guarantees of outperformance.

Historical fundamentals are not included because the available Yahoo Finance price feed does not provide reliable point-in-time fundamentals. The backtest requires at least 200 trading sessions for V2 indicators. Validate results on an untouched period before using any settings.


## Model architecture experiment comparison

The Strategy Experimenter now compares four variants on the same historical dates, starting capital, benchmark, universe, and parameter grid:
- `original`: legacy 20-day momentum / relative-strength / volatility / liquidity scoring.
- `v2`: blended 20/60-day momentum and relative strength, trend quality, volatility, liquidity, and relative-volume confirmation.
- `v2_regime`: V2 plus a bearish-market entry filter based on benchmark 50/200-day moving averages.
- `v2_regime_adaptive`: V2 plus the bearish-market entry filter and reduced position sizing in neutral regimes.

The result screen provides separate highest-return, lowest-drawdown, and highest-Sharpe rankings, plus average performance by model variant and excess return versus SPY. This is an in-sample comparison. Use a separate holdout period before selecting a model. Historical fundamentals are not included because the available data feed does not provide reliable point-in-time fundamentals.

## Two-month factor weight sweep (latest build)

The Backtesting page includes a **Factor Weight Sweep**. It tests 13 predeclared V2 price-factor weighting profiles across complete rolling two-calendar-month windows, with $5,000 starting capital and SPY as the benchmark. Profiles are ranked using only the earliest 70% of chronological windows; the latest 30% is held out and reported separately. The endpoint is `POST /api/backtest/weight-sweep`.

The six V2 price-derived factors are momentum, relative strength, trend quality, volatility risk, liquidity, and volume confirmation. They are not historical accounting-fundamental measures. The sweep is an exploratory robustness test, not a guarantee of beating SPY. Rolling windows overlap, and Yahoo Finance history, execution assumptions, missing historical universe membership, trading costs, slippage and taxes remain limitations.


## Asynchronous Factor Weight Sweep
The factor weight sweep now starts as a background job and immediately returns a job ID. The frontend polls `GET /api/backtest/weight-sweep/{job_id}` every two seconds and displays completed simulations. Job state is held in process memory; a Railway restart or redeploy will interrupt an active run, and jobs are not durable across restarts. Run one sweep at a time.

## Unified Two-Month Strategy Optimizer

The Backtesting area now uses one optimizer endpoint: `POST /api/backtest/optimizer`.
It evaluates 12 consecutive two-calendar-month windows across approximately the latest
24 months, requires a V2 entry score of at least 60, and varies six fixed factor-weight
profiles, three ATR stop distances (1.0 / 1.5 / 2.0), and four profit targets (1.5R / 2R /
2.5R / 3R). Positions remain open until a stop or target is reached, or the test window
ends. The stop is assumed to execute first when both levels are touched in one daily bar.
The first 67% of windows rank parameter sets; the final 33% are reported as holdout
validation. This is a historical research tool, not a forecast or an automatic strategy
change; running it does not overwrite saved strategy settings.


## Durable unified optimizer jobs
The unified optimizer job state and payload are stored in the configured SQL database (`optimizer_jobs`). The calculation runs in a server-side daemon worker, not in the browser request. Closing the page does not stop it. On service startup, queued/running jobs are re-queued from the saved payload; progress and completed results are persisted. This requires Railway to use a persistent PostgreSQL `DATABASE_URL` (not ephemeral local SQLite storage) for durability across deploys/restarts. The UI reconnects to the latest job through `/api/backtest/optimizer/active`.
