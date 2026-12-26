# WynnPool Backend

FastAPI service that records weekly snapshots of the public Wynncraft loot-pool API and provides data for the graph and odds views.

## Setup

Requires Python 3.9 or newer.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

These commands use the virtual environment's Python directly, so PowerShell script execution policy does not need to be changed or the environment activated.

By default, the scheduler uses `America/New_York` and writes history to `data/history.csv`. Set `TIMEZONE` to another IANA timezone or `HISTORY_CSV_PATH` to change these. The API URL can be overridden with `WYNNCRAFT_API_URL`. `CORS_ORIGINS` is a comma-separated list; its default permits common local React dev-server origins.

## Run

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

The scheduled job runs at 2:30 PM every Friday in the configured timezone (Eastern Time by default). The service must be running at that time. Run one application worker so multiple scheduler instances do not create duplicate jobs.

## Endpoints

- `GET /health` — liveness check.
- `POST /api/sync` — fetch and record a snapshot for the most recent Friday 2:30 PM cutoff in the configured timezone. On Friday before 2:30 PM, the endpoint does nothing; if the cutoff date is already in the CSV, it also does nothing. Existing dates are never replaced.
- `GET /api/views/graph?name=...&reward=...&type=camp|raid` — graph series and available dropdown options. `name` is a pool's `internalName`; `reward` is its exact reward name. Select either filter to get series; selecting both narrows the graph to that pool/reward. Values count matching reward entries, not `reward.amount`.
- `GET /api/views/odds?name=...&type=camp|raid` — per-pool reward presence rates and average amount per recorded week.

The graph response includes recorded dates for the selected pool type and zero-valued points for weeks in which a particular reward was absent. For Camp or Raid views, dates with no data for that type are excluded from the graph and odds denominator. Odds use the distinct recorded dates for each pool's type, including in the all-types view; each pool reports its own `recorded_weeks`. The appearance probability counts distinct weeks with a reward, while `amount_share_per_week` divides its summed `reward.amount` by those same type-specific weeks.
These are historical API-pool availability metrics, not the actual in-game probability of receiving a reward.

The CSV columns are `date,type,internalName,reward.name,reward.type,reward.amount,reward.tier`. `date` is the Friday used for the weekly snapshot cutoff. `type` is stored as lowercase `camp` or `raid`. Unspecified tiers are blank.

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
```
