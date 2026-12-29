# Praxis API

FastAPI service and data CLI. Setup is in the [main README](../README.md), the design in
[Architecture](../docs/ARCHITECTURE.md).

```bash
uv sync --extra etl --extra ml --extra dev
uv run uvicorn app.main:app --reload     # http://localhost:8000/api/docs
uv run pytest                            # unit tests, no database needed
uv run python -m app.cli --help          # loading data and training the model
```
