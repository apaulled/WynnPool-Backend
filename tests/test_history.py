import tempfile
import unittest
from datetime import date
from pathlib import Path

from app.history import build_graph, build_odds, flatten_api_response, read_history, write_snapshot


class HistoryTests(unittest.TestCase):
    def test_flatten_api_response_maps_camp_and_optional_tier(self):
        payload = [
            {
                "type": "CAMP",
                "internalName": "camp-a",
                "rewards": [
                    {"name": "Emerald", "type": "CURRENCY", "amount": 12, "always": False},
                ],
            }
        ]

        rows = flatten_api_response(payload, date(2026, 1, 3))

        self.assertEqual(
            rows,
            [
                {
                    "date": "2026-01-03",
                    "type": "camp",
                    "internalName": "camp-a",
                    "reward.name": "Emerald",
                    "reward.type": "CURRENCY",
                    "reward.amount": 12,
                    "reward.tier": "",
                }
            ],
        )

    def test_write_snapshot_does_not_replace_same_date_and_keeps_other_dates(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.csv"
            first = flatten_api_response(
                [{"type": "CAMP", "internalName": "camp-a", "rewards": [
                    {"name": "Old", "type": "ITEM", "amount": 1}
                ]}],
                date(2026, 1, 3),
            )
            next_week = flatten_api_response(
                [{"type": "CAMP", "internalName": "camp-a", "rewards": [
                    {"name": "Next", "type": "ITEM", "amount": 2}
                ]}],
                date(2026, 1, 10),
            )
            replacement = flatten_api_response(
                [{"type": "CAMP", "internalName": "camp-a", "rewards": [
                    {"name": "Updated", "type": "ITEM", "amount": 3}
                ]}],
                date(2026, 1, 3),
            )

            self.assertTrue(write_snapshot(path, date(2026, 1, 3), first))
            self.assertTrue(write_snapshot(path, date(2026, 1, 10), next_week))
            self.assertFalse(write_snapshot(path, date(2026, 1, 3), replacement))

            rows = read_history(path)
            self.assertEqual([row["reward.name"] for row in rows], ["Old", "Next"])

    def test_graph_filters_create_pool_and_reward_series_with_zero_weeks(self):
        rows = [
            self._row("2026-01-03", "camp-a", "Relic", "ITEM", 1),
            self._row("2026-01-03", "camp-b", "Relic", "ITEM", 2),
            self._row("2026-01-10", "camp-b", "Relic", "ITEM", 1),
            self._row("2026-01-10", "camp-a", "Rune", "ITEM", 4),
        ]

        by_reward = build_graph(rows, reward_name="Relic")
        self.assertEqual(
            [(series["internalName"], [point["value"] for point in series["points"]])
             for series in by_reward["series"]],
            [("camp-a", [1, 0]), ("camp-b", [1, 1])],
        )

        by_pool = build_graph(rows, pool_name="camp-a")
        self.assertEqual(
            [(series["reward"]["name"], [point["value"] for point in series["points"]])
             for series in by_pool["series"]],
            [("Relic", [1, 0]), ("Rune", [0, 1])],
        )

    def test_graph_filter_options_respect_selected_pool_type(self):
        rows = [
            self._row("2026-01-03", "shared-name", "Camp Reward", "ITEM", 1),
            {
                **self._row("2026-01-03", "shared-name", "Raid Reward", "ITEM", 1),
                "type": "raid",
            },
        ]

        graph = build_graph(rows, pool_type="camp")

        self.assertEqual(
            [reward["name"] for reward in graph["filters"]["rewards"]],
            ["Camp Reward"],
        )

    def test_graph_excludes_weeks_without_selected_pool_type_data(self):
        rows = [
            self._row("2026-01-03", "camp-a", "Other", "ITEM", 1),
            {
                **self._row("2026-01-10", "raid-a", "Relic", "ITEM", 2),
                "type": "raid",
            },
            {
                **self._row("2026-01-17", "raid-a", "Relic", "ITEM", 3),
                "type": "raid",
            },
        ]

        graph = build_graph(rows, reward_name="Relic", pool_type="raid")

        self.assertEqual(graph["weeks"], ["2026-01-10", "2026-01-17"])
        self.assertEqual(
            [point["date"] for point in graph["series"][0]["points"]],
            ["2026-01-10", "2026-01-17"],
        )

    def test_odds_use_presence_per_week_and_amount_over_all_weeks(self):
        rows = [
            self._row("2026-01-03", "camp-a", "Relic", "ITEM", 2),
            self._row("2026-01-03", "camp-a", "Relic", "ITEM", 3),
            self._row("2026-01-10", "camp-a", "Rune", "ITEM", 4),
        ]

        odds = build_odds(rows)
        relic = odds["pools"][0]["rewards"][0]

        self.assertEqual(odds["recorded_weeks"], 2)
        self.assertEqual(relic["weeks_present"], 1)
        self.assertEqual(relic["appearance_probability"], 0.5)
        self.assertEqual(relic["total_amount"], 5)
        self.assertEqual(relic["amount_share_per_week"], 2.5)

    def test_odds_denominator_is_pool_type_specific_in_all_pools_view(self):
        rows = [
            self._row("2026-01-03", "camp-a", "Other", "ITEM", 1),
            {
                **self._row("2026-01-10", "raid-a", "Relic", "ITEM", 2),
                "type": "raid",
            },
            {
                **self._row("2026-01-17", "raid-a", "Other", "ITEM", 1),
                "type": "raid",
            },
        ]

        odds = build_odds(rows)
        camp_pool = next(pool for pool in odds["pools"] if pool["type"] == "camp")
        raid_pool = next(pool for pool in odds["pools"] if pool["type"] == "raid")
        relic = next(
            reward for reward in raid_pool["rewards"] if reward["name"] == "Relic"
        )

        self.assertEqual(odds["recorded_weeks"], 3)
        self.assertEqual(camp_pool["recorded_weeks"], 1)
        self.assertEqual(raid_pool["recorded_weeks"], 2)
        self.assertEqual(relic["appearance_probability"], 0.5)
        self.assertEqual(relic["amount_share_per_week"], 1)

    @staticmethod
    def _row(snapshot_date, pool_name, reward_name, reward_type, amount):
        return {
            "date": snapshot_date,
            "type": "camp",
            "internalName": pool_name,
            "reward.name": reward_name,
            "reward.type": reward_type,
            "reward.amount": amount,
            "reward.tier": "",
        }


if __name__ == "__main__":
    unittest.main()
