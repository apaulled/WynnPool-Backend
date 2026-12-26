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
            current_datetime = datetime.now(self._timezone)
            if self._is_friday_before_cutoff(current_datetime):
                return {
                    "snapshot_date": current_datetime.date().isoformat(),
                    "updated": False,
                    "reason": "before_snapshot_cutoff",
                }

            snapshot_date = self._most_recent_friday(current_datetime)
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
            written = await asyncio.to_thread(write_snapshot, self._csv_path, snapshot_date, rows)
            if not written:
                return {
                    "snapshot_date": snapshot_date.isoformat(),
                    "updated": False,
                    "reason": "snapshot_already_exists",
                }

            return {
                "snapshot_date": snapshot_date.isoformat(),
                "updated": True,
                "pool_count": len({(row["type"], row["internalName"]) for row in rows}),
                "reward_count": len(rows),
            }

    async def history(self) -> list:
        return await asyncio.to_thread(read_history, self._csv_path)

    @staticmethod
    def _is_friday_before_cutoff(current_datetime: datetime) -> bool:
        return current_datetime.weekday() == 4 and (
            current_datetime.hour,
            current_datetime.minute,
        ) < (14, 30)

    @staticmethod
    def _most_recent_friday(current_datetime: datetime) -> date:
        days_since_friday = (current_datetime.weekday() - 4) % 7
        if WynnPoolService._is_friday_before_cutoff(current_datetime):
            days_since_friday += 7
        return (current_datetime - timedelta(days=days_since_friday)).date()
