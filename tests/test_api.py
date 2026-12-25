import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app


class FakeService:
    async def sync(self):
        return {"snapshot_date": "2026-01-03", "pool_count": 1, "reward_count": 1}

    async def history(self):
        return [
            {
                "date": "2026-01-03",
                "type": "camp",
                "internalName": "camp-a",
                "reward.name": "Relic",
                "reward.type": "ITEM",
                "reward.amount": 2,
                "reward.tier": "MYTHIC",
            },
            {
                "date": "2026-01-10",
                "type": "camp",
                "internalName": "camp-a",
                "reward.name": "Rune",
                "reward.type": "ITEM",
                "reward.amount": 4,
                "reward.tier": "",
            },
        ]


class ApiTests(unittest.TestCase):
    def test_manual_sync_and_view_routes(self):
        with tempfile.TemporaryDirectory() as directory:
            csv_path = os.path.join(directory, "history.csv")
            with patch.dict(os.environ, {"HISTORY_CSV_PATH": csv_path}):
                with TestClient(app) as client:
                    app.state.service = FakeService()

                    sync_response = client.post("/api/sync")
                    graph_response = client.get("/api/views/graph?reward=Relic")
                    odds_response = client.get("/api/views/odds?type=camp")

        self.assertEqual(sync_response.status_code, 200)
        self.assertEqual(sync_response.json()["reward_count"], 1)
        self.assertEqual(graph_response.status_code, 200)
        self.assertEqual(graph_response.json()["series"][0]["internalName"], "camp-a")
        self.assertEqual(odds_response.status_code, 200)
        self.assertEqual(odds_response.json()["recorded_weeks"], 2)


if __name__ == "__main__":
    unittest.main()
