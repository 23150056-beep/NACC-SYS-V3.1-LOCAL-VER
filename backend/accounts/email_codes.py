"""The six-digit code mailed to a Gmail address, to sign up or to sign in.

Same shape as the phone code, for the same reason: a short life, a few guesses, held in a row and
not in the cache, because under gunicorn a code stored by the worker that sent
it read as expired to the next. What differs:

* The row is keyed by (address, purpose), not by an account, so a sign-up code
  can exist before the account does and a sign-in code needs no password.
* The code itself is never stored; only an HMAC of it under SECRET_KEY, so a
  copy of the table signs nobody in.
* Asking again always mails a NEW code and resets the guesses: the old one is
  unknown to us now. The limits that stop that being a way to mail somebody on
  a loop are a minute apart and five an hour per row, plus the per-IP counters
  in accounts/signup_limit.py (the views apply those).

Every refusal reads the same (`REFUSAL`): a different sentence for wrong,
expired or burned would turn the door into a way to ask whether an address has
a code waiting.
"""
import hashlib
import hmac
import logging
import secrets
import threading
from datetime import timedelta

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from accounts.models import EmailCode

logger = logging.getLogger(__name__)

TTL_SECONDS = 10 * 60
MAX_ATTEMPTS = 5
RESEND_SECONDS = 60
MAX_PER_HOUR = 5

REFUSAL = "That code is not right, or it has expired. Ask for a new one."

SENT, LIMITED, FAILED = "sent", "limited", "failed"


def _hash(purpose, key, code):
    message = f"{purpose}:{key}:{code}".encode()
    return hmac.new(settings.SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def issue(email, key, purpose, background=False, window=timedelta(hours=1)):
    """Mail a new code for `key` (see accounts/gmail.py email_key). Returns
    SENT, LIMITED (too soon or too often, nothing mailed) or FAILED (the mail
    transport refused it; nothing outstanding, and the attempt is not counted).

    `email` is where it goes, `key` is what the row is keyed by. `window` is
    the span the MAX_PER_HOUR count covers, for a caller that allows fewer.

    `background=True` is for the open doors, which answer the same sentence
    whether or not anything is mailed: the mail transport takes seconds, so
    sending inside the request would make the ones that mail slower than the
    ones that do not, and the gap would say which addresses have an account.
    The claim is made in the request; the send runs on a daemon thread and
    undoes the claim itself if the transport refuses. Returns SENT as soon as
    the send is handed off (the answer is not known yet).
    """
    now = timezone.now()
    with transaction.atomic():
        EmailCode.objects.get_or_create(
            email_key=key, purpose=purpose, defaults={"email": email})
        row = EmailCode.objects.select_for_update().get(email_key=key, purpose=purpose)
        before = {"code_hash": row.code_hash, "tries": row.tries,
                  "expires_at": row.expires_at, "email": row.email,
                  "last_sent_at": row.last_sent_at,
                  "window_started_at": row.window_started_at,
                  "sent_in_window": row.sent_in_window}
        if (row.window_started_at is None
                or now - row.window_started_at >= window):
            row.window_started_at, row.sent_in_window = now, 0
        if (row.sent_in_window >= MAX_PER_HOUR
                or (row.last_sent_at is not None
                    and now - row.last_sent_at < timedelta(seconds=RESEND_SECONDS))):
            logger.info("%s code for %s not sent: asked for too often", purpose, key)
            # The window may have rolled over above; keep that, change nothing else.
            row.save(update_fields=["window_started_at", "sent_in_window"])
            return LIMITED
        code = f"{secrets.randbelow(1_000_000):06d}"
        row.email = email
        row.code_hash = _hash(purpose, key, code)
        row.tries = 0
        row.expires_at = now + timedelta(seconds=TTL_SECONDS)
        row.last_sent_at = now
        row.sent_in_window += 1
        row.save()

    # After the claim commits: SQLite locks the whole database for a write and
    # a mail transport can take seconds.
    if background and getattr(settings, "EMAIL_CODE_SEND_IN_BACKGROUND", True):
        def _send():
            try:
                _deliver(email, code, purpose, key, row.pk, before)
            finally:
                # The thread has its own connection; nothing else closes it.
                connection.close()

        threading.Thread(target=_send, daemon=True).start()
        return SENT
    return _deliver(email, code, purpose, key, row.pk, before)


def _deliver(email, code, purpose, key, pk, before):
    from children.notifications import send_login_code

    if send_login_code(email, code, purpose):
        return SENT
    # A refused send leaves nothing new outstanding and costs nothing.
    EmailCode.objects.filter(pk=pk, code_hash=_hash(purpose, key, code)).update(**before)
    logger.warning("Could not send a %s code to %s", purpose, email)
    return FAILED


def check(key, purpose, submitted):
    """Whether `submitted` is the live code for this address and purpose. A
    right code is burned; a wrong one costs a guess, and the fifth burns the
    code. Anything that is not a string of the right shape is a wrong guess
    without a lookup."""
    code = _text(submitted)
    if not key or not (len(code) == 6 and code.isdigit()):
        return False
    with transaction.atomic():
        row = (EmailCode.objects.select_for_update()
               .filter(email_key=key, purpose=purpose).first())
        if (row is None or not row.code_hash or row.expires_at is None
                or row.expires_at <= timezone.now()):
            return False
        row.tries += 1
        if row.tries > MAX_ATTEMPTS:
            row.code_hash = ""
            row.save(update_fields=["code_hash", "tries"])
            return False
        if not hmac.compare_digest(row.code_hash, _hash(purpose, key, code)):
            if row.tries >= MAX_ATTEMPTS:
                row.code_hash = ""
            row.save(update_fields=["code_hash", "tries"])
            return False
        # Used once. A reset row is blanked, not deleted: it carries the count
        # of codes mailed, which a finished reset must not start again.
        if purpose == EmailCode.RESET:
            row.code_hash = ""
            row.save(update_fields=["code_hash", "tries"])
        else:
            row.delete()
        return True
