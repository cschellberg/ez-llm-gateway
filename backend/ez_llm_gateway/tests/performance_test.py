"""Performance test (techspecs/testingspecs.md): many simultaneous chats with simulated models.

    pytest tests/performance_test.py

It also runs with unittest (IntelliJ's default test runner) or as a script.

It runs the real app on its own database, db/ez_llm_gateway_test.db, which every run overwrites. No provider
is called: a mock chat model waits and returns random text, or a 404 error for 1 of every 20 calls to a model.
Plain `pytest` leaves this test out (python_files in pyproject.toml): it is slow, and it has to choose its
database before the app is imported.
"""
import os
import random
import re
import string
import threading
import time
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parents[1]
TEST_DB = PROJECT / "db" / "ez_llm_gateway_test.db"
# The app reads these when it is imported; they override env/.env.
os.environ["EZ_LLM_GATEWAY_HOME"] = str(PROJECT)
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["LLM_API_KEY"] = ""  # never use the real key
os.environ["MAIL_API_KEY"] = ""  # never send email

import httpx  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from langchain_core.language_models import BaseChatModel  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402
from langchain_core.outputs import ChatGeneration, ChatResult  # noqa: E402
from openai import NotFoundError  # noqa: E402
from sqlalchemy import select  # noqa: E402

from ez_llm_gateway.app import app  # noqa: E402
from ez_llm_gateway.auth import create_admin_user, temporary_password_file  # noqa: E402
from ez_llm_gateway.db.database import SessionLocal, engine  # noqa: E402
from ez_llm_gateway.db.models import User  # noqa: E402
from ez_llm_gateway.db.response_writer import wait_until_saved  # noqa: E402
from ez_llm_gateway.graph import state_graph  # noqa: E402

ADMIN_EMAIL = "functest@gmail.com"
THREADS = 200
QUERIES_PER_THREAD = 5  # one after another, all to the thread's model
QUERY_LENGTH = 150
RESPONSE_LENGTH = 400
MIN_SLEEP_SECONDS = 3
MAX_SLEEP_SECONDS = 10
MAX_REQUESTS = 40  # what the backend handles at once (the default of FastAPI's thread pool)
CALLS_PER_ERROR = 20  # every 20th call to a model fails with a 404


def random_text(length: int) -> str:
    return "".join(random.choices(string.ascii_letters + string.digits, k=length))


class MockChatModel(BaseChatModel):
    """Takes the place of ChatOpenAI: sleeps, then answers with random text or fails like a real provider."""

    model: str
    api_key: str
    base_url: str

    @property
    def _llm_type(self) -> str:
        return "mock"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        with _lock:
            _calls.append((self.model, self.api_key))
            call_number = sum(model == self.model for model, _ in _calls)
            _running["now"] += 1
            _running["most"] = max(_running["most"], _running["now"])
        time.sleep(random.uniform(MIN_SLEEP_SECONDS, MAX_SLEEP_SECONDS))
        with _lock:
            _running["now"] -= 1
        if call_number % CALLS_PER_ERROR == 0:
            body = {"error": {"message": f"The model {self.model} was not found", "code": 404}}
            request = httpx.Request("POST", f"{self.base_url.rstrip('/')}/chat/completions")
            raise NotFoundError(
                f"Error code: 404 - {body}", response=httpx.Response(404, request=request, json=body), body=body
            )
        # About 4 characters per token, so that the dashboard has a cost to show.
        tokens_in, tokens_out = sum(len(m.text) for m in messages) // 4, RESPONSE_LENGTH // 4
        usage = {"input_tokens": tokens_in, "output_tokens": tokens_out, "total_tokens": tokens_in + tokens_out}
        answer = AIMessage(content=random_text(RESPONSE_LENGTH), usage_metadata=usage)
        return ChatResult(generations=[ChatGeneration(message=answer)])


_lock = threading.Lock()
_calls: list[tuple[str, str]] = []  # (model, API key) of every mock call
_running = {"now": 0, "most": 0}


def milliseconds_since(begun: float) -> float:
    return (time.perf_counter() - begun) * 1000


def ok(response):
    assert response.is_success, f"{response.request.url.path}: {response.status_code} {response.text}"
    return response.json() if response.content else None


def create_admin(client: TestClient) -> dict[str, str]:
    """Create the admin, replace the temporary password and return the headers with the stored API key."""
    create_admin_user(ADMIN_EMAIL)
    text = temporary_password_file(ADMIN_EMAIL).read_text(encoding="utf-8")
    temporary_password = re.search(r"^Temporary password: (\S+)$", text, re.MULTILINE).group(1)
    with SessionLocal() as session:
        api_key = session.scalar(select(User.api_key).where(User.email == ADMIN_EMAIL))
    headers = {"Authorization": f"Bearer {api_key}"}
    # The API key can't be used before this; it also deletes the password file.
    passwords = {"old_password": temporary_password, "new_password": random_text(20)}
    ok(client.post("/auth/change-password", json=passwords, headers=headers))
    return headers


def create_gateway(client: TestClient, headers: dict[str, str]) -> dict[str, str]:
    """Give each provider a dummy key and add one of its text models. Returns {model name: dummy key}."""
    llm_models = ok(client.get("/llm-models/active", headers=headers))
    gateway = {}
    for provider in ok(client.get("/llm-providers", headers=headers)):
        name = provider["provider_name"]
        key = f"dummy-key-{provider['id']}"
        update = {"provider_name": name, "external_url": provider["external_url"], "api_key": key}
        ok(client.put(f"/llm-providers/{provider['id']}", json=update, headers=headers))
        model_name = random.choice(
            [m["model_name"] for m in llm_models if m["provider_name"] == name and m["model_types"] == ["text"]]
        )
        ok(client.post("/gateway-models", json={"model_name": model_name}, headers=headers))
        gateway[model_name] = key
    return gateway


def dashboard(client: TestClient, headers: dict[str, str], started: datetime) -> tuple[list[dict], str]:
    """The dashboard's figures since the start, with each model's errors, and the same as a text table."""
    period = {"start": started.isoformat(), "end": (datetime.now(timezone.utc) + timedelta(minutes=1)).isoformat()}
    metrics = ok(client.get("/gateway-models/metrics", params=period, headers=headers))
    rows = [("Model name", "Successful invocations", "Failed invocations", "Cost", "Errors")]
    for row in metrics:
        row["errors"] = ok(
            client.get("/gateway-models/errors", params={"model_name": row["model_name"], **period}, headers=headers)
        )
        # One line per different error, with how often it occurred.
        errors = [f"{e['count']} x {e['error']}" for e in row["errors"]] or ["none"]
        rows.append(
            (
                row["model_name"],
                str(row["successful_invocations"]),
                str(row["failed_invocations"]),
                "-" if row["cost"] is None else f"${row['cost']:.6f}",
                errors[0],
            )
        )
        rows.extend(("", "", "", "", error) for error in errors[1:])
    widths = [max(len(row[i]) for row in rows) for i in range(5)]
    lines = [
        "  ".join(cell.rjust(w) if i in (1, 2, 3) else cell.ljust(w) for i, (cell, w) in enumerate(zip(row, widths)))
        for row in rows
    ]
    return metrics, "\n".join([lines[0], "  ".join("-" * w for w in widths), *lines[1:]])


class PerformanceTest(unittest.TestCase):
    show_output = staticmethod(nullcontext)

    @pytest.fixture(autouse=True)
    def _show_output(self, capsys):
        self.show_output = capsys.disabled  # pytest hides the output of tests that pass

    @patch.object(state_graph, "ChatOpenAI", MockChatModel)
    def test_simultaneous_chats(self):
        test_begun = time.perf_counter()
        # Never touch another database, e.g. if the app was already imported with the one in env/.env.
        assert engine.url.database == TEST_DB.as_posix(), "Run this file on its own: pytest tests/performance_test.py"
        TEST_DB.unlink(missing_ok=True)

        # Server errors become 500 responses, as for a real client, so the table is still printed.
        # Starting the app creates the database and imports llm_models.json.
        with TestClient(app, raise_server_exceptions=False) as client:
            headers = create_admin(client)
            gateway = create_gateway(client, headers)
            names = list(gateway)

            def run_queries(number: int) -> list[tuple[str, object, float]]:
                """One thread: its queries, each different and in a chat session of its own."""
                model_name = names[number % len(names)]
                answers = []
                all_ready.wait()
                for _ in range(QUERIES_PER_THREAD):
                    begun = time.perf_counter()
                    body = {"query": random_text(QUERY_LENGTH), "model_name": model_name}
                    response = client.post("/chat", json=body, headers=headers)
                    answers.append((model_name, response, milliseconds_since(begun)))
                return answers

            all_ready = threading.Barrier(THREADS)
            started, begun = datetime.now(timezone.utc) - timedelta(seconds=1), time.perf_counter()
            with ThreadPoolExecutor(THREADS) as pool:
                results = [answer for answers in pool.map(run_queries, range(THREADS)) for answer in answers]
            queries_ms = milliseconds_since(begun)
            wait_until_saved()  # one thread saves the responses, after the chats are answered
            metrics, table = dashboard(client, headers, started)
        engine.dispose()

        times = [ms for _, _, ms in results]
        test_ms = milliseconds_since(test_begun)
        with self.show_output():
            print(f"\n\n{table}\n")
            print(f"Queries: {len(results)} ({THREADS} threads x {QUERIES_PER_THREAD})")
            print(f"Test time: {test_ms:,.0f} ms, of which the queries took {queries_ms:,.0f} ms")
            print(f"Response time: fastest {min(times):,.0f} ms, average {sum(times) / len(times):,.0f} ms, "
                  f"slowest {max(times):,.0f} ms")
            print(f"Most model calls running at the same time: {_running['most']} of {THREADS}")

        called, failed = Counter(), Counter()
        for model_name, response, _ in results:
            answer = ok(response)  # when a model fails, the gateway answers with another one
            queried = answer["queried_models"]
            assert queried[0] == model_name and queried[-1] == answer["model_name"]
            assert len(set(queried)) == len(queried)
            assert len(answer["response"]) == RESPONSE_LENGTH
            called.update(queried)
            failed.update(queried[:-1])
        assert {m["model_name"] for m in metrics} == set(gateway)
        for m in metrics:
            name = m["model_name"]
            assert failed[name] == called[name] // CALLS_PER_ERROR
            assert m["failed_invocations"] == sum(e["count"] for e in m["errors"]) == failed[name]
            assert m["successful_invocations"] == called[name] - failed[name]
        # No chat waited for another one, e.g. for a database connection, unless the backend was full.
        assert _running["most"] == min(THREADS, MAX_REQUESTS)
        # Every model was called with its own provider's key.
        assert Counter(_calls) == Counter({(name, gateway[name]): count for name, count in called.items()})


if __name__ == "__main__":
    unittest.main()
