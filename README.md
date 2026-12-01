# Tariff Compare

<img src="unraid/icon.png" alt="Axolotl" width="96" align="right">

**Don't pay an Axolotl.** Compare gas and electricity tariffs on your real use.

- Reads a year of half-hourly use from an Octopus account (the key is used once, never saved) or takes a yearly total.
- Keeps tariffs from many suppliers, several options each: fixed terms, variable, Economy 7, time of use.
- Imports Octopus's products for your region; reads other suppliers' tariffs from a screenshot, PDF or pasted text, with a review screen before saving.
- Ranks every option, and electricity+gas bundles, against what you pay now.
- Serves the tariff data as JSON for [World Assistant](https://github.com/rpearson-dot/world-assistant) ([docs/tariff-api.md](docs/tariff-api.md)).

Install on Unraid: [docs/unraid.md](docs/unraid.md). Everything is set by environment variables (`TC_*`).

## Develop

```
uv pip install -r requirements-dev.lock && uv pip install --no-deps -e .
ruff check . && ruff format --check . && pytest
TC_DATA_DIR=./data TC_API_TOKEN=dev uvicorn app.main:app
```

Times are UTC throughout; tariff hours are read on the `TC_LOCAL_TZ` wall clock (Europe/London).
