# Tests

Two folders:
- `unit/` - does mock or heuristic-based tests (no network).
- `live/` - does a real test on Discord (uses network).

Run locally:
- `uv run pytest tests/unit` - to run an entire folder.
- `uv run --env-file tests/.env pytest tests/live` - to supply env file.
- `uv run pytest tests/live/test_ratelimit_ipc.py` - for a specific file.
