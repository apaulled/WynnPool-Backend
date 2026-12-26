import asyncio
from contextlib import asynccontextmanager
from typing import Literal, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware

from app.history import build_graph, build_odds
from app.service import WynnPoolService
from app.settings import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    try:
        timezone = ZoneInfo(settings.timezone_name)
    except ZoneInfoNotFoundError as error:
        raise RuntimeError("Unknown TIMEZONE: " + settings.timezone_name) from error

    settings.csv_path.parent.mkdir(parents=True, exist_ok=True)
    async with httpx.AsyncClient(timeout=30.0) as client:
        service = WynnPoolService(client, settings.api_url, settings.csv_path, timezone)
        scheduler = AsyncIOScheduler(timezone=timezone)
        scheduler.add_job(
            service.sync,
            CronTrigger(day_of_week="fri", hour=14, minute=30, timezone=timezone),
            id="weekly-pool-sync",
            replace_existing=True,
            coalesce=True,
            max_instances=1,
            misfire_grace_time=6 * 60 * 60,
        )
        scheduler.start()
        app.state.service = service
        app.state.scheduler = scheduler
        try:
            yield
        finally:
            scheduler.shutdown(wait=False)


app = FastAPI(title="WynnPool Backend", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(get_settings().cors_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


def get_service(request: Request) -> WynnPoolService:
    return request.app.state.service


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/api/sync")
async def trigger_sync(request: Request):
    try:
        result = await get_service(request).sync()
    except httpx.HTTPError as error:
        raise HTTPException(status_code=502, detail="Wynncraft API request failed") from error
    except (ValueError, TypeError) as error:
        raise HTTPException(status_code=502, detail="Wynncraft API returned invalid pool data") from error
    return result


@app.get("/api/views/graph")
async def graph(
    request: Request,
    name: Optional[str] = Query(default=None, description="Pool internalName"),
    reward: Optional[str] = Query(default=None, description="Exact reward name"),
    pool_type: Optional[Literal["camp", "raid"]] = Query(default=None, alias="type"),
):
    rows = await get_service(request).history()
    return build_graph(rows, pool_name=name, reward_name=reward, pool_type=pool_type)


@app.get("/api/views/odds")
async def odds(
    request: Request,
    name: Optional[str] = Query(default=None, description="Pool internalName"),
    pool_type: Optional[Literal["camp", "raid"]] = Query(default=None, alias="type"),
):
    rows = await get_service(request).history()
    return build_odds(rows, pool_type=pool_type, pool_name=name)
