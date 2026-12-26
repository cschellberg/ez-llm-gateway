"""Start the EZ LLM Gateway server with uvicorn.

Host and port come from HOST and PORT in env/.env (defaults: 127.0.0.1 and 8080).
Command-line options override them.

Usage (from the project root):
    python src/main.py
    python src/main.py --reload       # auto-reload on code changes
    python src/main.py --host 0.0.0.0 --port 9000
"""
import argparse
import logging
import sys
from pathlib import Path

try:
    import uvicorn

    from ez_llm_gateway.config import get_settings
except ModuleNotFoundError as exc:
    # Usually started with the system Python instead of the one in .venv, where the installer puts everything.
    root = Path(__file__).resolve().parent.parent
    venv_python = root / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    if venv_python.is_file() and Path(sys.prefix).resolve() != (root / ".venv").resolve():
        hint = f"Start the gateway with the Python in .venv. From {root} run:\n  {venv_python.relative_to(root)} src/main.py"
    else:
        hint = "Run the installer in scripts/ to install the dependencies."
    sys.exit(f"The module {exc.name!r} isn't installed for {sys.executable}.\n{hint}")


def main() -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Run the EZ LLM Gateway server.")
    parser.add_argument("--host", default=settings.host, help=f"Interface to bind (configured: {settings.host})")
    parser.add_argument("--port", type=int, default=settings.port, help=f"Port to listen on (configured: {settings.port})")
    parser.add_argument("--reload", action="store_true", help="Restart the server when code changes")
    args = parser.parse_args()

    # Show the application's own log messages (e.g. the model import) next to uvicorn's.
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s - %(message)s")
    for noisy in ("httpx", "httpx2"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    uvicorn.run("ez_llm_gateway.app:app", host=args.host, port=args.port, reload=args.reload)


if __name__ == "__main__":
    main()
