#!/usr/bin/env bash
# EZ LLM Gateway installer (Unix / macOS / Git Bash).
# Prompts for database settings (default: SQLite in ./db), writes env/.env,
# creates a virtual environment, installs dependencies and creates the database.
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

ENV_DIR="$PROJECT_ROOT/env"
ENV_FILE="$ENV_DIR/.env"
VENV_DIR="$PROJECT_ROOT/.venv"

ask() {  # ask "Prompt" "default" -> echoes answer
    local prompt="$1" default="${2:-}" reply
    if [[ -n "$default" ]]; then
        read -r -p "$prompt [$default]: " reply
    else
        read -r -p "$prompt: " reply
    fi
    echo "${reply:-$default}"
}

ask_secret() {
    local prompt="$1" reply
    read -r -s -p "$prompt: " reply
    echo >&2
    echo "$reply"
}

echo "=== EZ LLM Gateway installer ==="

# --- Python / virtualenv ------------------------------------------------------
PYTHON_BIN="$(command -v python3 || command -v python || true)"
if [[ -z "$PYTHON_BIN" ]]; then
    echo "Python 3.10+ is required but was not found on PATH." >&2
    exit 1
fi

if [[ ! -d "$VENV_DIR" ]]; then
    echo "Creating virtual environment in .venv ..."
    "$PYTHON_BIN" -m venv "$VENV_DIR"
fi
if [[ -x "$VENV_DIR/bin/python" ]]; then
    VENV_PY="$VENV_DIR/bin/python"
else
    VENV_PY="$VENV_DIR/Scripts/python.exe"
fi

echo "Installing dependencies ..."
"$VENV_PY" -m pip install --upgrade pip >/dev/null
"$VENV_PY" -m pip install -e ".[dev]"

# --- Administrator ------------------------------------------------------------
echo
echo "--- Administrator ---"
while true; do
    ADMIN_EMAIL="$(ask "Administrator email")"
    if [[ "$ADMIN_EMAIL" =~ ^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$ ]]; then
        break
    fi
    echo "Please enter a valid email address." >&2
done

# --- Backend server -----------------------------------------------------------
echo
echo "--- Backend server ---"
APP_HOST="$(ask "Backend host" "127.0.0.1")"
while true; do
    APP_PORT="$(ask "Backend port" "8080")"
    if [[ "$APP_PORT" =~ ^[0-9]+$ ]] && (( APP_PORT >= 1 && APP_PORT <= 65535 )); then
        break
    fi
    echo "Please enter a port number between 1 and 65535." >&2
done

# --- Database questions -------------------------------------------------------
echo
echo "--- Database configuration ---"
DB_TYPE="$(ask "Database type (sqlite/postgresql/mysql)" "sqlite")"
DB_TYPE="$(echo "$DB_TYPE" | tr '[:upper:]' '[:lower:]')"

urlencode() { "$VENV_PY" -c 'import sys, urllib.parse; print(urllib.parse.quote(sys.argv[1], safe=""))' "$1"; }

case "$DB_TYPE" in
    sqlite)
        DB_PATH="$(ask "SQLite database file" "db/ez_llm_gateway.db")"
        [[ "$DB_PATH" = /* ]] || DB_PATH="$PROJECT_ROOT/$DB_PATH"
        mkdir -p "$(dirname "$DB_PATH")"
        DATABASE_URL="sqlite:///$DB_PATH"
        ;;
    postgresql|postgres)
        DB_HOST="$(ask "Host" "localhost")"
        DB_PORT="$(ask "Port" "5432")"
        DB_NAME="$(ask "Database name" "ez_llm_gateway")"
        DB_USER="$(ask "User" "postgres")"
        DB_PASS="$(ask_secret "Password")"
        "$VENV_PY" -m pip install -e ".[dev,postgresql]"
        DATABASE_URL="postgresql+psycopg://$(urlencode "$DB_USER"):$(urlencode "$DB_PASS")@$DB_HOST:$DB_PORT/$DB_NAME"
        ;;
    mysql|mariadb)
        DB_HOST="$(ask "Host" "localhost")"
        DB_PORT="$(ask "Port" "3306")"
        DB_NAME="$(ask "Database name" "ez_llm_gateway")"
        DB_USER="$(ask "User" "root")"
        DB_PASS="$(ask_secret "Password")"
        "$VENV_PY" -m pip install -e ".[dev,mysql]"
        DATABASE_URL="mysql+pymysql://$(urlencode "$DB_USER"):$(urlencode "$DB_PASS")@$DB_HOST:$DB_PORT/$DB_NAME"
        ;;
    *)
        echo "Unsupported database type: $DB_TYPE" >&2
        exit 1
        ;;
esac

# --- LLM for classifying queries ----------------------------------------------
echo
echo "--- LLM used to classify chat queries ---"
echo "Any model on an OpenAI-compatible endpoint works; the default is the free tier of Gemini."
echo "Get a free Gemini API key at https://aistudio.google.com/apikey"
LLM_MODEL="$(ask "LLM model" "gemini-3-flash-preview")"
LLM_API_KEY="$(ask_secret "LLM API key")"
if [[ -z "$LLM_API_KEY" ]]; then
    echo "No API key entered. Every chat query is treated as text until LLM_API_KEY is set in env/.env." >&2
fi

# --- Outgoing email -----------------------------------------------------------
echo
echo "--- Outgoing email ---"
echo "The default is Gmail. Its key is an app password, not your normal password; create one at"
echo "https://myaccount.google.com/apppasswords (the account needs 2-Step Verification)."
while true; do
    MAIL_URL="$(ask "Mail server URL" "smtp://smtp.gmail.com:587")"
    if [[ "$MAIL_URL" =~ ^smtps?://[^[:space:]]+$ ]]; then
        break
    fi
    echo "Please enter a URL such as smtp://host:587 or smtps://host:465." >&2
done
MAIL_API_KEY="$(ask_secret "Mail API key (press Enter to skip email)")"
MAIL_FROM=""
if [[ -z "$MAIL_API_KEY" ]]; then
    echo "No mail API key entered. Email is off until MAIL_API_KEY and MAIL_FROM are set in env/.env." >&2
else
    while true; do
        MAIL_FROM="$(ask "Send emails from (for Gmail, the account's address)")"
        if [[ "$MAIL_FROM" =~ ^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$ ]]; then
            break
        fi
        echo "Please enter a valid email address." >&2
    done
fi

# --- Write env/.env -----------------------------------------------------------
mkdir -p "$ENV_DIR"
if [[ -f "$ENV_FILE" ]]; then
    OVERWRITE="$(ask "env/.env already exists. Overwrite? (y/n)" "n")"
    if [[ ! "$OVERWRITE" =~ ^[Yy] ]]; then
        echo "Keeping existing env/.env"
        SKIP_ENV=1
    fi
fi
if [[ -z "${SKIP_ENV:-}" ]]; then
    umask 077
    cat > "$ENV_FILE" <<EOF
# EZ LLM Gateway configuration - contains secrets, do not commit.
HOST=$APP_HOST
PORT=$APP_PORT

DATABASE_URL=$DATABASE_URL
DATABASE_ECHO=false

LLM_MODEL=$LLM_MODEL
LLM_API_KEY=$LLM_API_KEY

MAIL_URL=$MAIL_URL
MAIL_API_KEY=$MAIL_API_KEY
MAIL_FROM=$MAIL_FROM

# Email the admin when a gateway model fails more often than this in an hour
MAX_MODEL_INVOCATION_FAILURE=4
# Hourly cost limit in USD of models added without one; the admin gets an email when a model costs more
DEFAULT_HOURLY_COST_LIMIT=1.00
EOF
    echo "Wrote $ENV_FILE"
fi

# --- Create database and admin user -------------------------------------------
echo
echo "Creating database and admin user ..."
"$VENV_PY" -m ez_llm_gateway.install --admin-email "$ADMIN_EMAIL"

# --- Verify -------------------------------------------------------------------
echo
RUN_TEST="$(ask "Run the database connectivity test now? (y/n)" "y")"
if [[ "$RUN_TEST" =~ ^[Yy] ]]; then
    "$VENV_PY" -m pytest
fi

echo
echo "Done. Start the gateway with:"
echo "  ${VENV_PY#"$PROJECT_ROOT/"} src/main.py"
