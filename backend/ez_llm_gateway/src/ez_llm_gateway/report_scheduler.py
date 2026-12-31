"""Scheduled emails to the admin, sent by a thread that the app starts and stops.

- Every night at REPORT_TIME (server's time zone): the dashboard's report for the previous day.
- Every hour, on the hour: one alert with the gateway models that, in the hour that just ended, failed more
  than MAX_MODEL_INVOCATION_FAILURE times or cost more than their hourly_cost_limit.

What falls due while the backend isn't running is skipped. If the computer was asleep, the first report and
the first check that came due are done on waking.
"""
import logging
import threading
from datetime import date, datetime, time, timedelta, timezone

from ez_llm_gateway.config import get_settings
from ez_llm_gateway.db.database import SessionLocal
from ez_llm_gateway.db.metrics import list_gateway_metrics
from ez_llm_gateway.db.users import active_admin_emails
from ez_llm_gateway.mail import MailError, mail_configured
from ez_llm_gateway.report import send_limits_alert, send_report

logger = logging.getLogger(__name__)

REPORT_TIME = time(0, 30)
# The clock is checked this often, because one long wait would be off after sleep or a clock change.
_CHECK_SECONDS = 30

_stop = threading.Event()
_thread: threading.Thread | None = None


def start_report_scheduler() -> None:
    global _thread
    _stop.clear()
    _thread = threading.Thread(target=_run, name="report-scheduler", daemon=True)
    _thread.start()


def stop_report_scheduler() -> None:
    _stop.set()
    if _thread is not None:
        _thread.join(timeout=5)  # an email being sent may take longer; it doesn't hold up the shutdown


def next_run(now: datetime) -> datetime:
    """The first REPORT_TIME after now (both local, without a time zone)."""
    run = datetime.combine(now.date(), REPORT_TIME)
    return run if run > now else run + timedelta(days=1)


def send_daily_report(day: date) -> None:
    """Email the report from midnight to midnight (local time) of `day` to every active admin."""
    if not mail_configured():
        logger.warning("The daily report was not sent: email is not set up")
        return
    # Each midnight gets its own offset, so days with a clock change are right too.
    start, end = (datetime.combine(d, time()).astimezone() for d in (day, day + timedelta(days=1)))
    with SessionLocal() as session:
        metrics = list_gateway_metrics(session, start, end)
        emails = active_admin_emails(session)
    for email in emails:
        try:
            send_report(email, metrics, start, end)
        except MailError as exc:
            logger.error("The daily report for %s was not sent: %s", day, exc)


def next_hour(now: datetime) -> datetime:
    """The next full hour after now. In UTC, so clock changes don't skip or repeat an hour."""
    return now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)


def _exceeded(entry: dict, max_failures: int) -> str:
    """What a model (entry of list_gateway_metrics for one hour) exceeded: failures, cost, both or nothing."""
    exceeded = []
    if entry["failed_invocations"] > max_failures:
        exceeded.append("failures")
    # The cost is None if a price of the model is unknown; then it can't be checked.
    if entry["cost"] is not None and entry["cost"] > entry["hourly_cost_limit"]:
        exceeded.append("cost")
    return ", ".join(exceeded)


def check_limits(end: datetime) -> None:
    """Email every active admin one list of the gateway models that exceeded a limit in the hour before `end`, if any."""
    max_failures = get_settings().max_model_invocation_failure
    start, end = (t.astimezone() for t in (end - timedelta(hours=1), end))  # shown in local time
    with SessionLocal() as session:
        metrics = list_gateway_metrics(session, start, end)
        exceeding = [(entry, exceeded) for entry in metrics if (exceeded := _exceeded(entry, max_failures))]
        emails = active_admin_emails(session) if exceeding else []
    if not exceeding:
        return
    names = "; ".join(f"{entry['model_name']} ({exceeded})" for entry, exceeded in exceeding)
    logger.warning("Models over their limits in the past hour: %s", names)
    if not mail_configured():
        logger.warning("The alert was not sent: email is not set up")
        return
    for email in emails:
        try:
            send_limits_alert(email, exceeding, max_failures, start, end)
        except MailError as exc:
            logger.error("The alert was not sent: %s", exc)


def _run() -> None:
    report_at = next_run(datetime.now())
    check_at = next_hour(datetime.now(timezone.utc))
    while not _stop.wait(_CHECK_SECONDS):
        # One that fails must not stop the next ones. max(): never the same one twice, even if the clock went back.
        if datetime.now(timezone.utc) >= check_at:
            try:
                check_limits(check_at)
            except Exception:
                logger.exception("The hourly check of the model limits failed")
            check_at = next_hour(max(datetime.now(timezone.utc), check_at))
        if datetime.now() >= report_at:
            try:
                send_daily_report(report_at.date() - timedelta(days=1))
            except Exception:
                logger.exception("The daily report failed")
            report_at = next_run(max(datetime.now(), report_at))
