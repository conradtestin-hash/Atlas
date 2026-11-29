# Atlas — AI Investment Research

A standalone React + FastAPI investment research application. It does not depend on the user's existing InvestingApp.

## Included in this starter
- Dark responsive investment dashboard with $10,000 hypothetical portfolio.
- Stock + ETF discovery, short/medium/long horizons, ranked sample opportunities.
- Deterministic ATR-based example trade-plan calculations and position sizing.
- Optional local Ollama research endpoint; no ChatGPT API key required.
- FastAPI backend with health, demo discovery, and Ollama research endpoints.
- Docker Compose for local PostgreSQL, Ollama, backend and frontend.

## Important data status
The bundled opportunities are clearly marked **DEMO DATA**. They are illustrative fixtures, not live quotes or investment recommendations. No live market-data provider is wired in yet. Before real use, add a licensed market-data provider, timestamp/market-session metadata, durable authentication, migrations, monitoring and backtests.

## Run locally (frontend demo)
1. Install Node.js 20+.
2. `cd frontend && npm install && npm run dev`
3. Open http://localhost:5173

## Run API
1. Python 3.11+
2. `cd backend && python -m venv .venv`
3. Activate the environment, then `pip install -r requirements.txt`
4. `uvicorn app.main:app --reload --port 8000`

Set `OLLAMA_BASE_URL=http://localhost:11434` and `OLLAMA_MODEL=llama3.2` to enable local AI research. Install Ollama separately and pull a model, e.g. `ollama pull llama3.2`.

## Docker
`docker compose up --build`

Ollama model download is separate: `docker compose exec ollama ollama pull llama3.2`.

## Next production steps
1. Connect a licensed market-data provider and persist source + timestamp on every observation.
2. Add universe ingestion for U.S.-listed stocks and ETFs, corporate-action handling and ETF metadata.
3. Add scheduled screening, backtesting, walk-forward validation and recommendation outcome tracking.
4. Add user auth, encrypted secrets, audit logs and alerts.
5. Keep broker execution disabled; recommendations require user review.
