import json
import math
import os
import time
import threading
import random
import logging
import uuid
import urllib.request
import urllib.parse
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from typing import Any

import yfinance as yf
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import create_engine, text, inspect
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
COMPANY_PROFILES = {
    "PG": {"name":"Procter & Gamble", "sector":"Consumer Staples", "description":"Owns global household, personal-care and consumer brands; demand is generally tied to everyday products."},
    "XOM": {"name":"Exxon Mobil", "sector":"Energy", "description":"Integrated energy company spanning oil and gas production, refining, chemicals and lower-carbon businesses."},
    "JPM": {"name":"JPMorgan Chase", "sector":"Financials", "description":"Diversified financial institution with consumer banking, commercial banking, investment banking and asset management."},
    "TXRH": {"name":"Texas Roadhouse", "sector":"Consumer Discretionary", "description":"Casual-dining restaurant operator known for steakhouse restaurants; performance is exposed to traffic, labor and food costs."},
    "HUM": {"name":"Humana", "sector":"Healthcare", "description":"Health insurer with a large Medicare Advantage business; exposed to medical-cost trends and government reimbursement policy."},
    "NVDA": {"name":"NVIDIA", "sector":"Technology", "description":"Designs GPUs, accelerated computing platforms and networking products used in data centers, AI and gaming."},
    "JNJ": {"name":"Johnson & Johnson", "sector":"Healthcare", "description":"Healthcare company focused on innovative medicines and medical technology products."},
    "KO": {"name":"Coca-Cola", "sector":"Consumer Staples", "description":"Global beverage company with a broad portfolio of sparkling soft drinks, water, sports drinks and other beverages."},
    "CVX": {"name":"Chevron", "sector":"Energy", "description":"Integrated energy company with upstream production, refining, chemicals and energy-transition investments."},
    "MSFT": {"name":"Microsoft", "sector":"Technology", "description":"Software, cloud infrastructure, productivity and enterprise technology provider."},
    "AAPL": {"name":"Apple", "sector":"Technology", "description":"Consumer electronics, software and services ecosystem centered on iPhone, Mac, iPad and wearables."},
    "AMZN": {"name":"Amazon", "sector":"Consumer Discretionary / Technology", "description":"E-commerce, logistics, cloud computing through AWS, advertising and subscription services."},
    "GOOGL": {"name":"Alphabet", "sector":"Communication Services", "description":"Technology holding company with Google Search, YouTube, Android, advertising and Google Cloud."},
    "META": {"name":"Meta Platforms", "sector":"Communication Services", "description":"Social and messaging platforms supported primarily by digital advertising, with significant investment in AI and reality labs."},
    "COST": {"name":"Costco Wholesale", "sector":"Consumer Staples", "description":"Membership-based warehouse retailer focused on high-volume, low-margin merchandise and recurring membership fees."},
    "WMT": {"name":"Walmart", "sector":"Consumer Staples", "description":"Large-scale retailer operating stores, e-commerce, grocery and membership services."},
    "LLY": {"name":"Eli Lilly", "sector":"Healthcare", "description":"Pharmaceutical company with major diabetes, obesity and other innovative medicine franchises."},
    "ABBV": {"name":"AbbVie", "sector":"Healthcare", "description":"Biopharmaceutical company focused on immunology, oncology, neuroscience and aesthetics medicines."},
    "CAT": {"name":"Caterpillar", "sector":"Industrials", "description":"Manufacturer of construction, mining and industrial equipment, engines and related services."},
    "GE": {"name":"GE Aerospace", "sector":"Industrials", "description":"Aerospace propulsion and systems business serving commercial and defense aviation markets."},
    "HD": {"name":"Home Depot", "sector":"Consumer Discretionary", "description":"Home-improvement retailer serving do-it-yourself customers and professional contractors."},
    "LOW": {"name":"Lowe's", "sector":"Consumer Discretionary", "description":"Home-improvement retailer focused on repair, renovation and building products."},
    "V": {"name":"Visa", "sector":"Financials", "description":"Global payments network earning fees from electronic payment transactions; it is not a traditional lender."},
    "MA": {"name":"Mastercard", "sector":"Financials", "description":"Global payments technology network connecting consumers, merchants, banks and payment providers."},
    "BAC": {"name":"Bank of America", "sector":"Financials", "description":"Large U.S. bank with consumer banking, wealth management, commercial banking and capital markets businesses."},
    "GS": {"name":"Goldman Sachs", "sector":"Financials", "description":"Investment bank and financial services firm focused on markets, investment banking, asset and wealth management."},
    "UNH": {"name":"UnitedHealth Group", "sector":"Healthcare", "description":"Healthcare company combining health benefits through UnitedHealthcare and health services through Optum."},
    "MRK": {"name":"Merck", "sector":"Healthcare", "description":"Pharmaceutical company with oncology, vaccines, infectious disease and animal-health businesses."},
    "PEP": {"name":"PepsiCo", "sector":"Consumer Staples", "description":"Global food and beverage company with snack brands and beverage products."},
    "MCD": {"name":"McDonald's", "sector":"Consumer Discretionary", "description":"Global quick-service restaurant franchisor and operator with a large franchise-led business model."},
    "ORCL": {"name":"Oracle", "sector":"Technology", "description":"Enterprise database, software and cloud infrastructure provider."},
    "CRM": {"name":"Salesforce", "sector":"Technology", "description":"Enterprise customer-relationship-management software and cloud platform provider."},
    "ADBE": {"name":"Adobe", "sector":"Technology", "description":"Creative, document and digital-experience software provider with subscription-based products."},
    "AVGO": {"name":"Broadcom", "sector":"Technology", "description":"Semiconductor and infrastructure software company serving networking, broadband, storage and enterprise markets."},
    "AMD": {"name":"Advanced Micro Devices", "sector":"Technology", "description":"Semiconductor designer focused on CPUs, GPUs, data-center accelerators and adaptive computing."},
    "CSCO": {"name":"Cisco", "sector":"Technology", "description":"Networking, cybersecurity, collaboration and enterprise infrastructure technology provider."},
    "QCOM": {"name":"Qualcomm", "sector":"Technology", "description":"Wireless semiconductor and intellectual-property company with mobile, automotive and IoT exposure."},
    "TMO": {"name":"Thermo Fisher Scientific", "sector":"Healthcare", "description":"Life-sciences tools, analytical instruments, diagnostics and laboratory services provider."},
    "NEE": {"name":"NextEra Energy", "sector":"Utilities", "description":"Electric utility and renewable-energy developer with regulated and clean-energy businesses."},
    "COP": {"name":"ConocoPhillips", "sector":"Energy", "description":"Independent exploration and production company focused on oil and natural gas."},
    "SLB": {"name":"SLB", "sector":"Energy", "description":"Energy technology and services company supporting oil, gas and emerging energy projects."},
    "RTX": {"name":"RTX", "sector":"Industrials", "description":"Aerospace and defense company spanning aircraft engines, avionics, missiles and defense systems."},
    "HON": {"name":"Honeywell", "sector":"Industrials", "description":"Industrial technology company serving aerospace, building automation, energy and advanced materials markets."},
    "UPS": {"name":"UPS", "sector":"Industrials", "description":"Global package delivery, logistics and supply-chain services provider."},
    "FDX": {"name":"FedEx", "sector":"Industrials", "description":"Global transportation, express delivery and logistics company."},
    "DIS": {"name":"Walt Disney", "sector":"Communication Services", "description":"Entertainment company spanning streaming, studios, television, sports and theme parks."},
    "NFLX": {"name":"Netflix", "sector":"Communication Services", "description":"Global subscription streaming and entertainment production company."},
    "UBER": {"name":"Uber Technologies", "sector":"Industrials / Technology", "description":"Mobility and delivery platform connecting consumers, drivers, couriers and merchants."},
    "ABNB": {"name":"Airbnb", "sector":"Consumer Discretionary", "description":"Online marketplace for short-term stays and experiences."},
    "PLTR": {"name":"Palantir", "sector":"Technology", "description":"Software company providing data integration, analytics and AI-enabled platforms to government and commercial customers."},
    "SOFI": {"name":"SoFi Technologies", "sector":"Financials", "description":"Digital financial-services company offering lending, banking, investing and financial technology services."},
    "HOOD": {"name":"Robinhood Markets", "sector":"Financials", "description":"Retail-focused brokerage and financial-services platform; revenue is sensitive to trading activity and rates."},
    "RKLB": {"name":"Rocket Lab", "sector":"Industrials", "description":"Space company providing launch services and spacecraft components and systems."},
    "IONQ": {"name":"IonQ", "sector":"Technology", "description":"Quantum-computing company developing trapped-ion quantum hardware and cloud-accessible systems."}
}

# In-process cache for completed screens; prevents repeat requests on refresh.
_SCREEN_CACHE = {}
_SCREEN_CACHE_LOCK = threading.Lock()
_SCREEN_CACHE_TTL_SECONDS = 20 * 60
_LAB_CACHE = {}
_LAB_CACHE_TTL_SECONDS = 6 * 60 * 60
# Yahoo/yfinance is unofficial. Fetch exactly one symbol per request, serialize
# all work in a persistent queue, and use a conservative request interval.
_MARKET_DATA_LOCK = threading.Lock()
_MARKET_DATA_WORKER_LOCK = threading.Lock()
_MARKET_DATA_WORKER_ACTIVE = False
_MARKET_DATA_REQUEST_INTERVAL_SECONDS = float(os.getenv("YF_BATCH_REQUEST_INTERVAL_SECONDS", "15"))
_MARKET_DATA_BATCH_SIZE = max(1, min(20, int(os.getenv("YF_BATCH_SIZE", "5"))))
_YAHOO_RATE_LIMIT_COOLDOWN_SECONDS = max(60, int(os.getenv("YF_RATE_LIMIT_COOLDOWN_SECONDS", "300")))
_LAST_YAHOO_REQUEST_MONOTONIC = 0.0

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
        conn.execute(text("""CREATE TABLE IF NOT EXISTS prediction_snapshots (
            id INTEGER PRIMARY KEY, screen_run_id INTEGER NOT NULL, ticker TEXT NOT NULL,
            signal_date TEXT NOT NULL, entry_price REAL NOT NULL, score REAL NOT NULL,
            factors TEXT NOT NULL, weights TEXT NOT NULL, regime TEXT NOT NULL,
            strategy_version INTEGER, created_at TEXT NOT NULL,
            UNIQUE(screen_run_id,ticker)
        )"""))
        # Shared across replicas when DATABASE_URL points to PostgreSQL.
        conn.execute(text("""CREATE TABLE IF NOT EXISTS market_price_cache (
            ticker TEXT NOT NULL, price_date TEXT NOT NULL,
            open REAL, high REAL, low REAL, close REAL, volume REAL,
            cached_at TEXT NOT NULL, PRIMARY KEY (ticker, price_date)
        )"""))
        conn.execute(text("""CREATE TABLE IF NOT EXISTS market_quote_cache (
            ticker TEXT PRIMARY KEY, price REAL NOT NULL, quote_timestamp TEXT NOT NULL,
            fetched_at TEXT NOT NULL, interval TEXT NOT NULL DEFAULT '15m'
        )"""))
        conn.execute(text("""CREATE TABLE IF NOT EXISTS market_data_provider_state (
            provider TEXT PRIMARY KEY, cooldown_until REAL NOT NULL DEFAULT 0,
            last_error TEXT, updated_at TEXT NOT NULL
        )"""))
        conn.execute(text("""CREATE TABLE IF NOT EXISTS atlas_refresh_log (
            refresh_key TEXT PRIMARY KEY, completed_at TEXT, status TEXT, detail TEXT
        )"""))
        conn.execute(text("""CREATE TABLE IF NOT EXISTS market_data_sync_queue (
            ticker TEXT PRIMARY KEY, period TEXT NOT NULL, min_observations INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0,
            last_error TEXT, requested_at TEXT NOT NULL, updated_at TEXT NOT NULL
        )"""))
        # A lease serializes workers across Railway replicas. Stale in-progress
        # jobs are recovered only after the lease owner has disappeared.
        conn.execute(text("""CREATE TABLE IF NOT EXISTS market_data_worker_lease (
            id INTEGER PRIMARY KEY, owner TEXT NOT NULL DEFAULT '', lease_until REAL NOT NULL DEFAULT 0
        )"""))
        conn.execute(text("""CREATE TABLE IF NOT EXISTS atlas_daily_refresh (
            refresh_key TEXT PRIMARY KEY, refresh_date TEXT NOT NULL,
            queued_count INTEGER NOT NULL DEFAULT 0, completed_at TEXT
        )"""))
        conn.execute(text("""CREATE TABLE IF NOT EXISTS strategy_selected_stocks (
            ticker TEXT PRIMARY KEY, added_at TEXT NOT NULL, recommendation TEXT NOT NULL
        )"""))
        conn.execute(text("""CREATE TABLE IF NOT EXISTS strategy_cash_state (
            id INTEGER PRIMARY KEY, total_cash REAL NOT NULL, reserved_cash REAL NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        )"""))
        conn.execute(text("""CREATE TABLE IF NOT EXISTS strategy_cash_transactions (
            id INTEGER PRIMARY KEY, action TEXT NOT NULL, amount REAL NOT NULL,
            note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
            total_after REAL NOT NULL, reserved_after REAL NOT NULL
        )"""))
        conn.execute(text("""CREATE TABLE IF NOT EXISTS strategy_positions (
            ticker TEXT PRIMARY KEY, shares REAL NOT NULL, average_cost REAL NOT NULL,
            first_purchase_at TEXT NOT NULL, updated_at TEXT NOT NULL
        )"""))
        conn.execute(text("""CREATE TABLE IF NOT EXISTS strategy_position_trades (
            id INTEGER PRIMARY KEY, ticker TEXT NOT NULL, shares REAL NOT NULL,
            price REAL NOT NULL, total_cost REAL NOT NULL, created_at TEXT NOT NULL,
            action TEXT NOT NULL DEFAULT 'purchase',
            entry REAL, stop REAL, target REAL, score REAL
        )"""))
        conn.execute(text("""CREATE TABLE IF NOT EXISTS account_value_snapshots (
            id INTEGER PRIMARY KEY, captured_at TEXT NOT NULL,
            cash_value REAL NOT NULL, holdings_value REAL NOT NULL,
            total_value REAL NOT NULL, contributed_capital REAL NOT NULL,
            profit_loss REAL NOT NULL
        )"""))
        conn.execute(text("""CREATE TABLE IF NOT EXISTS optimizer_jobs (
            job_id TEXT PRIMARY KEY, status TEXT NOT NULL, payload TEXT NOT NULL,
            state TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        )"""))
        snapshot_columns = {column["name"] for column in inspect(conn).get_columns("account_value_snapshots")}
        for column in ("realized_pnl", "unrealized_pnl"):
            if column not in snapshot_columns:
                conn.execute(text(f"ALTER TABLE account_value_snapshots ADD COLUMN {column} REAL NOT NULL DEFAULT 0"))
        # Add purchase-time recommendation snapshots to existing databases.
        # Each ALTER runs in its own SAVEPOINT: PostgreSQL marks the current
        # transaction failed after a duplicate-column error, even if Python
        # catches the exception. Rolling back the nested transaction keeps the
        # outer initialization transaction usable for the cash/strategy queries.
        trade_columns = {column["name"] for column in inspect(conn).get_columns("strategy_position_trades")}
        for column, sql_type in (("entry", "REAL"), ("stop", "REAL"), ("target", "REAL"), ("score", "REAL")):
            if column in trade_columns:
                continue
            try:
                with conn.begin_nested():
                    conn.execute(text(f"ALTER TABLE strategy_position_trades ADD COLUMN {column} {sql_type}"))
                trade_columns.add(column)
            except SQLAlchemyError as exc:
                # A concurrent app replica may have added the column after the
                # inspection. The savepoint rollback prevents transaction poison.
                logging.info("Optional strategy_position_trades.%s migration skipped: %s", column, exc)
        cash_count = conn.execute(text("SELECT COUNT(*) FROM strategy_cash_state WHERE id=1")).scalar() or 0
        if not cash_count:
            now = datetime.now(timezone.utc).isoformat()
            conn.execute(text("INSERT INTO strategy_cash_state(id,total_cash,reserved_cash,updated_at) VALUES (1,10000,0,:d)"), {"d": now})
            conn.execute(text("INSERT INTO strategy_cash_transactions(id,action,amount,note,created_at,total_after,reserved_after) VALUES (1,'opening_balance',10000,'Initial strategy capital',:d,10000,0)"), {"d": now})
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
    # Inspect after the table-creation transaction commits. A duplicate-column
    # ALTER caught inside a PostgreSQL transaction still aborts that transaction.
    trade_columns = {column["name"] for column in inspect(engine).get_columns("strategy_position_trades")}
    if "action" not in trade_columns:
        with engine.begin() as migration_conn:
            migration_conn.execute(text(
                "ALTER TABLE strategy_position_trades ADD COLUMN action TEXT NOT NULL DEFAULT 'purchase'"
            ))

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

def weights_for_regime(regime, base_weights=None):
    if not base_weights:
        return dict(REGIME_WEIGHTS.get(regime, REGIME_WEIGHTS["unknown"]))
    base = {k: float(base_weights.get(k, 0)) for k in FACTORS}
    if regime == "unknown":
        return base
    if regime == "bull_trend":
        growth_share, risk_share = 70.0, 30.0
    elif regime in ("bear_trend", "high_volatility"):
        growth_share, risk_share = 30.0, 70.0
    else:
        growth_share, risk_share = 40.0, 60.0
    growth_total = base["momentum"] + base["relative_strength"]
    risk_total = base["risk"] + base["liquidity"]
    if growth_total <= 0: growth_momentum = growth_relative = growth_share / 2
    else:
        growth_momentum = growth_share * base["momentum"] / growth_total
        growth_relative = growth_share * base["relative_strength"] / growth_total
    if risk_total <= 0: risk_weight = liquidity_weight = risk_share / 2
    else:
        risk_weight = risk_share * base["risk"] / risk_total
        liquidity_weight = risk_share * base["liquidity"] / risk_total
    return {"momentum":round(growth_momentum,2),"relative_strength":round(growth_relative,2),
            "quality":0,"valuation":0,"risk":round(risk_weight,2),"liquidity":round(liquidity_weight,2)}

def _candidate_research_notes(ticker, price, entry, sma20, sma50, ret20, ret60, relative, vol20, atr_pct, avgvol, factors, weights, score, max_atr_pct):
    strengths = [
        f"20-session return {ret20:.1f}% and 60-session return {ret60:.1f}%.",
        f"Relative performance versus SPY over 60 sessions: {relative:+.1f} percentage points.",
        ("Price is above its 20-day and 50-day averages." if price > sma20 > sma50 else
         "Price is above its 50-day average but the short-term trend is mixed." if price > sma50 else
         "Price is below at least one key trend average; wait for improvement."),
        f"Annualized 20-session realized volatility is {vol20:.1f}%; ATR is {atr_pct:.1f}% of price.",
        f"Average daily volume over 30 sessions is approximately {avgvol:,.0f} shares."
    ]
    active_factors = [(k, factors[k], weights.get(k, 0)) for k in factors if k not in ("quality", "valuation") and weights.get(k, 0) > 0]
    strongest = sorted(active_factors, key=lambda item: item[1] * item[2], reverse=True)[:2]
    summary = f"{ticker} qualified with a {score:.1f}/100 composite score. Largest weighted contributions: " + " and ".join(f"{k.replace('_',' ')} ({v:.0f}/100 factor score; {v*weight/100:.1f} points contributed)" for k,v,weight in strongest) + "."
    before_buy = [
        f"Prefer a limit near the calculated entry of ${entry:.2f}; current reference price is ${price:.2f}.",
        "Confirm the latest daily close still supports the trend; avoid chasing a material gap above entry.",
        f"Check that ATR/price remains within the strategy's {max_atr_pct:.1f}% limit and relative strength has not deteriorated.",
        "Recheck SPY regime, current quote, bid-ask spread, earnings date and company news before buying.",
        "Use a limit order and recalculate the share quantity if the entry price changes."
    ]
    risk_notes = [
        "The ATR stop is a reference, not a guaranteed execution price; overnight gaps can cause larger losses.",
        "Technical scores are not fundamental valuation or a guarantee of future performance."
    ]
    return summary, strengths, before_buy, risk_notes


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
    # Scale the target distance to the selected investment window while keeping
    # the ATR-based stop anchored to current volatility. 42 sessions is baseline.
    horizon_scale = math.sqrt(max(5, float(strategy.get("horizon_days", 42))) / 42.0)
    target_r_multiple = max(1.0, min(4.0, 2.0 * horizon_scale))
    target = entry + (entry-stop)*target_r_multiple
    reward_risk = (target-entry)/(entry-stop) if entry>stop else 0
    profile = COMPANY_PROFILES.get(ticker, {"name":ticker,"sector":"Unknown","description":"Company profile is not yet available in Atlas's local reference set."})
    result = {
        "ticker":ticker,"name":profile["name"],"sector":profile["sector"],"company_description":profile["description"],
        "price":round(price,2),"score":round(score,1),"category":"Primary",
        "entry":round(entry,2),"stop":round(stop,2),"target":round(target,2),
        "upside_pct":round(pct_change(target,entry),2),"downside_pct":round((stop/entry-1)*100,2),
        "reward_risk":round(reward_risk,2),"target_r_multiple":round(target_r_multiple,2),"stop_atr_multiple":1.8,"shares":0,"allocation":0.0,"planned_loss":0.0,
        "factors":factors,"data_as_of":str(hist.index[-1]),
        "_avg_volume":avgvol,"_atr_pct":atr_pct,"_volatility":vol20,
        "_sector":profile["sector"]
    }
    summary, why_selected, before_buy, risk_notes = _candidate_research_notes(
        ticker, price, entry, sma20, sma50, ret20, ret60, relative, vol20, atr_pct, avgvol, factors, weights, score, strategy["max_atr_pct"]
    )
    result.update({"selection_summary": summary, "why_selected": why_selected, "before_buy": before_buy,
                   "risk_notes": risk_notes, "recommended_shares": 0, "position_cost": 0.0,
                   "share_rationale": "Calculated from portfolio risk budget and available capital after ranking."})
    return result

def _extract_ticker_history(raw, ticker):
    """Normalize the one-symbol yfinance response, including MultiIndex columns."""
    import pandas as pd
    if raw is None or raw.empty:
        return None
    try:
        hist = raw.copy()
        if getattr(hist.columns, "nlevels", 1) > 1:
            level0 = hist.columns.get_level_values(0)
            level1 = hist.columns.get_level_values(1)
            if ticker in level0:
                hist = hist[ticker].copy()
            elif ticker in level1:
                hist = hist.xs(ticker, axis=1, level=1).copy()
            else:
                # Some yfinance versions return a one-ticker MultiIndex whose
                # first level contains field names rather than the ticker.
                hist.columns = level0
        hist.columns = [str(c).title() for c in hist.columns]
        needed = ["Open", "High", "Low", "Close", "Volume"]
        if not all(col in hist.columns for col in needed):
            return None
        hist = hist[needed].copy()
        idx = pd.to_datetime(hist.index)
        if getattr(idx, "tz", None) is not None:
            idx = idx.tz_localize(None)
        hist.index = idx
        hist = hist[~hist.index.duplicated(keep="last")].sort_index()
        for col in needed:
            hist[col] = pd.to_numeric(hist[col], errors="coerce")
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
    with engine.begin() as conn:
        conn.execute(text("""INSERT INTO market_price_cache
            (ticker,price_date,open,high,low,close,volume,cached_at)
            VALUES (:ticker,:day,:o,:h,:l,:c,:v,:cached)
            ON CONFLICT (ticker,price_date) DO UPDATE SET
                open=excluded.open, high=excluded.high, low=excluded.low,
                close=excluded.close, volume=excluded.volume, cached_at=excluded.cached_at"""), rows)


def _provider_cooldown_until():
    with engine.connect() as conn:
        row = conn.execute(text("SELECT cooldown_until FROM market_data_provider_state WHERE provider='yahoo'")).first()
    return float(row[0]) if row and row[0] is not None else 0.0


def _set_provider_cooldown(seconds, error):
    until = time.time() + max(0, float(seconds))
    now = datetime.now(timezone.utc).isoformat()
    with engine.begin() as conn:
        conn.execute(text("""INSERT INTO market_data_provider_state
            (provider,cooldown_until,last_error,updated_at)
            VALUES ('yahoo',:until,:error,:now)
            ON CONFLICT (provider) DO UPDATE SET
              cooldown_until=excluded.cooldown_until,last_error=excluded.last_error,updated_at=excluded.updated_at"""),
            {"until": until, "error": str(error)[:500], "now": now})


def _clear_provider_cooldown():
    now = datetime.now(timezone.utc).isoformat()
    with engine.begin() as conn:
        conn.execute(text("""INSERT INTO market_data_provider_state
            (provider,cooldown_until,last_error,updated_at) VALUES ('yahoo',0,NULL,:now)
            ON CONFLICT (provider) DO UPDATE SET cooldown_until=0,last_error=NULL,updated_at=excluded.updated_at"""),
            {"now": now})


def _claim_market_data_batch(batch_size=None):
    size = int(batch_size or _MARKET_DATA_BATCH_SIZE)
    now = datetime.now(timezone.utc).isoformat()
    with engine.begin() as conn:
        rows = conn.execute(text("""UPDATE market_data_sync_queue
            SET status='in_progress', updated_at=:now
            WHERE ticker IN (
                SELECT ticker FROM market_data_sync_queue
                WHERE status='pending'
                ORDER BY CASE WHEN ticker IN (SELECT ticker FROM strategy_selected_stocks) THEN 0 ELSE 1 END,
                         requested_at,ticker LIMIT :limit
            )
            RETURNING ticker,period,min_observations,attempts"""),
            {"now": now, "limit": size}).mappings().all()
    return [dict(row) for row in rows]


def _download_yahoo_batch(tickers, period):
    """Download daily bars for a small batch in one Yahoo request."""
    import pandas as pd
    symbols = list(dict.fromkeys(tickers))
    cached = _load_cached_histories(symbols)
    min_needed = 170 if period == "2y" else 80
    days_requested = 730 if period == "2y" else 365
    today = pd.Timestamp.now().normalize()
    cutoff = today - pd.Timedelta(days=days_requested - 10)
    incremental = all(
        ticker in cached and len(cached[ticker]) >= min_needed
        and cached[ticker].index.min().normalize() <= cutoff
        and (today - cached[ticker].index.max().normalize()).days <= 10
        for ticker in symbols
    )
    kwargs = {"tickers": symbols, "interval": "1d", "auto_adjust": True,
              "progress": False, "threads": False, "timeout": 40,
              "group_by": "ticker", "multi_level_index": True}
    if incremental:
        start = min(cached[t].index.max().normalize() for t in symbols) - pd.Timedelta(days=5)
        kwargs["start"] = start.strftime("%Y-%m-%d")
        kwargs["end"] = (today + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    else:
        kwargs["period"] = period
    capture = _YFinanceLogCapture()
    logger = logging.getLogger("yfinance")
    logger.addHandler(capture)
    try:
        raw = yf.download(**kwargs)
    finally:
        logger.removeHandler(capture)
    log_text = " | ".join(capture.messages)
    if _is_yahoo_rate_limit(log_text):
        raise RuntimeError(log_text or "Yahoo Finance rate limited the batch request")
    results = {}
    for ticker in symbols:
        hist = _extract_ticker_history(raw, ticker)
        if hist is None or hist.empty:
            continue
        if incremental and ticker in cached:
            hist = pd.concat([cached[ticker], hist]).sort_index()
            hist = hist[~hist.index.duplicated(keep="last")]
        results[ticker] = hist
    if not results:
        raise ValueError("Yahoo Finance returned no usable history for the batch.")
    return results


def _download_intraday_quotes(tickers):
    """Fetch the latest available 15-minute bar for the requested symbols."""
    import pandas as pd
    symbols = list(dict.fromkeys(tickers))
    if not symbols:
        return {}
    capture = _YFinanceLogCapture()
    logger = logging.getLogger("yfinance")
    logger.addHandler(capture)
    try:
        raw = yf.download(tickers=symbols, period="5d", interval="15m",
                          prepost=True, auto_adjust=False, progress=False,
                          threads=False, timeout=35, group_by="ticker",
                          multi_level_index=True)
    finally:
        logger.removeHandler(capture)
    log_text = " | ".join(capture.messages)
    if _is_yahoo_rate_limit(log_text):
        raise RuntimeError(log_text or "Yahoo Finance rate limited intraday request")
    quotes = {}
    for ticker in symbols:
        if raw is None or getattr(raw, "empty", True):
            continue
        frame = raw.copy()
        try:
            if getattr(frame.columns, "nlevels", 1) > 1:
                l0, l1 = frame.columns.get_level_values(0), frame.columns.get_level_values(1)
                if ticker in l0:
                    frame = frame[ticker].copy()
                elif ticker in l1:
                    frame = frame.xs(ticker, axis=1, level=1).copy()
                else:
                    continue
            close = pd.to_numeric(frame.get("Close"), errors="coerce").dropna()
            if close.empty:
                continue
            stamp = close.index[-1]
            stamp_text = stamp.isoformat() if hasattr(stamp, "isoformat") else str(stamp)
            price = float(close.iloc[-1])
            if math.isfinite(price) and price > 0:
                quotes[ticker] = {"price": price, "timestamp": stamp_text}
        except Exception:
            continue
    if quotes:
        fetched = datetime.now(timezone.utc).isoformat()
        rows = [{"ticker": t, "price": q["price"], "stamp": q["timestamp"],
                 "fetched": fetched, "interval": "15m"} for t, q in quotes.items()]
        with engine.begin() as conn:
            conn.execute(text("""INSERT INTO market_quote_cache
                (ticker,price,quote_timestamp,fetched_at,interval)
                VALUES (:ticker,:price,:stamp,:fetched,:interval)
                ON CONFLICT (ticker) DO UPDATE SET price=excluded.price,
                quote_timestamp=excluded.quote_timestamp,fetched_at=excluded.fetched_at,
                interval=excluded.interval"""), rows)
    return quotes


def _queue_market_data(tickers, period, min_observations):
    """Persist refresh jobs; duplicate screen requests do not create duplicate work."""
    now = datetime.now(timezone.utc).isoformat()
    with engine.begin() as conn:
        for ticker in tickers:
            conn.execute(text("""INSERT INTO market_data_sync_queue
                (ticker,period,min_observations,status,attempts,last_error,requested_at,updated_at)
                VALUES (:ticker,:period,:minimum,'pending',0,NULL,:now,:now)
                ON CONFLICT (ticker) DO UPDATE SET
                    period=CASE WHEN market_data_sync_queue.period='2y' OR excluded.period='2y' THEN '2y' ELSE '1y' END,
                    min_observations=CASE WHEN market_data_sync_queue.min_observations > excluded.min_observations
                        THEN market_data_sync_queue.min_observations ELSE excluded.min_observations END,
                    status=CASE WHEN market_data_sync_queue.status IN ('pending','in_progress')
                        THEN market_data_sync_queue.status ELSE 'pending' END,
                    attempts=CASE WHEN market_data_sync_queue.status IN ('pending','in_progress')
                        THEN market_data_sync_queue.attempts ELSE 0 END,
                    last_error=CASE WHEN market_data_sync_queue.status IN ('pending','in_progress')
                        THEN market_data_sync_queue.last_error ELSE NULL END,
                    requested_at=CASE WHEN market_data_sync_queue.status IN ('pending','in_progress')
                        THEN market_data_sync_queue.requested_at ELSE excluded.requested_at END,
                    updated_at=excluded.updated_at"""),
                {"ticker": ticker, "period": period, "minimum": int(min_observations), "now": now})


def _claim_next_market_data_job():
    now = datetime.now(timezone.utc).isoformat()
    # Atomic claim prevents two worker loops from claiming the same symbol.
    with engine.begin() as conn:
        row = conn.execute(text("""UPDATE market_data_sync_queue
            SET status='in_progress', updated_at=:now
            WHERE ticker=(SELECT ticker FROM market_data_sync_queue
                WHERE status='pending' ORDER BY CASE WHEN ticker='SPY' THEN 0
                    WHEN ticker IN (SELECT ticker FROM strategy_selected_stocks) THEN 1 ELSE 2 END,
                    requested_at, ticker LIMIT 1)
              AND status='pending'
            RETURNING ticker,period,min_observations,attempts"""), {"now": now}).first()
    return row


def _update_market_data_job(ticker, status, error=None, increment_attempt=False):
    now = datetime.now(timezone.utc).isoformat()
    with engine.begin() as conn:
        conn.execute(text("""UPDATE market_data_sync_queue SET status=:status,
            attempts=attempts + :inc, last_error=:error, updated_at=:now WHERE ticker=:ticker"""),
            {"status": status, "inc": 1 if increment_attempt else 0,
             "error": str(error)[:500] if error else None, "now": now, "ticker": ticker})


class _YFinanceLogCapture(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.WARNING)
        self.messages = []
    def emit(self, record):
        self.messages.append(record.getMessage())


def _is_yahoo_rate_limit(error_text):
    value = str(error_text or "").lower()
    return any(token in value for token in (
        "yfratelimiterror", "rate limit", "ratelimit", "too many requests", "http 429", "status code 429"
    ))


def _download_one_yahoo_symbol(ticker, period):
    """Exactly one ticker per network request; no bulk downloads or worker threads."""
    import pandas as pd
    cached = _load_cached_histories([ticker]).get(ticker)
    min_needed = 170 if period == "2y" else 80
    today = pd.Timestamp.now().normalize()
    days_requested = 730 if period == "2y" else 365
    coverage_cutoff = today - pd.Timedelta(days=days_requested - 10)
    use_incremental = (cached is not None and len(cached) >= min_needed
                       and cached.index.min().normalize() <= coverage_cutoff
                       and (today - cached.index.max().normalize()).days <= 10)
    kwargs = {"interval": "1d", "auto_adjust": True, "progress": False,
              "threads": False, "timeout": 30}
    if use_incremental:
        kwargs["start"] = (cached.index.max().normalize() - pd.Timedelta(days=5)).strftime("%Y-%m-%d")
        kwargs["end"] = (today + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    else:
        kwargs["period"] = period
    capture = _YFinanceLogCapture()
    logger = logging.getLogger("yfinance")
    logger.addHandler(capture)
    try:
        raw = yf.download(ticker, **kwargs)
    finally:
        logger.removeHandler(capture)
    log_text = " | ".join(capture.messages)
    if _is_yahoo_rate_limit(log_text):
        raise RuntimeError(log_text or "Yahoo Finance rate limited this request")
    hist = _extract_ticker_history(raw, ticker)
    if hist is None or hist.empty:
        if raw is None or getattr(raw, "empty", True):
            raise ValueError(f"Yahoo Finance returned no rows for {ticker}; check ticker validity or provider response")
        raise ValueError(f"Yahoo Finance response for {ticker} did not contain usable OHLCV columns")
    if use_incremental and cached is not None:
        hist = pd.concat([cached, hist]).sort_index()
        hist = hist[~hist.index.duplicated(keep="last")]
    return hist


def _acquire_market_data_lease(owner):
    now = time.time()
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO market_data_worker_lease(id,owner,lease_until) VALUES (1,'',0) ON CONFLICT (id) DO NOTHING"))
        row = conn.execute(text("""UPDATE market_data_worker_lease SET owner=:owner, lease_until=:until
            WHERE id=1 AND (lease_until < :now OR owner=:owner) RETURNING owner"""),
            {"owner": owner, "until": now + 180, "now": now}).first()
    if row:
        stale_before = datetime.fromtimestamp(now - 180, timezone.utc).isoformat()
        with engine.begin() as conn:
            conn.execute(text("""UPDATE market_data_sync_queue SET status='pending', updated_at=:now
                WHERE status='in_progress' AND updated_at < :stale"""),
                {"now": datetime.now(timezone.utc).isoformat(), "stale": stale_before})
    return bool(row)


def _renew_market_data_lease(owner):
    now = time.time()
    with engine.begin() as conn:
        row = conn.execute(text("""UPDATE market_data_worker_lease SET lease_until=:until
            WHERE id=1 AND owner=:owner RETURNING owner"""),
            {"until": now + 180, "owner": owner}).first()
    return bool(row)


def _release_market_data_lease(owner):
    with engine.begin() as conn:
        conn.execute(text("UPDATE market_data_worker_lease SET owner='', lease_until=0 WHERE id=1 AND owner=:owner"),
                     {"owner": owner})


def _market_data_worker():
    global _MARKET_DATA_WORKER_ACTIVE, _LAST_YAHOO_REQUEST_MONOTONIC
    owner = uuid.uuid4().hex
    acquired = False
    try:
        acquired = _acquire_market_data_lease(owner)
        if not acquired:
            return
        while True:
            if not _renew_market_data_lease(owner):
                break
            if _provider_cooldown_until() > time.time():
                break
            jobs = _claim_market_data_batch()
            if not jobs:
                break
            wait_for = _MARKET_DATA_REQUEST_INTERVAL_SECONDS - (time.monotonic() - _LAST_YAHOO_REQUEST_MONOTONIC)
            if _LAST_YAHOO_REQUEST_MONOTONIC and wait_for > 0:
                time.sleep(wait_for)
            _LAST_YAHOO_REQUEST_MONOTONIC = time.monotonic()
            successful = []
            # Requests are batched by history period to avoid mixing incompatible ranges.
            by_period = {}
            for job in jobs:
                by_period.setdefault(job["period"], []).append(job)
            rate_limited = False
            for period, period_jobs in by_period.items():
                symbols = [job["ticker"] for job in period_jobs]
                try:
                    histories = _download_yahoo_batch(symbols, period)
                    for job in period_jobs:
                        ticker = job["ticker"]
                        history = histories.get(ticker)
                        if history is None or len(history) < int(job["min_observations"]):
                            attempts = int(job["attempts"] or 0) + 1
                            message = "Yahoo Finance returned no usable history for this symbol."
                            if attempts < 3:
                                _update_market_data_job(ticker, "pending", message, increment_attempt=True)
                            else:
                                _update_market_data_job(ticker, "failed", message, increment_attempt=True)
                            continue
                        _save_cached_history(ticker, history)
                        successful.append(ticker)
                    with _SCREEN_CACHE_LOCK:
                        _SCREEN_CACHE.clear()
                    _LAB_CACHE.clear()
                except Exception as exc:
                    message = f"{type(exc).__name__}: {exc}"
                    if _is_yahoo_rate_limit(message):
                        _set_provider_cooldown(_YAHOO_RATE_LIMIT_COOLDOWN_SECONDS, message)
                        for job in period_jobs:
                            _update_market_data_job(job["ticker"], "pending", message, increment_attempt=True)
                        rate_limited = True
                        break
                    for job in period_jobs:
                        attempts = int(job["attempts"] or 0) + 1
                        if attempts < 3:
                            _update_market_data_job(job["ticker"], "pending", message, increment_attempt=True)
                        else:
                            _update_market_data_job(job["ticker"], "failed", message, increment_attempt=True)
            if rate_limited:
                break
            # Intraday quotes are a separate, short-window cache. They improve
            # displayed current prices without changing daily technical indicators.
            intraday_rate_limited = False
            if successful:
                try:
                    wait_for = _MARKET_DATA_REQUEST_INTERVAL_SECONDS - (time.monotonic() - _LAST_YAHOO_REQUEST_MONOTONIC)
                    if _LAST_YAHOO_REQUEST_MONOTONIC and wait_for > 0:
                        time.sleep(wait_for)
                    _LAST_YAHOO_REQUEST_MONOTONIC = time.monotonic()
                    _download_intraday_quotes(successful)
                except Exception as exc:
                    message = f"{type(exc).__name__}: {exc}"
                    if _is_yahoo_rate_limit(message):
                        _set_provider_cooldown(_YAHOO_RATE_LIMIT_COOLDOWN_SECONDS, message)
                        intraday_rate_limited = True
                    # Daily history remains valid; intraday will retry next refresh.
                # Mark jobs complete only after the intraday quote attempt, so the
                # refresh UI does not race ahead and read yesterday's daily close.
                for ticker in successful:
                    _update_market_data_job(ticker, "done")
            if intraday_rate_limited:
                break
            # Keep the queue moving at a controlled batch cadence.
    finally:
        if acquired:
            _release_market_data_lease(owner)
        with _MARKET_DATA_WORKER_LOCK:
            _MARKET_DATA_WORKER_ACTIVE = False
        if acquired:
            with engine.connect() as conn:
                pending = conn.execute(text("SELECT COUNT(*) FROM market_data_sync_queue WHERE status='pending'")).scalar() or 0
            if pending:
                cooldown_until = _provider_cooldown_until()
                if cooldown_until <= time.time():
                    _start_market_data_worker()
                else:
                    # Resume automatically when Yahoo's persisted backoff expires.
                    timer = threading.Timer(max(1.0, cooldown_until - time.time() + 1.0), _start_market_data_worker)
                    timer.daemon = True
                    timer.start()


def _start_market_data_worker():
    global _MARKET_DATA_WORKER_ACTIVE
    with _MARKET_DATA_WORKER_LOCK:
        if _MARKET_DATA_WORKER_ACTIVE:
            return
        _MARKET_DATA_WORKER_ACTIVE = True
        thread = threading.Thread(target=_market_data_worker, name="atlas-yfinance-serial-worker", daemon=True)
        thread.start()


def _history_is_stale(index, today=None):
    import pandas as pd
    today = today or pd.Timestamp.now().normalize()
    if index is None or len(index) == 0:
        return True
    age_days = max(0, int((today - pd.Timestamp(index.max()).normalize()).days))
    # Refresh after a missed trading day, but do not repeatedly fetch over weekends.
    return age_days > 1 and (today.weekday() < 5 or age_days > 4)


def fetch_market_histories(tickers, period="1y", min_observations=80):
    """Return cached history immediately and queue stale/missing symbols one at a time.

    A background worker downloads one ticker per yfinance request, at most one
    request every 15 seconds. The queue is persisted in PostgreSQL/SQLite so a
    process restart does not lose the remaining universe.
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
        elif _history_is_stale(hist.index, today):
            needs_refresh.append(ticker)

    if needs_refresh:
        _queue_market_data(needs_refresh, period, min_observations)
        _start_market_data_worker()

    missing = [ticker for ticker in symbols if ticker not in histories or len(histories[ticker]) < min_observations]
    stale = [ticker for ticker in symbols if ticker in histories and _history_is_stale(histories[ticker].index, today)]
    warnings = []
    if needs_refresh:
        warnings.append(f"Queued {len(needs_refresh)} symbol(s) for one-at-a-time Yahoo Finance refresh. Requests are spaced {int(_MARKET_DATA_REQUEST_INTERVAL_SECONDS)} seconds apart; screening will use saved history while the queue fills.")
    cooldown = 0.0
    if missing:
        warnings.append(f"Price history unavailable or too short for {len(missing)} symbol(s): {', '.join(missing[:12])}{'…' if len(missing)>12 else ''}.")
    if stale:
        warnings.append(f"Cached prices for {len(stale)} symbol(s) missed a recent trading-day update; treat signals as stale.")
    with engine.connect() as conn:
        pending = conn.execute(text("SELECT COUNT(*) FROM market_data_sync_queue WHERE status='pending'")).scalar() or 0
        failed = conn.execute(text("SELECT COUNT(*) FROM market_data_sync_queue WHERE status='failed'")).scalar() or 0
    status = {"downloaded": 0, "cached": len(histories), "missing": missing, "stale": stale,
              "rate_limited": cooldown > time.time(), "queued": int(pending), "failed": int(failed),
              "warnings": warnings}
    return histories, status

def run_screen(strategy: dict, force_refresh: bool = False):
    # A user pressing Run Screen also wakes durable pending work, even if a
    # previously computed screen is still within its short result-cache window.
    with engine.connect() as conn:
        pending_jobs = conn.execute(text("SELECT COUNT(*) FROM market_data_sync_queue WHERE status='pending'")).scalar() or 0
    if pending_jobs:
        _start_market_data_worker()
    cache_key = json.dumps(strategy, sort_keys=True)
    now = time.time()
    with _SCREEN_CACHE_LOCK:
        cached = _SCREEN_CACHE.get(cache_key)
        if not force_refresh and cached and now - cached["created"] < _SCREEN_CACHE_TTL_SECONDS:
            return json.loads(json.dumps(cached["result"]))

    tickers = strategy["universe"]
    candidates, warnings = [], []
    rejection_counts = {"stale_data": 0, "missing_history": 0, "price_filter": 0, "liquidity_filter": 0, "volatility_filter": 0, "score_filter": 0, "calculation_error": 0}
    data_exclusions = []
    benchmark_return = None
    all_symbols = list(dict.fromkeys(["SPY"] + tickers))
    histories, data_status = fetch_market_histories(all_symbols, period="1y", min_observations=80)

    sp = histories.get("SPY")
    market = classify_market_regime(sp) if sp is not None else classify_market_regime(None)
    effective_weights = weights_for_regime(market["regime"], strategy.get("weights"))
    benchmark_stale = "SPY" in data_status["stale"]
    with engine.connect() as conn:
        queue_rows = conn.execute(text(
            "SELECT ticker,status,last_error FROM market_data_sync_queue"
        )).mappings().all()
    queue_by_ticker = {row["ticker"]: dict(row) for row in queue_rows}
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

    if sp is None or benchmark_stale:
        reason = "Benchmark data unavailable: SPY history is missing or stale, so Atlas withheld the technical screen."
        for ticker in tickers:
            data_exclusions.append({"ticker": ticker, "status": "benchmark_unavailable", "reason": reason})
    for ticker in ([] if sp is None or benchmark_stale else tickers):
        if ticker in data_status["stale"]:
            rejection_counts["stale_data"] += 1
            queue = queue_by_ticker.get(ticker, {})
            status = queue.get("status") or "refresh_pending"
            data_exclusions.append({"ticker": ticker, "status": "stale_data", "queue_status": status,
                                    "reason": "Cached price history is more than four calendar days old; Atlas withheld this ticker until refreshed."})
            continue
        hist = histories.get(ticker)
        if hist is None or hist.empty or len(hist) < 80:
            rejection_counts["missing_history"] += 1
            queue = queue_by_ticker.get(ticker, {})
            status = queue.get("status") or ("pending" if ticker in data_status.get("missing", []) else "not_queued")
            last_error = queue.get("last_error")
            reason = ("Market history is being downloaded." if status in ("pending", "in_progress") else
                      f"Market-data download failed: {last_error}" if status == "failed" and last_error else
                      "No usable price history is cached; a refresh is required.")
            data_exclusions.append({"ticker": ticker, "status": "missing_market_data", "queue_status": status, "reason": reason})
            continue
        try:
            c = score_candidate(ticker, hist, {}, effective_strategy, benchmark_return)
            if c["price"] < strategy["min_price"]:
                rejection_counts["price_filter"] += 1
                continue
            if c["_avg_volume"] < strategy["min_avg_volume"]:
                rejection_counts["liquidity_filter"] += 1
                continue
            if c["_atr_pct"] > strategy["max_atr_pct"]:
                rejection_counts["volatility_filter"] += 1
                continue
            if c["score"] < strategy["min_score"]:
                rejection_counts["score_filter"] += 1
                continue
            candidates.append(c)
        except Exception as exc:
            rejection_counts["calculation_error"] += 1
            data_exclusions.append({"ticker": ticker, "status": "calculation_error",
                                    "reason": f"Market data was present, but Atlas could not calculate the score: {str(exc)[:180]}"})
            continue

    warnings.extend(data_status["warnings"])
    rejected_summary = ", ".join(f"{count} {key.replace('_',' ')}" for key,count in rejection_counts.items() if count)
    if rejected_summary:
        warnings.append(f"Candidate filtering: {len(candidates)} qualified; excluded counts: {rejected_summary}. Stocks failing one or more filters are not shown as buy recommendations.")
    if data_exclusions:
        data_count = sum(1 for item in data_exclusions if item["status"] in ("missing_market_data", "stale_data", "benchmark_unavailable"))
        warnings.append(f"Market-data exclusions: {data_count} ticker(s) were not evaluated because price history is missing, stale, or benchmark data is unavailable.")
    if not candidates:
        warnings.append(
            "No symbols qualified. Yahoo Finance may be rate-limiting requests, or the strategy filters may be too restrictive."
        )
    warnings.append(
        "Quality and valuation scores currently use neutral defaults because per-ticker fundamentals requests are disabled to reduce rate limiting."
    )

    candidates.sort(key=lambda x: x["score"], reverse=True)
    # One unified ranked recommendation list. The legacy primary/alternate
    # settings are combined into a single recommendation count for compatibility.
    recommendation_count = max(1, int(strategy.get("primary_count", 5)) + int(strategy.get("alternate_count", 0)))
    selected = candidates[:recommendation_count]
    alternates = []

    # Total strategy capital drives portfolio risk and concentration limits.
    # Available cash is a separate constraint and must never redefine capital.
    risk_budget = strategy["capital"] * strategy["max_loss_pct"] / 100
    per_position = risk_budget / max(len(selected), 1)
    # Hard diversification guard: no single recommendation may consume more
    # than 20% of model capital, even when a tight ATR stop implies a very
    # large share count. Unused cash remains unallocated rather than forcing
    # oversized concentration into the highest-ranked name.
    per_name_cap = strategy["capital"] * 0.20
    available = max(0.0, float(strategy.get("available_cash", strategy["capital"])))
    # Existing holdings count toward the target position and concentration cap.
    # Only the incremental shares consume available cash during this screen.
    with engine.connect() as conn:
        existing_positions = {str(row[0]).upper(): float(row[1] or 0) for row in
            conn.execute(text("SELECT ticker,shares FROM strategy_positions")).all()}
    for c in selected:
        risk_per_share = max(c["entry"] - c["stop"], 0.01)
        owned = max(0, int(existing_positions.get(str(c["ticker"]).upper(), 0)))
        risk_total_shares = int(per_position / risk_per_share)
        cap_total_shares = int(per_name_cap / c["entry"])
        target_total_shares = min(risk_total_shares, cap_total_shares)
        additional_cash_shares = int(available / c["entry"])
        additional_shares = min(max(0, target_total_shares - owned), additional_cash_shares)
        total_target_shares = owned + additional_shares
        c["shares"] = max(0, total_target_shares)
        c["allocation"] = round(c["shares"] * c["entry"], 2)
        c["planned_loss"] = round(c["shares"] * risk_per_share, 2)
        c["recommended_shares"] = c["shares"]
        c["position_cost"] = c["allocation"]
        c["owned_shares"] = owned
        c["additional_shares"] = additional_shares
        if c["shares"] > 0:
            limits = []
            risk_shares = int(per_position / risk_per_share)
            cap_shares = int(per_name_cap / c["entry"])
            cash_shares = int(available / c["entry"])
            if risk_shares <= cap_shares and risk_shares <= cash_shares: limits.append(f"stop-risk budget ({risk_shares} shares)")
            if cap_shares <= risk_shares and cap_shares <= cash_shares: limits.append(f"20% single-stock cap (${per_name_cap:,.0f}; {cap_shares} shares)")
            if cash_shares <= risk_shares and cash_shares <= cap_shares: limits.append(f"remaining strategy cash (${available:,.2f}; {cash_shares} shares)")
            c["share_rationale"] = (f"Allocated {c['shares']} whole shares ({c['allocation']:,.2f}). Binding limit: "
                f"{' and '.join(limits) if limits else 'combined portfolio constraints'}. Planned stop risk: ${c['planned_loss']:,.2f} "
                f"against a per-position risk budget of ${per_position:,.2f}.")
        else:
            reasons = []
            if int(per_position / risk_per_share) < 1: reasons.append(f"one share would exceed the per-position stop-risk budget (${per_position:,.2f}; estimated one-share risk ${risk_per_share:,.2f})")
            if int(per_name_cap / c["entry"]) < 1: reasons.append(f"one share exceeds the 20% single-stock cap (${per_name_cap:,.2f})")
            if owned < target_total_shares and int(available / c["entry"]) < 1: reasons.append(f"remaining strategy cash (${available:,.2f}) cannot fund one additional share")
            c["share_rationale"] = "No allocation: " + ("; ".join(reasons) if reasons else "the combined portfolio constraints leave no whole-share position") + "."
        c["category"] = "Recommended"
        available -= round(additional_shares * c["entry"], 2)
    for c in alternates:
        c["category"] = "Alternate"
        risk_per_share = max(c["entry"] - c["stop"], 0.01)
        suggested_shares = min(int(per_position / risk_per_share), int(per_name_cap / max(c["entry"], 0.01)))
        c["shares"] = max(0, suggested_shares)
        c["recommended_shares"] = c["shares"]
        c["allocation"] = round(c["shares"] * c["entry"], 2)
        c["position_cost"] = c["allocation"]
        c["planned_loss"] = round(c["shares"] * risk_per_share, 2)
        if c["shares"] > 0:
            c["share_rationale"] = (f"Alternate — not funded in the current portfolio. If promoted, illustrative sizing is {c['shares']} whole shares "
                f"(${c['allocation']:,.2f}), constrained by the per-position stop-risk budget (${per_position:,.2f}) and 20% single-stock cap (${per_name_cap:,.2f}).")
        else:
            reasons = []
            if int(per_position / risk_per_share) < 1: reasons.append(f"one share exceeds the per-position stop-risk budget (${per_position:,.2f})")
            if int(per_name_cap / max(c["entry"], 0.01)) < 1: reasons.append(f"one share exceeds the 20% single-stock cap (${per_name_cap:,.2f})")
            c["share_rationale"] = "Alternate — not funded. " + ("; ".join(reasons) if reasons else "No whole-share illustrative size under current risk and allocation limits") + "."

    summary = {
        "screened": len(tickers),
        "qualified": len(candidates),
        "allocated": round(sum(x["allocation"] for x in selected), 2),
        "reserve": round(max(0, float(strategy.get("available_cash", strategy["capital"])) - sum(x["allocation"] for x in selected)), 2),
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
        "data_exclusions": data_exclusions,
        "data_exclusion_count": len(data_exclusions),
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



@app.get("/api/universe/discover")
def discover_universe(limit: int = 150, search: str = ""):
    """Build a preliminary US common-stock universe without depending on rate-limited screeners.

    SEC's public company ticker file is the resilient fallback. It supplies
    symbols and issuer names, not live prices or liquidity metrics. Atlas's
    own market-data/technical screen must qualify these symbols before use.
    """
    limit = max(25, min(int(limit), 300))
    errors = []
    candidates = []
    source = ""

    # First try SEC's single public company-ticker directory request.
    sec_url = "https://www.sec.gov/files/company_tickers.json"
    sec_req = urllib.request.Request(sec_url, headers={
        "User-Agent": "AtlasResearch contact support@atlas.local",
        "Accept": "application/json"
    })
    try:
        with urllib.request.urlopen(sec_req, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8"))
        rows = list(payload.values()) if isinstance(payload, dict) else payload
        for row in rows:
            ticker = str(row.get("ticker") or "").strip().upper()
            name = str(row.get("title") or "").strip()
            if not ticker or len(ticker) > 6 or any(ch not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ.-" for ch in ticker):
                continue
            upper_name = name.upper()
            if any(term in upper_name for term in (
                " ETF", " ETN", "WARRANT", "RIGHTS", "PREFERRED",
                "DEPOSITARY", "UNIT", "INCOME FUND", "MUTUAL FUND"
            )):
                continue
            candidates.append({
                "ticker": ticker, "name": name or ticker,
                "price": None, "volume": None, "market_cap": None,
                "dollar_volume": 0, "sector": "Not supplied",
                "industry": "Not supplied", "exchange": "U.S. public issuer",
                "source": "SEC company ticker directory",
                "screen_reason": "Issuer appears in SEC's public company directory. Price, market capitalization and liquidity have not yet been verified."
            })
        source = "SEC public company ticker directory"
    except Exception as exc:
        errors.append("SEC company directory: " + str(exc)[:180])

    # Secondary symbol-directory fallback; it is a one-request symbol list,
    # not a repeated quote/screener call.
    if not candidates:
        urls = [
            ("https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqtraded.txt", "Nasdaq Trader symbol directory"),
            ("https://www.nasdaqtrader.com/dynamic/SymDir/otherlisted.txt", "Nasdaq Trader other-listed directory")
        ]
        seen = set()
        for url, label in urls:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 AtlasUniverseResearch/1.0"})
                with urllib.request.urlopen(req, timeout=15) as response:
                    lines = response.read().decode("utf-8", "replace").splitlines()
                for line in lines[1:]:
                    cols = line.split("|")
                    if len(cols) < 2:
                        continue
                    ticker = cols[0].strip().upper()
                    name = cols[1].strip()
                    if ticker in ("", "FILE CREATION TIME") or ticker in seen:
                        continue
                    if not ticker.isalpha() or len(ticker) > 5:
                        continue
                    if any(term in name.upper() for term in (" ETF", " ETN", "WARRANT", "RIGHTS", "PREFERRED", "UNIT")):
                        continue
                    seen.add(ticker)
                    candidates.append({
                        "ticker": ticker, "name": name or ticker,
                        "price": None, "volume": None, "market_cap": None,
                        "dollar_volume": 0, "sector": "Not supplied",
                        "industry": "Not supplied", "exchange": label,
                        "source": label,
                        "screen_reason": "Symbol appears in a public U.S. exchange directory. Price, market capitalization and liquidity have not yet been verified."
                    })
            except Exception as exc:
                errors.append(label + ": " + str(exc)[:140])
        if candidates:
            source = "Nasdaq Trader public symbol directories"

    if not candidates:
        detail = "; ".join(errors) or "Public issuer directories returned no data."
        raise HTTPException(
            status_code=503,
            detail=f"Free universe discovery is temporarily unavailable. {detail}. The Nasdaq/Yahoo quote screeners are rate-limited, so Atlas is avoiding repeated requests. Retry later."
        )

    # Search across the full directory before limiting results, so users can
    # find a specific ticker or company name even if it is outside the first page.
    search_term = (search or "").strip().lower()
    if search_term:
        candidates = [c for c in candidates if search_term in c["ticker"].lower() or search_term in c["name"].lower()]
    # Directory order is not a quality ranking. Alphabetize for stable results.
    candidates.sort(key=lambda item: item["ticker"])
    if search_term and not candidates:
        raise HTTPException(404, f"No issuer matched '{search.strip()}' in the public directory.")
    return {
        "source": source,
        "search_query": search_term or None,
        "as_of": datetime.now(timezone.utc).isoformat(),
        "criteria": {"listing": "U.S. public issuer directory", "price_verified": False, "market_cap_verified": False, "liquidity_verified": False},
        "count": min(len(candidates), limit),
        "total_qualified": len(candidates),
        "candidates": candidates[:limit],
        "fallback_used": source != "SEC public company ticker directory",
        "source_note": "This is a broad symbol seed list, not a liquidity-qualified shortlist. Price, market cap and volume are intentionally shown as unavailable rather than guessed. Add symbols to the draft universe, then run Atlas's existing market-data and quantitative screen.",
        "disclaimer": "Directory inclusion is not a buy recommendation or proof of current listing/tradability. Atlas must verify current market data, liquidity, momentum, relative strength, volatility and risk before a symbol can qualify."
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
            "provider_cooldown_until":None}

@app.post("/api/market-data/daily-refresh")
def daily_market_data_refresh():
    """Queue the full strategy universe at most once per UTC calendar day."""
    _, strategy = current_strategy()
    tickers = list(dict.fromkeys(
        [str(t).strip().upper() for t in strategy.get("universe", []) if str(t).strip()]
    ))
    with engine.connect() as conn:
        selected = conn.execute(text("SELECT ticker FROM strategy_selected_stocks ORDER BY ticker")).all()
    tickers = list(dict.fromkeys(tickers + [str(row[0]).upper() for row in selected]))
    today = datetime.now(timezone.utc).date().isoformat()
    with engine.connect() as conn:
        prior = conn.execute(text(
            "SELECT refresh_date,queued_count FROM atlas_daily_refresh WHERE refresh_key='market_data'"
        )).first()
        if prior and prior[0] == today:
            pending = conn.execute(text(
                "SELECT COUNT(*) FROM market_data_sync_queue WHERE status IN ('pending','in_progress')"
            )).scalar() or 0
            return {"already_queued_today": True, "refresh_date": today,
                    "queued_count": int(prior[1]), "pending": int(pending)}
    # Queue outside the daily-marker transaction to avoid nested DB transactions.
    _queue_market_data(tickers, "1y", 80)
    with engine.begin() as conn:
        conn.execute(text("""INSERT INTO atlas_daily_refresh(refresh_key,refresh_date,queued_count,completed_at)
            VALUES ('market_data',:d,:n,NULL)
            ON CONFLICT (refresh_key) DO UPDATE SET refresh_date=excluded.refresh_date,
                queued_count=excluded.queued_count, completed_at=NULL"""),
            {"d": today, "n": len(tickers)})
    _start_market_data_worker()
    return {"already_queued_today": False, "refresh_date": today,
            "queued_count": len(tickers), "pending": len(tickers)}


def _daily_market_data_scheduler():
    # Runs while the Railway service is alive. The database date marker makes
    # this safe to coexist with the browser's initial-load request.
    while True:
        try:
            daily_market_data_refresh()
        except Exception:
            logging.exception("Atlas daily market-data refresh could not be queued")
        time.sleep(3600)


@app.on_event("startup")
def start_daily_market_data_scheduler():
    thread = threading.Thread(
        target=_daily_market_data_scheduler,
        name="atlas-daily-market-data-scheduler",
        daemon=True
    )
    thread.start()



@app.get("/api/refresh-status")
def refresh_status():
    with engine.connect() as conn:
        row = conn.execute(text("SELECT completed_at FROM atlas_daily_refresh WHERE refresh_key='recommendations'")).first()
        price_row = conn.execute(text("SELECT completed_at,status,detail FROM atlas_refresh_log WHERE refresh_key='manual_prices'")).first()
        quote = conn.execute(text("SELECT MAX(fetched_at) FROM market_quote_cache")).scalar()
        daily = conn.execute(text("SELECT MAX(price_date) FROM market_price_cache")).scalar()
    return {"recommendations_updated_at": row[0] if row and row[0] else None,
            "prices_updated_at": price_row[0] if price_row and price_row[0] else quote,
            "prices_refresh_status": price_row[1] if price_row else None,
            "prices_refresh_detail": price_row[2] if price_row else None,
            "last_refresh_attempt_at": price_row[0] if price_row and price_row[0] else None,
            "latest_daily_price_date": daily,
            "recommendation_schedule": "Every 10 minutes during U.S. market hours"}


@app.post("/api/market-data/refresh-prices")
def refresh_prices(payload: dict[str, Any]):
    """Fast price-only refresh: one batched intraday request, no history queue or screening."""
    raw = payload.get("tickers") or []
    if not isinstance(raw, list):
        raise HTTPException(422, "Tickers must be a list.")
    tickers = list(dict.fromkeys(str(t).strip().upper() for t in raw if str(t).strip()))
    if not tickers or len(tickers) > 100:
        raise HTTPException(422, "Refresh between 1 and 100 tickers at a time.")
    if any(not t.replace("-", "").replace(".", "").isalnum() for t in tickers):
        raise HTTPException(422, "One or more ticker symbols are invalid.")
    now = datetime.now(timezone.utc).isoformat()
    try:
        quotes = _download_intraday_quotes(tickers)
        if not quotes:
            detail = "Refresh request completed, but Yahoo Finance returned no newer intraday quotes. Existing cached prices were preserved; the daily price date may remain unchanged."
            with engine.begin() as conn:
                conn.execute(text("""INSERT INTO atlas_refresh_log(refresh_key,completed_at,status,detail)
                    VALUES ('manual_prices',:at,'no_new_data',:detail)
                    ON CONFLICT (refresh_key) DO UPDATE SET completed_at=excluded.completed_at,
                    status=excluded.status,detail=excluded.detail"""), {"at": now, "detail": detail})
            return {"requested": len(tickers), "updated": 0, "failed": tickers,
                    "completed_at": now, "status": "no_new_data", "detail": detail}
        detail = f"Updated {len(quotes)} of {len(tickers)} requested symbols using the latest available 15-minute bars."
        with engine.begin() as conn:
            conn.execute(text("""INSERT INTO atlas_refresh_log(refresh_key,completed_at,status,detail)
                VALUES ('manual_prices',:at,'success',:detail)
                ON CONFLICT (refresh_key) DO UPDATE SET completed_at=excluded.completed_at,
                status=excluded.status,detail=excluded.detail"""), {"at": now, "detail": detail})
        return {"requested": len(tickers), "updated": len(quotes), "failed": [t for t in tickers if t not in quotes],
                "completed_at": now, "detail": detail}
    except Exception as exc:
        with engine.begin() as conn:
            conn.execute(text("""INSERT INTO atlas_refresh_log(refresh_key,completed_at,status,detail)
                VALUES ('manual_prices',:at,'failed',:detail)
                ON CONFLICT (refresh_key) DO UPDATE SET completed_at=excluded.completed_at,
                status=excluded.status,detail=excluded.detail"""), {"at": now, "detail": str(exc)[:500]})
        raise HTTPException(503, f"Price-only refresh failed: {exc}")


def _daily_recommendation_refresh():
    """Recalculate recommendations every 10 minutes during regular U.S. market hours."""
    eastern = ZoneInfo("America/New_York")
    while True:
        try:
            now = datetime.now(eastern)
            in_session = now.weekday() < 5 and ((now.hour > 9 or (now.hour == 9 and now.minute >= 30)) and now.hour < 16)
            if in_session and now.minute % 10 == 0:
                run_key = now.strftime("%Y-%m-%d %H:%M")
                claimed = False
                with engine.begin() as conn:
                    row = conn.execute(text("SELECT refresh_date FROM atlas_daily_refresh WHERE refresh_key='recommendations'")).first()
                    if not row:
                        conn.execute(text("INSERT INTO atlas_daily_refresh(refresh_key,refresh_date,queued_count,completed_at) VALUES ('recommendations',:d,0,NULL)"), {"d": run_key})
                        claimed = True
                    elif str(row[0]) != run_key:
                        conn.execute(text("UPDATE atlas_daily_refresh SET refresh_date=:d,queued_count=0,completed_at=NULL WHERE refresh_key='recommendations'"), {"d": run_key})
                        claimed = True
                if claimed:
                    try:
                        _, strategy = current_strategy()
                        symbols = [str(t).strip().upper() for t in strategy.get("universe", []) if str(t).strip()]
                        if symbols:
                            _queue_market_data(symbols, "1y", 80)
                            _start_market_data_worker()
                            screen({"strategy": strategy, "force_refresh": True})
                        with engine.begin() as conn:
                            conn.execute(text("UPDATE atlas_daily_refresh SET queued_count=:n,completed_at=:c WHERE refresh_key='recommendations' AND refresh_date=:d"), {"n": len(symbols), "c": datetime.now(timezone.utc).isoformat(), "d": run_key})
                    except Exception:
                        logging.exception("Atlas scheduled recommendation refresh failed")
            time.sleep(20)
        except Exception:
            logging.exception("Atlas recommendation scheduler loop failed")
            time.sleep(30)


@app.on_event("startup")
def start_daily_recommendation_scheduler():
    thread = threading.Thread(
        target=_daily_recommendation_refresh,
        name="atlas-daily-recommendation-scheduler",
        daemon=True
    )
    thread.start()




@app.get("/api/universe/score")
def score_full_universe():
    """Score all configured symbols, not just recommendation-qualified names."""
    _, strategy = current_strategy()
    symbols = list(dict.fromkeys(str(x).strip().upper() for x in strategy.get("universe", []) if str(x).strip()))
    histories, data_status = fetch_market_histories(list(dict.fromkeys(["SPY"] + symbols)), period="1y", min_observations=80)
    spy = histories.get("SPY")
    benchmark_return = None
    if spy is not None and len(spy["Close"].dropna()) > 60:
        close = spy["Close"].dropna()
        benchmark_return = pct_change(float(close.iloc[-1]), float(close.iloc[-61]))
    market = classify_market_regime(spy) if spy is not None else {"regime":"unknown"}
    effective = dict(strategy)
    effective["weights"] = weights_for_regime(market.get("regime","unknown"), strategy.get("weights"))
    quote_rows = []
    with engine.connect() as conn:
        quote_rows = conn.execute(text("SELECT ticker,price,quote_timestamp,fetched_at FROM market_quote_cache")).all()
    quote_map = {}
    now = datetime.now(timezone.utc)
    for q in quote_rows:
        try:
            stamp = datetime.fromisoformat(str(q[2]).replace("Z","+00:00"))
            fetched = datetime.fromisoformat(str(q[3]).replace("Z","+00:00"))
            if stamp.tzinfo is None: stamp=stamp.replace(tzinfo=timezone.utc)
            if fetched.tzinfo is None: fetched=fetched.replace(tzinfo=timezone.utc)
            if (now-stamp).total_seconds() <= 18*3600 and (now-fetched).total_seconds() <= 18*3600:
                quote_map[q[0]] = float(q[1])
        except Exception:
            pass
    rows = []
    for ticker in symbols:
        hist = histories.get(ticker)
        if hist is None or len(hist) < 80:
            rows.append({"ticker":ticker,"name":COMPANY_PROFILES.get(ticker,{}).get("name",ticker),
                         "status":"Missing data","reason":"Price history is missing or still queued.",
                         "score":None,"price":None,"upside_pct":None,"downside_pct":None,"recommended":False})
            continue
        try:
            c = score_candidate(ticker,hist,{},effective,benchmark_return)
            price = quote_map.get(ticker,c["price"])
            reasons=[]
            if c["price"] < strategy["min_price"]: reasons.append(f"Price below ${strategy['min_price']:g}")
            if c["_avg_volume"] < strategy["min_avg_volume"]: reasons.append(f"Average volume below {strategy['min_avg_volume']:,}")
            if c["_atr_pct"] > strategy["max_atr_pct"]: reasons.append(f"ATR volatility above {strategy['max_atr_pct']:g}%")
            if c["score"] < strategy["min_score"]: reasons.append(f"Score below {strategy['min_score']:g}")
            rows.append({"ticker":ticker,"name":c["name"],"status":"Qualified" if not reasons else "Filtered",
                "reason":"Meets current filters" if not reasons else " · ".join(reasons),
                "score":c["score"],"price":round(price,2),"entry":c["entry"],"stop":c["stop"],"target":c["target"],
                "upside_pct":round((c["target"]/price-1)*100,2) if price else None,
                "downside_pct":round((c["stop"]/price-1)*100,2) if price else None,
                "reward_risk":c["reward_risk"],"data_as_of":c["data_as_of"],
                "factors":c["factors"],"recommended":not reasons,
                "recommendation":{k:v for k,v in c.items() if not k.startswith("_")}})
        except Exception as exc:
            rows.append({"ticker":ticker,"name":ticker,"status":"Calculation error","reason":str(exc)[:160],
                "score":None,"price":None,"upside_pct":None,"downside_pct":None,"recommended":False})
    rows.sort(key=lambda x:(x["score"] is None,-(x["score"] or 0),x["ticker"]))
    return {"rows":rows,"total":len(rows),"market_regime":market.get("regime","unknown"),"market_data":data_status}

@app.get("/api/market-data/status")
def market_data_status():
    with engine.connect() as conn:
        count = conn.execute(text("SELECT COUNT(*) FROM market_price_cache")).scalar() or 0
        symbols = conn.execute(text("SELECT COUNT(DISTINCT ticker) FROM market_price_cache")).scalar() or 0
        latest = conn.execute(text("SELECT MAX(price_date) FROM market_price_cache")).scalar()
        oldest = conn.execute(text("SELECT MIN(price_date) FROM market_price_cache")).scalar()
        pending = conn.execute(text("SELECT COUNT(*) FROM market_data_sync_queue WHERE status='pending'")).scalar() or 0
        active = conn.execute(text("SELECT ticker FROM market_data_sync_queue WHERE status='in_progress' ORDER BY updated_at DESC LIMIT 1")).first()
        completed = conn.execute(text("SELECT COUNT(*) FROM market_data_sync_queue WHERE status='done'")).scalar() or 0
        failed = conn.execute(text("SELECT COUNT(*) FROM market_data_sync_queue WHERE status='failed'")).scalar() or 0
        last_error = conn.execute(text("SELECT last_error FROM market_data_sync_queue WHERE status='failed' AND last_error IS NOT NULL ORDER BY updated_at DESC LIMIT 1")).first()
        fresh_quotes = conn.execute(text("SELECT COUNT(*) FROM market_quote_cache WHERE fetched_at >= :cutoff"),
                                    {"cutoff": (datetime.now(timezone.utc)-timedelta(hours=18)).isoformat()}).scalar() or 0
    cooldown = _provider_cooldown_until()
    return {"provider":"Yahoo Finance via yfinance (batched daily + 15-minute quotes)", "cached_rows":int(count),
            "cached_symbols":int(symbols), "oldest_cached_date":oldest,
            "latest_cached_date":latest, "cooldown_active":cooldown > time.time(),
            "cooldown_until":cooldown if cooldown > time.time() else None,
            "sync_mode":"batched_background_queue", "batch_size":_MARKET_DATA_BATCH_SIZE, "request_interval_seconds":int(_MARKET_DATA_REQUEST_INTERVAL_SECONDS),
            "provider_cooldown_until":cooldown if cooldown > time.time() else None,
            "queue_pending":int(pending), "current_ticker":active[0] if active else None,
            "queue_completed":int(completed), "queue_failed":int(failed), "fresh_intraday_quotes":int(fresh_quotes),
            "last_failure":last_error[0] if last_error else None,
            "worker_active":bool(_MARKET_DATA_WORKER_ACTIVE),
            "cache_storage":"DATABASE_URL (PostgreSQL on Railway recommended)"}


@app.get("/api/market-data/refresh-prices/status")
def refresh_prices_status(tickers: str):
    symbols = list(dict.fromkeys(t.strip().upper() for t in tickers.split(",") if t.strip()))
    if not symbols:
        raise HTTPException(422, "At least one ticker is required.")
    if len(symbols) > 500:
        raise HTTPException(422, "Refresh status supports up to 500 tickers.")
    params = {f"t{i}": t for i, t in enumerate(symbols)}
    placeholders = ",".join(f":t{i}" for i in range(len(symbols)))
    with engine.connect() as conn:
        rows = conn.execute(text(
            f"SELECT ticker,status,last_error FROM market_data_sync_queue WHERE ticker IN ({placeholders})"
        ), params).all()
    states = {r[0]: {"status": r[1], "error": r[2]} for r in rows}
    pending = [t for t in symbols if states.get(t, {}).get("status") in ("pending", "in_progress")]
    failed = [t for t in symbols if states.get(t, {}).get("status") == "failed"]
    done = [t for t in symbols if states.get(t, {}).get("status") == "done"]
    cooldown = _provider_cooldown_until()
    cooling_down = cooldown > time.time()
    return {"states": states, "pending": pending, "failed": failed, "done": done,
            "complete": not pending, "cooldown_active": cooling_down,
            "cooldown_until": cooldown if cooling_down else None,
            "request_interval_seconds": int(_MARKET_DATA_REQUEST_INTERVAL_SECONDS),
            "batch_size": _MARKET_DATA_BATCH_SIZE}


@app.get("/api/market-data/latest-prices")
def latest_market_prices(tickers: str):
    symbols = list(dict.fromkeys(t.strip().upper() for t in tickers.split(",") if t.strip()))
    if not symbols:
        raise HTTPException(422, "At least one ticker is required.")
    if len(symbols) > 500:
        raise HTTPException(422, "Latest-price lookup supports up to 500 tickers.")
    params = {f"t{i}": t for i, t in enumerate(symbols)}
    placeholders = ",".join(f":t{i}" for i in range(len(symbols)))
    with engine.connect() as conn:
        daily = conn.execute(text(
            f"""SELECT p.ticker,p.close,p.price_date FROM market_price_cache p
                JOIN (SELECT ticker,MAX(price_date) AS max_date FROM market_price_cache
                      WHERE ticker IN ({placeholders}) GROUP BY ticker) latest
                ON p.ticker=latest.ticker AND p.price_date=latest.max_date"""
        ), params).all()
        intraday = conn.execute(text(
            f"""SELECT ticker,price,quote_timestamp,fetched_at,interval FROM market_quote_cache
                WHERE ticker IN ({placeholders})"""
        ), params).all()
    now = datetime.now(timezone.utc)
    daily_map = {r[0]: {"price": float(r[1]) if r[1] is not None else None,
                        "price_date": r[2], "source": "daily"} for r in daily}
    quote_map = {}
    for r in intraday:
        try:
            fetched = datetime.fromisoformat(str(r[3]).replace("Z", "+00:00"))
            if fetched.tzinfo is None:
                fetched = fetched.replace(tzinfo=timezone.utc)
            stamp = datetime.fromisoformat(str(r[2]).replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            if (now - fetched).total_seconds() <= 18 * 3600 and (now - stamp).total_seconds() <= 18 * 3600:
                quote_map[r[0]] = {"price": float(r[1]), "price_date": r[2],
                                   "fetched_at": r[3], "source": r[4]}
        except Exception:
            continue
    output = {}
    for ticker in symbols:
        output[ticker] = quote_map.get(ticker) or daily_map.get(ticker) or {
            "price": None, "price_date": None, "source": "unavailable"}
    return {"prices": output}

@app.get("/api/strategy/stocks")
def get_strategy_stocks():
    with engine.connect() as conn:
        rows=conn.execute(text("SELECT ticker,added_at,recommendation FROM strategy_selected_stocks ORDER BY added_at DESC")).all()
        output=[]
        for r in rows:
            rec=json.loads(r[2])
            intraday=conn.execute(text("SELECT price,quote_timestamp,fetched_at FROM market_quote_cache WHERE ticker=:t"),{"t":r[0]}).first()
            quote=conn.execute(text("SELECT close,price_date FROM market_price_cache WHERE ticker=:t ORDER BY price_date DESC LIMIT 1"),{"t":r[0]}).first()
            use_intraday=False
            if intraday:
                try:
                    fetched=datetime.fromisoformat(str(intraday[2]).replace("Z","+00:00"))
                    if fetched.tzinfo is None: fetched=fetched.replace(tzinfo=timezone.utc)
                    stamp=datetime.fromisoformat(str(intraday[1]).replace("Z","+00:00"))
                    if stamp.tzinfo is None: stamp=stamp.replace(tzinfo=timezone.utc)
                    now_utc=datetime.now(timezone.utc)
                    use_intraday=(now_utc-fetched).total_seconds() <= 18*3600 and (now_utc-stamp).total_seconds() <= 18*3600
                except Exception: use_intraday=False
            latest_price=float(intraday[0]) if use_intraday else (float(quote[0]) if quote and quote[0] is not None else rec.get("price"))
            price_date=intraday[1] if use_intraday else (quote[1] if quote else rec.get("data_as_of"))
            price_source="15m" if use_intraday else "daily"
            pos=conn.execute(text("SELECT shares,average_cost,first_purchase_at FROM strategy_positions WHERE ticker=:t"),{"t":r[0]}).first()
            trades=conn.execute(text("""SELECT id,shares,price,total_cost,created_at,action,entry,stop,target,score
                FROM strategy_position_trades WHERE ticker=:t ORDER BY id ASC"""),{"t":r[0]}).all()
            trade_items=[{"id":int(t[0]),"shares":float(t[1]),"price":float(t[2]),
                          "total":float(t[3]),"created_at":t[4],"action":t[5],"entry":t[6],"stop":t[7],"target":t[8],"score":t[9]} for t in trades]
            shares=float(pos[0]) if pos else 0.0
            avg=float(pos[1]) if pos else None
            market_value=shares*float(latest_price) if shares and latest_price else 0.0
            cost_basis=shares*avg if shares and avg else 0.0
            pnl=market_value-cost_basis
            output.append({"ticker":r[0],"added_at":r[1],"recommendation":rec,
                           "current_price":round(float(latest_price),2) if latest_price is not None else None,
                           "price_as_of":price_date,"price_source":price_source,"price_fetched_at":intraday[2] if use_intraday else None,"shares_owned":shares,"average_purchase_price":round(avg,2) if avg is not None else None,
                           "cost_basis":round(cost_basis,2),"market_value":round(market_value,2),
                           "unrealized_pnl":round(pnl,2),"unrealized_pnl_pct":round(pnl/cost_basis*100,2) if cost_basis else None,
                           "first_purchase_at":pos[2] if pos else None,
                           "trades":trade_items})
    return {"stocks":output}

@app.post("/api/strategy/stocks")
def add_strategy_stock(payload:dict[str,Any]):
    ticker=str(payload.get("ticker","")).strip().upper()
    recommendation=payload.get("recommendation") or {}
    if not ticker or len(ticker)>20: raise HTTPException(422,"A valid ticker is required.")
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO strategy_selected_stocks(ticker,added_at,recommendation) VALUES (:t,:d,:r) ON CONFLICT(ticker) DO UPDATE SET recommendation=excluded.recommendation"),{"t":ticker,"d":datetime.now(timezone.utc).isoformat(),"r":json.dumps(recommendation)})
    return get_strategy_stocks()

@app.post("/api/strategy/stocks/{ticker}/recommendation")
def update_strategy_recommendation(ticker: str, payload: dict[str, Any]):
    ticker = ticker.strip().upper()
    recommendation = payload.get("recommendation") or {}
    if str(recommendation.get("ticker", "")).upper() != ticker:
        raise HTTPException(422, "Recommendation ticker does not match the selected stock.")
    with engine.begin() as conn:
        row = conn.execute(text("SELECT recommendation FROM strategy_selected_stocks WHERE ticker=:t"), {"t": ticker}).first()
        if not row:
            raise HTTPException(404, "Stock is not in My Strategy.")
        current = json.loads(row[0] or "{}")
        history = list(current.get("level_history") or [])
        history.append({
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "entry": current.get("entry"), "stop": current.get("stop"),
            "target": current.get("target"), "score": current.get("score"),
            "data_as_of": current.get("data_as_of")
        })
        updated = dict(recommendation)
        updated["level_history"] = history[-20:]
        updated["recommendation_updated_at"] = datetime.now(timezone.utc).isoformat()
        conn.execute(text("UPDATE strategy_selected_stocks SET recommendation=:r WHERE ticker=:t"),
                     {"r": json.dumps(updated), "t": ticker})
    return get_strategy_stocks()

@app.delete("/api/strategy/stocks/{ticker}")
def remove_strategy_stock(ticker:str):
    with engine.begin() as conn: conn.execute(text("DELETE FROM strategy_selected_stocks WHERE ticker=:t"),{"t":ticker.upper()})
    return get_strategy_stocks()

@app.post("/api/strategy/purchase")
def record_strategy_purchase(payload:dict[str,Any]):
    ticker=str(payload.get("ticker","")).strip().upper()
    try:
        shares=float(payload.get("shares",0)); price=round(float(payload.get("price",0)),4)
    except (TypeError,ValueError): raise HTTPException(422,"Enter valid shares and purchase price.")
    if not ticker or not math.isfinite(shares) or shares<=0 or not float(shares).is_integer() or not math.isfinite(price) or price<=0:
        raise HTTPException(422,"Ticker and purchase price must be valid; share quantity must be a positive whole number.")
    if shares>1000000: raise HTTPException(422,"Share quantity is too large.")
    amount=round(shares*price,2); now=datetime.now(timezone.utc).isoformat()
    with engine.begin() as conn:
        state=conn.execute(text("SELECT total_cash,reserved_cash FROM strategy_cash_state WHERE id=1")).first()
        total,reserved=(float(state[0]),float(state[1])) if state else (10000.0,0.0)
        available=total-reserved
        if amount>available+0.001: raise HTTPException(400,f"Purchase costs {amount:.2f}, but only {available:.2f} is available.")
        pos=conn.execute(text("SELECT shares,average_cost,first_purchase_at FROM strategy_positions WHERE ticker=:t"),{"t":ticker}).first()
        old_shares,old_avg=(float(pos[0]),float(pos[1])) if pos else (0.0,0.0)
        new_shares=old_shares+shares; new_avg=((old_shares*old_avg)+(shares*price))/new_shares
        if pos:
            conn.execute(text("UPDATE strategy_positions SET shares=:s,average_cost=:a,updated_at=:d WHERE ticker=:t"),{"s":new_shares,"a":new_avg,"d":now,"t":ticker})
        else:
            conn.execute(text("INSERT INTO strategy_positions(ticker,shares,average_cost,first_purchase_at,updated_at) VALUES (:t,:s,:a,:d,:d)"),{"t":ticker,"s":new_shares,"a":new_avg,"d":now})
        conn.execute(text("UPDATE strategy_cash_state SET total_cash=:t,updated_at=:d WHERE id=1"),{"t":round(total-amount,2),"d":now})
        tid=int(conn.execute(text("SELECT COALESCE(MAX(id),0)+1 FROM strategy_position_trades")).scalar())
        conn.execute(text("INSERT INTO strategy_position_trades(id,ticker,shares,price,total_cost,created_at) VALUES (:i,:t,:s,:p,:c,:d)"),{"i":tid,"t":ticker,"s":shares,"p":price,"c":amount,"d":now})
        cash_id=int(conn.execute(text("SELECT COALESCE(MAX(id),0)+1 FROM strategy_cash_transactions")).scalar())
        conn.execute(text("INSERT INTO strategy_cash_transactions(id,action,amount,note,created_at,total_after,reserved_after) VALUES (:i,'purchase',:a,:n,:d,:t,:r)"),{"i":cash_id,"a":amount,"n":f"Purchase {shares:g} {ticker} @ ${price:.4f}","d":now,"t":round(total-amount,2),"r":reserved})
    return {"stocks":get_strategy_stocks()["stocks"],"cash":get_strategy_cash()}

@app.post("/api/strategy/sale")
def record_strategy_sale(payload:dict[str,Any]):
    ticker=str(payload.get("ticker","")).strip().upper()
    try:
        shares=float(payload.get("shares",0)); price=round(float(payload.get("price",0)),4)
    except (TypeError,ValueError): raise HTTPException(422,"Enter valid shares and sale price.")
    if not ticker or shares<=0 or not shares.is_integer() or price<=0 or not math.isfinite(shares+price):
        raise HTTPException(422,"Enter a valid ticker, positive whole-share quantity, and sale price.")
    now=datetime.now(timezone.utc).isoformat(); proceeds=round(shares*price,2)
    with engine.begin() as conn:
        pos=conn.execute(text("SELECT shares,average_cost,first_purchase_at FROM strategy_positions WHERE ticker=:t"),{"t":ticker}).first()
        owned=float(pos[0]) if pos else 0.0
        if shares>owned+0.0001: raise HTTPException(400,f"You own {owned:g} shares of {ticker}; cannot sell {shares:g}.")
        new_shares=round(owned-shares,8); avg=float(pos[1])
        if new_shares<=0.000001: conn.execute(text("DELETE FROM strategy_positions WHERE ticker=:t"),{"t":ticker})
        else: conn.execute(text("UPDATE strategy_positions SET shares=:s,updated_at=:d WHERE ticker=:t"),{"s":new_shares,"d":now,"t":ticker})
        state=conn.execute(text("SELECT total_cash,reserved_cash FROM strategy_cash_state WHERE id=1")).first(); total,reserved=float(state[0]),float(state[1])
        conn.execute(text("UPDATE strategy_cash_state SET total_cash=:t,updated_at=:d WHERE id=1"),{"t":round(total+proceeds,2),"d":now})
        tid=int(conn.execute(text("SELECT COALESCE(MAX(id),0)+1 FROM strategy_position_trades")).scalar())
        conn.execute(text("INSERT INTO strategy_position_trades(id,ticker,shares,price,total_cost,created_at,action) VALUES (:i,:t,:s,:p,:c,:d,'sale')"),{"i":tid,"t":ticker,"s":shares,"p":price,"c":proceeds,"d":now})
        cid=int(conn.execute(text("SELECT COALESCE(MAX(id),0)+1 FROM strategy_cash_transactions")).scalar())
        conn.execute(text("INSERT INTO strategy_cash_transactions(id,action,amount,note,created_at,total_after,reserved_after) VALUES (:i,'deposit',:a,:n,:d,:t,:r)"),{"i":cid,"a":proceeds,"n":f"Sale {shares:g} {ticker} @ ${price:.4f}","d":now,"t":round(total+proceeds,2),"r":reserved})
    return {"stocks":get_strategy_stocks()["stocks"],"cash":get_strategy_cash()}

@app.post("/api/strategy/purchase/{trade_id}/undo")
def undo_strategy_purchase(trade_id:int):
    now=datetime.now(timezone.utc).isoformat()
    with engine.begin() as conn:
        trade=conn.execute(text("SELECT ticker,shares,price,total_cost,action FROM strategy_position_trades WHERE id=:i"),{"i":trade_id}).first()
        if not trade or trade[4]!="purchase": raise HTTPException(404,"Purchase record not found.")
        ticker,qty,price,cost=trade[0],float(trade[1]),float(trade[2]),float(trade[3])
        later_sales=conn.execute(text("SELECT COALESCE(SUM(shares),0) FROM strategy_position_trades WHERE ticker=:t AND action='sale' AND id>:i"),{"t":ticker,"i":trade_id}).scalar() or 0
        if float(later_sales)>0: raise HTTPException(400,"This purchase has subsequent sales. Record a correcting transaction instead of deleting its history.")
        pos=conn.execute(text("SELECT shares,average_cost,first_purchase_at FROM strategy_positions WHERE ticker=:t"),{"t":ticker}).first()
        if not pos or float(pos[0])+0.0001<qty: raise HTTPException(400,"Purchase cannot be removed because later activity depends on it.")
        remain=round(float(pos[0])-qty,8)
        # Rebuild weighted average from remaining purchase records, excluding the removed trade.
        buys=conn.execute(text("SELECT shares,price FROM strategy_position_trades WHERE ticker=:t AND action='purchase' AND id<>:i"),{"t":ticker,"i":trade_id}).all()
        total_qty=sum(float(b[0]) for b in buys); total_cost=sum(float(b[0])*float(b[1]) for b in buys)
        if remain<=0.000001: conn.execute(text("DELETE FROM strategy_positions WHERE ticker=:t"),{"t":ticker})
        else: conn.execute(text("UPDATE strategy_positions SET shares=:s,average_cost=:a,updated_at=:d WHERE ticker=:t"),{"s":remain,"a":total_cost/total_qty if total_qty else float(pos[1]),"d":now,"t":ticker})
        state=conn.execute(text("SELECT total_cash,reserved_cash FROM strategy_cash_state WHERE id=1")).first(); total,reserved=float(state[0]),float(state[1])
        conn.execute(text("UPDATE strategy_cash_state SET total_cash=:t,updated_at=:d WHERE id=1"),{"t":round(total+cost,2),"d":now})
        conn.execute(text("DELETE FROM strategy_position_trades WHERE id=:i"),{"i":trade_id})
        cid=int(conn.execute(text("SELECT COALESCE(MAX(id),0)+1 FROM strategy_cash_transactions")).scalar())
        conn.execute(text("INSERT INTO strategy_cash_transactions(id,action,amount,note,created_at,total_after,reserved_after) VALUES (:i,'deposit',:a,:n,:d,:t,:r)"),{"i":cid,"a":cost,"n":f"Undo purchase {qty:g} {ticker} @ ${price:.4f}","d":now,"t":round(total+cost,2),"r":reserved})
    return {"stocks":get_strategy_stocks()["stocks"],"cash":get_strategy_cash()}

@app.get("/api/strategy/trades/{ticker}")
def get_strategy_trades(ticker:str):
    with engine.connect() as conn:
        rows=conn.execute(text("SELECT id,shares,price,total_cost,created_at,action FROM strategy_position_trades WHERE ticker=:t ORDER BY id DESC"),{"t":ticker.upper()}).all()
    return {"trades":[{"id":int(r[0]),"shares":float(r[1]),"price":float(r[2]),"total":float(r[3]),"created_at":r[4],"action":r[5]} for r in rows]}

def capture_account_value_snapshot(force:bool=False):
    # Performance is investment P/L only: unrealized mark-to-market plus realized sale P/L.
    # Cash is part of total account value, never treated as a loss or negative investment.
    with engine.connect() as conn:
        cash_state = conn.execute(text("SELECT total_cash FROM strategy_cash_state WHERE id=1")).first()
        last = conn.execute(text("SELECT captured_at FROM account_value_snapshots ORDER BY id DESC LIMIT 1")).first()
        trades = conn.execute(text("SELECT ticker,shares,price,action FROM strategy_position_trades ORDER BY id ASC")).all()
    cash_value = float(cash_state[0]) if cash_state else 10000.0
    now_dt = datetime.now(timezone.utc)
    if last and not force:
        try:
            last_dt = datetime.fromisoformat(str(last[0]).replace("Z", "+00:00"))
            if last_dt.tzinfo is None: last_dt = last_dt.replace(tzinfo=timezone.utc)
            if (now_dt-last_dt).total_seconds() < 300: return
        except Exception: pass

    # Realized P/L uses the app's weighted-average cost basis at each sale.
    holdings = {}
    realized_pnl = 0.0
    for ticker, shares, price, action in trades:
        qty, px = float(shares or 0), float(price or 0)
        state = holdings.setdefault(ticker, {"shares": 0.0, "cost": 0.0})
        if action == "sale":
            avg_cost = state["cost"] / state["shares"] if state["shares"] > 0 else 0.0
            realized_pnl += (px - avg_cost) * qty
            state["shares"] = max(0.0, state["shares"] - qty)
            state["cost"] = state["shares"] * avg_cost
        else:
            state["shares"] += qty
            state["cost"] += qty * px

    holdings_value = 0.0
    unrealized_pnl = 0.0
    try:
        for stock in get_strategy_stocks().get("stocks", []):
            price = stock.get("current_price")
            shares = float(stock.get("shares_owned") or 0)
            if price is not None and shares > 0:
                holdings_value += shares * float(price)
            unrealized_pnl += float(stock.get("unrealized_pnl") or 0)
    except Exception as exc:
        logging.info("Account snapshot holdings valuation skipped: %s", exc)
    total_value = cash_value + holdings_value
    total_pnl = unrealized_pnl + realized_pnl
    captured = now_dt.isoformat()
    with engine.begin() as conn:
        snapshot_id = int(conn.execute(text("SELECT COALESCE(MAX(id),0)+1 FROM account_value_snapshots")).scalar() or 1)
        conn.execute(text("INSERT INTO account_value_snapshots(id,captured_at,cash_value,holdings_value,total_value,contributed_capital,profit_loss,realized_pnl,unrealized_pnl) VALUES (:i,:d,:c,:h,:t,:k,:p,:r,:u)"),
                     {"i":snapshot_id,"d":captured,"c":round(cash_value,2),"h":round(holdings_value,2),"t":round(total_value,2),"k":0.0,"p":round(total_pnl,2),"r":round(realized_pnl,2),"u":round(unrealized_pnl,2)})

@app.get("/api/cash")
def get_strategy_cash():
    capture_account_value_snapshot()
    with engine.connect() as conn:
        state = conn.execute(text("SELECT total_cash,reserved_cash,updated_at FROM strategy_cash_state WHERE id=1")).first()
        rows = conn.execute(text("SELECT id,action,amount,note,created_at,total_after,reserved_after FROM strategy_cash_transactions ORDER BY id DESC LIMIT 100")).all()
        history = conn.execute(text("SELECT captured_at,cash_value,holdings_value,total_value,contributed_capital,profit_loss,realized_pnl,unrealized_pnl FROM account_value_snapshots ORDER BY captured_at ASC LIMIT 2000")).all()
        trades = conn.execute(text("SELECT ticker,shares,price,action FROM strategy_position_trades ORDER BY id ASC")).all()
    total = float(state[0]) if state else 10000.0
    reserved = float(state[1]) if state else 0.0
    realized_pnl = 0.0
    ledger_positions = {}
    for ticker, shares, price, action in trades:
        qty, px = float(shares or 0), float(price or 0)
        st = ledger_positions.setdefault(ticker, {"shares": 0.0, "cost": 0.0})
        if action == "sale":
            avg_cost = st["cost"] / st["shares"] if st["shares"] > 0 else 0.0
            realized_pnl += (px - avg_cost) * qty
            st["shares"] = max(0.0, st["shares"] - qty)
            st["cost"] = st["shares"] * avg_cost
        else:
            st["shares"] += qty
            st["cost"] += qty * px
    unrealized_pnl = sum(float(x.get("unrealized_pnl") or 0) for x in get_strategy_stocks().get("stocks", []))
    return {"realized_pnl":round(realized_pnl,2),"unrealized_pnl":round(unrealized_pnl,2),"total_pnl":round(realized_pnl+unrealized_pnl,2),"total_cash":round(total,2),"reserved_cash":round(reserved,2),"available_cash":round(total-reserved,2),"updated_at":state[2] if state else None,
            "history":[{"date":r[0],"cash":float(r[1]),"holdings":float(r[2]),"total_value":float(r[3]),"contributed_capital":float(r[4]),"profit_loss":float(r[5]),"total_pnl":float(r[5]),"realized_pnl":float(r[6]),"unrealized_pnl":float(r[7])} for r in history],
            "transactions":[{"id":r[0],"action":r[1],"amount":r[2],"note":r[3],"created_at":r[4],"total_after":r[5],"reserved_after":r[6]} for r in rows]}

@app.post("/api/cash/transaction")
def cash_transaction(payload:dict[str,Any]):
    action=str(payload.get("action","")).lower().strip()
    try: amount=round(float(payload.get("amount",0)),2)
    except (TypeError,ValueError): raise HTTPException(422,"Enter a valid amount.")
    note=str(payload.get("note", ""))[:240]
    if action not in {"deposit","withdrawal","reserve","release"}: raise HTTPException(422,"Action must be deposit, withdrawal, reserve, or release.")
    if not math.isfinite(amount) or amount<=0: raise HTTPException(422,"Amount must be greater than zero.")
    now=datetime.now(timezone.utc).isoformat()
    with engine.begin() as conn:
        state=conn.execute(text("SELECT total_cash,reserved_cash FROM strategy_cash_state WHERE id=1")).first()
        total,reserved=(float(state[0]),float(state[1])) if state else (10000.0,0.0)
        if action=="deposit": total+=amount
        elif action=="withdrawal":
            if amount>total-reserved+0.001: raise HTTPException(400,"Withdrawal exceeds available cash. Release reserves first if appropriate.")
            total-=amount
        elif action=="reserve":
            if amount>total-reserved+0.001: raise HTTPException(400,"Reserve exceeds available cash.")
            reserved+=amount
        elif action=="release":
            if amount>reserved+0.001: raise HTTPException(400,"Release exceeds reserved cash.")
            reserved-=amount
        conn.execute(text("UPDATE strategy_cash_state SET total_cash=:t,reserved_cash=:r,updated_at=:d WHERE id=1"),{"t":round(total,2),"r":round(reserved,2),"d":now})
        tid=int(conn.execute(text("SELECT COALESCE(MAX(id),0)+1 FROM strategy_cash_transactions")).scalar())
        conn.execute(text("INSERT INTO strategy_cash_transactions(id,action,amount,note,created_at,total_after,reserved_after) VALUES (:i,:a,:v,:n,:d,:t,:r)"),{"i":tid,"a":action,"v":amount,"n":note,"d":now,"t":round(total,2),"r":round(reserved,2)})
    return get_strategy_cash()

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
    # Preserve configured total strategy capital for risk and concentration
    # calculations. Ledger cash is passed separately as the spendable limit.
    with engine.connect() as conn:
        cash_state=conn.execute(text("SELECT total_cash,reserved_cash FROM strategy_cash_state WHERE id=1")).first()
    strategy["available_cash"] = (max(0.0, round(float(cash_state[0])-float(cash_state[1]),2))
                                   if cash_state else float(strategy["capital"]))
    if strategy["available_cash"] <= 0:
        raise HTTPException(400,"No available cash to allocate. Add cash or release a reserve first.")
    result=run_screen(strategy, force_refresh=bool(payload.get("force_refresh", False)))
    version,_=current_strategy()
    with engine.begin() as conn:
        next_id = int(conn.execute(text("SELECT COALESCE(MAX(id),0)+1 FROM screen_runs")).scalar())
        screen_created = datetime.now(timezone.utc).isoformat()
        conn.execute(text("INSERT INTO screen_runs(id,strategy_version,created_at,results) VALUES (:id,:v,:d,:r)"),
                     {"id":next_id,"v":version,"d":screen_created,"r":json.dumps(result)})
        # Persist the exact recommendation snapshot so future outcomes can be
        # evaluated against the price and factors known at the signal date.
        candidates = result.get("primary", []) + result.get("alternates", []) + result.get("speculative", [])
        effective_weights = result.get("effective_weights") or strategy.get("weights", {})
        regime_label = (result.get("market_regime") or {}).get("regime", "unknown")
        for candidate in candidates:
            ticker = str(candidate.get("ticker", "")).upper()
            price = candidate.get("price")
            as_of = str(candidate.get("data_as_of") or screen_created)[:10]
            if not ticker or not price or float(price) <= 0:
                continue
            snap_id = int(conn.execute(text("SELECT COALESCE(MAX(id),0)+1 FROM prediction_snapshots")).scalar())
            conn.execute(text("""INSERT INTO prediction_snapshots
                (id,screen_run_id,ticker,signal_date,entry_price,score,factors,weights,regime,strategy_version,created_at)
                SELECT :id,:run,:ticker,:date,:price,:score,:factors,:weights,:regime,:version,:created
                WHERE NOT EXISTS (SELECT 1 FROM prediction_snapshots
                    WHERE ticker=:ticker AND signal_date=:date AND score=:score AND weights=:weights)
                ON CONFLICT(screen_run_id,ticker) DO NOTHING"""),
                {"id":snap_id,"run":next_id,"ticker":ticker,"date":as_of,"price":float(price),
                 "score":float(candidate.get("score",0)),"factors":json.dumps(candidate.get("factors",{})),
                 "weights":json.dumps(effective_weights),"regime":regime_label,"version":version,"created":screen_created})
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

@app.get("/api/learning/analytics")
def learning_analytics():
    """Evaluate saved recommendation snapshots against later cached closes."""
    horizons = [21, 42, 63]
    with engine.connect() as conn:
        rows = conn.execute(text("""SELECT id,ticker,signal_date,entry_price,score,factors,weights,regime,created_at
            FROM prediction_snapshots ORDER BY id DESC LIMIT 5000""")).all()
    outcomes = []
    tickers = list(dict.fromkeys(str(row[1]) for row in rows))
    price_map = {}
    if tickers:
        params = {f"t{i}": ticker for i, ticker in enumerate(tickers)}
        placeholders = ",".join(f":t{i}" for i in range(len(tickers)))
        with engine.connect() as conn:
            price_rows = conn.execute(text(f"""SELECT ticker,price_date,close FROM market_price_cache
                WHERE ticker IN ({placeholders}) ORDER BY ticker,price_date ASC"""), params).all()
        for ticker, day, close in price_rows:
            price_map.setdefault(ticker, []).append((str(day), float(close)))
    for row in rows:
        try:
            signal = str(row[2])[:10]
            future = [(day, close) for day, close in price_map.get(row[1], []) if day > signal][:90]
            item = {"id":row[0],"ticker":row[1],"signal_date":signal,"entry_price":float(row[3]),
                    "score":float(row[4]),"factors":json.loads(row[5] or "{}"),"weights":json.loads(row[6] or "{}"),
                    "regime":row[7],"created_at":row[8],"returns":{}}
            for horizon in horizons:
                if len(future) >= horizon:
                    close = float(future[horizon-1][1])
                    item["returns"][str(horizon)] = round((close / float(row[3]) - 1) * 100, 2)
                else:
                    item["returns"][str(horizon)] = None
            outcomes.append(item)
        except Exception:
            continue
    summary = {}
    for horizon in horizons:
        mature = [x for x in outcomes if x["returns"][str(horizon)] is not None]
        summary[str(horizon)] = {
            "sample_size":len(mature),
            "average_return_pct":round(sum(x["returns"][str(horizon)] for x in mature)/len(mature),2) if mature else None,
            "win_rate_pct":round(sum(x["returns"][str(horizon)]>0 for x in mature)/len(mature)*100,1) if mature else None,
            "average_spy_relative_pct":None
        }
    buckets = []
    for low, high in [(0,49.99),(50,59.99),(60,69.99),(70,79.99),(80,89.99),(90,100)]:
        sample = [x for x in outcomes if low <= x["score"] <= high and x["returns"]["42"] is not None]
        buckets.append({"range":f"{int(low)}–{int(high)}","count":len(sample),
            "average_return_42d_pct":round(sum(x["returns"]["42"] for x in sample)/len(sample),2) if sample else None,
            "win_rate_42d_pct":round(sum(x["returns"]["42"]>0 for x in sample)/len(sample)*100,1) if sample else None})
    return {"snapshots":len(outcomes),"mature_21d":summary["21"]["sample_size"],
        "mature_42d":summary["42"]["sample_size"],"mature_63d":summary["63"]["sample_size"],
        "horizons":summary,"score_buckets":buckets,"recent":outcomes[:30],
        "method":"Forward close-to-close returns from the saved signal price, using the 21st, 42nd and 63rd subsequent cached trading sessions.",
        "warnings":["Only recommendations generated after prediction tracking was installed are included.",
            "Outcomes are incomplete until the full horizon has elapsed and the corresponding market history is cached.",
            "This is an observational diagnostic, not a causal proof that the score predicts returns.",
            "The current implementation does not yet calculate benchmark-relative returns or model execution costs."]}


@app.post("/api/strategy/optimize")
def optimize_strategy(payload: dict[str, Any]):
    """Optimize weights on earlier folds, then report a separate later holdout."""
    try:
        strategy = StrategyPayload(**payload.get("strategy", {})).model_dump()
    except Exception as exc:
        raise HTTPException(422, str(exc))
    tickers = strategy["universe"][:60]
    histories, data_status = fetch_market_histories(list(dict.fromkeys(["SPY"] + tickers)), period="2y", min_observations=170)
    spy = histories.get("SPY")
    if spy is None or len(spy["Close"].dropna()) < 170:
        raise HTTPException(502, "Optimization needs at least 170 saved daily SPY observations. Let the market-data queue finish, then retry.")
    spy_close = spy["Close"].dropna()
    dates = spy_close.index
    profiles = []
    for momentum in range(0, 101, 10):
        for relative in range(0, 101 - momentum, 10):
            for risk in range(0, 101 - momentum - relative, 10):
                profiles.append({"momentum":momentum,"relative_strength":relative,"quality":0,"valuation":0,
                                 "risk":risk,"liquidity":100-momentum-relative-risk})
    folds = []
    for idx in range(126, len(dates)-21, 21):
        signal, forward = dates[idx], dates[idx+21]
        benchmark = pct_change(float(spy_close.loc[signal]), float(spy_close.iloc[max(0,idx-60)]))
        rows = []
        for ticker in tickers:
            hist = histories.get(ticker)
            if hist is None: continue
            hist = hist.loc[:signal]
            try:
                if len(hist)<80: continue
                c = score_candidate(ticker,hist,{},strategy,benchmark)
                if c["price"]<strategy["min_price"] or c["_avg_volume"]<strategy["min_avg_volume"] or c["_atr_pct"]>strategy["max_atr_pct"]: continue
                close = histories[ticker]["Close"].dropna()
                if signal in close.index and forward in close.index:
                    rows.append((c,float(close.loc[forward]/close.loc[signal]-1)))
            except Exception: continue
        if rows: folds.append(rows)
    if len(folds)<6:
        raise HTTPException(502,"Not enough complete historical periods. At least six valid 21-session folds are required for training plus holdout.")
    split = max(4, int(len(folds)*0.70))
    split = min(split, len(folds)-2)
    train_folds, holdout_folds = folds[:split], folds[split:]
    results=[]
    for weights in profiles:
        period_returns=[]
        for fold in train_folds:
            ranked=[]
            for c,fwd in fold:
                score=sum(c["factors"][k]*weights[k]/100 for k in FACTORS)
                if score>=strategy["min_score"]: ranked.append((score,fwd))
            ranked.sort(key=lambda x:x[0],reverse=True)
            picks=ranked[:strategy["primary_count"]]
            if picks: period_returns.append(sum(x[1] for x in picks)/len(picks))
        if len(period_returns)<4: continue
        metrics=portfolio_metrics(period_returns)
        objective=((metrics["annualized_return_pct"] or -100)-abs(metrics["max_drawdown_pct"] or 0)*0.65
                   +((metrics["win_rate_pct"] or 0)-50)*0.10+(metrics["sharpe"] or 0)*1.5)
        results.append({"weights":weights,"metrics":metrics,"objective_score":round(objective,3),"valid_periods":len(period_returns)})
    if not results: raise HTTPException(502,"No scoring profile had enough valid training periods.")
    results.sort(key=lambda x:x["objective_score"],reverse=True)
    best=results[0]; w=best["weights"]
    holdout_returns=[]
    for fold in holdout_folds:
        ranked=[]
        for c,fwd in fold:
            score=sum(c["factors"][k]*w[k]/100 for k in FACTORS)
            if score>=strategy["min_score"]: ranked.append((score,fwd))
        ranked.sort(key=lambda x:x[0],reverse=True)
        picks=ranked[:strategy["primary_count"]]
        if picks: holdout_returns.append(sum(x[1] for x in picks)/len(picks))
    holdout_metrics=portfolio_metrics(holdout_returns)
    baseline_returns=[]
    for fold in holdout_folds:
        ranked=[]
        for c,fwd in fold:
            score=sum(c["factors"][k]*strategy["weights"][k]/100 for k in FACTORS)
            if score>=strategy["min_score"]: ranked.append((score,fwd))
        ranked.sort(key=lambda x:x[0],reverse=True)
        picks=ranked[:strategy["primary_count"]]
        if picks: baseline_returns.append(sum(x[1] for x in picks)/len(picks))
    baseline_metrics=portfolio_metrics(baseline_returns)
    return {"profile_name":"Atlas train/holdout optimizer","weights":w,"objective_score":best["objective_score"],
        "metrics":best["metrics"],"valid_periods":best["valid_periods"],"profiles_tested":len(profiles),"profiles_scored":len(results),
        "training_periods":len(train_folds),"holdout_periods":len(holdout_folds),
        "holdout_metrics":holdout_metrics,"baseline_holdout_metrics":baseline_metrics,
        "holdout_improved":(holdout_metrics["total_return_pct"] or -999) > (baseline_metrics["total_return_pct"] or -999),
        "search_method":"286 weight profiles optimized on the earlier 70% of non-overlapping 21-session folds; the later 30% is held out and never used to select the winning profile.",
        "explanation":[f"Momentum {w['momentum']}%: weight recent price-trend strength.",
            f"Relative strength {w['relative_strength']}%: reward outperformance versus SPY.",
            f"Risk {w['risk']}%: penalize realized volatility and ATR expansion.",
            f"Liquidity {w['liquidity']}%: favor stronger trading volume.",
            "Quality and valuation remain at 0% because Atlas has no dependable fundamentals feed."],
        "caveats":["The holdout is a more honest check, but it is still a small historical sample and may not represent future market conditions.",
            "The training metrics are selection-biased; judge the candidate profile primarily by the separate holdout comparison.",
            "Simulation uses daily close-to-close equal-weight returns and excludes trading costs, slippage, taxes and stop execution.",
            "A historical winner is not proof of future edge; prefer stable results across different market conditions."],
        "data_warnings":data_status["warnings"],"as_of":datetime.now(timezone.utc).isoformat()}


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
        adaptive_weights = weights_for_regime(regime["regime"], strategy.get("weights"))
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

@app.post("/api/strategy/optimize")
def optimize_strategy(payload: dict[str, Any]):
    """Search a 286-profile scoring grid using rolling historical folds."""
    try:
        strategy = StrategyPayload(**payload.get("strategy", {})).model_dump()
    except Exception as exc:
        raise HTTPException(422, str(exc))
    tickers = strategy["universe"][:60]
    histories, data_status = fetch_market_histories(list(dict.fromkeys(["SPY"] + tickers)), period="2y", min_observations=170)
    spy = histories.get("SPY")
    if spy is None or len(spy["Close"].dropna()) < 170:
        raise HTTPException(502, "Optimization needs at least 170 saved daily SPY observations. Let the market-data queue finish, then retry.")
    spy_close = spy["Close"].dropna()
    dates = spy_close.index
    profiles = []
    for momentum in range(0, 101, 10):
        for relative in range(0, 101 - momentum, 10):
            for risk in range(0, 101 - momentum - relative, 10):
                profiles.append({"momentum":momentum,"relative_strength":relative,"quality":0,"valuation":0,
                                 "risk":risk,"liquidity":100-momentum-relative-risk})
    folds = []
    for idx in range(126, len(dates)-21, 21):
        signal, forward = dates[idx], dates[idx+21]
        benchmark = pct_change(float(spy_close.loc[signal]), float(spy_close.iloc[max(0,idx-60)]))
        rows = []
        for ticker in tickers:
            hist = histories.get(ticker)
            if hist is None: continue
            hist = hist.loc[:signal]
            try:
                if len(hist)<80: continue
                base = dict(strategy); base["weights"] = profiles[0]
                c = score_candidate(ticker,hist,{},base,benchmark)
                if c["price"]<strategy["min_price"] or c["_avg_volume"]<strategy["min_avg_volume"] or c["_atr_pct"]>strategy["max_atr_pct"]: continue
                close = histories[ticker]["Close"].dropna()
                if signal in close.index and forward in close.index:
                    rows.append((c,float(close.loc[forward]/close.loc[signal]-1)))
            except Exception: continue
        if rows: folds.append(rows)
    if len(folds)<4:
        raise HTTPException(502,"Not enough complete historical periods to optimize weights; at least four are required.")
    results=[]
    for weights in profiles:
        period_returns=[]
        for fold in folds:
            ranked=[]
            for c,fwd in fold:
                score=sum(c["factors"][k]*weights[k]/100 for k in FACTORS)
                if score>=strategy["min_score"]: ranked.append((score,fwd))
            ranked.sort(key=lambda x:x[0],reverse=True)
            picks=ranked[:strategy["primary_count"]]
            if picks: period_returns.append(sum(x[1] for x in picks)/len(picks))
        if len(period_returns)<4: continue
        metrics=portfolio_metrics(period_returns)
        objective=((metrics["annualized_return_pct"] or -100)-abs(metrics["max_drawdown_pct"] or 0)*0.65
                   +((metrics["win_rate_pct"] or 0)-50)*0.10+(metrics["sharpe"] or 0)*1.5)
        results.append({"weights":weights,"metrics":metrics,"objective_score":round(objective,3),"valid_periods":len(period_returns)})
    if not results: raise HTTPException(502,"No scoring profile had enough valid historical periods.")
    results.sort(key=lambda x:x["objective_score"],reverse=True)
    best=results[0]; w=best["weights"]
    return {"profile_name":"Atlas historical optimizer","weights":w,"objective_score":best["objective_score"],
        "metrics":best["metrics"],"valid_periods":best["valid_periods"],"profiles_tested":len(profiles),"profiles_scored":len(results),
        "search_method":"286 combinations in 10-percentage-point increments across momentum, relative strength, risk and liquidity; 126-session warm-up and 21-session forward windows.",
        "explanation":[f"Momentum {w['momentum']}%: weight recent price-trend strength.",
            f"Relative strength {w['relative_strength']}%: reward outperformance versus SPY.",
            f"Risk {w['risk']}%: penalize realized volatility and ATR expansion.",
            f"Liquidity {w['liquidity']}%: favor stronger trading volume.",
            "Quality and valuation remain at 0% because Atlas has no dependable fundamentals feed."],
        "caveats":["The best profile is selected using the same historical folds being summarized, so metrics are selection-biased, not an independent holdout.",
            "Simulation uses daily close-to-close equal-weight returns and excludes trading costs, slippage, taxes and stop execution.",
            "A historical winner is not proof of future edge; prefer stable results across different market conditions."],
        "data_warnings":data_status["warnings"],"as_of":datetime.now(timezone.utc).isoformat()}



@app.post("/api/backtest")
def backtest(payload:dict[str,Any]):
    """Portfolio-level historical simulation using point-in-time price-only factors.

    Signals are formed after each daily close and executed at the next available
    close. Stops/targets are checked against daily OHLC; when both are touched
    on one bar, the conservative stop-first assumption is used.
    """
    try:
        strategy=StrategyPayload(**payload.get("strategy",{})).model_dump()
    except Exception as e:
        raise HTTPException(422,str(e))
    period=str(payload.get("period","2y")).lower()
    if period not in {"1y","2y","3y","5y"}:
        raise HTTPException(422,"Period must be 1y, 2y, 3y, or 5y.")
    benchmark=str(payload.get("benchmark","SPY")).upper()
    if benchmark not in {"SPY","QQQ","NONE"}:
        raise HTTPException(422,"Benchmark must be SPY, QQQ, or none.")
    capital=float(payload.get("starting_capital",5000))
    stop_atr=float(payload.get("stop_atr",1.5))
    target_r=float(payload.get("target_r",2.0))
    rebalance_days=int(payload.get("rebalance_days",5))
    min_score_override=float(payload.get("min_score",strategy["min_score"]))
    min_hold_days=int(payload.get("min_hold_days",0))
    slippage_bps=float(payload.get("slippage_bps",10.0))
    commission_per_share=float(payload.get("commission_per_share",0.0))
    if not (0<=slippage_bps<=100 and 0<=commission_per_share<=1):
        raise HTTPException(422,"Execution costs must be between 0–100 bps slippage and $0–$1 commission per share.")
    if not (0.5<=stop_atr<=5 and 0.5<=target_r<=5 and 1<=rebalance_days<=30 and 0<=min_hold_days<=60):
        raise HTTPException(422,"Experiment parameters are outside supported ranges.")
    if not math.isfinite(capital) or capital<100 or capital>100000000:
        raise HTTPException(422,"Starting capital must be between $100 and $100,000,000.")
    tickers=strategy["universe"][:100]
    symbols=list(dict.fromkeys(tickers+([] if benchmark=="NONE" else [benchmark])))
    histories,data_status=fetch_market_histories(symbols,period=period,min_observations=100)
    warnings=list(data_status.get("warnings",[]))
    import pandas as pd
    import numpy as np
    frames={}
    for ticker in symbols:
        h=histories.get(ticker)
        if h is None or len(h)<100: continue
        try:
            f=h.copy()
            f.columns=[str(c).title() for c in f.columns]
            if "Close" not in f: continue
            for col in ("Open","High","Low","Close","Volume"):
                if col not in f: f[col]=f["Close"] if col!="Volume" else 0
            f=f[["Open","High","Low","Close","Volume"]].apply(pd.to_numeric,errors="coerce").dropna(subset=["Close"])
            frames[ticker]=f
        except Exception: continue
    bench=frames.get(benchmark) if benchmark!="NONE" else None
    eligible=[t for t in tickers if t in frames]
    if len(eligible)<2:
        raise HTTPException(502,"Not enough cached historical price data to run a portfolio backtest. Let Atlas finish downloading its market history, then retry.")
    # Align on common trading dates, preserving only data actually available at each date.
    dates=sorted(set.intersection(*[set(frames[t].index) for t in eligible]))
    if bench is not None: dates=sorted(set(dates).intersection(set(bench.index)))
    if len(dates)<110:
        raise HTTPException(502,"Historical data is incomplete for the selected universe. Refresh the price history and retry.")
    close=pd.DataFrame({t:frames[t]["Close"].reindex(dates) for t in eligible},index=dates)
    high=pd.DataFrame({t:frames[t]["High"].reindex(dates) for t in eligible},index=dates)
    low=pd.DataFrame({t:frames[t]["Low"].reindex(dates) for t in eligible},index=dates)
    volume=pd.DataFrame({t:frames[t]["Volume"].reindex(dates) for t in eligible},index=dates)
    bclose=bench["Close"].reindex(dates) if bench is not None else None
    weights=strategy["weights"]
    scoring_model=str(payload.get("scoring_model","v2")).lower()
    if scoring_model not in {"original","v2"}: raise HTTPException(422,"scoring_model must be original or v2.")
    rets=close.pct_change()
    mom20=close.pct_change(20)
    mom60=close.pct_change(60)
    rel20=mom20.sub(bclose.pct_change(20),axis=0) if bclose is not None else mom20
    rel60=mom60.sub(bclose.pct_change(60),axis=0) if bclose is not None else mom60
    vol=rets.rolling(20).std()*np.sqrt(252)
    avgvol=volume.rolling(20).mean()
    vol_ratio=volume/avgvol.replace(0,np.nan)
    atr_pct=(high-low).rolling(14).mean()/close*100
    score=pd.DataFrame(index=close.index,columns=close.columns,dtype=float)
    factor_scores: dict[str, Any] = {}
    if scoring_model=="original":
        available_factors={"momentum":weights.get("momentum",0),"relative_strength":weights.get("relative_strength",0),
                           "risk":weights.get("risk",0),"liquidity":weights.get("liquidity",0)}
        weight_sum=sum(available_factors.values())
        if weight_sum<=0: raise HTTPException(422,"Current strategy has no usable price-based factor weights.")
        norm={k:v/weight_sum for k,v in available_factors.items()}
        factor_scores={k:pd.DataFrame(index=close.index,columns=close.columns,dtype=float) for k in available_factors}
        for i in range(60,len(dates)):
            idx=dates[i]
            raw={"momentum":mom20.loc[idx].rank(pct=True)*100,
                 "relative_strength":rel20.loc[idx].rank(pct=True)*100,
                 "risk":(-vol.loc[idx]).rank(pct=True)*100,
                 "liquidity":np.log1p(avgvol.loc[idx].clip(lower=0)).rank(pct=True)*100}
            for k in norm: factor_scores[k].loc[idx]=raw[k]
            score.loc[idx]=sum(raw[k]*norm[k] for k in norm)
    else:
        sma50=close.rolling(50).mean()
        sma200=close.rolling(200).mean()
        trend_quality=(close/sma50-1)*100+(sma50/sma200-1)*100
        momentum_blend=0.40*mom20+0.60*mom60
        relative_blend=0.40*rel20+0.60*rel60
        factor_scores={k:pd.DataFrame(index=close.index,columns=close.columns,dtype=float) for k in ("momentum","relative_strength","trend_quality","risk","liquidity","volume_confirmation")}
        for i in range(200,len(dates)):
            idx=dates[i]
            raw={"momentum":momentum_blend.loc[idx].rank(pct=True)*100,
                 "relative_strength":relative_blend.loc[idx].rank(pct=True)*100,
                 "trend_quality":trend_quality.loc[idx].rank(pct=True)*100,
                 "risk":(-vol.loc[idx]).rank(pct=True)*100,
                 "liquidity":np.log1p(avgvol.loc[idx].clip(lower=0)).rank(pct=True)*100,
                 "volume_confirmation":vol_ratio.loc[idx].rank(pct=True)*100}
            v2_weights=payload.get("v2_weights") or {"momentum":25,"relative_strength":25,"trend_quality":20,"risk":10,"liquidity":10,"volume_confirmation":10}
            usable={k:max(0.0,float(v2_weights.get(k,0))) for k in raw}
            total_weight=sum(usable.values())
            if total_weight<=0: raise HTTPException(422,"V2 scoring weights must sum to a positive value.")
            for k in raw: factor_scores[k].loc[idx]=raw[k]
            score.loc[idx]=sum(raw[k]*(usable[k]/total_weight) for k in raw)
    # Benchmark regime uses only prior-day values at each rebalance.
    regime_filter=bool(payload.get("regime_filter",False))
    adaptive_sizing=bool(payload.get("adaptive_sizing",False))
    regime_series={d:"NEUTRAL" for d in dates}
    if bclose is not None:
        b50=bclose.rolling(50).mean(); b200=bclose.rolling(200).mean()
        for d in dates:
            if pd.isna(b50.loc[d]) or pd.isna(b200.loc[d]): continue
            if bclose.loc[d]>b50.loc[d] and b50.loc[d]>b200.loc[d]: regime_series[d]="BULL"
            elif bclose.loc[d]<b50.loc[d] and b50.loc[d]<b200.loc[d]: regime_series[d]="BEAR"
        # Daily close signal, next-close execution. Rebalance weekly to avoid churn.
    cash=capital; positions={}; lots=[]; closed=[]; equity_rows=[]; trade_log=[]
    max_positions=max(1,min(int(strategy["primary_count"]),10))
    cap_per_name=capital*0.20
    risk_budget=capital*float(strategy["max_loss_pct"])/100
    per_position_risk=risk_budget/max_positions
    horizon=max(5,int(strategy["horizon_days"]))
    first_trade_index=201 if scoring_model=="v2" else 61
    requested_start=payload.get("simulation_start")
    requested_end=payload.get("simulation_end")
    simulation_start_index=first_trade_index
    simulation_end_index=len(dates)-1
    if requested_start:
        start_ts=pd.Timestamp(requested_start)
        simulation_start_index=max(first_trade_index,next((j for j,d in enumerate(dates) if d>=start_ts),len(dates)))
    if requested_end:
        end_ts=pd.Timestamp(requested_end)
        simulation_end_index=next((j for j in range(len(dates)-1,-1,-1) if dates[j]<=end_ts),-1)
    if simulation_end_index-simulation_start_index<20:
        raise HTTPException(422,"The selected simulation window has fewer than 21 usable trading sessions after indicator warmup.")
    for i in range(simulation_start_index,simulation_end_index+1):
        day=dates[i]; prev=dates[i-1]
        # Exit evaluation uses today's OHLC for positions held before today's close.
        for ticker,pos in list(positions.items()):
            op=float(frames[ticker].loc[day,"Open"]); hi=float(high.loc[day,ticker]); lo=float(low.loc[day,ticker]); px=float(close.loc[day,ticker])
            reason=None; exit_px=px
            if op<=pos["stop"]: reason="STOP_GAP"; exit_px=op
            elif op>=pos["target"]: reason="TARGET_GAP"; exit_px=op
            elif lo<=pos["stop"] and hi>=pos["target"]: reason="STOP_AMBIGUOUS_BAR"; exit_px=pos["stop"]
            elif lo<=pos["stop"]: reason="STOP"; exit_px=pos["stop"]
            elif hi>=pos["target"]: reason="TARGET"; exit_px=pos["target"]
            elif (i-pos["entry_i"])>=horizon and not bool(payload.get("hold_until_exit",False)): reason="TIME_EXIT"
            if reason:
                fill_px=exit_px*(1-slippage_bps/10000)
                proceeds=pos["shares"]*fill_px
                exit_fee=pos["shares"]*commission_per_share
                cost=float(pos.get("entry_cost",pos["shares"]*pos["entry"]))
                cash+=proceeds-exit_fee; pnl=proceeds-exit_fee-cost
                closed.append(pnl); trade_log.append({"date":str(day.date()),"ticker":ticker,"action":"SELL","shares":pos["shares"],"price":round(fill_px,4),"reason":reason,"realized_pnl":round(pnl,2),"entry_price":round(pos["entry"],4),"return_pct":round((fill_px/pos["entry"]-1)*100,2),"entry_fee":round(pos.get("entry_fee",0),2),"exit_fee":round(exit_fee,2),"holding_days":i-pos["entry_i"],"entry_score":round(pos.get("entry_score"),2) if pos.get("entry_score") is not None else None,"entry_factors":pos.get("entry_factors",{}),"entry_regime":pos.get("entry_regime","NEUTRAL")})
                del positions[ticker]
        # Rebalance each fifth trading session using yesterday's completed data.
        if (i-(simulation_start_index if requested_start else 0))%rebalance_days==0:
            signal_scores=score.loc[prev].dropna().sort_values(ascending=False)
            candidates=[]
            for ticker,val in signal_scores.items():
                px=float(close.loc[prev,ticker])
                av=float(avgvol.loc[prev,ticker]) if pd.notna(avgvol.loc[prev,ticker]) else 0
                atr=float(atr_pct.loc[prev,ticker]) if pd.notna(atr_pct.loc[prev,ticker]) else 999
                if px>=strategy["min_price"] and av>=strategy["min_avg_volume"] and atr<=strategy["max_atr_pct"] and val>=min_score_override:
                    candidates.append((ticker,float(val)))
            current_regime=regime_series.get(prev,"NEUTRAL")
            if regime_filter and current_regime=="BEAR":
                candidates=[]
            chosen=[t for t,_ in candidates[:max_positions]]
            # Exit names no longer selected only when horizon/stop/target has not already exited.
            for ticker,pos in list(positions.items()):
                if not bool(payload.get("hold_until_exit",False)) and ticker not in chosen and (i-pos["entry_i"])>=min_hold_days:
                    px=float(close.loc[day,ticker])*(1-slippage_bps/10000); exit_fee=pos["shares"]*commission_per_share; proceeds=pos["shares"]*px-exit_fee; cost=float(pos.get("entry_cost",pos["shares"]*pos["entry"])); cash+=proceeds
                    pnl=proceeds-cost; closed.append(pnl)
                    trade_log.append({"date":str(day.date()),"ticker":ticker,"action":"SELL","shares":pos["shares"],"price":round(px,4),"reason":"REBALANCE","realized_pnl":round(pnl,2),"entry_price":round(pos["entry"],4),"return_pct":round((px/pos["entry"]-1)*100,2),"holding_days":i-pos["entry_i"],"entry_fee":round(pos.get("entry_fee",0),2),"exit_fee":round(exit_fee,2),"entry_score":round(pos.get("entry_score"),2) if pos.get("entry_score") is not None else None,"entry_factors":pos.get("entry_factors",{}),"entry_regime":pos.get("entry_regime","NEUTRAL")})
                    del positions[ticker]
            for ticker in chosen:
                if ticker in positions or len(positions)>=max_positions: continue
                signal_px=float(frames[ticker].loc[day,"Open"])
                px=signal_px*(1+slippage_bps/10000)
                atr=float((high[ticker]-low[ticker]).rolling(14).mean().iloc[i-1])
                if not math.isfinite(atr) or atr<=0: continue
                stop=max(0.01,px-stop_atr*atr); target=px+target_r*(px-stop)
                risk_per_share=px-stop
                regime_multiplier=(1.0 if current_regime=="BULL" else 0.65 if current_regime=="NEUTRAL" else 0.35)
                if not adaptive_sizing: regime_multiplier=1.0
                shares=min(int((per_position_risk*regime_multiplier)/risk_per_share),int((cap_per_name*regime_multiplier)/px),int(cash/px))
                if shares<1: continue
                entry_fee=shares*commission_per_share; cost=shares*px+entry_fee; cash-=cost
                entry_score=float(score.loc[prev,ticker]) if pd.notna(score.loc[prev,ticker]) else None
                entry_factors={k:round(float(frame.loc[prev,ticker]),2) for k,frame in factor_scores.items() if pd.notna(frame.loc[prev,ticker])}
                entry_regime=regime_series.get(prev,"NEUTRAL")
                positions[ticker]={"shares":shares,"entry":px,"entry_cost":cost,"entry_fee":entry_fee,"stop":stop,"target":target,"entry_i":i,"entry_score":entry_score,"entry_factors":entry_factors,"entry_regime":entry_regime}
                trade_log.append({"date":str(day.date()),"ticker":ticker,"action":"BUY","shares":shares,"price":round(px,4),"reason":"TOP_RANKED_SIGNAL","stop":round(stop,4),"target":round(target,4),"entry_fee":round(entry_fee,2),"entry_score":round(entry_score,2) if entry_score is not None else None,"entry_factors":entry_factors,"entry_regime":entry_regime})
        holdings=sum(pos["shares"]*float(close.loc[day,t]) for t,pos in positions.items())
        equity_rows.append({"date":str(day.date()),"equity":cash+holdings,"cash":cash,"holdings":holdings})
    if not equity_rows: raise HTTPException(502,"No portfolio observations could be simulated.")
    eq=pd.DataFrame(equity_rows).set_index("date")
    vals=eq["equity"].astype(float).values
    total_return=(vals[-1]/capital-1)*100
    years=max((len(vals)-1)/252,1/252)
    annualized=((vals[-1]/capital)**(1/years)-1)*100 if vals[-1]>0 else -100
    peak=np.maximum.accumulate(vals); drawdown=(vals/peak-1)*100
    daily_returns=pd.Series(vals).pct_change().dropna()
    sharpe=float((daily_returns.mean()/daily_returns.std())*np.sqrt(252)) if len(daily_returns)>2 and daily_returns.std()>0 else None
    wins=sum(1 for x in closed if x>0); losses=sum(1 for x in closed if x<0)
    gross_win=sum(x for x in closed if x>0); gross_loss=abs(sum(x for x in closed if x<0))
    benchmark_result=None
    if bclose is not None:
        b=bclose.reindex(pd.to_datetime(eq.index)).dropna()
        if len(b)>1:
            br=(float(b.iloc[-1]/b.iloc[0]-1)*100)
            benchmark_result={"ticker":benchmark,"buy_hold_return_pct":round(br,2),"ending_value":round(capital*(1+br/100),2),"observations":len(b)}
    # Close open positions at final close for completed-trade statistics, while
    # keeping final equity marked-to-market and open positions visible.
    open_positions=[]
    last_day=dates[simulation_end_index]
    for t,pos in positions.items():
        px=float(close.loc[last_day,t]); open_positions.append({"ticker":t,"shares":pos["shares"],"entry":round(pos["entry"],4),"current_price":round(px,4),"stop":round(pos["stop"],4),"target":round(pos["target"],4),"unrealized_pnl":round(pos["shares"]*(px-pos["entry"]),2)})
    curve=[{"date":str(d),"equity":round(float(r.equity),2),"cash":round(float(r.cash),2),"holdings":round(float(r.holdings),2)} for d,r in eq.iterrows()]
    sell_trades=[x for x in trade_log if x.get("action")=="SELL"]
    def summarize_trades(items):
        pnls=[float(x.get("realized_pnl",0)) for x in items]
        wins_n=sum(1 for v in pnls if v>0); gw=sum(v for v in pnls if v>0); gl=abs(sum(v for v in pnls if v<0))
        return {"trades":len(items),"wins":wins_n,"losses":sum(1 for v in pnls if v<0),"win_rate_pct":round(wins_n/len(items)*100,1) if items else None,"realized_pnl":round(sum(pnls),2),"average_pnl":round(sum(pnls)/len(items),2) if items else 0,"profit_factor":round(gw/gl,2) if gl else (None if not gw else "Infinity"),"average_return_pct":round(sum(float(x.get("return_pct",0)) for x in items)/len(items),2) if items else 0}
    by_ticker=[]
    for ticker in sorted(set(x["ticker"] for x in sell_trades)):
        by_ticker.append({"ticker":ticker,**summarize_trades([x for x in sell_trades if x["ticker"]==ticker])})
    by_ticker.sort(key=lambda x:x["realized_pnl"])
    by_exit_reason=[]
    for reason in sorted(set(x.get("reason","UNKNOWN") for x in sell_trades)):
        by_exit_reason.append({"reason":reason,**summarize_trades([x for x in sell_trades if x.get("reason","UNKNOWN")==reason])})
    stop_review=[]
    for trade in sell_trades:
        if not str(trade.get("reason","")).startswith("STOP"): continue
        try: idx=dates.index(pd.Timestamp(trade["date"]))
        except ValueError: continue
        future=close[trade["ticker"]].iloc[idx+1:idx+21].dropna()
        if len(future)<5: continue
        ep=float(trade["price"]); up=(float(future.max())/ep-1)*100; down=(float(future.min())/ep-1)*100
        stop_review.append({"ticker":trade["ticker"],"date":trade["date"],"exit_price":round(ep,4),"max_upside_next_20d_pct":round(up,2),"max_downside_next_20d_pct":round(down,2),"recovered_3pct":bool(up>=3),"observations":len(future)})
    stop_diagnostics={"stopped_trades_reviewed":len(stop_review),"recovered_3pct_count":sum(1 for x in stop_review if x["recovered_3pct"]),"recovered_3pct_pct":round(sum(1 for x in stop_review if x["recovered_3pct"])/len(stop_review)*100,1) if stop_review else None,"examples":stop_review[:100],"method":"Post-exit 20-session price path; diagnostic only, not proof a stop was wrong."}
    def entry_group(label, items):
        stats=summarize_trades(items)
        return {"group":label,**stats}
    score_bands=[("60–64.9",60,65),("65–69.9",65,70),("70–74.9",70,75),("75–79.9",75,80),("80+",80,float("inf"))]
    by_score_band=[entry_group(label,[x for x in sell_trades if x.get("entry_score") is not None and low<=float(x["entry_score"])<high]) for label,low,high in score_bands]
    by_regime=[entry_group(regime,[x for x in sell_trades if x.get("entry_regime")==regime]) for regime in ("BULL","NEUTRAL","BEAR")]
    factor_diagnostics=[]
    for factor in sorted({k for trade in sell_trades for k in (trade.get("entry_factors") or {})}):
        values=[(float(x["entry_factors"][factor]),float(x.get("realized_pnl",0))) for x in sell_trades if factor in (x.get("entry_factors") or {})]
        winners=[v for v,pnl in values if pnl>0]; losers=[v for v,pnl in values if pnl<0]
        ordered=sorted(values,key=lambda z:z[0]); cut=max(1,len(ordered)//3) if ordered else 0
        low_items=[x for x in sell_trades if factor in (x.get("entry_factors") or {}) and float(x["entry_factors"][factor])<= (ordered[cut-1][0] if ordered else -1)]
        high_items=[x for x in sell_trades if factor in (x.get("entry_factors") or {}) and float(x["entry_factors"][factor])>= (ordered[-cut][0] if ordered else 101)]
        factor_diagnostics.append({"factor":factor,"trades":len(values),"avg_entry_score_winners":round(sum(winners)/len(winners),2) if winners else None,"avg_entry_score_losers":round(sum(losers)/len(losers),2) if losers else None,"high_bucket":entry_group("Top third",high_items),"low_bucket":entry_group("Bottom third",low_items)})
    # Factor attribution is descriptive: compares point-in-time factor percentiles
    # at entry for winning and losing trades; it is not causal attribution.
    entry_quality={"by_score_band":by_score_band,"by_market_regime":by_regime,"factor_comparison":factor_diagnostics,"method":"Entry factors are cross-sectional percentile scores known at the prior close; trade outcomes include modeled execution costs. Factor comparisons are descriptive, not causal. Groups with fewer than 5 trades should be treated as low-confidence."}
    rebalance_count=sum(1 for x in sell_trades if x.get("reason")=="REBALANCE")
    split=max(1,min(len(vals)-1,int(len(vals)*0.70)))
    def segment_stats(segment):
        if len(segment)<2: return {"return_pct":None,"max_drawdown_pct":None,"observations":len(segment)}
        sd=segment/np.maximum.accumulate(segment)-1
        return {"return_pct":round((segment[-1]/segment[0]-1)*100,2),"max_drawdown_pct":round(float(sd.min()*100),2),"observations":len(segment)}
    out_of_sample={"method":"Chronological 70% development / 30% holdout split; fixed settings throughout; no optimization performed.","development":segment_stats(vals[:split]),"holdout":segment_stats(vals[split:])}
    return {"simulation_type":"portfolio_level_daily_ohlc","period":period,"simulation_start":str(dates[simulation_start_index].date()),"simulation_end":str(last_day.date()),"starting_capital":capital,"ending_value":round(float(vals[-1]),2),
        "total_return_pct":round(total_return,2),"annualized_return_pct":round(annualized,2),"max_drawdown_pct":round(float(drawdown.min()),2),
        "sharpe":round(sharpe,2) if sharpe is not None else None,"closed_trades":len(closed),"win_rate_pct":round(wins/len(closed)*100,1) if closed else None,
        "profit_factor":round(gross_win/gross_loss,2) if gross_loss>0 else (None if gross_win==0 else "Infinity"),
        "realized_pnl":round(float(sum(closed)),2),"unrealized_pnl":round(float(sum(x["unrealized_pnl"] for x in open_positions)),2),
        "cash":round(float(cash),2),"holdings_value":round(float(sum(x["shares"]*float(close.loc[last_day,t]) for t,x in positions.items())),2),
        "benchmark_result":benchmark_result,"equity_curve":curve,"trade_log":trade_log[-500:],"open_positions":open_positions,
        "diagnostics":{"by_ticker":by_ticker,"by_exit_reason":by_exit_reason,"entry_quality":entry_quality,"stop_review":stop_diagnostics,"rebalance":{"rebalance_exits":rebalance_count,"all_closed_trades":len(sell_trades),"rebalance_share_pct":round(rebalance_count/len(sell_trades)*100,1) if sell_trades else None},"out_of_sample":out_of_sample},
        "regime_summary":{"bull_days":sum(1 for d in dates if regime_series.get(d)=="BULL"),"neutral_days":sum(1 for d in dates if regime_series.get(d)=="NEUTRAL"),"bear_days":sum(1 for d in dates if regime_series.get(d)=="BEAR"),"regime_filter_enabled":regime_filter,"adaptive_sizing_enabled":adaptive_sizing},
        "settings_used":{"scoring_model":scoring_model,"primary_count":max_positions,"max_loss_pct":strategy["max_loss_pct"],"single_stock_cap_pct":20,"horizon_days":horizon,"stop_atr":stop_atr,"target_r":target_r,"rebalance_days":rebalance_days,"min_score":min_score_override,"min_hold_days":min_hold_days,"slippage_bps_per_side":slippage_bps,"commission_per_share":commission_per_share,"weights":weights,"regime_filter":regime_filter,"adaptive_sizing":adaptive_sizing,"universe_size":len(tickers)},
        "warnings":warnings+["Historical signals use price-only factor proxies. Quality and valuation cannot be reconstructed point-in-time from the available feed.","Daily OHLC simulation uses conservative stop-first handling when stop and target are both touched in one session.",f"Execution costs modeled at {slippage_bps:g} bps slippage per side and ${commission_per_share:g} commission per share; taxes and dividend cash flows are not modeled. Historical price adjustment behavior depends on the cached Yahoo Finance series."],
        "data_status":"cached_daily_history","as_of":datetime.now(timezone.utc).isoformat()}


_OPTIMIZER_JOBS: dict[str, dict[str, Any]] = {}
_OPTIMIZER_LOCK = threading.Lock()

def _compute_backtest_optimizer(payload:dict[str,Any], job_id:str|None=None):
    """Unified two-month optimizer: 24 months of consecutive 2-month windows,
    fixed score threshold >=60, stop/target grid and factor-weight profiles.
    Positions remain open until stop/target or the window closes."""
    import pandas as pd
    base=dict(payload)
    try:
        strategy=StrategyPayload(**base.get("strategy",{})).model_dump()
    except Exception as e:
        raise HTTPException(422,str(e))
    strategy["min_score"]=60
    capital=float(base.get("starting_capital",5000))
    benchmark=str(base.get("benchmark","SPY")).upper()
    if benchmark not in {"SPY","QQQ","NONE"}: raise HTTPException(422,"Benchmark must be SPY, QQQ, or none.")
    # Six deterministic, interpretable weight vectors; each sums to 100.
    profiles=[
      {"momentum":30,"relative_strength":25,"trend_quality":20,"risk":10,"liquidity":5,"volume_confirmation":10},
      {"momentum":20,"relative_strength":20,"trend_quality":20,"risk":20,"liquidity":10,"volume_confirmation":10},
      {"momentum":25,"relative_strength":30,"trend_quality":15,"risk":15,"liquidity":5,"volume_confirmation":10},
      {"momentum":20,"relative_strength":15,"trend_quality":30,"risk":15,"liquidity":10,"volume_confirmation":10},
      {"momentum":15,"relative_strength":20,"trend_quality":15,"risk":30,"liquidity":10,"volume_confirmation":10},
      {"momentum":20,"relative_strength":20,"trend_quality":20,"risk":10,"liquidity":15,"volume_confirmation":15},
    ]
    stops=[1.0,1.5,2.0]
    targets=[1.5,2.0,2.5,3.0]
    # Twelve adjacent two-calendar-month windows cover approximately 24 months.
    syms=list(dict.fromkeys(strategy["universe"][:100]+([] if benchmark=="NONE" else [benchmark])))
    histories,status=fetch_market_histories(syms,period="3y",min_observations=100)
    valid=[t for t in strategy["universe"][:100] if t in histories and histories[t] is not None and len(histories[t])>=100]
    if len(valid)<2: raise HTTPException(502,"Insufficient cached history for the optimizer. Refresh market data and retry.")
    common=sorted(set.intersection(*[set(histories[t].index) for t in valid]))
    if benchmark!="NONE":
        if benchmark not in histories: raise HTTPException(502,"Benchmark history is unavailable.")
        common=sorted(set(common).intersection(set(histories[benchmark].index)))
    if len(common)<500: raise HTTPException(502,"The available history does not cover two years plus indicator warm-up.")
    last=pd.Timestamp(common[-1]).normalize()
    def on_or_after(day): return next((d for d in common if pd.Timestamp(d).normalize()>=pd.Timestamp(day).normalize()),None)
    def on_or_before(day): return next((d for d in reversed(common) if pd.Timestamp(d).normalize()<=pd.Timestamp(day).normalize()),None)
    windows=[]
    for n in range(12,0,-1):
        start=last-pd.DateOffset(months=n*2)
        end=start+pd.DateOffset(months=2)-pd.Timedelta(days=1)
        a=on_or_after(start); b=on_or_before(min(end,last))
        if a is not None and b is not None and a<b:
            windows.append({"window":len(windows)+1,"start":str(pd.Timestamp(a).date()),"end":str(pd.Timestamp(b).date())})
    if len(windows)<8: raise HTTPException(502,"Fewer than eight complete two-month windows are available.")
    results=[]
    total_runs=len(windows)*len(profiles)*len(stops)*len(targets)
    completed_runs=0
    if job_id:
        with _OPTIMIZER_LOCK:
            job=_OPTIMIZER_JOBS.get(job_id)
            if job: job.update({"status":"running","progress":0,"total":total_runs,"message":"Preparing historical price windows…","window_count":len(windows),"simulations_total":total_runs})
    for wi,w in enumerate(windows):
      for pi,weights in enumerate(profiles,1):
       for st in stops:
        for tg in targets:
         run={**base,"strategy":strategy,"period":"3y","benchmark":benchmark,"starting_capital":capital,
              "simulation_start":w["start"],"simulation_end":w["end"],"scoring_model":"v2",
              "v2_weights":weights,"min_score":60,"stop_atr":st,"target_r":tg,
              "rebalance_days":5,"min_hold_days":0,"hold_until_exit":True,
              "slippage_bps":10.0,"commission_per_share":0.0}
         try:
          r=backtest(run)
          spy=(r.get("benchmark_result") or {}).get("buy_hold_return_pct")
          reasons=(r.get("diagnostics") or {}).get("by_exit_reason",[])
          reason_counts={x.get("reason"):x.get("trades",0) for x in reasons}
          sells=[x for x in (r.get("trade_log") or []) if x.get("action")=="SELL"]
          pnls=[float(x.get("realized_pnl",0)) for x in sells]
          winners=[x for x in sells if float(x.get("realized_pnl",0))>0]
          losers=[x for x in sells if float(x.get("realized_pnl",0))<0]
          holds=[float(x.get("holding_days",0)) for x in sells]
          results.append({**w,"profile_id":pi,"weights":weights,"stop_atr":st,"target_r":tg,
            "return_pct":r["total_return_pct"],"max_drawdown_pct":r["max_drawdown_pct"],
            "win_rate_pct":r["win_rate_pct"],"profit_factor":r["profit_factor"],
            "sharpe":r["sharpe"],"closed_trades":r["closed_trades"],"spy_return_pct":spy,
            "excess_vs_spy_pp":round(r["total_return_pct"]-(spy or 0),2),"exit_reasons":reason_counts,
            "trade_stats":{"closed":len(sells),"wins":len(winners),"losses":len(losers),"average_winner_pnl":round(sum(float(x["realized_pnl"]) for x in winners)/len(winners),2) if winners else 0,"average_loser_pnl":round(sum(float(x["realized_pnl"]) for x in losers)/len(losers),2) if losers else 0,"average_holding_days":round(sum(holds)/len(holds),1) if holds else None,"average_trade_return_pct":round(sum(float(x.get("return_pct",0)) for x in sells)/len(sells),2) if sells else None,"target_exits":sum(1 for x in sells if str(x.get("reason","")).startswith("TARGET")),"stop_exits":sum(1 for x in sells if str(x.get("reason","")).startswith("STOP"))}})
         except HTTPException as e:
          results.append({**w,"profile_id":pi,"weights":weights,"stop_atr":st,"target_r":tg,"error":str(e.detail)})
         completed_runs += 1
         if job_id and (completed_runs % 3 == 0 or completed_runs == total_runs):
          with _OPTIMIZER_LOCK:
           job=_OPTIMIZER_JOBS.get(job_id)
           if job: job.update({"status":"running","progress":completed_runs,"total":total_runs,"percent":round(completed_runs/total_runs*100,1),"current_window":wi+1,"current_profile":pi,"message":f"Testing window {wi+1}/{len(windows)} · profile {pi}/{len(profiles)} · stop {st} ATR · target {tg}R"})
          _persist_optimizer_job(job_id, {"status":"running","progress":completed_runs,"total":total_runs,"percent":round(completed_runs/total_runs*100,1),"current_window":wi+1,"current_profile":pi,"message":f"Testing window {wi+1}/{len(windows)} · profile {pi}/{len(profiles)} · stop {st} ATR · target {tg}R"})
    good=[x for x in results if "error" not in x]
    # Rank each complete parameter set by average window excess, consistency,
    # drawdown and worst window. A separate final four windows are held out.
    split=max(1,int(len(windows)*0.67))
    grouped=[]
    for pi,weights in enumerate(profiles,1):
      for st in stops:
       for tg in targets:
        rows=[x for x in good if x["profile_id"]==pi and x["stop_atr"]==st and x["target_r"]==tg]
        train=[x for x in rows if x["window"]<=split]; hold=[x for x in rows if x["window"]>split]
        if not train: continue
        ex=[x["excess_vs_spy_pp"] for x in train]
        avg=sum(ex)/len(ex); beat=sum(v>0 for v in ex)/len(ex)
        worst=min(ex)
        avgdd=sum(abs(x["max_drawdown_pct"]) for x in train)/len(train)
        objective=avg+8*(beat-.5)+.15*worst-.12*avgdd
        hx=[x["excess_vs_spy_pp"] for x in hold]
        grouped.append({"profile_id":pi,"weights":weights,"stop_atr":st,"target_r":tg,
          "training_windows":len(train),"training_avg_excess_pp":round(avg,2),
          "training_beat_spy_pct":round(beat*100,1),"training_worst_excess_pp":round(worst,2),
          "training_avg_drawdown_pct":round(avgdd,2),"holdout_windows":len(hold),
          "holdout_avg_excess_pp":round(sum(hx)/len(hx),2) if hx else None,
          "holdout_beat_spy_pct":round(sum(v>0 for v in hx)/len(hx)*100,1) if hx else None,
          "holdout_worst_excess_pp":round(min(hx),2) if hx else None,
          "holdout_avg_drawdown_pct":round(sum(abs(x["max_drawdown_pct"]) for x in hold)/len(hold),2) if hold else None,
          "selection_score":round(objective,3)})
    # Reliability is a separate holdout-only diagnostic, never a training score.
    # 40 points for average excess (capped at +10pp), 30 for beat-SPY rate,
    # 20 for drawdown (0 at 20% average DD), and 10 for positive worst window.
    for item in grouped:
        hx=item["holdout_avg_excess_pp"]; beat=item["holdout_beat_spy_pct"]; dd=item["holdout_avg_drawdown_pct"]; worst=item["holdout_worst_excess_pp"]
        if hx is None or beat is None or dd is None:
            item["reliability_score"]=None; item["reliability_grade"]="Insufficient holdout"
        else:
            excess_points=max(0,min(40,(hx+5)*4))
            beat_points=max(0,min(30,beat*.30))
            drawdown_points=max(0,20*(1-min(abs(dd),20)/20))
            consistency_points=10 if worst is not None and worst>0 else (5 if worst is not None and worst>=-2 else 0)
            score=round(excess_points+beat_points+drawdown_points+consistency_points,1)
            item["reliability_score"]=score
            item["reliability_grade"]="Strong" if score>=70 and hx>0 and beat>=60 else ("Mixed" if score>=45 else "Weak")
    ranked=sorted(grouped,key=lambda x:x["selection_score"],reverse=True)
    best=ranked[0] if ranked else None
    reliable=sorted([x for x in grouped if x.get("reliability_score") is not None],key=lambda x:x["reliability_score"],reverse=True)
    best_reliable=reliable[0] if reliable else None
    return {"study":"unified_two_month_optimizer","data_start":str(pd.Timestamp(common[0]).date()),"data_end":str(last.date()),
      "window_count":len(windows),"windows":windows,"profiles_tested":len(profiles),"stop_values":stops,"target_values":targets,
      "minimum_score":60,"simulation_count":len(results),"valid_simulations":len(good),"training_windows":split,
      "holdout_windows":len(windows)-split,"best":best,"best_reliable":best_reliable,"rankings":ranked[:20],"reliability_rankings":reliable[:20],"results":good,
      "methodology":"All eligible entries require a V2 score of at least 60. Signals use prior-session data and enter at the next session open with 10 bps slippage per side. Positions are not sold for rebalance or time expiry; they remain open until the ATR stop, R-multiple target, or final session of that two-month test window. Stop is checked first if both stop and target are touched in one daily bar. The first 67% of chronological windows rank settings; the final 33% are untouched validation.",
      "warnings":list(status.get("warnings",[]))+["Six fixed factor-weight profiles, three ATR stop distances and four profit-target multiples were tested.","Each window starts with the same starting capital; windows are separate simulations, not one compounded portfolio.","Execution assumes next-session-open entries and 10 bps slippage on each buy and sell; commissions are set to $0 per share. Taxes and dividend cash flows are not modeled. Price-derived factors only; results are historical diagnostics, not forecasts."]}


def _persist_optimizer_job(job_id: str, changes: dict[str, Any]):
    """Persist optimizer status so browser closure and service restarts do not lose the job."""
    with _OPTIMIZER_LOCK:
        job = _OPTIMIZER_JOBS.setdefault(job_id, {"job_id": job_id})
        job.update(changes)
        snapshot = dict(job)
    now = datetime.now(timezone.utc).isoformat()
    with engine.begin() as conn:
        conn.execute(text("UPDATE optimizer_jobs SET status=:s,state=:j,updated_at=:u WHERE job_id=:i"),
                     {"s": snapshot.get("status", "queued"), "j": json.dumps(snapshot), "u": now, "i": job_id})


def _optimizer_worker(job_id:str, payload:dict[str,Any]):
    try:
        _persist_optimizer_job(job_id, {"status":"running", "message":"Optimizer running on the Atlas server. You can safely close this page."})
        result=_compute_backtest_optimizer(payload, job_id)
        with _OPTIMIZER_LOCK:
            job=_OPTIMIZER_JOBS.get(job_id, {})
            final={**job,"status":"completed","progress":job.get("total",0),"percent":100,
                   "message":"Optimizer complete.","result":result,"completed_at":datetime.now(timezone.utc).isoformat()}
            _OPTIMIZER_JOBS[job_id]=final
        _persist_optimizer_job(job_id, final)
    except Exception as exc:
        logging.exception("Unified optimizer job %s failed",job_id)
        _persist_optimizer_job(job_id, {"status":"failed","error":str(exc)[:1200],
            "message":"Optimizer failed.","completed_at":datetime.now(timezone.utc).isoformat()})


def _launch_optimizer_worker(job_id: str, payload: dict[str, Any]):
    with _OPTIMIZER_LOCK:
        existing = _OPTIMIZER_JOBS.get(job_id, {})
        if existing.get("worker_started"):
            return
        existing["worker_started"] = True
        _OPTIMIZER_JOBS[job_id] = existing
    thread = threading.Thread(target=_optimizer_worker, args=(job_id, payload),
                              name=f"atlas-optimizer-{job_id[:8]}", daemon=True)
    thread.start()


@app.post("/api/backtest/optimizer")
def start_backtest_optimizer(payload:dict[str,Any]):
    job_id=str(uuid.uuid4())
    now=datetime.now(timezone.utc).isoformat()
    state={"job_id":job_id,"status":"queued","progress":0,"total":864,"percent":0,
           "message":"Queued on the Atlas server. You can safely close this page.","created_at":now}
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO optimizer_jobs(job_id,status,payload,state,created_at,updated_at) VALUES (:i,'queued',:p,:s,:n,:n)"),
                     {"i":job_id,"p":json.dumps(payload),"s":json.dumps(state),"n":now})
    with _OPTIMIZER_LOCK:
        _OPTIMIZER_JOBS[job_id]=state
    _launch_optimizer_worker(job_id,dict(payload))
    return state


@app.get("/api/backtest/optimizer/active")
def get_active_backtest_optimizer():
    with engine.connect() as conn:
        row=conn.execute(text("SELECT state FROM optimizer_jobs ORDER BY CASE WHEN status IN ('queued','running') THEN 0 ELSE 1 END, created_at DESC LIMIT 1")).first()
    if not row:
        return {"status":"none"}
    try: return json.loads(row[0])
    except Exception: return {"status":"none"}


@app.get("/api/backtest/optimizer/{job_id}")
def get_backtest_optimizer(job_id:str):
    with engine.connect() as conn:
        row=conn.execute(text("SELECT state FROM optimizer_jobs WHERE job_id=:i"),{"i":job_id}).first()
    if not row: raise HTTPException(404,"Optimizer job not found.")
    try: job=json.loads(row[0])
    except Exception: raise HTTPException(500,"Saved optimizer status could not be read.")
    with _OPTIMIZER_LOCK: _OPTIMIZER_JOBS[job_id]=job
    return job


@app.on_event("startup")
def resume_persisted_optimizer_jobs():
    """Resume queued/running jobs after a Railway process restart."""
    with engine.connect() as conn:
        rows=conn.execute(text("SELECT job_id,payload,state FROM optimizer_jobs WHERE status IN ('queued','running') ORDER BY created_at ASC")).all()
    for job_id,payload_raw,state_raw in rows:
        try:
            payload=json.loads(payload_raw); state=json.loads(state_raw)
            state.update({"status":"queued","message":"Resuming optimizer after server restart…"})
            with _OPTIMIZER_LOCK: _OPTIMIZER_JOBS[job_id]=state
            _persist_optimizer_job(job_id,state)
            _launch_optimizer_worker(job_id,payload)
        except Exception:
            logging.exception("Could not resume optimizer job %s",job_id)


@app.post("/api/backtest/rolling-study")
def backtest_rolling_study(payload:dict[str,Any]):
    """Evaluate the four Atlas model variants across 12 non-overlapping and 23 rolling two-month windows."""
    import pandas as pd
    base=dict(payload)
    try:
        strategy=StrategyPayload(**base.get("strategy",{})).model_dump()
    except Exception as e:
        raise HTTPException(422,str(e))
    capital=float(base.get("starting_capital",5000))
    benchmark=str(base.get("benchmark","SPY")).upper()
    variants=[("original","original",False,False),("v2","v2",False,False),
              ("v2_regime","v2",True,False),("v2_regime_adaptive","v2",True,True)]
    # Fetch once to establish the actual common market-data calendar; each simulation
    # then reuses the application's history cache and includes indicator warm-up data.
    syms=list(dict.fromkeys(strategy["universe"][:100]+[benchmark]))
    histories,status=fetch_market_histories(syms,period="3y",min_observations=100)
    valid=[t for t in strategy["universe"][:100] if t in histories and histories[t] is not None and len(histories[t])>=100]
    if len(valid)<2 or benchmark not in histories:
        raise HTTPException(502,"Insufficient cached three-year price history for the rolling study. Refresh market history and retry.")
    common=sorted(set.intersection(*[set(histories[t].index) for t in valid]+[set(histories[benchmark].index)]))
    if len(common)<500:
        raise HTTPException(502,"The available history does not cover two years plus indicator warm-up.")
    last=pd.Timestamp(common[-1]).normalize()
    # Use 12 consecutive, adjacent two-calendar-month windows ending at the latest
    # available session, plus 23 monthly-start rolling windows.
    def session_on_or_after(day):
        return next((d for d in common if pd.Timestamp(d).normalize()>=pd.Timestamp(day).normalize()),None)
    def session_on_or_before(day):
        return next((d for d in reversed(common) if pd.Timestamp(d).normalize()<=pd.Timestamp(day).normalize()),None)
    rolling=[]
    for offset in range(23,0,-1):
        st=last-pd.DateOffset(months=offset+1)
        en=st+pd.DateOffset(months=2)-pd.Timedelta(days=1)
        a=session_on_or_after(st); b=session_on_or_before(min(en,last))
        if a is not None and b is not None and a<b:
            rolling.append({"window_id":f"rolling_{len(rolling)+1:02d}","start":str(pd.Timestamp(a).date()),"end":str(pd.Timestamp(b).date()),"type":"rolling_monthly"})
    consecutive=[]
    for k in range(12):
        st=last-pd.DateOffset(months=(12-k)*2)
        en=st+pd.DateOffset(months=2)-pd.Timedelta(days=1)
        a=session_on_or_after(st); b=session_on_or_before(min(en,last))
        if a is not None and b is not None and a<b:
            consecutive.append({"window_id":f"consecutive_{k+1:02d}","start":str(pd.Timestamp(a).date()),"end":str(pd.Timestamp(b).date()),"type":"consecutive"})
    windows=consecutive+rolling
    if not windows:
        raise HTTPException(502,"Could not construct usable two-month windows from the available price history.")
    all_results=[]
    for window in windows:
        for name,scoring,regime,adaptive in variants:
            run={**base,"strategy":strategy,"period":"3y","benchmark":benchmark,
                 "starting_capital":capital,"simulation_start":window["start"],"simulation_end":window["end"],
                 "scoring_model":scoring,"regime_filter":regime,"adaptive_sizing":adaptive,
                 "stop_atr":float(base.get("stop_atr",2.0)),"target_r":float(base.get("target_r",1.5)),
                 "rebalance_days":int(base.get("rebalance_days",5)),"min_hold_days":int(base.get("min_hold_days",0))}
            try:
                result=backtest(run)
                spy=(result.get("benchmark_result") or {}).get("buy_hold_return_pct")
                all_results.append({**window,"model_variant":name,"return_pct":result["total_return_pct"],
                    "spy_return_pct":spy,"excess_vs_spy_pp":round(result["total_return_pct"]-(spy or 0),2),
                    "max_drawdown_pct":result["max_drawdown_pct"],"sharpe":result["sharpe"],
                    "profit_factor":result["profit_factor"],"closed_trades":result["closed_trades"],
                    "ending_value":result["ending_value"]})
            except HTTPException as e:
                all_results.append({**window,"model_variant":name,"error":str(e.detail)})
    summaries={}
    for name,_,_,_ in variants:
        rows=[x for x in all_results if x["model_variant"]==name and "error" not in x]
        def avg(key):
            vals=[float(x[key]) for x in rows if x.get(key) is not None and isinstance(x.get(key),(int,float))]
            return round(sum(vals)/len(vals),2) if vals else None
        summaries[name]={"valid_windows":len(rows),"avg_return_pct":avg("return_pct"),
            "median_return_pct":round(float(pd.Series([x["return_pct"] for x in rows]).median()),2) if rows else None,
            "avg_spy_return_pct":avg("spy_return_pct"),"avg_excess_vs_spy_pp":avg("excess_vs_spy_pp"),
            "periods_beating_spy":sum(1 for x in rows if x.get("excess_vs_spy_pp",-999)>0),
            "win_rate_vs_spy_pct":round(sum(1 for x in rows if x.get("excess_vs_spy_pp",-999)>0)/len(rows)*100,1) if rows else None,
            "worst_period_pct":min([x["return_pct"] for x in rows],default=None),
            "avg_max_drawdown_pct":avg("max_drawdown_pct"),"avg_sharpe":avg("sharpe"),"total_trades":sum(x["closed_trades"] for x in rows)}
    def summarize_group(group_type):
        out={}
        for name,_,_,_ in variants:
            rows=[x for x in all_results if x["model_variant"]==name and x.get("type")==group_type and "error" not in x]
            out[name]={"valid_windows":len(rows),"avg_return_pct":round(sum(x["return_pct"] for x in rows)/len(rows),2) if rows else None,
                "avg_spy_return_pct":round(sum(x["spy_return_pct"] for x in rows if x.get("spy_return_pct") is not None)/max(1,sum(1 for x in rows if x.get("spy_return_pct") is not None)),2) if rows else None,
                "avg_excess_vs_spy_pp":round(sum(x["excess_vs_spy_pp"] for x in rows)/len(rows),2) if rows else None,
                "periods_beating_spy":sum(1 for x in rows if x.get("excess_vs_spy_pp",-999)>0),
                "win_rate_vs_spy_pct":round(sum(1 for x in rows if x.get("excess_vs_spy_pp",-999)>0)/len(rows)*100,1) if rows else None,
                "worst_period_pct":min([x["return_pct"] for x in rows],default=None),
                "avg_max_drawdown_pct":round(sum(x["max_drawdown_pct"] for x in rows)/len(rows),2) if rows else None}
        return out
    rankings=sorted(summaries,key=lambda n:(summaries[n]["avg_excess_vs_spy_pp"] if summaries[n]["avg_excess_vs_spy_pp"] is not None else -999,
        summaries[n]["win_rate_vs_spy_pct"] if summaries[n]["win_rate_vs_spy_pct"] is not None else -1),reverse=True)
    return {"study":"two_month_rolling","data_start":str(pd.Timestamp(common[0]).date()),"data_end":str(last.date()),
        "starting_capital":capital,"benchmark":benchmark,"window_counts":{"consecutive":len(consecutive),"rolling_monthly":len(rolling)},
        "model_count":len(variants),"run_count":len(all_results),"summaries":summaries,"summary_by_window_type":{"consecutive":summarize_group("consecutive"),"rolling_monthly":summarize_group("rolling_monthly")},"consistency_ranking":rankings,
        "results":all_results,"warnings":list(status.get("warnings",[]))+[
            "Rolling monthly windows overlap and are not statistically independent.",
            "Each window is independently initialized with the same starting capital; positions are not carried between windows.",
            "Signals use price-only factors and cached Yahoo Finance history; no commissions, slippage, taxes, or dividend cash flows are included.",
            "This is a retrospective comparison, not a live forecast or guarantee of future outperformance."]}


# Background weight-sweep jobs are held in process memory. This avoids tying up the
# browser request; the UI polls progress and receives the final result when ready.
_WEIGHT_SWEEP_JOBS = {}
_WEIGHT_SWEEP_LOCK = threading.Lock()

def _weight_sweep_worker(job_id: str, payload: dict):
    with _WEIGHT_SWEEP_LOCK:
        _WEIGHT_SWEEP_JOBS[job_id]["status"] = "running"
    try:
        result = _compute_weight_sweep(payload, job_id)
        with _WEIGHT_SWEEP_LOCK:
            job = _WEIGHT_SWEEP_JOBS.get(job_id)
            if job is not None:
                job.update({"status":"completed","progress":job["total"],"result":result,"completed_at":datetime.now(timezone.utc).isoformat()})
    except Exception as exc:
        logging.exception("Weight sweep job %s failed", job_id)
        with _WEIGHT_SWEEP_LOCK:
            job = _WEIGHT_SWEEP_JOBS.get(job_id)
            if job is not None:
                job.update({"status":"failed","error":str(exc)[:1000],"completed_at":datetime.now(timezone.utc).isoformat()})

@app.post("/api/backtest/weight-sweep")
def start_backtest_weight_sweep(payload:dict[str,Any], background_tasks: BackgroundTasks):
    job_id = str(uuid.uuid4())
    # 60 profiles × up to 23 monthly windows; progress total is refined by worker.
    with _WEIGHT_SWEEP_LOCK:
        _WEIGHT_SWEEP_JOBS[job_id] = {"job_id":job_id,"status":"queued","progress":0,"total":1380,"message":"Queued 60-profile weight sweep"}
    background_tasks.add_task(_weight_sweep_worker, job_id, dict(payload))
    return {"job_id":job_id,"status":"queued","progress":0,"total":1380,"message":"60-profile weight sweep queued"}

@app.get("/api/backtest/weight-sweep/{job_id}")
def get_backtest_weight_sweep(job_id:str):
    with _WEIGHT_SWEEP_LOCK:
        job = _WEIGHT_SWEEP_JOBS.get(job_id)
        if job is None:
            raise HTTPException(404,"Weight sweep job not found. It may have expired after a server restart.")
        # Avoid returning bulky result while queued/running.
        return dict(job)

def _compute_weight_sweep(payload:dict[str,Any], job_id:str|None=None):
    """Compare a predeclared set of V2 price-factor weights on identical 60-calendar-day windows.
    The first 70% of chronological windows selects weights; the final 30% is untouched holdout.
    """
    import pandas as pd
    base=dict(payload)
    try: strategy=StrategyPayload(**base.get("strategy",{})).model_dump()
    except Exception as e: raise HTTPException(422,str(e))
    capital=float(base.get("starting_capital",5000)); benchmark=str(base.get("benchmark","SPY")).upper()
    syms=list(dict.fromkeys(strategy["universe"][:100]+[benchmark]))
    histories,status=fetch_market_histories(syms,period="3y",min_observations=220)
    valid=[t for t in strategy["universe"][:100] if t in histories and histories[t] is not None and len(histories[t])>=220]
    if len(valid)<2 or benchmark not in histories: raise HTTPException(502,"Insufficient common historical price data. Refresh market history and retry.")
    common=sorted(set.intersection(*[set(histories[t].index) for t in valid]+[set(histories[benchmark].index)]))
    if len(common)<500: raise HTTPException(502,"At least two years plus indicator warm-up are required for weight testing.")
    last=pd.Timestamp(common[-1]).normalize()
    def on_or_after(day): return next((d for d in common if pd.Timestamp(d).normalize()>=pd.Timestamp(day).normalize()),None)
    def on_or_before(day): return next((d for d in reversed(common) if pd.Timestamp(d).normalize()<=pd.Timestamp(day).normalize()),None)
    windows=[]
    # 23 monthly-start windows, all exactly two calendar months by construction.
    for offset in range(23,0,-1):
        st=last-pd.DateOffset(months=offset+1); en=st+pd.DateOffset(months=2)-pd.Timedelta(days=1)
        a=on_or_after(st); b=on_or_before(min(en,last))
        if a is not None and b is not None and a<b and (pd.Timestamp(b).normalize()-pd.Timestamp(a).normalize()).days>=50:
            windows.append({"window_id":f"W{len(windows)+1:02d}","start":str(pd.Timestamp(a).date()),"end":str(pd.Timestamp(b).date())})
    if len(windows)<12: raise HTTPException(502,"Not enough complete two-month windows to run a reliable weight sweep.")
    # Deliberately small, predeclared, interpretable search grid; avoid an enormous in-sample fishing expedition.
    profiles=[
      {"momentum":35,"relative_strength":25,"trend_quality":15,"risk":10,"liquidity":10,"volume_confirmation":5},
      {"momentum":25,"relative_strength":35,"trend_quality":15,"risk":10,"liquidity":10,"volume_confirmation":5},
      {"momentum":20,"relative_strength":20,"trend_quality":30,"risk":10,"liquidity":10,"volume_confirmation":10},
      {"momentum":30,"relative_strength":25,"trend_quality":20,"risk":15,"liquidity":5,"volume_confirmation":5},
      {"momentum":25,"relative_strength":25,"trend_quality":20,"risk":20,"liquidity":5,"volume_confirmation":5},
      {"momentum":25,"relative_strength":25,"trend_quality":15,"risk":10,"liquidity":15,"volume_confirmation":10},
      {"momentum":20,"relative_strength":25,"trend_quality":20,"risk":15,"liquidity":10,"volume_confirmation":10},
      {"momentum":40,"relative_strength":20,"trend_quality":15,"risk":10,"liquidity":10,"volume_confirmation":5},
      {"momentum":20,"relative_strength":40,"trend_quality":15,"risk":10,"liquidity":10,"volume_confirmation":5},
      {"momentum":20,"relative_strength":20,"trend_quality":20,"risk":20,"liquidity":10,"volume_confirmation":10},
      {"momentum":30,"relative_strength":20,"trend_quality":20,"risk":10,"liquidity":10,"volume_confirmation":10},
      {"momentum":25,"relative_strength":25,"trend_quality":25,"risk":10,"liquidity":5,"volume_confirmation":10},
      {"momentum":25,"relative_strength":25,"trend_quality":20,"risk":10,"liquidity":10,"volume_confirmation":10}
    ]
    # Expand the hand-picked seed set into a reproducible, broad search of 60
    # distinct profiles. Every factor stays between 5% and 40%, in 5-point
    # increments, and every profile sums to 100%. The seed makes runs comparable.
    rng = random.Random(20261227)
    seen = {tuple(p[k] for k in ("momentum","relative_strength","trend_quality","risk","liquidity","volume_confirmation")) for p in profiles}
    factor_keys = ("momentum","relative_strength","trend_quality","risk","liquidity","volume_confirmation")
    while len(profiles) < 60:
        units = [1] * 6
        remaining = 20 - 6
        for _ in range(remaining):
            units[rng.randrange(6)] += 1
        rng.shuffle(units)
        candidate = {k: int(v * 5) for k, v in zip(factor_keys, units)}
        signature = tuple(candidate[k] for k in factor_keys)
        if max(candidate.values()) > 40 or signature in seen:
            continue
        seen.add(signature)
        profiles.append(candidate)
    split=max(1,min(len(windows)-1,int(len(windows)*0.70)))
    rows=[]
    total_runs=len(profiles)*len(windows)
    if job_id:
        with _WEIGHT_SWEEP_LOCK:
            if job_id in _WEIGHT_SWEEP_JOBS:
                _WEIGHT_SWEEP_JOBS[job_id].update({"total":total_runs,"message":"Running historical simulations"})
    for pi,weights in enumerate(profiles,1):
        for wi,w in enumerate(windows):
            run={**base,"strategy":strategy,"period":"3y","benchmark":benchmark,"starting_capital":capital,
                 "simulation_start":w["start"],"simulation_end":w["end"],"scoring_model":"v2","v2_weights":weights,
                 "regime_filter":False,"adaptive_sizing":False,"stop_atr":float(base.get("stop_atr",2.0)),
                 "target_r":float(base.get("target_r",1.5)),"rebalance_days":int(base.get("rebalance_days",5)),
                 "min_hold_days":int(base.get("min_hold_days",0))}
            try:
                r=backtest(run); spy=(r.get("benchmark_result") or {}).get("buy_hold_return_pct")
                rows.append({**w,"profile_id":pi,"weights":weights,"split":"train" if wi<split else "holdout",
                  "return_pct":r["total_return_pct"],"spy_return_pct":spy,
                  "excess_pp":round(r["total_return_pct"]-(spy or 0),2),"max_drawdown_pct":r["max_drawdown_pct"],
                  "sharpe":r.get("sharpe"),"trades":r.get("closed_trades",0)})
            except HTTPException as e:
                rows.append({**w,"profile_id":pi,"weights":weights,"split":"train" if wi<split else "holdout","error":str(e.detail)})
            finally:
                if job_id:
                    with _WEIGHT_SWEEP_LOCK:
                        job = _WEIGHT_SWEEP_JOBS.get(job_id)
                        if job is not None:
                            job["progress"] = len(rows)
                            job["message"] = f"Completed {len(rows)} of {total_runs} simulations"
    summaries=[]
    for pi,weights in enumerate(profiles,1):
        def stats(split_name):
            rr=[x for x in rows if x["profile_id"]==pi and x["split"]==split_name and "error" not in x]
            if not rr:return {"valid":0,"avg_excess_pp":None,"median_excess_pp":None,"beat_spy":0,"win_rate_pct":None,"worst_excess_pp":None,"avg_drawdown_pct":None,"avg_sharpe":None}
            ex=[x["excess_pp"] for x in rr]
            sharpes=[float(x["sharpe"]) for x in rr if x.get("sharpe") is not None]
            return {"valid":len(rr),"avg_excess_pp":round(sum(ex)/len(ex),2),"median_excess_pp":round(float(pd.Series(ex).median()),2),
              "beat_spy":sum(v>0 for v in ex),"win_rate_pct":round(sum(v>0 for v in ex)/len(ex)*100,1),
              "worst_excess_pp":round(min(ex),2),"avg_drawdown_pct":round(sum(x["max_drawdown_pct"] for x in rr)/len(rr),2),
              "avg_sharpe":round(sum(sharpes)/len(sharpes),2) if sharpes else None}
        tr=stats("train"); ho=stats("holdout")
        # Selection objective rewards average excess and consistency, penalizes severe negative windows and drawdown.
        objective=(-999 if tr["valid"]<max(4,split-2) else (tr["avg_excess_pp"] or -999)+0.035*((tr["win_rate_pct"] or 0)-50)+0.10*(tr["worst_excess_pp"] or 0)-0.08*abs(tr["avg_drawdown_pct"] or 0))
        holdout_pass = bool(ho["valid"] >= max(2, len(windows)-split-1) and (ho["avg_excess_pp"] or -999) > 0 and (ho["win_rate_pct"] or 0) >= 60)
        summaries.append({"profile_id":pi,"weights":weights,"train":tr,"holdout":ho,"selection_score":round(objective,3),"holdout_validation":"PASS" if holdout_pass else "NOT PASSED"})
    ranked=sorted(summaries,key=lambda x:x["selection_score"],reverse=True)
    best=ranked[0] if ranked else None
    # Expanding-window walk-forward: for each later window, select a profile
    # using only earlier windows, then score that chosen profile on the next
    # unseen window. No future/holdout observations enter the selection step.
    walk_forward=[]
    warmup=max(5, min(8, split-1))
    for wi in range(warmup, len(windows)):
        prior=[]
        for pi, weights in enumerate(profiles,1):
            hist=[x for x in rows if x["profile_id"]==pi and "error" not in x and windows.index(next(w for w in windows if w["window_id"]==x["window_id"])) < wi]
            if len(hist)<warmup: continue
            ex=[x["excess_pp"] for x in hist]
            score=sum(ex)/len(ex)+0.035*((sum(v>0 for v in ex)/len(ex)*100)-50)+0.10*min(ex)-0.08*abs(sum(x["max_drawdown_pct"] for x in hist)/len(hist))
            prior.append((score,pi,weights))
        if not prior: continue
        _,chosen_id,chosen_weights=max(prior,key=lambda z:z[0])
        test=next((x for x in rows if x["profile_id"]==chosen_id and x["window_id"]==windows[wi]["window_id"] and "error" not in x),None)
        if test:
            walk_forward.append({"window_id":test["window_id"],"start":test["start"],"end":test["end"],"profile_id":chosen_id,"weights":chosen_weights,"return_pct":test["return_pct"],"spy_return_pct":test["spy_return_pct"],"excess_pp":test["excess_pp"],"max_drawdown_pct":test["max_drawdown_pct"]})
    wf_excess=[x["excess_pp"] for x in walk_forward]
    walk_forward_summary={"windows":len(walk_forward),"avg_excess_pp":round(sum(wf_excess)/len(wf_excess),2) if wf_excess else None,"beat_spy":sum(v>0 for v in wf_excess),"win_rate_pct":round(sum(v>0 for v in wf_excess)/len(wf_excess)*100,1) if wf_excess else None,"worst_excess_pp":round(min(wf_excess),2) if wf_excess else None,"method":"Expanding-window selection: each test window uses only earlier windows to select its factor profile."}
    response = {"study":"two_month_weight_sweep","data_start":str(pd.Timestamp(common[0]).date()),"data_end":str(last.date()),
      "window_count":len(windows),"train_windows":split,"holdout_windows":len(windows)-split,"profiles_tested":len(profiles),
      "simulation_count":len(rows),"best_training_profile":best,"rankings":ranked,"results":rows,
      "validation_summary":{"profiles_passing_holdout":sum(1 for x in ranked if x["holdout_validation"]=="PASS"),"holdout_rule":"Positive average excess versus SPY and at least 60% of valid holdout windows beating SPY. This is a diagnostic threshold, not a guarantee."},
      "walk_forward_summary":walk_forward_summary,"walk_forward_results":walk_forward,
      "warnings":list(status.get("warnings",[]))+["60 reproducible profiles were tested. Profiles are ranked only on the earlier 70% of chronological two-month windows; the later 30% is held out and never used to rank or tune them.",
      "Windows overlap by design; win rates are descriptive and not independent observations.",
      "V2 factors are price-derived proxies: trend quality, relative strength, momentum, volatility risk, liquidity and volume confirmation. No point-in-time fundamentals, commissions, slippage or taxes are modeled.",
      "No weighting can be guaranteed to beat SPY consistently; a strong holdout result is evidence to investigate, not a forecast."]}
    # Pandas/NumPy scalars (especially numpy.int64 counts) are not JSON serializable by FastAPI.
    # Normalize the complete nested response before it reaches FastAPI's response encoder.
    def _json_safe(value):
        if isinstance(value, dict):
            return {str(k): _json_safe(v) for k, v in value.items()}
        if isinstance(value, (list, tuple, set)):
            return [_json_safe(v) for v in value]
        if value is None or isinstance(value, (str, int, bool)):
            return value
        if isinstance(value, float):
            import math
            return value if math.isfinite(value) else None
        # NumPy scalar types expose item(); convert them to native Python values.
        item = getattr(value, "item", None)
        if callable(item):
            try:
                return _json_safe(item())
            except (TypeError, ValueError):
                pass
        # Convert pandas timestamps and other date-like scalar objects to ISO text.
        if type(value).__module__.startswith("pandas") and callable(getattr(value, "isoformat", None)):
            return value.isoformat()
        return str(value)
    return _json_safe(response)


@app.post("/api/backtest/experiment")
def backtest_experiment(payload:dict[str,Any]):
    """Compare model architecture and risk settings over identical dates and universe."""
    base=dict(payload)
    try: strategy=StrategyPayload(**base.get("strategy",{})).model_dump()
    except Exception as e: raise HTTPException(422,str(e))
    period=str(base.get("period","2y")).lower()
    if period not in {"1y","2y","3y","5y"}: raise HTTPException(422,"Period must be 1y, 2y, 3y, or 5y.")
    model_variants=base.get("model_variants",["original","v2","v2_regime","v2_regime_adaptive"])
    valid_variants={"original","v2","v2_regime","v2_regime_adaptive"}
    if not model_variants or any(v not in valid_variants for v in model_variants):
        raise HTTPException(422,"Unknown model variant.")
    stops=base.get("stop_atr_values",[1.5,2.0,2.5])
    targets=base.get("target_r_values",[1.5,2.0])
    rebalances=base.get("rebalance_days_values",[5,10])
    scores=base.get("min_score_values",[strategy["min_score"]])
    holds=base.get("min_hold_days_values",[0])
    combos=[(variant,float(st),float(tg),int(rb),float(sc),int(mh)) for variant in model_variants
            for st in stops for tg in targets for rb in rebalances for sc in scores for mh in holds]
    if not combos or len(combos)>72: raise HTTPException(422,"Choose no more than 72 experiment combinations.")
    results=[]
    for n,(variant,st,tg,rb,sc,mh) in enumerate(combos,1):
        regime=variant in {"v2_regime","v2_regime_adaptive"}
        adaptive=variant=="v2_regime_adaptive"
        run_payload={**base,"strategy":strategy,"scoring_model":"original" if variant=="original" else "v2",
            "regime_filter":regime,"adaptive_sizing":adaptive,"stop_atr":st,"target_r":tg,
            "rebalance_days":rb,"min_score":sc,"min_hold_days":mh}
        try:
            r=backtest(run_payload)
            results.append({"experiment":n,"model_variant":variant,
                "settings":{"model_variant":variant,"stop_atr":st,"target_r":tg,"rebalance_days":rb,
                            "min_score":sc,"min_hold_days":mh,"regime_filter":regime,"adaptive_sizing":adaptive},
                "total_return_pct":r["total_return_pct"],"annualized_return_pct":r["annualized_return_pct"],
                "max_drawdown_pct":r["max_drawdown_pct"],"profit_factor":r["profit_factor"],
                "win_rate_pct":r["win_rate_pct"],"closed_trades":r["closed_trades"],
                "ending_value":r["ending_value"],"sharpe":r["sharpe"],
                "benchmark_return_pct":(r.get("benchmark_result") or {}).get("buy_hold_return_pct"),
                "excess_return_pct":round(r["total_return_pct"]-(r.get("benchmark_result") or {}).get("buy_hold_return_pct",0),2),
                "realized_pnl":r["realized_pnl"],"unrealized_pnl":r["unrealized_pnl"]})
        except HTTPException as e:
            results.append({"experiment":n,"model_variant":variant,
                "settings":{"model_variant":variant,"stop_atr":st,"target_r":tg,"rebalance_days":rb,
                            "min_score":sc,"min_hold_days":mh,"regime_filter":regime,"adaptive_sizing":adaptive},
                "error":str(e.detail)})
    valid=[x for x in results if "error" not in x]
    by_return=sorted(valid,key=lambda x:x["total_return_pct"],reverse=True)
    by_drawdown=sorted(valid,key=lambda x:x["max_drawdown_pct"],reverse=True)
    by_sharpe=sorted(valid,key=lambda x:(x["sharpe"] if x["sharpe"] is not None else -999),reverse=True)
    return {"period":period,"starting_capital":float(base.get("starting_capital",5000)),
        "benchmark":str(base.get("benchmark","SPY")).upper(),"experiment_count":len(results),
        "valid_count":len(valid),"results":results,
        "rankings":{"highest_return":[x["experiment"] for x in by_return],
                    "lowest_drawdown":[x["experiment"] for x in by_drawdown],
                    "best_sharpe":[x["experiment"] for x in by_sharpe]},
        "best_return":by_return[0] if by_return else None,
        "best_drawdown":by_drawdown[0] if by_drawdown else None,
        "best_sharpe":by_sharpe[0] if by_sharpe else None,
        "model_comparison":{variant:{"count":sum(1 for x in valid if x["model_variant"]==variant),
            "average_return_pct":round(sum(x["total_return_pct"] for x in valid if x["model_variant"]==variant)/
                max(1,sum(1 for x in valid if x["model_variant"]==variant)),2),
            "best_return_pct":max([x["total_return_pct"] for x in valid if x["model_variant"]==variant],default=None),
            "average_excess_return_pct":round(sum(x["excess_return_pct"] for x in valid if x["model_variant"]==variant)/
                max(1,sum(1 for x in valid if x["model_variant"]==variant)),2)}
            for variant in model_variants},
        "methodology":"All variants use identical dates, capital, benchmark, universe and parameter grid. Original scoring is compared with V2 price-only scoring, V2 plus bearish-regime entry filter, and V2 plus regime filter and adaptive sizing. Rankings are in-sample diagnostics, not proof of future outperformance. Use a separate untouched holdout period before selecting a model."}

if os.path.isdir("dist"):
    from fastapi.staticfiles import StaticFiles
    app.mount("/",StaticFiles(directory="dist",html=True),name="frontend")
