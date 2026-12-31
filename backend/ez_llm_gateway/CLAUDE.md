# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project status and scope

This is the backend of EZ LLM Gateway: FastAPI, Pydantic (settings) and SQLAlchemy 2.0. Requirements
come from the specs in `techspecs/`, starting with `general_instructions.md`. Build only what a spec
or the user asks for. The app is deliberately minimal right now: it creates the database, connects to
it, exposes `GET /health`, implements the authorization spec (`techspecs/authorization.md`), and
fills an empty `llm_models` table from `init_files/llm_models.json` (the user replaced the LLM call
of `techspecs/llm_data_init.md` with this file), and manages gateway models (`techspecs/llm_gateway_models.md`).
Routing requests to LLM providers hasn't
been requested yet, so don't add it speculatively.

The React + TypeScript frontend lives in `../../frontend` (Vite, port 3000). Its dev server forwards
`/auth`, `/gateway-models`, `/llm-models`, `/llm-providers` and exactly `/chat`, `/chat/files` and `/chat/media/` to this backend on port 8080, so the backend has no CORS setup. If you add routes the
frontend calls under a new prefix, add that prefix to the `proxy` in `frontend/vite.config.ts`. See
`frontend/README.md`.

The spec also fixes these locations: secrets go in `env/.env` (git-ignored), installers in `scripts/`,
the tests in `tests/`, and database code in `src/ez_llm_gateway/db/`.

The three READMEs (repo root, backend, frontend) each have a Spanish version, `README.es.md`, and
`docs/api_keys.md` has `docs/api_keys.es.md`. Change both when you change one.

## Commands

All commands run from the project root (`backend/ez_llm_gateway/`), using the venv at `.venv`
(Python 3.13 locally, `>=3.11` supported, which LangChain requires).

```bash
pip install -e ".[dev]"                 # editable install; extras: postgresql, mysql
python src/main.py                      # run server on HOST/PORT from env/.env (default 127.0.0.1:8080)
python src/main.py --reload --port 9000 # CLI flags override the config for one run
uvicorn ez_llm_gateway.app:app --reload          # alternative entry point
python -m ez_llm_gateway.export_openapi        # regenerate docs/openapi.json (Swagger)
pytest                                  # tests/test_db_connectivity.py only
pytest tests/performance_test.py        # many simultaneous chats with a mock ChatOpenAI, on db/ez_llm_gateway_test.db; run on its own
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
  `Base.metadata.create_all()`. There are no migrations (the user removed them): `create_all`
  only creates missing tables, so a new or changed column needs a fresh database or a manual `ALTER TABLE`; tell the user.
  New ORM models must subclass `db.database.Base` and be imported
  before `init_db()` runs. `get_session()` is the FastAPI session dependency.
- **App** (`app.py`): builds the FastAPI `app`. Its lifespan hook calls `init_db()` at startup.
  All endpoints are `APIRouter`s in `controllers/` (`health_controller.py` for `/health`,
  `authorization.py` mounted at `/auth`), registered in `app.py` with `include_router`.
- **Authorization**: the `users` table (`db/models.py`) holds the spec's columns plus `id` and
  `must_change_password`. API keys are stored in plain text (the spec requires it, and login returns
  the key), so lookup is a direct match on `api_key` in `users_by_api_key()` (`db/users.py`), a dict loaded once and created again after any committed ORM change to a `User`. Its users belong to no session: load one by id to change it. Bulk statements and changes from another process aren't noticed (restart). Passwords are hashed with `pwdlib` (Argon2).
  `auth.py` provides the request dependencies: `get_current_user` (Bearer API key, active user, no
  pending password change), `get_user_pending_password_change` (used only by `/auth/change-password`)
  and `require_admin`. New protected endpoints should depend on `get_current_user` or
  `require_admin`. The admin is created only by `python -m ez_llm_gateway.install` (called by both
  installers). It emails the admin the temporary password with a short explanation; if email isn't set up or
  fails, it writes the same text to `<app home>/email/<email>.txt`, which is deleted when the password is changed.
- **LLM data** (`initial_models.py`): `import_initial_models()` fills `llm_models` from
  `init_files/llm_models.json` (in the app home, else the copy the wheel ships through hatch
  `force-include`), only while the table is empty. Called by `install.py` and by the app lifespan after
  `init_db()`. The file has the `POST /llm-models/export` format and is validated with
  `LLMModelImport` (provider by name, not id), so keep those in step when fields change. All or nothing; errors are logged and
  the app carries on. The user removed the earlier LLM-generated fill, so don't bring it back; the
  admin maintains the models afterwards. `LLM_MODEL`/`LLM_API_KEY` remain for the chat graph.
- **Model types**: `llm_models.model_types` is a JSON list of every output type the model can produce
  (at least one; validated and ordered by `LLMModel`). Assign a new list, never change it in place.
  `input_types` (`text`, always there, `image`, `audio`) is what the model can read.
  `status` is `active`, `inactive` (retired) or `paused` (temporarily off); code only tests for `active`, so the last
  two behave alike. It's an `Enum` column: PostgreSQL/MySQL databases need an `ALTER` for a new value, SQLite doesn't.
  In the chat graph and `/chat` response, `model_type` (singular) is the one type being answered with.
- **LLM models API** (`controllers/llm_models.py`, `techspecs/llm_models_apis.md`):
  `GET /llm-models` (admin) lists all rows by name; `GET /llm-models/active` (any user via
  `get_current_user`, not cached) lists active rows by name;
  `POST /llm-models` (add; `409` on a duplicate `model_name`), `DELETE /llm-models/{id}` (`409` while
  the model is in the gateway), `POST /llm-models/export` (writes all models without `id` to a
  timestamped JSON file in `<app home>/model_exports/`, `MODEL_EXPORTS_DIR`), `POST /llm-models/import` (list in that format; upsert by
  `model_name`, never deletes, all or nothing), `POST /llm-models/{id}/test` (`graph/model_test.py`: fixed query with the
  provider's stored key; no metrics), `GET /llm-models/{id}` and
  `PUT /llm-models/{id}` (full replace of the editable fields, `409` on a
  duplicate `model_name`) are `require_admin`. `/active` is declared before `/{model_id}`, so keep
  that order. Edits invalidate the gateway list cache through the ORM events.
- **LLM providers**: `llm_providers` (`LLMProvider`: `provider_name`, `external_url`, `api_key`), linked by
  `llm_models.provider_id`. `controllers/llm_providers.py` (`/llm-providers`, `require_admin`) never returns the
  key, only `has_api_key`. Models are always called with their provider's `api_key`. `external_url` is the base URL passed to `ChatOpenAI` (not a web page); `infer_provider`
  (`graph/providers.py`) returns a model's provider name from `llm_models_by_name()`, a dict of all models kept in
  memory until a committed ORM change (`cache_generation()` in `db/gateway_models.py`).
- **Gateway models**: `gateway_models` (`GatewayModel`) = FK `llm_model_id` (unique) to `llm_models`.
  `controllers/gateway_models.py` (`/gateway-models`): `GET` for any user with `get_current_user`,
  `POST` (active models only, by `model_name`) and `DELETE /{model_name:path}` for `require_admin`.
  The joined list is cached in memory in `db/gateway_models.py`. SQLAlchemy `Session` events
  (`after_flush` + `after_commit`) clear it whenever any committed ORM change touches a `GatewayModel`,
  `LLMModel` or `LLMProvider` row. Core/bulk statements bypass these events, so change
  those tables through the ORM. `init_db()` imports the module so the listeners are registered.
- **Chat state graph** (`graph/`, `controllers/chat.py`, `techspecs/state_graph.md`): LangGraph
  `START -> classify -> respond -> END`, with `respond -> fallback -> respond` when a model fails or can't be called:
  `fallback` picks the next cheapest suitable model not in `queried_models` (also after a model the user named; the user's
  decision) and raises the `502` with all `errors` when none is left. Compiled once in the app lifespan with an `InMemorySaver`
  (the user's choice: sessions end when the backend stops, so run one worker) and kept on
  `app.state.chat_graph`. Thread id = `user-<id>:<session_id>`. `classify` picks the model (LLM
  classifier for the type, then, among the models whose `model_types` include it, `pricing.cheapest_first` (input cost, then output cost, unknown last), which mirrors `frontend/src/pricing.ts`;
  keep them in sync); `respond` calls it via `ChatOpenAI` with its provider's `external_url` as
  base URL and its key, and adds one `gateway_response` row per call (FK `llm_model_id`, `successful`, `error`, and tokens from `usage_metadata` via `token_counts`, which keeps `output_tokens` and `text_reasoning_output_tokens` disjoint because providers differ on whether output includes reasoning; `record_response` adds it by id so the gateway cache isn't cleared). Chats don't use the database themselves (the user's decision): users, `gateway_models()` and `llm_models_by_name()` (`graph/providers.py`) come from memory and are loaded again after a change, and `push_response()` queues the row for the single `response-writer` thread (`db/response_writer.py`), which the lifespan starts and, on shutdown, stops once the queue is saved. So a row can appear just after the answer; tests call `wait_until_saved()`. The dashboard's counts, errors and cost are summed from those rows for a period (`db/metrics.py`). Nodes raise
  `ChatError`; unless `keep_query` (every suitable model failed), the controller rolls the
  thread back with `update_state`. `model_name` in a request is the user's pick (chat page dropdown) and skips the choice; `model_picked` records it, so the next request without one is classified afresh, while a model the gateway chose is kept. `queried_models` lists every model tried for the last query;
  requery excludes them, and `respond` replaces the old answer only after the new model succeeds. Image, audio and video answers come from `graph/media.py` (Google: Interactions API over httpx; others: OpenAI images/audio endpoints; video only Google), are stored in `<app home>/media/user-<id>/` (`MEDIA_DIR`) and served by `GET /chat/media/{file_name}` to that user only; messages keep just the file name in `response_metadata["media"]`, never the bytes (checkpoints).
- **Attached files** (`graph/attachments.py`): `POST /chat/files` takes the raw file as the body (so no
  `python-multipart` dependency), detects the type from the contents and stores it in `MEDIA_DIR`. The
  query's `HumanMessage` keeps only references in `additional_kwargs["files"]`; contents are added when a model is
  called. A model reads images/audio if that type is in its `input_types` (`can_read` in `graph/providers.py`; the user's
  decision, no matching on model names).
  For an image answer without an attached image, the conversation's latest image is sent along.
- **Email** (`mail.py`): `send_email(to, subject, text, html=None)` sends through the SMTP server in `MAIL_URL`
  (default Gmail), logging in with `MAIL_API_KEY` (for Gmail, an app password) as `MAIL_FROM` or the user in the
  URL. TLS is always required. It blocks and raises `MailError`; check
  `mail_configured()` first, since email is optional. `POST /auth/register` emails the new user's API key in a
  background task (the user's decision; failures are only logged), and `POST /gateway-models/report`
  (`report.py`, the dashboard's Send report button) emails the metrics table to the calling admin.
  `report_scheduler.py` is a thread started in the lifespan that emails the previous day's table (local
  midnight to midnight) to every active admin at 12:30 am (`REPORT_TIME`),
  and every hour on the hour emails them one list of the gateway models with more than `MAX_MODEL_INVOCATION_FAILURE`
  (default 4) failures or a cost above their `llm_models.hourly_cost_limit` in the hour just ended (`check_limits`).
  The limit only alerts; it doesn't stop the model. Models added without one get `DEFAULT_HOURLY_COST_LIMIT` (1.00). Each worker process would send its own.
- **API docs**: FastAPI serves Swagger UI at `/docs` and `/openapi.json`. `docs/openapi.json` is a
  committed copy written by `export_openapi.py`; regenerate it whenever endpoints or schemas change.
- **Installers**: they prompt for the admin email, backend host/port, and the database (default
  SQLite), the LLM model and API key, and the mail server URL, key and sender. They write `env/.env` with the keys `HOST`, `PORT`,
  `DATABASE_URL`, `DATABASE_ECHO`, `LLM_MODEL`, `LLM_API_KEY`, `MAIL_URL`, `MAIL_API_KEY`, `MAIL_FROM`,
  `MAX_MODEL_INVOCATION_FAILURE` and `DEFAULT_HOURLY_COST_LIMIT` (written as 4 and 1.00 without asking)
  (the admin email is deliberately not stored), then run
  `python -m ez_llm_gateway.install --admin-email <email>` (database + model import + admin) and optionally
  pytest. When adding a setting, update
  `Settings`, both installers, and the README's `.env` example together. Keep `install.ps1` pure ASCII
  (PowerShell 5.1 reads BOM-less files as ANSI), and write `.env` without a BOM.
