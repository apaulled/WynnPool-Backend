import asyncio
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import httpx

from app.history import flatten_api_response, read_history, write_snapshot
from app.service import WynnPoolService


class ServiceTests(unittest.TestCase):
    def test_most_recent_friday_observes_230_pm_cutoff(self):
        self.assertEqual(
            WynnPoolService._most_recent_friday(
                datetime(2026, 1, 9, 14, 29, tzinfo=ZoneInfo("America/New_York"))
            ),
            date(2026, 1, 2),
        )
        self.assertEqual(
            WynnPoolService._most_recent_friday(
                datetime(2026, 1, 9, 14, 30, tzinfo=ZoneInfo("America/New_York"))
            ),
            date(2026, 1, 9),
        )
        self.assertEqual(
            WynnPoolService._most_recent_friday(
                datetime(2026, 1, 10, 12, 0, tzinfo=ZoneInfo("America/New_York"))
            ),
            date(2026, 1, 9),
        )
        self.assertEqual(
            WynnPoolService._most_recent_friday(
                datetime(2026, 1, 8, 12, 0, tzinfo=ZoneInfo("America/New_York"))
            ),
            date(2026, 1, 2),
        )

    def test_sync_fetches_and_persists_api_snapshot(self):
        payload = self._payload()
        transport = httpx.MockTransport(
            lambda request: httpx.Response(200, json=payload, request=request)
        )

        async def run_sync(path: Path):
            async with httpx.AsyncClient(transport=transport) as client:
                service = WynnPoolService(
                    client,
                    "https://example.test/loot-pools",
                    path,
                    ZoneInfo("America/New_York"),
                )
                return await service.sync()

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.csv"
            with patch("app.service.datetime") as mocked_datetime:
                mocked_datetime.now.return_value = datetime(
                    2026, 1, 9, 14, 30, tzinfo=ZoneInfo("America/New_York")
                )
                result = asyncio.run(run_sync(path))
            saved_rows = read_history(path)

        self.assertEqual(result["snapshot_date"], "2026-01-09")
        self.assertTrue(result["updated"])
        self.assertEqual(result["pool_count"], 1)
        self.assertEqual(result["reward_count"], 1)
        self.assertEqual(saved_rows[0]["type"], "raid")
        self.assertEqual(saved_rows[0]["reward.name"], "Tome")
        self.assertEqual(saved_rows[0]["date"], "2026-01-09")

    def test_sync_skips_api_request_when_recent_friday_exists(self):
        requests = []

        def respond(request):
            requests.append(request)
            return httpx.Response(200, json=self._payload(), request=request)

        transport = httpx.MockTransport(respond)

        async def run_sync(path: Path):
            async with httpx.AsyncClient(transport=transport) as client:
                service = WynnPoolService(
                    client,
                    "https://example.test/loot-pools",
                    path,
                    ZoneInfo("America/New_York"),
                )
                return await service.sync()

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.csv"
            existing_rows = flatten_api_response(
                [
                    {
                        "type": "CAMP",
                        "internalName": "camp-a",
                        "rewards": [{"name": "Old", "type": "ITEM", "amount": 1}],
                    }
                ],
                date(2026, 1, 9),
            )
            write_snapshot(path, date(2026, 1, 9), existing_rows)

            with patch("app.service.datetime") as mocked_datetime:
                mocked_datetime.now.return_value = datetime(
                    2026, 1, 9, 14, 30, tzinfo=ZoneInfo("America/New_York")
                )
                result = asyncio.run(run_sync(path))

            saved_rows = read_history(path)

        self.assertEqual(result["snapshot_date"], "2026-01-09")
        self.assertFalse(result["updated"])
        self.assertEqual(result["reason"], "snapshot_already_exists")
        self.assertEqual(requests, [])
        self.assertEqual([row["reward.name"] for row in saved_rows], ["Old"])

    def test_sync_does_nothing_before_friday_cutoff(self):
        requests = []

        def respond(request):
            requests.append(request)
            return httpx.Response(200, json=self._payload(), request=request)

        transport = httpx.MockTransport(respond)

        async def run_sync(path: Path):
            async with httpx.AsyncClient(transport=transport) as client:
                service = WynnPoolService(
                    client,
                    "https://example.test/loot-pools",
                    path,
                    ZoneInfo("America/New_York"),
                )
                return await service.sync()

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.csv"
            with patch("app.service.datetime") as mocked_datetime:
                mocked_datetime.now.return_value = datetime(
                    2026, 1, 9, 14, 29, tzinfo=ZoneInfo("America/New_York")
                )
                result = asyncio.run(run_sync(path))

        self.assertEqual(result["snapshot_date"], "2026-01-09")
        self.assertFalse(result["updated"])
        self.assertEqual(result["reason"], "before_snapshot_cutoff")
        self.assertEqual(requests, [])
        self.assertEqual(read_history(path), [])

    @staticmethod
    def _payload():
        return [
            {
                "type": "RAID",
                "internalName": "raid-a",
                "rewards": [{"name": "Tome", "type": "TOME", "amount": 1}],
            }
        ]


if __name__ == "__main__":
    unittest.main()
