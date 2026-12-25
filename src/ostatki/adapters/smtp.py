"""SMTP delivery for the teaching stand. Mailpit captures the messages locally."""

from email.message import EmailMessage

import aiosmtplib
from aiosmtplib.errors import SMTPException, SMTPRecipientsRefused, SMTPResponseException

from ostatki.ports.events import PermanentFailure, TemporaryFailure


class SmtpNotices:
    def __init__(self, host: str, port: int) -> None:
        self.host = host
        self.port = port

    async def send(self, recipient: str, subject: str, text: str, event_id: str) -> None:
        mail = EmailMessage()
        mail["From"] = "noreply@ostatki.example"
        mail["To"] = recipient
        mail["Subject"] = subject
        mail["Message-ID"] = f"<{event_id}@ostatki.example>"
        mail.set_content(text)
        try:
            await aiosmtplib.send(mail, hostname=self.host, port=self.port, timeout=3)
        except SMTPRecipientsRefused as error:
            if any(r.code < 500 for r in error.recipients):
                raise TemporaryFailure("smtp_busy") from error
            raise PermanentFailure("recipient_refused") from error
        except SMTPResponseException as error:
            if error.code >= 500:
                raise PermanentFailure("smtp_rejected") from error
            raise TemporaryFailure("smtp_busy") from error
        except (OSError, SMTPException) as error:
            raise TemporaryFailure("smtp_unavailable") from error
