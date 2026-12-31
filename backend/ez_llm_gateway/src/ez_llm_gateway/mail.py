"""Sends emails through the SMTP server set by MAIL_URL, MAIL_API_KEY and MAIL_FROM."""
import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import unquote, urlsplit

from ez_llm_gateway.config import get_settings

TIMEOUT_SECONDS = 30


class MailError(Exception):
    """The email couldn't be sent, or the mail settings are missing or wrong."""


def mail_configured() -> bool:
    settings = get_settings()
    return bool(settings.mail_url and settings.mail_api_key and settings.mail_from)


def _connect(mail_url: str) -> smtplib.SMTP:
    """Open an encrypted connection: smtps:// uses TLS from the start, smtp:// switches to it (STARTTLS)."""
    try:
        url = urlsplit(mail_url)
        host, port = url.hostname, url.port
    except ValueError as exc:
        raise MailError(f"MAIL_URL is not valid: {exc}") from exc
    if url.scheme not in ("smtp", "smtps") or not host:
        raise MailError("MAIL_URL must look like smtp://host:587 or smtps://host:465")
    context = ssl.create_default_context()
    if url.scheme == "smtps":
        return smtplib.SMTP_SSL(host, port or 465, timeout=TIMEOUT_SECONDS, context=context)
    server = smtplib.SMTP(host, port or 587, timeout=TIMEOUT_SECONDS)
    try:
        server.starttls(context=context)  # raises if the server has no TLS, so the key is never sent in the clear
    except BaseException:
        server.close()
        raise
    return server


def send_email(to: str, subject: str, text: str, html: str | None = None) -> None:
    """Send an email, with an HTML version if given. Raises MailError if it can't be sent.

    Waits for the mail server, so call it from a background task or thread, not while a request waits.
    """
    if not mail_configured():
        raise MailError("Email is not set up: MAIL_URL, MAIL_API_KEY and MAIL_FROM are required in env/.env")
    settings = get_settings()

    try:
        message = EmailMessage()
        message["From"] = settings.mail_from
        message["To"] = to
        message["Subject"] = subject
        message.set_content(text)
        if html is not None:
            message.add_alternative(html, subtype="html")
        with _connect(settings.mail_url) as server:
            # The user name is the sender's address unless the URL has one (smtp://apikey@host)
            user = unquote(urlsplit(settings.mail_url).username or "") or settings.mail_from
            # Google shows app passwords in groups separated by spaces, which aren't part of the password
            try:
                server.login(user, "".join(settings.mail_api_key.split()))
            except (smtplib.SMTPAuthenticationError, smtplib.SMTPServerDisconnected) as exc:
                # Gmail may just close the connection when it refuses a login
                raise MailError(
                    f"The mail server refused the login of {user}. Check MAIL_API_KEY and MAIL_FROM in env/.env; "
                    f"for Gmail the key must be a 16-letter app password. ({exc})"
                ) from exc
            server.send_message(message)
    except (OSError, smtplib.SMTPException, ValueError) as exc:
        raise MailError(f"Could not send the email: {exc}") from exc
