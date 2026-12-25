import asyncio
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict
from zoneinfo import ZoneInfo

import httpx

from app.history import flatten_api_response, read_history, write_snapshot


class WynnPoolService:
    def __init__(self, client: httpx.AsyncClient, api_url: str, csv_path: Path, timezone: ZoneInfo):
        self._client = client
        self._api_url = api_url
        self._csv_path = csv_path
        self._timezone = timezone
        self._sync_lock = asyncio.Lock()

    async def sync(self) -> Dict[str, Any]:
        async with self._sync_lock:
            snapshot_date = self._most_recent_saturday(datetime.now(self._timezone).date())
            history = await asyncio.to_thread(read_history, self._csv_path)
            if any(row["date"] == snapshot_date.isoformat() for row in history):
                return {
                    "snapshot_date": snapshot_date.isoformat(),
                    "updated": False,
                    "reason": "snapshot_already_exists",
                }

            response = await self._client.get(self._api_url)
            response.raise_for_status()
            payload = response.json()
            rows = flatten_api_response(payload, snapshot_date)
            await asyncio.to_thread(write_snapshot, self._csv_path, snapshot_date, rows)

            return {
                "snapshot_date": snapshot_date.isoformat(),
                "updated": True,
                "pool_count": len({(row["type"], row["internalName"]) for row in rows}),
                "reward_count": len(rows),
            }

    async def history(self) -> list:
        return await asyncio.to_thread(read_history, self._csv_path)

    @staticmethod
    def _most_recent_saturday(current_date: date) -> date:
        days_since_saturday = (current_date.weekday() - 5) % 7
        return current_date - timedelta(days=days_since_saturday)
