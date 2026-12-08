"""Email notices through the Resend REST API (free tier). https://resend.com/docs

The service is switched off (status "Inactive") until RESEND_API_KEY is set, so the
system works without it and tests never send real mail.
"""
import os

import requests


class EmailServiceError(Exception):
    """The email service refused or could not send a message."""


class EmailService:
    API_URL = "https://api.resend.com/emails"

    def __init__(self, api_key=None, sender=None):
        self.__api_key = api_key if api_key is not None else os.environ.get("RESEND_API_KEY", "")
        self._sender = sender or os.environ.get("EMAIL_FROM", "onboarding@resend.dev")

    @property
    def enabled(self):
        return bool(self.__api_key)

    def send(self, to, subject, html):
        """Send one message. Returns {'status': 'sent' | 'skipped', 'count': n}."""
        recipients = [address for address in to if address]
        if not recipients:
            return {"status": "skipped", "count": 0}
        if not self.enabled:
            return {"status": "skipped", "count": 0}
        try:
            response = requests.post(
                self.API_URL, timeout=8,
                headers={"Authorization": f"Bearer {self.__api_key}"},
                json={"from": self._sender, "to": recipients, "subject": subject,
                      "html": html})
            response.raise_for_status()
        except requests.RequestException as exc:
            raise EmailServiceError("The email service could not send the notice.") from exc
        return {"status": "sent", "count": len(recipients)}


def notify_schedule(schedule, recipients, service=None):
    """Tell a barangay's officials about a payout schedule."""
    service = service or EmailService()
    subject = f"Pension payout schedule: {schedule.period_label}, {schedule.barangay_name}"
    html = (f"<p>A pension payout is scheduled for <strong>{schedule.barangay_name}</strong>."
            f"</p><p>Period: {schedule.period_label}<br>Payout date: {schedule.payout_date}"
            f"<br>Status: {schedule.status}</p>")
    return service.send(recipients, subject, html)
