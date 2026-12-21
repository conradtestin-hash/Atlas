import json
import math
import os
import time
import threading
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
    "weights": {"momentum":25,"relative_strength":20,"quality":20,"valuation":15,"risk":10,"liquidity":10},
    "universe": ["PG","XOM","JPM","TXRH","HUM","NVDA","JNJ","KO","CVX","MSFT","AAPL","AMZN","GOOGL","META","COST","WMT","LLY","ABBV","CAT","GE","HD","LOW","V","MA","BAC","GS","UNH","MRK","PEP","MCD","ORCL","CRM","ADBE","AVGO","AMD","CSCO","QCOM","TMO","NEE","COP","SLB","RTX","HON","UPS","FDX","DIS","NFLX","UBER","ABNB","PLTR","SOFI","HOOD","RKLB","IONQ"]
}
FACTORS = list(DEFAULT["weights"].keys())

# In-process cache for completed screens; prevents repeat requests on refresh.
_SCREEN_CACHE = {}
_SCREEN_CACHE_LOCK = threading.Lock()
_SCREEN_CACHE_TTL_SECONDS = 20 * 60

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
        count = conn.execute(text("SELECT COUNT(*) FROM strategies")).scalar()
        if not count:
            conn.execute(text("INSERT INTO strategies(version,name,config,created_at) VALUES (1,:n,:c,:d)"),
                         {"n": DEFAULT["name"], "c": json.dumps(DEFAULT), "d": datetime.now(timezone.utc).isoformat()})
init_db()

def current_strategy():
    with engine.connect() as conn:
        row = conn.execute(text("SELECT version,config FROM strategies ORDER BY version DESC LIMIT 1")).first()
    if not row:
        return 1, DEFAULT
    return int(row[0]), json.loads(row[1])

def clamp(v): return max(0.0, min(100.0, float(v)))
def pct_change(a,b): return ((a/b)-1)*100 if b else 0.0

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
    tr = (hist["High"] - hist["Low"]).dropna()
    atr = float(tr.tail(14).mean())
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
        "reward_risk":round(reward_risk,2),"shares":0,"allocation":0.0,"planned_loss":0.0,
        "factors":factors,"data_as_of":str(hist.index[-1]),
        "_avg_volume":avgvol,"_atr_pct":atr_pct,"_volatility":vol20,
        "_sector":"Unknown"
    }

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
    histories, failed_batches = {}, []

    # Fetch daily price/volume data in moderate batches, with one retry.
    # Do not call Ticker.get_info() for each symbol.
    for start_idx in range(0, len(all_symbols), 15):
        batch = all_symbols[start_idx:start_idx + 15]
        raw = None
        for attempt in range(2):
            try:
                raw = yf.download(
                    batch, period="6mo", interval="1d", auto_adjust=True,
                    group_by="ticker", progress=False, threads=False, timeout=20
                )
                if raw is not None and not raw.empty:
                    break
            except Exception:
                raw = None
            if attempt == 0:
                time.sleep(5)

        if raw is None or raw.empty:
            failed_batches.append(batch)
            continue

        for ticker in batch:
            try:
                if len(batch) == 1:
                    hist = raw.copy()
                elif hasattr(raw.columns, "nlevels") and raw.columns.nlevels > 1:
                    if ticker not in raw.columns.get_level_values(0):
                        continue
                    hist = raw[ticker].dropna(how="all")
                else:
                    hist = raw.copy()
                if hist is not None and not hist.empty:
                    histories[ticker] = hist
            except Exception:
                continue

    sp = histories.get("SPY")
    if sp is not None:
        try:
            sp_close = sp["Close"].dropna()
            if len(sp_close) > 60:
                benchmark_return = pct_change(float(sp_close.iloc[-1]), float(sp_close.iloc[-61]))
        except Exception:
            benchmark_return = None

    for ticker in tickers:
        hist = histories.get(ticker)
        if hist is None or hist.empty:
            continue
        try:
            c = score_candidate(ticker, hist, {}, strategy, benchmark_return)
            if c["price"] < strategy["min_price"]: continue
            if c["_avg_volume"] < strategy["min_avg_volume"]: continue
            if c["_atr_pct"] > strategy["max_atr_pct"]: continue
            if c["score"] < strategy["min_score"]: continue
            candidates.append(c)
        except Exception:
            continue

    if failed_batches:
        failed_count = sum(len(batch) for batch in failed_batches)
        warnings.append(
            f"Yahoo Finance did not return data for some symbols ({failed_count} symbols in failed batches). "
            "The provider may be rate-limiting requests; wait before retrying."
        )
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
        "data_status": "daily_unofficial" if candidates else "no_live_results",
        "as_of": datetime.now(timezone.utc).isoformat(),
        "strategy": strategy,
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
            "market_data_provider":"yfinance_unofficial_daily"}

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

@app.post("/api/backtest")
def backtest(payload:dict[str,Any]):
    try:
        strategy=StrategyPayload(**payload.get("strategy",{})).model_dump()
    except Exception as e: raise HTTPException(422,str(e))
    # Basic historical momentum proxy: intentionally avoids pretending this is a full stop/target trade simulator.
    tickers=strategy["universe"][:100]
    returns=[]; equity=[1.0]; warnings=[]
    for t in tickers:
        try:
            hist=yf.Ticker(t).history(period="2y",interval="1d",auto_adjust=True)
            closes=hist["Close"].dropna()
            if len(closes)<100: continue
            daily=closes.pct_change().dropna()
            signal=(closes.pct_change(20)>0).shift(1).reindex(daily.index).fillna(False)
            strat=daily[signal]
            if len(strat): returns.extend(strat.tolist())
        except Exception: continue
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
            "note":"Preliminary signal-day diagnostic, not a complete portfolio backtest. It does not yet model portfolio rebalancing, stop/target intraday order, slippage, or overlapping positions. Do not use it as proof of an edge."}

if os.path.isdir("dist"):
    from fastapi.staticfiles import StaticFiles
    app.mount("/",StaticFiles(directory="dist",html=True),name="frontend")
