import csv
import os
import tempfile
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


CSV_FIELDS = [
    "date",
    "type",
    "internalName",
    "reward.name",
    "reward.type",
    "reward.amount",
    "reward.tier",
]

RewardKey = Tuple[str, str, str]
PoolKey = Tuple[str, str]


def _required_string(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("Expected a non-empty string for " + field)
    return value


def flatten_api_response(payload: Any, snapshot_date: date) -> List[Dict[str, Any]]:
    if not isinstance(payload, list) or not payload:
        raise ValueError("Wynncraft API response must be a non-empty list of pools")

    rows: List[Dict[str, Any]] = []
    for pool in payload:
        if not isinstance(pool, dict):
            raise ValueError("Each loot pool must be an object")

        pool_type = _required_string(pool.get("type"), "pool.type").lower()
        if pool_type not in {"camp", "raid"}:
            raise ValueError("Unsupported loot pool type: " + pool_type)

        internal_name = _required_string(pool.get("internalName"), "pool.internalName")
        rewards = pool.get("rewards")
        if not isinstance(rewards, list):
            raise ValueError("Expected pool.rewards to be a list")

        for reward in rewards:
            if not isinstance(reward, dict):
                raise ValueError("Each reward must be an object")

            amount = reward.get("amount")
            if isinstance(amount, bool) or not isinstance(amount, int):
                raise ValueError("Expected reward.amount to be an integer")

            tier: Optional[str] = reward.get("tier")
            if tier is not None and not isinstance(tier, str):
                raise ValueError("Expected reward.tier to be a string or null")

            rows.append(
                {
                    "date": snapshot_date.isoformat(),
                    "type": pool_type,
                    "internalName": internal_name,
                    "reward.name": _required_string(reward.get("name"), "reward.name"),
                    "reward.type": _required_string(reward.get("type"), "reward.type"),
                    "reward.amount": amount,
                    "reward.tier": tier or "",
                }
            )

    if not rows:
        raise ValueError("Wynncraft API response contained no rewards")
    return rows


def read_history(csv_path: Path) -> List[Dict[str, Any]]:
    if not csv_path.exists():
        return []

    rows: List[Dict[str, Any]] = []
    with csv_path.open("r", encoding="utf-8", newline="") as history_file:
        reader = csv.DictReader(history_file)
        if reader.fieldnames != CSV_FIELDS:
            raise ValueError("History CSV has an unexpected header")

        for row in reader:
            row["reward.amount"] = int(row["reward.amount"])
            rows.append(row)
    return rows


def write_snapshot(csv_path: Path, snapshot_date: date, new_rows: List[Dict[str, Any]]) -> bool:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    existing_rows = read_history(csv_path)
    if any(row["date"] == snapshot_date.isoformat() for row in existing_rows):
        return False

    all_rows = existing_rows + new_rows
    all_rows.sort(
        key=lambda row: (
            row["date"],
            row["type"],
            row["internalName"],
            row["reward.name"],
            row["reward.type"],
            row["reward.tier"],
        )
    )

    temp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            dir=csv_path.parent,
            prefix=".history-",
            suffix=".tmp",
            delete=False,
        ) as temp_file:
            temp_path = Path(temp_file.name)
            writer = csv.DictWriter(temp_file, fieldnames=CSV_FIELDS)
            writer.writeheader()
            writer.writerows(all_rows)

        os.replace(temp_path, csv_path)
    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink()
    return True


def aggregate_rows(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    weeks = sorted({row["date"] for row in rows})
    counts: Dict[Tuple[str, PoolKey, RewardKey], int] = defaultdict(int)
    amounts: Dict[Tuple[PoolKey, RewardKey], int] = defaultdict(int)
    appearances: Dict[Tuple[PoolKey, RewardKey], set] = defaultdict(set)
    pools = set()
    rewards_by_pool: Dict[PoolKey, set] = defaultdict(set)
    rewards = set()

    for row in rows:
        pool_key = (row["type"], row["internalName"])
        reward_key = (row["reward.name"], row["reward.type"], row["reward.tier"])
        pools.add(pool_key)
        rewards_by_pool[pool_key].add(reward_key)
        rewards.add(reward_key)
        counts[(row["date"], pool_key, reward_key)] += 1
        amounts[(pool_key, reward_key)] += row["reward.amount"]
        appearances[(pool_key, reward_key)].add(row["date"])

    return {
        "weeks": weeks,
        "counts": counts,
        "amounts": amounts,
        "appearances": appearances,
        "pools": pools,
        "rewards_by_pool": rewards_by_pool,
        "rewards": rewards,
    }


def build_graph(
    rows: List[Dict[str, Any]],
    pool_name: Optional[str] = None,
    reward_name: Optional[str] = None,
    pool_type: Optional[str] = None,
) -> Dict[str, Any]:
    aggregates = aggregate_rows(rows)
    weeks = sorted(
        {
            row["date"]
            for row in rows
            if pool_type is None or row["type"] == pool_type
        }
    )
    pools = sorted(
        (pool for pool in aggregates["pools"] if pool_type is None or pool[0] == pool_type),
        key=lambda pool: (pool[0], pool[1].casefold()),
    )
    reward_keys = sorted(
        (reward for reward in aggregates["rewards"] if reward_name is None or reward[0] == reward_name),
        key=lambda reward: (reward[0].casefold(), reward[1], reward[2]),
    )

    series_specs: List[Tuple[PoolKey, RewardKey]] = []
    if pool_name is not None:
        selected_pools = [pool for pool in pools if pool[1] == pool_name]
        for pool in selected_pools:
            pool_rewards = aggregates["rewards_by_pool"].get(pool, set())
            for reward in reward_keys:
                if reward in pool_rewards:
                    series_specs.append((pool, reward))
    elif reward_name is not None:
        for pool in pools:
            pool_rewards = aggregates["rewards_by_pool"].get(pool, set())
            for reward in reward_keys:
                if reward in pool_rewards:
                    series_specs.append((pool, reward))

    series = []
    for pool, reward in series_specs:
        if pool_name is not None and reward_name is None:
            label = reward[0]
            if reward[2]:
                label += " (" + reward[2].lower() + ")"
        else:
            label = pool[1]

        series.append(
            {
                "id": "|".join((pool[0], pool[1], reward[0], reward[1], reward[2])),
                "label": label,
                "type": pool[0],
                "internalName": pool[1],
                "reward": {"name": reward[0], "type": reward[1], "tier": reward[2] or None},
                "points": [
                    {
                        "date": week,
                        "value": aggregates["counts"].get((week, pool, reward), 0),
                    }
                    for week in weeks
                ],
            }
        )

    available_rewards = sorted(
        (
            reward
            for reward in aggregates["rewards"]
            if any(
                (pool_name is None or pool[1] == pool_name)
                and (pool_type is None or pool[0] == pool_type)
                and reward in pool_rewards
                for pool, pool_rewards in aggregates["rewards_by_pool"].items()
            )
        ),
        key=lambda reward: (reward[0].casefold(), reward[1], reward[2]),
    )

    return {
        "weeks": weeks,
        "filters": {
            "names": [{"type": pool[0], "internalName": pool[1]} for pool in pools],
            "rewards": [
                {"name": reward[0], "type": reward[1], "tier": reward[2] or None}
                for reward in available_rewards
            ],
        },
        "series": series,
    }


def build_odds(
    rows: List[Dict[str, Any]],
    pool_type: Optional[str] = None,
    pool_name: Optional[str] = None,
) -> Dict[str, Any]:
    aggregates = aggregate_rows(rows)
    weeks_by_type: Dict[str, set] = defaultdict(set)
    for row in rows:
        weeks_by_type[row["type"]].add(row["date"])
    week_count = len(
        {
            row["date"]
            for row in rows
            if pool_type is None or row["type"] == pool_type
        }
    )
    pools = []

    for pool_type_value, internal_name in sorted(
        aggregates["pools"], key=lambda pool: (pool[0], pool[1].casefold())
    ):
        if pool_type is not None and pool_type_value != pool_type:
            continue
        if pool_name is not None and internal_name != pool_name:
            continue

        pool_key = (pool_type_value, internal_name)
        pool_week_count = len(weeks_by_type[pool_type_value])
        pool_rewards = []
        for reward in sorted(
            aggregates["rewards_by_pool"][pool_key],
            key=lambda key: (key[0].casefold(), key[1], key[2]),
        ):
            present_weeks = len(aggregates["appearances"][(pool_key, reward)])
            total_amount = aggregates["amounts"][(pool_key, reward)]
            pool_rewards.append(
                {
                    "name": reward[0],
                    "type": reward[1],
                    "tier": reward[2] or None,
                    "weeks_present": present_weeks,
                    "appearance_probability": (
                        present_weeks / pool_week_count if pool_week_count else 0
                    ),
                    "appearance_percent": (
                        present_weeks * 100 / pool_week_count if pool_week_count else 0
                    ),
                    "total_amount": total_amount,
                    "amount_share_per_week": (
                        total_amount / pool_week_count if pool_week_count else 0
                    ),
                }
            )

        pools.append(
            {
                "type": pool_type_value,
                "internalName": internal_name,
                "recorded_weeks": pool_week_count,
                "rewards": pool_rewards,
            }
        )

    return {"recorded_weeks": week_count, "pools": pools}
