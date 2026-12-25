import os
from dataclasses import dataclass
from pathlib import Path
from typing import Tuple

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    api_url: str
    csv_path: Path
    timezone_name: str
    cors_origins: Tuple[str, ...]


def get_settings() -> Settings:
    csv_path = Path(os.getenv("HISTORY_CSV_PATH", "data/history.csv")).expanduser()
    if not csv_path.is_absolute():
        csv_path = PROJECT_ROOT / csv_path

    return Settings(
        api_url=os.getenv(
            "WYNNCRAFT_API_URL",
            "https://api.wynncraft.com/v3/map/loot-pools",
        ),
        csv_path=csv_path,
        timezone_name=os.getenv("TIMEZONE", "America/New_York"),
        cors_origins=tuple(
            origin.strip()
            for origin in os.getenv(
                "CORS_ORIGINS",
                "http://localhost:5173,http://localhost:3000",
            ).split(",")
            if origin.strip()
        ),
    )
