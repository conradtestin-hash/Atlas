import json
import math
import os
import time
import threading
import random
from datetime import datetime, timezone, timedelta
from typing import Any

import yfinance as yf
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./atlas.db")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)
elif DATABASE_URL.startswith("postgresql://") and "+psycopg" not in DATABASE_URL:
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)
engine = create_engine(DATABASE_URL, pool_pre_ping=True, future=True)
app = FastAPI(title="Atlas Rules-Based Investment Engine", version="0.2.0")
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("CORS_ORIGINS", "*").split(","), allow_credentials=False, allow_methods=["*"], allow_headers=["*"])

DEFAULT = {
    "name": "Two-Month Core Strategy", "horizon_days": 42, "capital": 10000,
    "max_loss_pct": 5, "target_return_pct": 5, "primary_count": 5,
    "alternate_count": 5, "speculative_cap": 300, "min_price": 5,
    "min_avg_volume": 500000, "max_atr_pct": 8, "min_score": 55,
    "weights": {"momentum":35,"relative_strength":25,"quality":0,"valuation":0,"risk":20,"liquidity":20},
    "universe": ["PG","XOM","JPM","TXRH","HUM","NVDA","JNJ","KO","CVX","MSFT","AAPL","AMZN","GOOGL","META","COST","WMT","LLY","ABBV","CAT","GE","HD","LOW","V","MA","BAC","GS","UNH","MRK","PEP","MCD","ORCL","CRM","ADBE","AVGO","AMD","CSCO","QCOM","TMO","NEE","COP","SLB","RTX","HON","UPS","FDX","DIS","NFLX","UBER","ABNB","PLTR","SOFI","HOOD","RKLB","IONQ"]
}
FACTORS = list(DEFAULT["weights"].keys())

# In-process cache for completed screens; prevents repeat requests on refresh.
_SCREEN_CACHE = {}
_SCREEN_CACHE_LOCK = threading.Lock()
_SCREEN_CACHE_TTL_SECONDS = 20 * 60
_LAB_CACHE = {}
_LAB_CACHE_TTL_SECONDS = 6 * 60 * 60
# Yahoo is an unofficial source. Keep requests serialized and honor a persistent
# provider cooldown so repeated dashboard refreshes cannot amplify a rate limit.
_MARKET_DATA_LOCK = threading.Lock()
_PROVIDER_COOLDOWN_SECONDS = 30 * 60
_MARKET_DATA_BATCH_SIZE = 5
_MARKET_DATA_BATCH_PAUSE_SECONDS = 2.5

class StrategyPayload(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    horizon_days: int = Field(ge=5, le=252)
    capital: float = Field(gt=100, le=100000000)
    max_loss_pct: float = Field(gt=0, le=30)
    target_return_pct: float = Field(gt=0, le=100)
    primary_count: int = Field(ge=1, le=20)
    alternate_count: int = Field(ge=0, le=50)
    speculative_cap: float = Field(ge=0, le=10000000)
    min_price: float = Field(gt=0, le=100000)
    min_avg_volume: int = Field(ge=0, le=1000000000)
    max_atr_pct: float = Field(gt=0, le=100)
    min_score: float = Field(ge=0, le=100)
    weights: dict[str, float]
    universe: list[str] = Field(min_length=1, max_length=5000)

    @field_validator("weights")
    @classmethod
    def weights_sum_to_100(cls, value):
        if set(value.keys()) != set(FACTORS):
            raise ValueError(f"Weights must contain exactly: {', '.join(FACTORS)}")
        if any(v < 0 or v > 100 for v in value.values()) or round(sum(value.values()), 4) != 100:
            raise ValueError("Scoring weights must be nonnegative and total exactly 100.")
        return value

    @field_validator("universe")
    @classmethod
    def normalize_universe(cls, value):
        cleaned = list(dict.fromkeys(x.strip().upper() for x in value if x.strip()))
        if not cleaned:
            raise ValueError("Add at least one ticker.")
        if any(not x.replace("-", "").replace(".", "").isalnum() for x in cleaned):
            raise ValueError("Universe contains an invalid ticker symbol.")
        return cleaned

def init_db():
    with engine.begin() as conn:
        conn.execute(text("""CREATE TABLE IF NOT EXISTS strategies (
            version INTEGER PRIMARY KEY, name TEXT NOT NULL, config TEXT NOT NULL,
            created_at TEXT NOT NULL
        )"""))
        conn.execute(text("""CREATE TABLE IF NOT EXISTS screen_runs (
            id INTEGER PRIMARY KEY, strategy_version INTEGER, created_at TEXT NOT NULL,
            results TEXT NOT NULL
        )"""))
        conn.execute(text("""CREATE TABLE IF NOT EXISTS strategy_lab_runs (
            id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, strategy_name TEXT NOT NULL,
            results TEXT NOT NULL
        )"""))
        # Shared across replicas when DATABASE_URL points to PostgreSQL.
        conn.execute(text("""CREATE TABLE IF NOT EXISTS market_price_cache (
            ticker TEXT NOT NULL, price_date TEXT NOT NULL,
            open REAL, high REAL, low REAL, close REAL, volume REAL,
            cached_at TEXT NOT NULL, PRIMARY KEY (ticker, price_date)
        )"""))
        conn.execute(text("""CREATE TABLE IF NOT EXISTS market_data_provider_state (
            provider TEXT PRIMARY KEY, cooldown_until REAL NOT NULL DEFAULT 0,
            last_error TEXT, updated_at TEXT NOT NULL
        )"""))
        count = conn.execute(text("SELECT COUNT(*) FROM strategies")).scalar()
        if not count:
            conn.execute(text("INSERT INTO strategies(version,name,config,created_at) VALUES (1,:n,:c,:d)"),
                         {"n": DEFAULT["name"], "c": json.dumps(DEFAULT), "d": datetime.now(timezone.utc).isoformat()})
        else:
            latest = conn.execute(text("SELECT version,config FROM strategies ORDER BY version DESC LIMIT 1")).first()
            if latest:
                try:
                    saved = json.loads(latest[1])
                    legacy_weights = {"momentum":25,"relative_strength":20,"quality":20,"valuation":15,"risk":10,"liquidity":10}
                    if saved.get("weights") == legacy_weights:
                        migrated = dict(saved)
                        migrated["weights"] = dict(DEFAULT["weights"])
                        new_version = int(latest[0]) + 1
                        conn.execute(
                            text("INSERT INTO strategies(version,name,config,created_at) VALUES (:v,:n,:c,:d)"),
                            {"v": new_version, "n": migrated["name"], "c": json.dumps(migrated), "d": datetime.now(timezone.utc).isoformat()}
                        )
                except Exception:
                    pass
init_db()

def current_strategy():
    with engine.connect() as conn:
        row = conn.execute(text("SELECT version,config FROM strategies ORDER BY version DESC LIMIT 1")).first()
    if not row:
        return 1, DEFAULT
    return int(row[0]), json.loads(row[1])

def clamp(v): return max(0.0, min(100.0, float(v)))
def pct_change(a,b): return ((a/b)-1)*100 if b else 0.0


REGIME_WEIGHTS = {
    "bull_trend": {"momentum": 40, "relative_strength": 30, "quality": 0, "valuation": 0, "risk": 15, "liquidity": 15},
    "bear_trend": {"momentum": 15, "relative_strength": 15, "quality": 0, "valuation": 0, "risk": 40, "liquidity": 30},
    "high_volatility": {"momentum": 15, "relative_strength": 15, "quality": 0, "valuation": 0, "risk": 40, "liquidity": 30},
    "range_bound": {"momentum": 20, "relative_strength": 20, "quality": 0, "valuation": 0, "risk": 30, "liquidity": 30},
    "unknown": {"momentum": 35, "relative_strength": 25, "quality": 0, "valuation": 0, "risk": 20, "liquidity": 20}
}

def classify_market_regime(hist):
    try:
        closes = hist["Close"].dropna()
        if len(closes) < 80:
            return {"regime": "unknown", "label": "Insufficient history", "reason": "Not enough benchmark history to classify the market.", "volatility_20d": None, "return_60d": None}
        price = float(closes.iloc[-1])
        sma20 = float(closes.tail(20).mean())
        sma50 = float(closes.tail(50).mean())
        sma100 = float(closes.tail(100).mean()) if len(closes) >= 100 else sma50
        returns = closes.pct_change().dropna()
        vol20 = float(returns.tail(20).std() * math.sqrt(252) * 100)
        ret60 = pct_change(price, float(closes.iloc[-61]))
        if vol20 >= 24:
            regime = "high_volatility"
            reason = f"SPY 20-day annualized volatility is {vol20:.1f}%, above the 24% stress threshold."
        elif price > sma50 and sma50 > sma100 and ret60 > 2:
            regime = "bull_trend"
            reason = "SPY is above rising medium-term trend averages with positive 60-session momentum."
        elif price < sma50 and sma50 < sma100 and ret60 < -2:
            regime = "bear_trend"
            reason = "SPY is below declining medium-term trend averages with negative 60-session momentum."
        else:
            regime = "range_bound"
            reason = "Trend and volatility signals do not meet the bull or bear thresholds."
        labels = {"bull_trend": "Bull trend", "bear_trend": "Bear trend", "high_volatility": "High volatility", "range_bound": "Range-bound", "unknown": "Insufficient data"}
        return {"regime": regime, "label": labels[regime], "reason": reason, "volatility_20d": round(vol20, 2), "return_60d": round(ret60, 2), "price": round(price, 2), "sma20": round(sma20, 2), "sma50": round(sma50, 2), "sma100": round(sma100, 2)}
    except Exception as exc:
        return {"regime": "unknown", "label": "Unavailable", "reason": f"Could not classify benchmark: {str(exc)[:120]}", "volatility_20d": None, "return_60d": None}

def weights_for_regime(regime):
    return dict(REGIME_WEIGHTS.get(regime, REGIME_WEIGHTS["unknown"]))

def score_candidate(ticker: str, hist, info: dict, strategy: dict, benchmark_return: float | None):
    closes = hist["Close"].dropna()
    volumes = hist["Volume"].dropna()
    if len(closes) < 80: raise ValueError("Insufficient price history")
    price = float(closes.iloc[-1])
    prev20 = float(closes.iloc[-21])
    prev60 = float(closes.iloc[-61])
    sma20 = float(closes.tail(20).mean())
    sma50 = float(closes.tail(50).mean())
    ret20 = pct_change(price, prev20)
    ret60 = pct_change(price, prev60)
    returns = closes.pct_change().dropna()
    vol20 = float(returns.tail(20).std() * math.sqrt(252) * 100)
    previous_close = hist["Close"].shift(1)
    pd = __import__("pandas")
    true_range = pd.concat([
        (hist["High"] - hist["Low"]).abs(),
        (hist["High"] - previous_close).abs(),
        (hist["Low"] - previous_close).abs()
    ], axis=1).max(axis=1).dropna()
    atr = float(true_range.tail(14).mean())
    atr_pct = atr / price * 100 if price else 100
    avgvol = float(volumes.tail(30).mean()) if len(volumes) else 0
    relative = ret60 - (benchmark_return or 0)
    momentum_score = clamp(50 + ret20*2.0 + ret60*0.8 + (10 if price>sma20>sma50 else -10 if price<sma20<sma50 else 0))
    relative_score = clamp(50 + relative*2.5)
    # Fundamentals are not requested per ticker: Yahoo's info endpoint can
    # trigger aggressive rate limiting. Neutral scores are used until a
    # separately supported fundamentals provider is configured.
    quality_score = 50.0
    valuation_score = 50.0
    risk_score = clamp(100 - vol20*3.5 - max(0,atr_pct-3)*4)
    liquidity_score = clamp((math.log10(max(avgvol,1))-4)*25)
    factors = {
        "momentum": round(momentum_score,1), "relative_strength": round(relative_score,1),
        "quality": round(clamp(quality_score),1), "valuation": round(valuation_score,1),
        "risk": round(risk_score,1), "liquidity": round(liquidity_score,1)
    }
    weights = strategy["weights"]
    score = sum(factors[k] * weights[k] / 100 for k in FACTORS)
    # Rule-based levels: pullback reference near 20-day average, ATR stop and risk/reward target.
    entry = min(price, max(sma20, price - atr*0.35))
    stop = max(0.01, entry - atr*1.8)
    target = entry + (entry-stop)*2.0
    reward_risk = (target-entry)/(entry-stop) if entry>stop else 0
    return {
        "ticker":ticker,"name":ticker,
        "price":round(price,2),"score":round(score,1),"category":"Primary",
        "entry":round(entry,2),"stop":round(stop,2),"target":round(target,2),
        "upside_pct":round(pct_change(target,entry),2),"downside_pct":round((stop/entry-1)*100,2),
        "reward_risk":round(reward_risk,2),"target_r_multiple":2.0,"stop_atr_multiple":1.8,"shares":0,"allocation":0.0,"planned_loss":0.0,
        "factors":factors,"data_as_of":str(hist.index[-1]),
        "_avg_volume":avgvol,"_atr_pct":atr_pct,"_volatility":vol20,
        "_sector":"Unknown"
    }

def _extract_ticker_history(raw, ticker, batch_size):
    """Normalize yfinance's single- and multi-ticker response for one symbol."""
    import pandas as pd
    if raw is None or raw.empty:
        return None
    try:
        if batch_size == 1:
            hist = raw.copy()
        elif getattr(raw.columns, "nlevels", 1) > 1:
            level0 = raw.columns.get_level_values(0)
            level1 = raw.columns.get_level_values(1)
            if ticker in level0:
                hist = raw[ticker].copy()
            elif ticker in level1:
                hist = raw.xs(ticker, axis=1, level=1).copy()
            else:
                return None
        else:
            hist = raw.copy()
        hist = hist.rename(columns={str(c).title(): str(c).title() for c in hist.columns})
        needed = ["Open", "High", "Low", "Close", "Volume"]
        if not all(col in hist.columns for col in needed):
            return None
        hist = hist[needed].copy()
        hist.index = pd.to_datetime(hist.index).tz_localize(None) if getattr(hist.index, "tz", None) else pd.to_datetime(hist.index)
        hist = hist[~hist.index.duplicated(keep="last")].sort_index()
        return hist.dropna(subset=["Close"])
    except Exception:
        return None


def _load_cached_histories(tickers):
    import pandas as pd
    output = {}
    if not tickers:
        return output
    with engine.connect() as conn:
        rows = []
        for ticker in tickers:
            rows.extend(conn.execute(text("""SELECT ticker,price_date,open,high,low,close,volume
                FROM market_price_cache WHERE ticker=:ticker ORDER BY price_date"""),
                {"ticker": ticker}).all())
    grouped = {}
    for row in rows:
        grouped.setdefault(row[0], []).append(row)
    for ticker, values in grouped.items():
        frame = pd.DataFrame(values, columns=["ticker", "date", "Open", "High", "Low", "Close", "Volume"])
        frame["date"] = pd.to_datetime(frame["date"])
        frame = frame.set_index("date").drop(columns=["ticker"])
        for col in ["Open", "High", "Low", "Close", "Volume"]:
            frame[col] = pd.to_numeric(frame[col], errors="coerce")
        output[ticker] = frame.dropna(subset=["Close"])
    return output


def _save_cached_history(ticker, hist):
    if hist is None or hist.empty:
        return
    now_iso = datetime.now(timezone.utc).isoformat()
    rows = []
    for idx, row in hist.iterrows():
        day = idx.strftime("%Y-%m-%d")
        def val(key):
            value = row.get(key)
            try:
                return float(value) if value is not None and math.isfinite(float(value)) else None
            except Exception:
                return None
        rows.append({"ticker": ticker, "day": day, "o": val("Open"), "h": val("High"),
                     "l": val("Low"), "c": val("Close"), "v": val("Volume"), "cached": now_iso})
    # PostgreSQL and modern SQLite both support this portable conflict clause.
    with engine.begin() as conn:
        conn.execute(text("""INSERT INTO market_price_cache
            (ticker,price_date,open,high,low,close,volume,cached_at)
            VALUES (:ticker,:day,:o,:h,:l,:c,:v,:cached)
            ON CONFLICT (ticker,price_date) DO UPDATE SET
                open=excluded.open, high=excluded.high, low=excluded.low,
                close=excluded.close, volume=excluded.volume, cached_at=excluded.cached_at"""), rows)


def _provider_cooldown_until():
    with engine.connect() as conn:
        row = conn.execute(text("SELECT cooldown_until FROM market_data_provider_state WHERE provider='yahoo' ")).first()
    return float(row[0]) if row else 0.0


def _set_provider_cooldown(seconds, error):
    until = time.time() + seconds
    now_iso = datetime.now(timezone.utc).isoformat()
    with engine.begin() as conn:
        exists = conn.execute(text("SELECT 1 FROM market_data_provider_state WHERE provider='yahoo'")).first()
        if exists:
            conn.execute(text("UPDATE market_data_provider_state SET cooldown_until=:u,last_error=:e,updated_at=:d WHERE provider='yahoo'"),
                         {"u": until, "e": str(error)[:500], "d": now_iso})
        else:
            conn.execute(text("INSERT INTO market_data_provider_state(provider,cooldown_until,last_error,updated_at) VALUES ('yahoo',:u,:e,:d)"),
                         {"u": until, "e": str(error)[:500], "d": now_iso})


def fetch_market_histories(tickers, period="1y", min_observations=80):
    """Read PostgreSQL/SQLite cache first, then make paced Yahoo requests only as needed.

    Returns (histories, status) where status includes provider/cache warnings.
    Cached data remains usable during a provider outage, but its age is explicit.
    """
    import pandas as pd
    symbols = list(dict.fromkeys(str(x).upper() for x in tickers if x))
    histories = _load_cached_histories(symbols)
    days_requested = 730 if period == "2y" else 365
    cutoff = pd.Timestamp.now().normalize() - pd.Timedelta(days=days_requested - 10)
    today = pd.Timestamp.now().normalize()
    needs_refresh = []
    for ticker in symbols:
        hist = histories.get(ticker)
        if hist is None or len(hist) < min_observations or hist.index.min() > cutoff:
            needs_refresh.append(ticker)
        elif (today - pd.Timestamp(hist.index.max()).normalize()).days > 4:
            needs_refresh.append(ticker)

    warnings = []
    downloaded = 0
    rate_limited = False
    with _MARKET_DATA_LOCK:
        cooldown = _provider_cooldown_until()
        if needs_refresh and cooldown > time.time():
            wait_mins = max(1, int((cooldown - time.time()) / 60))
            warnings.append(f"Yahoo Finance is in a {wait_mins}-minute cooldown after rate limiting. Using saved price history where available.")
        else:
            for offset in range(0, len(needs_refresh), _MARKET_DATA_BATCH_SIZE):
                batch = needs_refresh[offset:offset + _MARKET_DATA_BATCH_SIZE]
                raw = None
                batch_error = None
                for attempt in range(3):
                    try:
                        raw = yf.download(batch, period=period, interval="1d", auto_adjust=True,
                                          group_by="ticker", progress=False, threads=False, timeout=25)
                        # yfinance can return an empty frame and only log "Failed downloads";
                        # it does not always raise YFRateLimitError. Treat empty responses as
                        # provider failures rather than silently leaving cooldown inactive.
                        if raw is not None and not raw.empty:
                            break
                        batch_error = "Yahoo Finance returned an empty response (possible rate limit)."
                    except Exception as exc:
                        batch_error = f"{type(exc).__name__}: {exc}"
                        if "ratelimit" in batch_error.lower() or "too many requests" in batch_error.lower():
                            break
                    raw = None
                    if attempt < 2:
                        time.sleep((5 * (2 ** attempt)) + random.uniform(0.5, 1.5))
                if raw is None or raw.empty:
                    rate_limited = True
                    _set_provider_cooldown(_PROVIDER_COOLDOWN_SECONDS, batch_error or "Empty Yahoo Finance response")
                    warnings.append("Yahoo Finance returned no usable data for a batch. Atlas has activated a 30-minute provider cooldown and will use cached history where available.")
                    break
                batch_downloaded = 0
                for ticker in batch:
                    hist = _extract_ticker_history(raw, ticker, len(batch))
                    if hist is not None and not hist.empty:
                        _save_cached_history(ticker, hist)
                        histories[ticker] = hist
                        downloaded += 1
                        batch_downloaded += 1
                # A non-empty DataFrame can still contain no usable ticker data after
                # Yahoo silently reports per-symbol failures.
                if batch_downloaded == 0:
                    rate_limited = True
                    _set_provider_cooldown(_PROVIDER_COOLDOWN_SECONDS, "Yahoo Finance returned no usable ticker histories (possible rate limit).")
                    warnings.append("Yahoo Finance returned a response without usable price history. Atlas has activated a 30-minute provider cooldown.")
                    break
                if rate_limited:
                    break
                if offset + _MARKET_DATA_BATCH_SIZE < len(needs_refresh):
                    time.sleep(_MARKET_DATA_BATCH_PAUSE_SECONDS + random.uniform(0.0, 1.0))

    missing = [ticker for ticker in symbols if ticker not in histories or len(histories[ticker]) < min_observations]
    stale = [ticker for ticker in symbols if ticker in histories and (today - pd.Timestamp(histories[ticker].index.max()).normalize()).days > 4]
    if missing:
        warnings.append(f"Price history unavailable or too short for {len(missing)} symbol(s): {', '.join(missing[:12])}{'…' if len(missing)>12 else ''}.")
    if stale:
        warnings.append(f"Cached prices for {len(stale)} symbol(s) are more than four calendar days old; treat signals as stale.")
    if downloaded:
        warnings.append(f"Updated saved daily price history for {downloaded} symbol(s).")
    status = {"downloaded": downloaded, "cached": len(histories), "missing": missing,
              "stale": stale, "rate_limited": rate_limited or _provider_cooldown_until() > time.time(),
              "warnings": warnings}
    return histories, status


def run_screen(strategy: dict):
    cache_key = json.dumps(strategy, sort_keys=True)
    now = time.time()
    with _SCREEN_CACHE_LOCK:
        cached = _SCREEN_CACHE.get(cache_key)
        if cached and now - cached["created"] < _SCREEN_CACHE_TTL_SECONDS:
            return json.loads(json.dumps(cached["result"]))

    tickers = strategy["universe"]
    candidates, warnings = [], []
    benchmark_return = None
    all_symbols = list(dict.fromkeys(["SPY"] + tickers))
    histories, data_status = fetch_market_histories(all_symbols, period="1y", min_observations=80)

    sp = histories.get("SPY")
    market = classify_market_regime(sp) if sp is not None else classify_market_regime(None)
    effective_weights = weights_for_regime(market["regime"])
    benchmark_stale = "SPY" in data_status["stale"]
    if sp is None:
        warnings.append("SPY benchmark history is unavailable. Market regime is unknown; recommendations are withheld until benchmark data is available.")
    elif benchmark_stale:
        warnings.append("SPY benchmark history is stale. Recommendations are withheld until a recent benchmark price history is available.")
    if sp is not None:
        try:
            sp_close = sp["Close"].dropna()
            if len(sp_close) > 60:
                benchmark_return = pct_change(float(sp_close.iloc[-1]), float(sp_close.iloc[-61]))
        except Exception:
            benchmark_return = None
    effective_strategy = dict(strategy)
    effective_strategy["weights"] = effective_weights

    for ticker in ([] if sp is None or benchmark_stale else tickers):
        if ticker in data_status["stale"]:
            continue
        hist = histories.get(ticker)
        if hist is None or hist.empty:
            continue
        try:
            c = score_candidate(ticker, hist, {}, effective_strategy, benchmark_return)
            if c["price"] < strategy["min_price"]: continue
            if c["_avg_volume"] < strategy["min_avg_volume"]: continue
            if c["_atr_pct"] > strategy["max_atr_pct"]: continue
            if c["score"] < strategy["min_score"]: continue
            candidates.append(c)
        except Exception:
            continue

    warnings.extend(data_status["warnings"])
    if not candidates:
        warnings.append(
            "No symbols qualified. Yahoo Finance may be rate-limiting requests, or the strategy filters may be too restrictive."
        )
    warnings.append(
        "Quality and valuation scores currently use neutral defaults because per-ticker fundamentals requests are disabled to reduce rate limiting."
    )

    candidates.sort(key=lambda x: x["score"], reverse=True)
    selected = candidates[:strategy["primary_count"]]
    alternates = [c for c in candidates if c["ticker"] not in {x["ticker"] for x in selected}][:strategy["alternate_count"]]

    risk_budget = strategy["capital"] * strategy["max_loss_pct"] / 100
    per_position = risk_budget / max(len(selected), 1)
    available = strategy["capital"]
    for c in selected:
        risk_per_share = max(c["entry"] - c["stop"], 0.01)
        shares = min(int(per_position / risk_per_share), int(available / c["entry"]))
        c["shares"] = max(0, shares)
        c["allocation"] = round(c["shares"] * c["entry"], 2)
        c["planned_loss"] = round(c["shares"] * risk_per_share, 2)
        c["category"] = "Primary"
        available -= c["allocation"]
    for c in alternates:
        c["category"] = "Alternate"

    summary = {
        "screened": len(tickers),
        "qualified": len(candidates),
        "allocated": round(sum(x["allocation"] for x in selected), 2),
        "reserve": round(max(0, strategy["capital"] - sum(x["allocation"] for x in selected)), 2),
        "planned_loss": round(sum(x["planned_loss"] for x in selected), 2),
        "target_profit": round(sum(x["shares"] * (x["target"] - x["entry"]) for x in selected), 2)
    }
    result = {
        "data_status": ("daily_unofficial" if candidates and not data_status["stale"] and not data_status["rate_limited"] else
                        "cached_daily" if candidates else "no_live_results"),
        "as_of": datetime.now(timezone.utc).isoformat(),
        "strategy": strategy,
        "market_regime": market,
        "effective_weights": effective_weights,
        "primary": selected,
        "alternates": alternates,
        "speculative": [],
        "summary": summary,
        "warnings": warnings
    }
    with _SCREEN_CACHE_LOCK:
        _SCREEN_CACHE[cache_key] = {"created": time.time(), "result": json.loads(json.dumps(result))}
    return result

def empty_dashboard(strategy: dict):
    return {
        "data_status": "not_run",
        "as_of": datetime.now(timezone.utc).isoformat(),
        "strategy": strategy,
        "primary": [],
        "alternates": [],
        "speculative": [],
        "summary": {
            "screened": len(strategy.get("universe", [])),
            "qualified": 0,
            "allocated": 0,
            "reserve": strategy.get("capital", 0),
            "planned_loss": 0,
            "target_profit": 0
        },
        "market_regime": {"regime": "unknown", "label": "Not screened", "reason": "Run a screen to classify the current market."},
        "effective_weights": weights_for_regime("unknown"),
        "warnings": ["No screen has been run yet. Select Run stock screen to request market data."]
    }

@app.get("/api/health")
def health():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        database_status = "connected"
    except SQLAlchemyError:
        database_status = "error"
    return {"status":"ok" if database_status=="connected" else "degraded",
            "service":"atlas-rules-engine","timestamp":datetime.now(timezone.utc).isoformat(),
            "database":database_status,"ai_provider":"none",
            "market_data_provider":"yfinance_unofficial_daily",
            "market_data_cache":"persistent_database_cache",
            "provider_cooldown_until":_provider_cooldown_until()}

@app.get("/api/market-data/status")
def market_data_status():
    with engine.connect() as conn:
        count = conn.execute(text("SELECT COUNT(*) FROM market_price_cache")).scalar() or 0
        symbols = conn.execute(text("SELECT COUNT(DISTINCT ticker) FROM market_price_cache")).scalar() or 0
        latest = conn.execute(text("SELECT MAX(price_date) FROM market_price_cache")).scalar()
        oldest = conn.execute(text("SELECT MIN(price_date) FROM market_price_cache")).scalar()
    cooldown = _provider_cooldown_until()
    return {"provider":"Yahoo Finance (unofficial)", "cached_rows":int(count),
            "cached_symbols":int(symbols), "oldest_cached_date":oldest,
            "latest_cached_date":latest, "cooldown_active":cooldown > time.time(),
            "cooldown_until":datetime.fromtimestamp(cooldown, timezone.utc).isoformat() if cooldown > time.time() else None,
            "cache_storage":"DATABASE_URL (PostgreSQL on Railway recommended)"}

@app.get("/api/dashboard")
def dashboard():
    version, strategy = current_strategy()
    cache_key = json.dumps(strategy, sort_keys=True)
    with _SCREEN_CACHE_LOCK:
        cached = _SCREEN_CACHE.get(cache_key)
        if cached and time.time() - cached["created"] < _SCREEN_CACHE_TTL_SECONDS:
            result = json.loads(json.dumps(cached["result"]))
        else:
            result = empty_dashboard(strategy)
    result["strategy_version"] = version
    return result

@app.get("/api/strategies")
def list_strategies():
    with engine.connect() as conn:
        rows=conn.execute(text("SELECT version,name,created_at FROM strategies ORDER BY version DESC")).all()
    return {"versions":[{"version":r[0],"name":r[1],"created_at":r[2]} for r in rows]}

@app.get("/api/strategies/{version}")
def get_strategy(version:int):
    with engine.connect() as conn:
        row=conn.execute(text("SELECT config FROM strategies WHERE version=:v"),{"v":version}).first()
    if not row: raise HTTPException(404,"Strategy version not found.")
    return {"version":version,"strategy":json.loads(row[0])}

@app.post("/api/strategies")
def save_strategy(payload:StrategyPayload):
    config=payload.model_dump()
    with engine.begin() as conn:
        version=int(conn.execute(text("SELECT COALESCE(MAX(version),0)+1 FROM strategies")).scalar())
        conn.execute(text("INSERT INTO strategies(version,name,config,created_at) VALUES (:v,:n,:c,:d)"),
                     {"v":version,"n":config["name"],"c":json.dumps(config),"d":datetime.now(timezone.utc).isoformat()})
    return {"version":version,"strategy":config}

@app.post("/api/screen")
def screen(payload:dict[str,Any]):
    try:
        strategy=StrategyPayload(**payload.get("strategy",{})).model_dump()
    except Exception as e:
        raise HTTPException(422,str(e))
    result=run_screen(strategy)
    version,_=current_strategy()
    with engine.begin() as conn:
        next_id = int(conn.execute(text("SELECT COALESCE(MAX(id),0)+1 FROM screen_runs")).scalar())
        conn.execute(text("INSERT INTO screen_runs(id,strategy_version,created_at,results) VALUES (:id,:v,:d,:r)"),
                     {"id":next_id,"v":version,"d":datetime.now(timezone.utc).isoformat(),"r":json.dumps(result)})
    return result


def portfolio_metrics(period_returns):
    if not period_returns:
        return {"periods": 0, "total_return_pct": None, "annualized_return_pct": None, "max_drawdown_pct": None, "win_rate_pct": None, "sharpe": None}
    import numpy as np
    arr = np.asarray(period_returns, dtype=float)
    equity = np.cumprod(1.0 + arr)
    peaks = np.maximum.accumulate(np.concatenate(([1.0], equity)))
    drawdowns = np.concatenate(([1.0], equity)) / peaks - 1.0
    total = float(equity[-1] - 1.0)
    years = max(len(arr) * 21 / 252, 1 / 12)
    annualized = (float(equity[-1]) ** (1 / years) - 1) if equity[-1] > 0 else -1.0
    sharpe = (float(arr.mean()) / float(arr.std()) * math.sqrt(12)) if len(arr) > 1 and arr.std() > 0 else None
    return {
        "periods": int(len(arr)),
        "total_return_pct": round(total * 100, 2),
        "annualized_return_pct": round(annualized * 100, 2),
        "max_drawdown_pct": round(float(drawdowns.min()) * 100, 2),
        "win_rate_pct": round(float((arr > 0).mean()) * 100, 1),
        "sharpe": round(sharpe, 2) if sharpe is not None else None
    }

@app.post("/api/strategy-lab")
def strategy_lab(payload: dict[str, Any]):
    try:
        strategy = StrategyPayload(**payload.get("strategy", {})).model_dump()
    except Exception as exc:
        raise HTTPException(422, str(exc))

    cache_key = json.dumps(strategy, sort_keys=True)
    cached = _LAB_CACHE.get(cache_key)
    if cached and time.time() - cached["created"] < _LAB_CACHE_TTL_SECONDS:
        return json.loads(json.dumps(cached["result"]))
    tickers = strategy["universe"][:100]
    symbols = list(dict.fromkeys(["SPY"] + tickers))
    histories, data_status = fetch_market_histories(symbols, period="2y", min_observations=170)
    spy = histories.get("SPY")
    if spy is None:
        raise HTTPException(502, "SPY benchmark history is unavailable; regime-aware validation cannot run.")
    spy_close = spy["Close"].dropna()
    if len(spy_close) < 170:
        raise HTTPException(502, "At least 170 daily observations are required for walk-forward validation.")

    static_returns, adaptive_returns, benchmark_returns = [], [], []
    fold_rows = []
    # 126 sessions are reserved for feature warm-up. Each following fold
    # evaluates the next 21 sessions, with no future data in its signal.
    dates = spy_close.index
    for idx in range(126, len(dates) - 21, 21):
        signal_date = dates[idx]
        forward_date = dates[idx + 21]
        benchmark_forward = float(spy_close.loc[forward_date] / spy_close.loc[signal_date] - 1)
        spy_hist = spy.loc[:signal_date]
        regime = classify_market_regime(spy_hist)
        adaptive_weights = weights_for_regime(regime["regime"])
        static_picks, adaptive_picks = [], []

        for ticker in tickers:
            hist = histories.get(ticker)
            if hist is None:
                continue
            hist = hist.loc[:signal_date]
            try:
                if len(hist) < 80:
                    continue
                c_static = score_candidate(ticker, hist, {}, strategy, pct_change(float(spy_close.loc[signal_date]), float(spy_close.iloc[max(0, idx-60)])))
                adaptive_strategy = dict(strategy)
                adaptive_strategy["weights"] = adaptive_weights
                c_adaptive = score_candidate(ticker, hist, {}, adaptive_strategy, pct_change(float(spy_close.loc[signal_date]), float(spy_close.iloc[max(0, idx-60)])))
                if c_static["price"] < strategy["min_price"] or c_static["_avg_volume"] < strategy["min_avg_volume"] or c_static["_atr_pct"] > strategy["max_atr_pct"]:
                    continue
                if c_static["score"] >= strategy["min_score"]:
                    static_picks.append(c_static)
                if c_adaptive["score"] >= strategy["min_score"]:
                    adaptive_picks.append(c_adaptive)
            except Exception:
                continue

        static_picks.sort(key=lambda x: x["score"], reverse=True)
        adaptive_picks.sort(key=lambda x: x["score"], reverse=True)
        static_picks = static_picks[:strategy["primary_count"]]
        adaptive_picks = adaptive_picks[:strategy["primary_count"]]

        def forward_portfolio_return(picks):
            values = []
            for pick in picks:
                try:
                    hist = histories[pick["ticker"]]["Close"].dropna()
                    if signal_date in hist.index and forward_date in hist.index:
                        values.append(float(hist.loc[forward_date] / hist.loc[signal_date] - 1))
                except Exception:
                    pass
            return float(sum(values) / len(values)) if values else None

        static_ret = forward_portfolio_return(static_picks)
        adaptive_ret = forward_portfolio_return(adaptive_picks)
        if static_ret is not None and adaptive_ret is not None:
            static_returns.append(static_ret)
            adaptive_returns.append(adaptive_ret)
            benchmark_returns.append(benchmark_forward)
        fold_rows.append({
            "signal_date": str(signal_date.date()),
            "forward_date": str(forward_date.date()),
            "regime": regime["label"],
            "static_picks": [x["ticker"] for x in static_picks],
            "adaptive_picks": [x["ticker"] for x in adaptive_picks],
            "static_return_pct": round(static_ret * 100, 2) if static_ret is not None else None,
            "adaptive_return_pct": round(adaptive_ret * 100, 2) if adaptive_ret is not None else None,
            "benchmark_return_pct": round(benchmark_forward * 100, 2)
        })

    if len(adaptive_returns) < 4:
        raise HTTPException(502, "Not enough valid historical folds to produce a meaningful walk-forward comparison.")

    static_metrics = portfolio_metrics(static_returns)
    adaptive_metrics = portfolio_metrics(adaptive_returns)
    benchmark_metrics = portfolio_metrics(benchmark_returns)
    better = "adaptive" if (adaptive_metrics["total_return_pct"] or -999) > (static_metrics["total_return_pct"] or -999) else "static"
    result = {
        "method": "Rolling walk-forward: 126-session warm-up, then non-overlapping 21-session out-of-sample holding periods. Equal-weight positions, no look-ahead in signal features.",
        "static_profile": static_metrics,
        "adaptive_profile": adaptive_metrics,
        "benchmark": benchmark_metrics,
        "relative_winner": better,
        "folds": fold_rows,
        "warnings": [
            *data_status["warnings"],
            "This is a historical model comparison, not a forecast or proof of future edge.",
            "The simulation equal-weights selected names and holds for 21 sessions; it does not simulate intraday stop/target execution, taxes, borrow, or all real-world costs.",
            "Yahoo Finance data is unofficial and may be incomplete or rate-limited. A fold is omitted when forward data is missing."
        ],
        "as_of": datetime.now(timezone.utc).isoformat()
    }
    with engine.begin() as conn:
        next_id = int(conn.execute(text("SELECT COALESCE(MAX(id),0)+1 FROM strategy_lab_runs")).scalar())
        conn.execute(
            text("INSERT INTO strategy_lab_runs(id,created_at,strategy_name,results) VALUES (:id,:d,:n,:r)"),
            {"id": next_id, "d": result["as_of"], "n": strategy["name"], "r": json.dumps(result)}
        )
    _LAB_CACHE[cache_key] = {"created": time.time(), "result": json.loads(json.dumps(result))}
    return result

@app.get("/api/strategy-lab/history")
def strategy_lab_history():
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT id,created_at,strategy_name,results FROM strategy_lab_runs ORDER BY id DESC LIMIT 20")
        ).all()
    history = []
    for row in rows:
        try:
            result = json.loads(row[3])
            history.append({
                "id": row[0], "created_at": row[1], "strategy_name": row[2],
                "adaptive_return_pct": result.get("adaptive_profile", {}).get("total_return_pct"),
                "static_return_pct": result.get("static_profile", {}).get("total_return_pct"),
                "benchmark_return_pct": result.get("benchmark", {}).get("total_return_pct"),
                "adaptive_drawdown_pct": result.get("adaptive_profile", {}).get("max_drawdown_pct"),
                "periods": result.get("adaptive_profile", {}).get("periods")
            })
        except Exception:
            continue
    return {"history": history}

@app.post("/api/backtest")
def backtest(payload:dict[str,Any]):
    try:
        strategy=StrategyPayload(**payload.get("strategy",{})).model_dump()
    except Exception as e: raise HTTPException(422,str(e))
    # Basic historical momentum proxy: intentionally avoids pretending this is a full stop/target trade simulator.
    tickers=strategy["universe"][:100]
    returns=[]; equity=[1.0]; warnings=[]
    histories, data_status = fetch_market_histories(tickers, period="2y", min_observations=100)
    warnings.extend(data_status["warnings"])
    for ticker in tickers:
        try:
            hist = histories.get(ticker)
            if hist is None:
                continue
            closes=hist["Close"].dropna()
            if len(closes)<100: continue
            daily=closes.pct_change().dropna()
            signal=(closes.pct_change(20)>0).shift(1).reindex(daily.index).fillna(False)
            strat=daily[signal]
            if len(strat): returns.extend(strat.tolist())
        except Exception:
            continue
    if not returns:
        raise HTTPException(502,"No historical data available for this universe.")
    # Simple cross-sectional proxy statistics; not equivalent to portfolio-level execution simulation.
    import numpy as np
    arr=np.array(returns,dtype=float)
    wins=float((arr>0).mean()*100)
    avg=float(arr.mean()*100)
    cumulative=np.cumprod(1+arr)
    peak=np.maximum.accumulate(cumulative)
    dd=(cumulative/peak-1)*100
    return {"trades":int(len(arr)),"win_rate":round(wins,1),"average_return":round(avg,3),
            "max_drawdown":round(float(dd.min()),2),
            "note":"Preliminary signal-day diagnostic, not a complete portfolio backtest. It does not yet model portfolio rebalancing, stop/target intraday order, slippage, or overlapping positions. Do not use it as proof of an edge.",
            "warnings": warnings, "data_status": "cached_or_fresh_daily"}

if os.path.isdir("dist"):
    from fastapi.staticfiles import StaticFiles
    app.mount("/",StaticFiles(directory="dist",html=True),name="frontend")
