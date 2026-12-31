**English** | [Español](README.es.md)

# EZ LLM Gateway

Initial FastAPI application for the EZ LLM Gateway. At this stage it creates the configured database
and connects to it using SQLAlchemy. Settings are validated with Pydantic.

## Project layout

```
ez_llm_gateway/
├── db/                      # SQLite database file lives here (default)
├── email/                   # admin's temporary password file, if it wasn't emailed (git-ignored)
├── docs/openapi.json        # OpenAPI (Swagger) description of the API
├── docs/api_keys.md         # How to get each provider's API key
├── env/                     # .env with secrets (git-ignored)
├── init_files/llm_models.json  # Models imported into an empty llm_models table
├── model_exports/           # JSON exports of llm_models (created by the first export)
├── scripts/
│   ├── install.sh           # Unix / macOS / Git Bash installer
│   └── install.ps1          # Windows PowerShell installer
├── src/
│   ├── main.py              # Starts the server with uvicorn
│   └── ez_llm_gateway/      # The importable package
│       ├── app.py           # FastAPI app: startup hook, registers the controllers
│       ├── controllers/     # API endpoints (health, authorization, gateway_models, llm_models)
│       ├── auth.py          # Password hashing, API keys, auth dependencies
│       ├── install.py       # First-install steps: database + admin user
│       ├── initial_models.py  # Fills an empty llm_models table from init_files/llm_models.json
│       ├── graph/           # LangGraph chat state graph and provider endpoints
│       ├── pricing.py       # Cheapest-first selection by input/output cost
│       ├── config.py        # Settings loaded from env/.env
│       ├── mail.py          # Sends emails through the configured mail server
│       ├── report.py        # Emails the dashboard's table and the hourly alert to the admin
│       ├── report_scheduler.py  # Sends the previous day's report every night at 12:30 am; checks the models' limits hourly
│       └── db/              # All database access code (engine, models, users, llm_models, gateway_models)
├── tests/
│   ├── test_db_connectivity.py
│   └── performance_test.py   # Many simultaneous chats with simulated models
└── pyproject.toml           # Package metadata, dependencies, pytest config
```

## Requirements

- Python 3.11 or newer
- An email API key(optional).  If absent, upon install, the temporary password will be store in the emails directory with the name <admin email>.txt

## Installing as a package

Other projects can install the package with pip:

```bash
pip install ez-llm-gateway                 # SQLite (no extra driver needed)
pip install "ez-llm-gateway[postgresql]"   # adds the PostgreSQL driver
pip install "ez-llm-gateway[mysql]"        # adds the MySQL driver
```

Then use it in code:

```python
from ez_llm_gateway.config import get_settings
from ez_llm_gateway.db import init_db, check_connection, get_session

init_db()                  # create the database if it does not exist
assert check_connection()  # verify the connection
```

or run the app with `uvicorn ez_llm_gateway.app:app`.

The package looks for `env/.env` starting in the **current working directory** and moving up
through its parent folders, so running from `src/` or any subfolder finds the project root. `db/` is
placed next to the `env/` folder it finds. To use a specific directory, set the
`EZ_LLM_GATEWAY_HOME` environment variable. You can also set any setting directly
as an environment variable, for example `DATABASE_URL` or `PORT`.

## Installing from source (development)

The installer creates a virtual environment in `.venv` and installs the package in editable mode
with its development tools. It then asks for the administrator's email address, the backend host
and port (defaults `127.0.0.1` and `8080`), a few questions about the database, and the LLM model
and API key used to classify chat queries (see [Chat](#chat-state-graph)), and the mail server
(see [Email](#email)). It writes the answers to
`env/.env`, creates the database, imports the LLM models (see [LLM data](#llm-data)) and creates the admin user (see [Authorization](#authorization)).
**Press Enter to accept the defaults.** The default is a SQLite database stored at
`db/ez_llm_gateway.db`. PostgreSQL and MySQL also work. If you pick one of them, the installer
installs its driver and creates the database on the server if it doesn't exist yet.

The `env/` directory is excluded from git.

**Unix / macOS / Git Bash**

```bash
chmod +x scripts/install.sh
./scripts/install.sh
```

**Windows PowerShell**

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1
```

To set things up by hand instead, run `pip install -e ".[dev]"` and create `env/.env` yourself:

```dotenv
HOST=127.0.0.1
PORT=8080
DATABASE_URL=sqlite:///C:/path/to/ez_llm_gateway/db/ez_llm_gateway.db
# DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/ez_llm_gateway
# DATABASE_URL=mysql+pymysql://user:password@localhost:3306/ez_llm_gateway
DATABASE_ECHO=false
LLM_MODEL=gemini-3-flash-preview
LLM_API_KEY=your-gemini-api-key
# LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/   # default
MAIL_URL=smtp://smtp.gmail.com:587
MAIL_API_KEY=your-gmail-app-password
MAIL_FROM=you@gmail.com
MAX_MODEL_INVOCATION_FAILURE=4   # default
DEFAULT_HOURLY_COST_LIMIT=1.00   # default
```

If `env/.env` is missing, the app uses SQLite at `db/ez_llm_gateway.db`.

## Email

The gateway sends email through an SMTP server, set in `env/.env`:

| Setting | Meaning |
|---|---|
| `MAIL_URL` | Mail server, default `smtp://smtp.gmail.com:587`. Use `smtps://host:465` for a server that uses TLS from the start. The connection is always encrypted. |
| `MAIL_API_KEY` | The mail server's key or password. Email is off while it is empty. |
| `MAIL_FROM` | The sender's address. It is also the user name, unless the URL has one, as in `smtp://apikey@smtp.sendgrid.net:587`. |
| `MAX_MODEL_INVOCATION_FAILURE` | Failed invocations allowed per gateway model and hour, default `4`. With more, the admin gets an alert. |
| `DEFAULT_HOURLY_COST_LIMIT` | `hourly_cost_limit` in USD of models that are added or imported without one, default `1.00`. Changing it doesn't change existing models. |

For Gmail, `MAIL_API_KEY` is an [app password](https://myaccount.google.com/apppasswords), not the
account's normal password. The account needs 2-Step Verification.

Five things send email: creating the admin (their temporary password), registering (`POST /auth/register` emails new users their API key; a failure is
only logged), the dashboard's **Send report** button (`POST /gateway-models/report`), the hourly
alert, and the daily report: every night at 12:30 am (the server's time zone) the backend emails the admin the dashboard's
table for the previous day, midnight to midnight. The backend must be running at that time; a missed or
failed report isn't sent again, but **Send report** can send any period.

**Hourly alert:** every hour, on the hour, the backend adds up each gateway model's calls in the hour that just
ended (`gateway_response`). If any model failed more than `MAX_MODEL_INVOCATION_FAILURE` times or cost more than
its `hourly_cost_limit`, the admin gets one email listing all of those models: the name, which limit was
exceeded, failed and successful invocations, cost and cost limit. The cost of a model whose price is unknown
can't be checked. The alert is repeated
every hour in which a model exceeds the limit. Hours that end while the backend is stopped aren't checked.

## Running the app

Activate the virtual environment, then start the server from the project root:

```bash
source .venv/bin/activate          # Windows: .\.venv\Scripts\Activate.ps1
python src/main.py
```

The dependencies are only in `.venv`, so without activating it `python` can't find them
(`No module named 'uvicorn'`). To skip activation, run `.venv/bin/python src/main.py`
(Windows: `.\.venv\Scripts\python.exe src\main.py`).

The server listens on `HOST` and `PORT` from `env/.env` (defaults `127.0.0.1` and `8080`).
Options: `--host` and `--port` override the configured values for one run, and `--reload` restarts
the server when code changes. You can also call uvicorn directly:
`uvicorn ez_llm_gateway.app:app --port 8080 --reload`.

The database is created on startup if it doesn't already exist. Check the connection at
<http://127.0.0.1:8080/health>, which returns `{"status": "ok", "database": true}`.

## Chat (state graph)

`POST /chat` (any user's API key) sends a query through the gateway. A LangGraph state graph
handles it:

1. **Classify**: on the first query of a session, the configured LLM (`LLM_MODEL`) decides what
   kind of output the query asks for (`text`, `image`, `audio` or `video`; text if unsure or if
   `LLM_API_KEY` isn't set). The cheapest active gateway model of that type is chosen, using the
   same cheapest-first rules as the admin screen.
2. **Respond**: for a text answer, the conversation is formatted with a `ChatPromptTemplate` and sent to the chosen
   model with its provider's `api_key`, through the provider's OpenAI-compatible endpoint.
3. **Fall back**: if the model fails, the next one is tried (see **Errors** below).

| Field | Meaning |
|---|---|
| `query` | The question (leave out when `requery` is true) |
| `session_id` | Continue a session; leave out to start one (the response returns its id) |
| `model_name` | Answer with this gateway model. Leave out to let the gateway choose: it keeps the model it chose earlier in the session, or classifies the query if there is none or if the previous query named its model |
| `files` | Files to send with the query (see **Attached files** below) |
| `requery` | `true`: answer the session's last query again with a different model (`model_name`, or else the cheapest of the same type not yet queried with that question); the old answer is replaced once the new model answers, and that model becomes the session's model |

The response has `session_id`, `model_name`, `model_type`, `response` and `queried_models`,
and for image, audio and video answers `media_url` and `media_mime_type`.

- **Queried models**: the session remembers every model queried with its last question
  (`queried_models`, in order; the last one answered), including models that failed. Each requery
  skips all of them; when every active model of the type has been tried, `/chat` returns `409`. A
  new query starts the list again with the model that answers it.

- **Memory**: each session's messages and chosen model are kept in the backend's memory, not
  in a database: restarting the backend ends every session (an old `session_id` then starts an empty one). Run a
  single worker process, since each would have its own sessions. Later queries in a session use the same model, unless they name one with `model_name`. Sessions are per user.
- **Providers**: a model is called at the `external_url` of its provider, with the provider's `api_key` (see
  [LLM providers](#llm-providers)). Any API that accepts OpenAI chat completions works.
- **Images, audio and video**: the generated file is stored in `media/user-<id>/` (git-ignored) and
  `media_url` is its path: `GET /chat/media/<file>` with the same user's API key. Files are never
  deleted automatically. Google models (e.g. `gemini-3.1-flash-image`, `gemini-3.8-flash-tts`,
  `gemini-omni-1.2-flash`) use the Gemini Interactions API; other providers are called through the
  OpenAI images and audio endpoints. Video works only with Google models. Speech models read text
  word for word, so `LLM_MODEL` first writes the words to say (without `LLM_API_KEY`, the query itself
  is read aloud). Image and audio calls stop after 3 minutes, video after about 5.
- **Attached files**: `POST /chat/files?name=<original name>` with the file itself as the request body
  stores a file and returns its `file_name`, `name` and `mime_type`; put that object in `files` of
  `POST /chat`. Allowed are text files (up to 1 MB), PNG, JPEG or WebP images and MP3 or WAV audio (up to
  10 MB each), at most 5 files and 14 MB per query. They are kept in `media/user-<id>/` too. To modify an
  image, attach it and describe the change; further changes in the session work on the latest image.
  Images can be modified with Google and OpenAI (`gpt-image`) models. A query with files is always
  classified, and the gateway only chooses models whose `input_types` include the types of the attached
  files (text files work with any model); a model named with `model_name` is always tried.
- **Several types**: a session keeps its model, but if that model has several types, every query is
  classified to choose which of them to answer with.
- **Errors**: if a model returns an error, times out or can't be called (its provider has no API key or URL), the
  gateway tries the next cheapest active model of the same type that can read the attached files, until one
  answers. This also applies to a model named with `model_name`. The model that answers becomes the session's
  model, and `queried_models` shows which ones were tried. Only if every suitable model fails does `/chat` return
  `502` with the reasons; the query stays in the session so it can be requeried with another model, and the session
  keeps the model that last answered. A failed requery keeps the previous answer. Any other error (unknown model, no model
  of the needed type, ...) leaves the session unchanged.
- **Responses**: every call to a model adds a row to `gateway_response` (FK `llm_model_id` to `llm_models`):
  `created_at`, `successful` (true or false), `error` (why it failed, shortened to at most 2 sentences with the
  API key masked; empty if it succeeded), and `input_tokens`, `output_tokens` (without reasoning tokens) and
  `text_reasoning_output_tokens` as reported by the provider (empty if it reports none or the call failed).
  Removing a model from the gateway keeps its rows; deleting the LLM model deletes them.
  Chats only put the row in a queue, and a single thread saves the queue to the database, so a row can appear a
  moment after the answer. Stopping the backend saves the rest of the queue first; killing it loses those rows.

```bash
curl -X POST http://127.0.0.1:8080/chat \
  -H "Authorization: Bearer <api_key>" -H "Content-Type: application/json" \
  -d '{"query": "Explain recursion in one paragraph"}'
```

To modify an image, upload it and use the returned `file_name`:

```bash
curl -X POST "http://127.0.0.1:8080/chat/files?name=cat.png" \
  -H "Authorization: Bearer <api_key>" -H "Content-Type: application/octet-stream" --data-binary @cat.png

curl -X POST http://127.0.0.1:8080/chat \
  -H "Authorization: Bearer <api_key>" -H "Content-Type: application/json" \
  -d '{"query": "Make the background blue", "files": [{"file_name": "<file_name>", "name": "cat.png"}]}'
```

## API documentation (Swagger)

While the server runs, all endpoints are documented at:

- <http://127.0.0.1:8080/docs>: Swagger UI. Click **Authorize** and paste an API key to try the
  protected endpoints.
- <http://127.0.0.1:8080/redoc>: ReDoc.
- <http://127.0.0.1:8080/openapi.json>: the raw OpenAPI 3.1 description.

The same description is saved in `docs/openapi.json`, so it can be viewed without running the
server, for example by opening it in <https://editor.swagger.io> or uploading it to SwaggerHub.
Regenerate it after changing endpoints:

```bash
python -m ez_llm_gateway.export_openapi            # or: -o <path>
```

## Authorization

Requests are authorized with an API key in the request header:

```
Authorization: Bearer <api_key>
```

**Admin user.** The installer creates the admin user (role `admin`) with the email you enter and a
random temporary password. The email is used only to create the admin and isn't saved in
`env/.env`. The temporary password is emailed to the admin with a short explanation. If [email](#email) isn't
set up, or the email can't be sent, the same text is written to `email/<admin email>.txt` instead. The
installer says which. The password is stored hashed in the database. To finish setup:

1. `POST /auth/login` with the admin email and the temporary password. The response contains the
   admin's API key and `"password_change_required": true`.
2. `POST /auth/change-password` with that API key. The new password is stored hashed and the
   temporary password file, if there is one, is deleted.

Until the password is changed, the admin's API key works only for `/auth/change-password`. To
create the admin without the installer, run `python -m ez_llm_gateway.install --admin-email <email>`.
It does nothing if an admin already exists.

**Other users** register themselves and always get the role `user`. If [email](#email) is
set up, their API key is also emailed to them.

| Endpoint | Auth | Body | Result |
|---|---|---|---|
| `POST /auth/login` | none | `email`, `password` | `email`, `role`, `api_key`, `password_change_required` |
| `POST /auth/register` | none | `email`, `password` (min 8 chars) | `201` with `email`, `role`, `api_key` |
| `POST /auth/change-password` | API key | `old_password`, `new_password` (min 8 chars) | `204` |
| `POST /auth/users/activate` | admin API key | `email` | `email`, `is_active` |
| `POST /auth/users/deactivate` | admin API key | `email` | `email`, `is_active` |

Deactivated users can't log in, and their API key is rejected. An admin can't deactivate their own
account. Emails are case-insensitive.

Example:

```bash
curl -X POST http://127.0.0.1:8080/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email": "user@example.com", "password": "a-long-password"}'
```

## LLM data

To help an admin choose models, the backend keeps an `llm_models` table in its database: commonly
used generative AI models that are available online (local-only models are excluded). Each row has
an `id` plus:

| Field | Content |
|---|---|
| `model_name` | Model name as used in API calls |
| `model_description` | Short description |
| `provider_id` | The model's provider: a foreign key to `llm_providers` (see [LLM providers](#llm-providers)) |
| `input_cost` | Price in USD per 1 million input tokens (double); empty if unknown or not priced per token |
| `output_cost` | Price in USD per 1 million output tokens (double); empty if unknown or not priced per token |
| `text_reason_output_cost` | Price in USD per 1 million text reasoning output tokens (double, default 0); these tokens aren't covered by `output_cost` |
| `hourly_cost_limit` | Limit in USD for one hour of calls (double, default `DEFAULT_HOURLY_COST_LIMIT`). It doesn't stop the model: the admin gets an email when it is exceeded |
| `model_types` | List of every output type the model can produce, at least one of `text`, `image`, `audio` and `video`, e.g. `["text", "image"]` |
| `input_types` | List of what the model can read: `text` (always included, the default), `image` and `audio`. The gateway uses it to choose a model for a query with attached files |
| `status` | `active`, `inactive` (deprecated or retired) or `paused` (temporarily off). The gateway only chooses active models; it treats the other two alike |

The models come from `init_files/llm_models.json`, a list of models with the fields above, except that each
names its provider with `provider_name` and `external_url` instead of `provider_id`. Providers that don't
exist yet are added, without an API key (files never contain keys). Older files with a `model_url` still work:
a model that is already in the table keeps its provider, and for others a provider named after the URL's
host is used, whose external URL you have to enter. In files without `input_types`, new models get only `text`.
The file is
imported by the installer, and also when the backend starts, but only while the `llm_models` table is
empty. From then on the admin maintains the models (the LLM models screen and `PUT /llm-models/{id}`).
The installed pip package has its own copy of the file, used when the app home has no
`init_files/llm_models.json`.

To change the models a new installation starts with, replace the file with one written by
`POST /llm-models/export` (the **Export** button). If the file is missing or invalid, the error is
logged, nothing is imported and the app carries on; the next start tries again.

Check the costs against the providers' pricing pages before relying on them.

**Endpoints:**

| Endpoint | Auth | Body | Result |
|---|---|---|---|
| `GET /llm-models` | admin API key | none | All models, whatever their status, sorted by `model_name` |
| `GET /llm-models/active` | API key | none | Active models (the ones that can be added to the gateway), sorted by `model_name` |
| `POST /llm-models` | admin API key | all of `model_name`, `model_description`, `provider_id`, `input_cost`, `output_cost`, `text_reason_output_cost`, `hourly_cost_limit`, `model_types`, `input_types`, `status` (costs are numbers ≥ 0, default 0, or `DEFAULT_HOURLY_COST_LIMIT` for `hourly_cost_limit`; `input_cost` and `output_cost` can be `null`) | `201` with the new model; `409` if a model already has that name |
| `POST /llm-models/export` | admin API key | none | `201` with `file_name` and `exported` (number of models). Writes all models, without their `id`, to `model_exports/llm_models_<YYYYMMDD_HHMMSS_mmm>.json` (local time) in the app home |
| `POST /llm-models/import` | admin API key | a list of models in the export format | `added` and `updated` (counts). Models are matched by `model_name`: new ones are added, existing ones updated (a cost left out keeps its value), others left alone. All or nothing: `422` if an entry is invalid, `400` if a name is repeated |
| `GET /llm-models/{id}` | admin API key | none | One model, or `404` |
| `PUT /llm-models/{id}` | admin API key | all of `model_name`, `model_description`, `provider_id`, `input_cost`, `output_cost`, `text_reason_output_cost`, `hourly_cost_limit`, `model_types`, `input_types`, `status` | The updated model; `404` if missing, `409` if another model has that name |
| `POST /llm-models/{id}/test` | admin API key | none | `successful` and, if it failed, a short `error`. Sends the model a fixed, very simple query with its provider's `api_key`, which the provider charges for; image, audio and video models generate a small file, which is discarded. `404` if missing |
| `DELETE /llm-models/{id}` | admin API key | none | `204`, the row is removed; `404` if missing, `409` if the model is in the gateway (remove it there first) |

Each model has `id`, `model_name`, `model_description`, `provider_id`, `provider_name`, `external_url`, `input_cost`, `output_cost`, `text_reason_output_cost`, `hourly_cost_limit`, `model_types`, `input_types` and
`status`. `PUT` is for correcting a model and for changing its status. The
import at startup never overwrites those edits, since it only fills an empty table;
`POST /llm-models/import` does, for the models in its list.

## LLM providers

The `llm_providers` table holds the companies whose models are in `llm_models`: `id`, `provider_name`
(unique), `external_url` (the base URL of the provider's
OpenAI-compatible API, where its models are called, e.g. `https://api.openai.com/v1`) and `api_key`, the key all of the provider's models are called with.
It is stored in the database as entered, because it has to be sent to the provider, and never returned by the
API.

| Endpoint | Auth | Body | Result |
|---|---|---|---|
| `GET /llm-providers` | admin API key | none | All providers, sorted by name: `id`, `provider_name`, `external_url`, `has_api_key` |
| `POST /llm-providers` | admin API key | `provider_name`, `external_url`, optional `api_key` | `201` with the new provider; `409` if the name is taken |
| `GET /llm-providers/{id}` | admin API key | none | One provider, or `404` |
| `PUT /llm-providers/{id}` | admin API key | `provider_name`, `external_url`, optional `api_key` (left out: keep the stored one; empty: remove it) | The updated provider; `404` if missing, `409` if the name is taken |
| `DELETE /llm-providers/{id}` | admin API key | none | `204`; `404` if missing, `409` while it still has models |

## Gateway models

The admin chooses which models from `llm_models` (see [LLM data](#llm-data)) the gateway offers.
These are stored in the `gateway_models` table: a foreign key to `llm_models`. They are
called with the `api_key` of their [provider](#llm-providers), which must be stored first (`400` otherwise). A
model can be added once.

To get a key from each provider, see [Getting provider API keys](docs/api_keys.md).

| Endpoint | Auth | Body | Result |
|---|---|---|---|
| `GET /gateway-models` | API key | none | List of `id`, `model_name`, `model_description`, `provider_id`, `provider_name`, `external_url`, `input_cost`, `output_cost`, `text_reason_output_cost`, `hourly_cost_limit`, `model_types`, `input_types`, `status` |
| `POST /gateway-models` | admin API key | `model_name` | `201` with the new list entry |
| `DELETE /gateway-models/{model_name}` | admin API key | none | `204` |
| `GET /gateway-models/metrics?start=<ISO 8601>&end=<ISO 8601>` | admin API key | optional `start` (inclusive; default: today's midnight in the server's time zone) and `end` (exclusive; default: now) | Per gateway model, for that period: `model_name`, `successful_invocations`, `failed_invocations` (zeros if it wasn't called), `cost` (USD: input tokens × `input_cost` + output tokens × `output_cost` + text reasoning output tokens × `text_reason_output_cost`, costs being per 1M tokens; `null` if tokens were used at an unknown cost). `422` if the start isn't before the end |
| `POST /gateway-models/report?start=<ISO 8601>&end=<ISO 8601>` | admin API key | optional `start` and `end`, as above | Emails the metrics of the period as a table to the admin who calls it and returns `email`, the address. Times are shown in the offset they are given in. `503` if [email](#email) isn't set up, `502` if sending fails |
| `GET /gateway-models/errors?model_name=<name>` | admin API key | optional `start` and `end`, as above | That gateway model's errors in the period, each different message once, newest first: `error`, `count`, `last_at` (`404` if not in the gateway) |

- Only models whose status in `llm_models` is `active` can be added (`400` otherwise; `404` if the
  name isn't in `llm_models`; `409` if it's already added).
- The list joins `gateway_models` with `llm_models`. If an added model is later deactivated or
  paused, it stays in the list with `status: inactive` or `paused`.
- The list is cached in memory. The cache is cleared whenever a change to `gateway_models`,
  `llm_models` or `llm_providers` is committed. With several uvicorn workers, each worker has its own cache.

Example:

```bash
curl -X POST http://127.0.0.1:8080/gateway-models \
  -H "Authorization: Bearer <admin api_key>" \
  -H "Content-Type: application/json" \
  -d '{"model_name": "gpt-4o-mini"}'
```

## Running the tests

The connectivity test checks that the app can create and connect to the database
configured in `env/.env`. From the project root, with the virtual environment active:

```bash
pytest
```

The performance test runs many simultaneous threads that each send several different queries through the chat API. It
then prints a table like the dashboard's, the time the test took and the response times, in milliseconds:

```bash
pytest tests/performance_test.py
```

It creates `db/ez_llm_gateway_test.db` from `init_files/llm_models.json`, overwriting the one of the previous
run, and doesn't touch your own database. No provider is called: a mock model waits a few seconds and
returns random text, or a 404 error for 1 of every 20 calls to a model. The constants at the top of the file set the
number of threads and queries, the waiting time and the text lengths. Plain `pytest` doesn't run it.

## Publishing to PyPI

```bash
python -m build                 # creates dist/*.whl and dist/*.tar.gz
python -m twine upload dist/*   # needs a PyPI account and API token
```

Bump `__version__` in `src/ez_llm_gateway/__init__.py` before each release.
