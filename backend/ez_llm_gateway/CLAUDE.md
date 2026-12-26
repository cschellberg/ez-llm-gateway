# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project status and scope

This is the backend of EZ LLM Gateway: FastAPI, Pydantic (settings) and SQLAlchemy 2.0. Requirements
come from the specs in `techspecs/`, starting with `general_instructions.md`. Build only what a spec
or the user asks for. The app is deliberately minimal right now: it creates the database, connects to
it, exposes `GET /health`, implements the authorization spec (`techspecs/authorization.md`), and
fills an empty `llm_models` table once (`techspecs/llm_data_init.md`, changed by the user to use the
database instead of a JSON file and to run only while the table is empty, with no schedule), and manages gateway models (`techspecs/llm_gateway_models.md`).
Routing requests to LLM providers hasn't
been requested yet, so don't add it speculatively.

The React + TypeScript frontend lives in `../../frontend` (Vite, port 3000). Its dev server forwards
`/auth`, `/gateway-models`, `/llm-models` and exactly `/chat` and `/chat/media/` to this backend on port 8080, so the backend has no CORS setup. If you add routes the
frontend calls under a new prefix, add that prefix to the `proxy` in `frontend/vite.config.ts`. See
`frontend/README.md`.

The spec also fixes these locations: secrets go in `env/.env` (git-ignored), installers in `scripts/`,
the single test in `tests/`, and database code in `src/ez_llm_gateway/db/`.

## Commands

All commands run from the project root (`backend/ez_llm_gateway/`), using the venv at `.venv`
(Python 3.13 locally, `>=3.11` supported, which LangChain requires).

```bash
pip install -e ".[dev]"                 # editable install; extras: postgresql, mysql
python src/main.py                      # run server on HOST/PORT from env/.env (default 127.0.0.1:8080)
python src/main.py --reload --port 9000 # CLI flags override the config for one run
uvicorn ez_llm_gateway.app:app --reload          # alternative entry point
python -m ez_llm_gateway.export_openapi        # regenerate docs/openapi.json (Swagger)
python -m ez_llm_gateway.cron.llm_data_job      # fill llm_models now (only if it's empty)
pytest                                  # the one test: tests/test_db_connectivity.py
pytest tests/test_db_connectivity.py::test_database_connectivity
python -m build && python -m twine check dist/*  # build and validate the PyPI package
```

There is no linter configured. Installers: `scripts/install.sh` (bash) and `scripts/install.ps1`
(Windows PowerShell 5.1).

## Architecture

- **Packaging**: the code is a src-layout package `ez_llm_gateway`, published to PyPI as
  `ez-llm-gateway` via `pyproject.toml` (hatchling; version comes from
  `src/ez_llm_gateway/__init__.py`). Always import by the absolute package name
  (`from ez_llm_gateway.db import ...`), never as top-level `config`/`db`. `src/main.py` is a
  launcher outside the package, so it isn't shipped in the wheel. pytest finds the package through
  `pythonpath = ["src"]` in `pyproject.toml`.
- **Configuration** (`config.py`): `Settings` is a pydantic-settings class read from `env/.env`,
  cached by `get_settings()`. Environment variables override `.env` values. The "app home" (the
  folder holding `env/` and `db/`) is resolved once at import time: `EZ_LLM_GATEWAY_HOME` if set;
  otherwise the nearest folder containing `env/.env`, starting at the working directory and moving up
  through its parents; otherwise the working directory. The upward search matters because the
  IntelliJ run configuration uses `src/` as its working directory. The default `DATABASE_URL` is
  SQLite at `<app home>/db/ez_llm_gateway.db`.
- **Database** (`db/database.py`): the module-level `engine` and `SessionLocal` are built at import
  time from settings, so changing the database URL requires a fresh process (or env vars set before
  import). `create_database()` creates the SQLite folder, or runs `CREATE DATABASE` for
  PostgreSQL/MySQL by connecting to the server-level database. `init_db()` = `create_database()` +
  `Base.metadata.create_all()` + `_split_llm_costs()` (one-time: fills `llm_models.input_cost`/`output_cost`, doubles in USD per 1M tokens, from the old free-text `costs` via `pricing.parse_costs`) + `_convert_model_type_to_list()` (one-time: `model_type` -> `model_types`) + `_add_reasoning_columns()` + dropping the columns listed in `_REMOVED_COLUMNS` (create_all never
  drops anything), so new ORM models must subclass `db.database.Base` and be imported
  before `init_db()` runs. `get_session()` is the FastAPI session dependency.
- **App** (`app.py`): builds the FastAPI `app`. Its lifespan hook calls `init_db()` at startup.
  All endpoints are `APIRouter`s in `controllers/` (`health_controller.py` for `/health`,
  `authorization.py` mounted at `/auth`), registered in `app.py` with `include_router`.
- **Authorization**: the `users` table (`db/models.py`) holds the spec's columns plus `id` and
  `must_change_password`. API keys are stored in plain text (the spec requires it, and login returns
  the key), so lookup is a direct match on `api_key`. Passwords are hashed with `pwdlib` (Argon2).
  `auth.py` provides the request dependencies: `get_current_user` (Bearer API key, active user, no
  pending password change), `get_user_pending_password_change` (used only by `/auth/change-password`)
  and `require_admin`. New protected endpoints should depend on `get_current_user` or
  `require_admin`. The admin is created only by `python -m ez_llm_gateway.install` (called by both
  installers). It writes the temporary password to `<app home>/email/<email>.txt`, and that file is
  deleted when the password is changed. Only the admin gets this file.
- **LLM data** (`cron/`): `cron/llm_data_job.py` asks an LLM for a list of online models
  (fields fixed by the spec, enforced with a Pydantic schema through LangChain's
  `with_structured_output(..., method="json_schema")`). It calls `ChatOpenAI` with `LLM_BASE_URL`,
  which defaults to Gemini's OpenAI-compatible endpoint, so any OpenAI-compatible provider works.
  Results are merged into the `llm_models` table (`LLMModel` in `db/models.py`) by
  `db/llm_models.merge_llm_models`, keyed on the unique `model_name`. The user's rule: new models
  are inserted; existing rows are never otherwise changed, except that status goes from active to
  inactive when the new list says inactive (no deletes, no reactivation). A failed generation writes
  nothing. A run is aborted after `REFRESH_TIMEOUT_SECONDS` (180): the LLM call runs in a daemon
  thread and its late result is discarded; `ChatOpenAI` also has `timeout=180`, `max_retries=0`.
  A lock prevents overlapping runs. The user wants the LLM only as a one-time head start: the app
  lifespan calls `start_initial_fill()` after `init_db()`, which runs the fill in a daemon thread
  only if `llm_models` is empty. There is deliberately no scheduler; the admin maintains the
  models afterwards.
- **Model types**: `llm_models.model_types` is a JSON list of every output type the model can produce
  (at least one; validated and ordered by `LLMModel`). Assign a new list, never change it in place.
  In the chat graph and `/chat` response, `model_type` (singular) is the one type being answered with.
- **LLM models API** (`controllers/llm_models.py`, `techspecs/llm_models_apis.md`):
  `GET /llm-models` (admin) lists all rows by name; `GET /llm-models/active` (any user via
  `get_current_user`, not cached) lists active rows by name;
  `POST /llm-models` (add; `409` on a duplicate `model_name`), `DELETE /llm-models/{id}` (`409` while
  the model is in the gateway), `GET /llm-models/{id}` and
  `PUT /llm-models/{id}` (full replace of the editable fields, `409` on a
  duplicate `model_name`) are `require_admin`. `/active` is declared before `/{model_id}`, so keep
  that order. Edits invalidate the gateway list cache through the ORM events.
- **Gateway models**: `gateway_models` (`GatewayModel`) = FK `llm_model_id` (unique) to `llm_models`
  + `model_api_key` (provider key, stored as entered, never returned by the API).
  `controllers/gateway_models.py` (`/gateway-models`): `GET` for any user with `get_current_user`,
  `POST` (active models only, by `model_name`) and `DELETE /{model_name:path}` for `require_admin`.
  The joined list is cached in memory in `db/gateway_models.py`. SQLAlchemy `Session` events
  (`after_flush` + `after_commit`) clear it whenever any committed ORM change touches a `GatewayModel`
  or `LLMModel` row, including from the cron job. Core/bulk statements bypass these events, so change
  those tables through the ORM. `init_db()` imports the module so the listeners are registered.
- **Chat state graph** (`graph/`, `controllers/chat.py`, `techspecs/state_graph.md`): LangGraph
  `START -> classify -> respond -> END`, compiled once in the app lifespan with a `SqliteSaver` on
  `<app home>/db/checkpoints.sqlite` (separate from `DATABASE_URL`) and kept on
  `app.state.chat_graph`. Thread id = `user-<id>:<session_id>`. `classify` picks the model (LLM
  classifier for the type, then, among the models whose `model_types` include it, `pricing.cheapest_first` (input cost, then output cost, unknown last), which mirrors `frontend/src/pricing.ts`;
  keep them in sync); `respond` calls it via `ChatOpenAI` with a base URL inferred from the model
  name in `graph/providers.py`, and updates `gateway_model_metrics`, adding each error to `gateway_errors` and, for each answer, a `gateway_token_consumption` row (FK `llm_model_id`, tokens from `usage_metadata` via `token_counts`, which keeps `output_tokens` and `text_reasoning_output_tokens` disjoint because providers differ on whether output includes reasoning; added by id so the gateway cache isn't cleared) (`db/metrics.py`). Nodes raise
  `ChatError`; unless `keep_query` (the model couldn't be called or failed), the controller rolls the
  thread back with `update_state`. `queried_models` lists every model tried for the last query;
  requery excludes them, and `respond` replaces the old answer only after the new model succeeds. Image, audio and video answers come from `graph/media.py` (Google: Interactions API over httpx; others: OpenAI images/audio endpoints; video only Google), are stored in `<app home>/media/user-<id>/` (`MEDIA_DIR`) and served by `GET /chat/media/{file_name}` to that user only; messages keep just the file name in `response_metadata["media"]`, never the bytes (checkpoints).
- **API docs**: FastAPI serves Swagger UI at `/docs` and `/openapi.json`. `docs/openapi.json` is a
  committed copy written by `export_openapi.py`; regenerate it whenever endpoints or schemas change.
- **Installers**: they prompt for the admin email, backend host/port, and the database (default
  SQLite), and the LLM model and API key. They write `env/.env` with the keys `HOST`, `PORT`,
  `DATABASE_URL`, `DATABASE_ECHO`, `LLM_MODEL`, `LLM_API_KEY`
  (the admin email is deliberately not stored), then run
  `python -m ez_llm_gateway.install --admin-email <email>` (database + admin) and optionally
  pytest. When adding a setting, update
  `Settings`, both installers, and the README's `.env` example together. Keep `install.ps1` pure ASCII
  (PowerShell 5.1 reads BOM-less files as ANSI), and write `.env` without a BOM.
