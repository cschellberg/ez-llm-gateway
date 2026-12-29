"""Saves the chats' responses in gateway_response, all from one thread.

Chats run in many threads. They only push their response onto a queue, and the writer thread saves them one
after another, in the order they came in. The app starts the thread, and when it stops, the responses still
in the queue are saved first (if the process is killed, they are lost).
"""
import logging
import threading
from datetime import datetime, timezone
from queue import Queue

from ez_llm_gateway.db.database import SessionLocal
from ez_llm_gateway.db.metrics import record_response

logger = logging.getLogger(__name__)

_STOP = None
_queue: Queue[dict | None] = Queue()
_thread: threading.Thread | None = None


def push_response(llm_model_id: int, successful: bool, **details) -> None:
    """Hand over the outcome of one invocation (see record_response). Returns at once, without the database."""
    # The time of the response, not of saving it; in whole seconds, like CURRENT_TIMESTAMP in SQLite.
    created_at = datetime.now(timezone.utc).replace(microsecond=0)
    _queue.put({"llm_model_id": llm_model_id, "successful": successful, "created_at": created_at, **details})


def wait_until_saved() -> None:
    """Wait until everything pushed so far is saved."""
    _queue.join()


def start_response_writer() -> None:
    global _thread
    _thread = threading.Thread(target=_write_responses, name="response-writer", daemon=True)
    _thread.start()


def stop_response_writer() -> None:
    """Save what is left in the queue, then end the thread."""
    _queue.put(_STOP)
    if _thread is not None:
        _thread.join()


def _write_responses() -> None:
    while True:
        response = _queue.get()
        try:
            if response is _STOP:
                return
            with SessionLocal() as session:
                record_response(session, **response)
        except Exception:  # one response that can't be saved must not stop the others
            logger.exception("Saving a response failed; the dashboard won't count it: %s", response)
        finally:
            _queue.task_done()
