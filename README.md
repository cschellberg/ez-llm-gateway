**English** | [Español](README.es.md)

# EZ LLM Gateway by Succinct Solutions  
Email: dschellberg@succinctsolutions.net  
Tel: 484-688-3233  
Website: [Succinct Solutions](https://succinctsolutions.net)  
Address: 945 McKinney St #18843, Houston, TX 77002

A small, self-hosted gateway in front of hosted LLM providers. Users chat through one API (or the
web UI); the gateway classifies each query, picks the cheapest suitable model the admin has made
available, calls the provider, and records invocations, errors, token usage and cost.

The repository has two parts:

| Folder | What it is | Details |
|---|---|---|
| [`backend/ez_llm_gateway`](backend/ez_llm_gateway/README.md) | Python API: FastAPI, Pydantic, SQLAlchemy 2.0, LangChain, LangGraph | [Backend README](backend/ez_llm_gateway/README.md) |
| [`frontend`](frontend/README.md) | Web UI: React 19 + TypeScript, built with Vite | [Frontend README](frontend/README.md) |

## Features

- **Accounts and API keys**: users register themselves; every request carries an API key
  (`Authorization: Bearer <api_key>`). The admin is created by the installer and must replace a
  temporary password on first login.
- **LLM model catalog** (`llm_models`): imported from `init_files/llm_models.json` when the table is
  empty, then maintained by the admin (add, edit, delete, filter by type). Each model has a type
  (text, image, audio, video), a status, and input and output costs in USD per 1M tokens.
- **Gateway models**: the admin chooses which catalog models the gateway offers. The API key is stored
  once per provider (it is never returned by the API).
- **Chat**: a LangGraph state graph classifies the query's type, uses the cheapest active gateway
  model of that type, and keeps the conversation per session. If a model fails, the next cheapest one is tried. **Submit to another model** asks the
  same question again with a model that hasn't answered it yet.
- **Dashboard**: per gateway model, successful and failed invocations, the errors, and the cost
  (tokens × cost per 1M tokens) between a start and an end date and time, by default
  from 12 AM today until now.
- **API docs**: Swagger UI at `/docs`, with a committed copy in
  [`backend/ez_llm_gateway/docs/openapi.json`](backend/ez_llm_gateway/docs/openapi.json).

## How it fits together

```
Browser ──> Vite dev server (port 3000) ──proxy /auth, /gateway-models, /llm-models, /chat──> FastAPI backend (port 8080)
                                                                                                   │
                                                          SQLite / PostgreSQL / MySQL  <───────────┤
                                                          LLM providers (OpenAI-compatible APIs) <─┘
```

The browser only talks to the frontend's dev server, which forwards API calls to the backend, so
the backend needs no CORS setup.

## Repository layout

```
ez-llm-gateway/
├── README.md                    # this file
├── README.es.md                 # Spanish version
├── backend/
│   └── ez_llm_gateway/          # backend project root (run backend commands here)
│       ├── src/ez_llm_gateway/  # the Python package (controllers, db, graph, ...)
│       ├── init_files/          # llm_models.json, the initial models
│       ├── scripts/             # install.sh / install.ps1
│       ├── techspecs/           # the specifications the project is built from
│       ├── docs/openapi.json    # OpenAPI description of the API
│       ├── tests/               # pytest
│       ├── env/.env             # settings and secrets (git-ignored, written by the installer)
│       └── db/                  # SQLite database (default)
└── frontend/                    # React app (run frontend commands here)
    └── src/                     # pages, API client, styles
```

## Quick start

Requirements: **Python 3.11+** and **Node.js 20.19+ (or 22.12+)**.

**1. Install the backend.** The installer creates a virtual environment, asks for the admin email,
host and port, database, the LLM key used to classify chat queries and the mail server, writes `env/.env`, creates
the database, imports the initial LLM models and creates the admin user.

```bash
cd backend/ez_llm_gateway
./scripts/install.sh                                              # macOS / Linux / Git Bash
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1    # Windows PowerShell
```

**2. Start the backend** (from `backend/ez_llm_gateway`):

```bash
source .venv/bin/activate          # Windows: .\.venv\Scripts\Activate.ps1
python src/main.py                 # http://127.0.0.1:8080, health check at /health
```

The dependencies are only in `.venv`, so without activating it `python` can't find them
(`No module named 'uvicorn'`). To skip activation, run `.venv/bin/python src/main.py`
(Windows: `.\.venv\Scripts\python.exe src\main.py`).

**3. Start the frontend** (in another terminal):

```bash
cd frontend
npm install
npm run dev                        # http://localhost:3000
```

**4. Sign in as the admin.** The temporary password is emailed to you if you set up email in the
installer; otherwise it is in `backend/ez_llm_gateway/email/<admin email>.txt`. Log in with it at <http://localhost:3000>; you are
asked to choose a new password, and the file, if there is one, is deleted. Then store your provider API
keys under **Providers**, add models to the gateway and start chatting.

## Development

| Task | Where | Command |
|---|---|---|
| Run the backend with auto-reload | `backend/ez_llm_gateway` | `python src/main.py --reload` |
| Run the backend test | `backend/ez_llm_gateway` | `pytest` |
| Regenerate the OpenAPI file | `backend/ez_llm_gateway` | `python -m ez_llm_gateway.export_openapi` |
| Build the frontend | `frontend` | `npm run build` |
| Lint the frontend | `frontend` | `npm run lint` |

Secrets (`env/`) and the admin's password file (`email/`) are excluded from git. See the
[backend README](backend/ez_llm_gateway/README.md) for configuration, the full API reference and
packaging, and the [frontend README](frontend/README.md) for every screen.

## License

Copyright (c) 2026 SuccinctSolutions. Free to use, modify and share, but not to resell to third
parties. See [LICENSE](LICENSE) for the terms and contact details.
