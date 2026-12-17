"""The durable record of how each email left the server (`EmailDelivery`).

No address, subject, text or code is ever stored here. Writing a row must never
break a send, so `record` swallows database errors and says so in the log."""
import logging
from datetime import timedelta

from django.db import DatabaseError
from django.utils import timezone

logger = logging.getLogger(__name__)

KEEP = timedelta(days=30)


def record(description, transport, outcome):
    from accounts.models import EmailDelivery
    try:
        EmailDelivery.objects.create(description=str(description)[:80],
                                     transport=transport, outcome=outcome)
    except DatabaseError:
        logger.exception("Could not record the email delivery (%s)", description)
    except Exception:                                            # noqa: BLE001
        logger.exception("Could not record the email delivery (%s)", description)


def prune(now=None):
    """Delete rows older than `KEEP`; returns how many went. Never raises."""
    from accounts.models import EmailDelivery
    try:
        now = now or timezone.now()
        return EmailDelivery.objects.filter(created_at__lt=now - KEEP).delete()[0]
    except Exception:                                            # noqa: BLE001
        logger.exception("Could not prune the email delivery records")
        return 0
