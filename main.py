import os
from datetime import datetime, timezone
from typing import Literal
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from pathlib import Path
from fastapi.staticfiles import StaticFiles

app = FastAPI(title="Atlas Investment Intelligence API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:5173").split(","), allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

class ResearchRequest(BaseModel):
    ticker: str = Field(min_length=1, max_length=12)
    horizon: Literal["short", "medium", "long"] = "medium"
    context: str = Field(default="", max_length=5000)

class LevelRequest(BaseModel):
    price: float = Field(gt=0)
    atr: float = Field(gt=0)
    risk_reward: float = Field(default=2.0, gt=0.5, le=8)
    horizon: Literal["short", "medium", "long"] = "medium"

@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "atlas-api", "timestamp": datetime.now(timezone.utc).isoformat(), "market_data": "not_configured", "ai_provider": "ollama_local"}

@app.get("/api/discovery/demo")
async def demo_discovery(horizon: str = "all"):
    # Intentionally no live quote claims. Frontend fixtures are illustrative only.
    return {"mode": "demo", "data_status": "illustrative_not_live", "horizon": horizon, "message": "Connect a licensed market-data provider before treating results as current."}

@app.post("/api/levels/calculate")
async def calculate_levels(req: LevelRequest):
    # Transparent example rule: ATR stop distance is horizon-scaled; not a validated strategy.
    multiplier = {"short": 1.5, "medium": 2.0, "long": 2.8}[req.horizon]
    stop = req.price - req.atr * multiplier
    risk = req.price - stop
    target = req.price + risk * req.risk_reward
    return {"entry_reference": round(req.price, 2), "stop": round(stop, 2), "target": round(target, 2), "risk_per_share": round(risk, 2), "reward_risk": req.risk_reward, "method": f"ATR x {multiplier}; illustrative rule requiring backtesting"}

@app.post("/api/research/local")
async def local_research(req: ResearchRequest):
    base = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    model = os.getenv("OLLAMA_MODEL", "llama3.2")
    prompt = f"You are a cautious equity and ETF research assistant. Analyze {req.ticker.upper()} for a {req.horizon}-term horizon. Context: {req.context}. Return: business/ETF overview, bullish evidence, bearish evidence, upcoming catalysts to verify, key risks, data gaps, and what would invalidate the thesis. Do not invent current prices, facts, sources, or guaranteed returns. State when data is missing. This is research, not personalized financial advice."
    try:
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(f"{base}/api/generate", json={"model": model, "prompt": prompt, "stream": False})
            response.raise_for_status()
            payload = response.json()
        return {"provider": "ollama", "model": model, "ticker": req.ticker.upper(), "research": payload.get("response", ""), "generated_at": datetime.now(timezone.utc).isoformat()}
    except httpx.ConnectError:
        raise HTTPException(status_code=503, detail="Ollama is not reachable. Start Ollama and pull the configured model.")
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail=f"Ollama returned HTTP {exc.response.status_code}.")
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="Local model request timed out.")
if Path("dist").exists():
    app.mount(
        "/",
        StaticFiles(directory="dist", html=True),
        name="frontend"
    )
