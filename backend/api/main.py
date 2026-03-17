from __future__ import annotations

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.routers import (
    alerts,
    chat,
    insights,
    investments,
    networth,
    plaid,
    retirement,
    scenarios,
    spending,
    sync,
    transactions,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    from graph.finance_graph import init_graph
    from scheduler.daily_jobs import start_scheduler
    await init_graph()
    scheduler = start_scheduler()
    yield
    # Shutdown
    scheduler.shutdown(wait=False)


app = FastAPI(title="AI Financial Dashboard", version="1.0.0", lifespan=lifespan)

# ── CORS ──────────────────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routers ───────────────────────────────────────────────────────────────────
app.include_router(networth.router, prefix="/api")
app.include_router(spending.router, prefix="/api")
app.include_router(transactions.router, prefix="/api")
app.include_router(investments.router, prefix="/api")
app.include_router(retirement.router, prefix="/api")
app.include_router(scenarios.router, prefix="/api")
app.include_router(alerts.router, prefix="/api")
app.include_router(insights.router, prefix="/api")
app.include_router(chat.router, prefix="/api")
app.include_router(sync.router, prefix="/api")
app.include_router(plaid.router, prefix="/api")


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "version": "1.0.0"}
