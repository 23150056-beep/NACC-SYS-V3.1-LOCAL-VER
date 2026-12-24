"""Transactional mail: the sender every email in this system goes through,
and the messages that are not about a person's work.

Restored from V2, with two deliberate changes that every email since keeps.

**No name, no case details.** V2's assignment email carried the child's full
name and case number in the body. Brevo is a processor outside the agency's
data-processing agreements (see the data-residency section of
docs/CLOUD-DEPLOYMENT.md), and a child's name in a third party's mail logs is
exactly the disclosure that section exists to prevent. An email about a case
carries its reference and nothing else - the person signs in to see who it is.

**Off the request thread.** V2 called Brevo synchronously with a 20-second
timeout, inside the request that saved the child record. A slow or unreachable
Brevo would have held the save open and, on a small instance, tied up the
worker. A send now happens after the transaction commits, on a daemon thread:
the record is the source of truth and the mail must never be able to break it.

What lives here: the Brevo request itself (`_post`, `_build_request`), the
sign-in address and the palette every email shares, the configuration test,
the temporary password and the sign-up verification code. The emails sent to
psychologists and social workers about their work - a case waiting for an
answer, an answer, a handover - are a catalogue of their own with a switch
each: accounts/email_notifications.py.
"""
import base64
import html
import json
import logging
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from email.mime.text import MIMEText
from email.utils import formataddr

from django.conf import settings
from django.core.mail import EmailMultiAlternatives, get_connection
from django.db import transaction

from accounts.display import display_name, entered_name

logger = logging.getLogger(__name__)

BREVO_ENDPOINT = "https://api.brevo.com/v3/smtp/email"
_TIMEOUT = 20


def _build_request(payload):
    """The Brevo request itself.

    Shared because both senders build it identically and differ only in what
    they do with a failure: _post returns a boolean for the log, while the
    configuration test returns a sentence for an administrator to read.
    """
    return urllib.request.Request(
        BREVO_ENDPOINT,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "accept": "application/json",
            "api-key": settings.BREVO_API_KEY,
            "content-type": "application/json",
        },
        method="POST",
    )


GMAIL, BREVO, OFF = "gmail", "brevo", "off"


def mail_transport():
    """Which door mail leaves by: "gmail" when a Gmail app password is set,
    else "brevo" when a Brevo key is, else "off" (every email is then one
    console line). Read from settings each call, so a test or a restart that
    changes them is believed.

    Gmail comes first because it is what a small agency can set up in five
    minutes with an app password and no domain; Brevo stays for a deployment
    that already uses it (docs/LOCAL-SETUP.md, "Sending real email")."""
    if settings.GMAIL_APP_PASSWORD and gmail_user():
        return GMAIL
    if settings.BREVO_API_KEY:
        return BREVO
    return OFF


def gmail_user():
    return settings.GMAIL_USER or settings.BREVO_SENDER_EMAIL


def mail_configured():
    return mail_transport() != OFF


def _recipients(payload):
    return [formataddr((r.get("name", ""), r["email"])) if r.get("name") else r["email"]
            for r in payload.get("to", [])]


def _send_smtp(payload, description):
    """The same message `_post` would send to Brevo, over Gmail's SMTP with the
    app password. Brevo's payload is the one shape every sender in this system
    builds, so it is converted here rather than each sender learning a second.

    Returns True when Gmail accepted it, False otherwise; never raises, like
    the Brevo branch. The calendar invite stays `text/calendar` with its
    METHOD, or Gmail would show a file and not an invitation."""
    connection = None
    try:
        sender = payload.get("sender") or {}
        name = sender.get("name") or settings.BREVO_SENDER_NAME
        text = payload.get("textContent") or re.sub(
            r"<[^>]+>", "", payload.get("htmlContent", ""))
        message = EmailMultiAlternatives(
            subject=payload["subject"], body=text,
            from_email=formataddr((name, gmail_user())),
            to=_recipients(payload),
            connection=get_connection(fail_silently=False))
        connection = message.connection
        if payload.get("htmlContent"):
            message.attach_alternative(payload["htmlContent"], "text/html")
        for item in payload.get("attachment") or []:
            body = base64.b64decode(item["content"]).decode("utf-8")
            found = re.search(r"^METHOD:(\w+)", body, re.M)
            part = MIMEText(body, "calendar", "utf-8")
            part.set_param("method", found.group(1) if found else "REQUEST")
            part.add_header("Content-Disposition", "attachment", filename=item["name"])
            message.attach(part)
        # Open and send apart from closing: once the server has accepted the
        # message, a failure while the connection shuts is not a failed send,
        # and reading it as one would mail the same message again by Brevo.
        connection.open()
        return connection.send_messages([message]) == 1
    except Exception:                                            # noqa: BLE001
        logger.exception("Gmail %s failed", description)
        return False
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:                                    # noqa: BLE001
                logger.warning("Gmail %s: closing the connection failed",
                               description, exc_info=True)


def _post(payload, description):
    """Send one message by whichever transport is set up: Gmail's SMTP, else
    Brevo. `description` names which mail this is, and exists only for the
    log: more than one kind of message goes through here, and a failure that
    does not say which one leaves whoever is reading the logs looking at the
    wrong feature.

    When Gmail is the transport and fails, and a Brevo key is also set, the
    same message goes through Brevo. Render's free web services block outbound
    SMTP, so there Gmail can only fail; the fallback keeps sign-in codes
    arriving. With no Brevo key Gmail's failure stands."""
    to = ", ".join(_recipients(payload)) or "(nobody)"
    if mail_transport() == GMAIL:
        if _send_smtp(payload, description):
            logger.info("Email %s to %s sent via Gmail", description, to)
            _record(description, "gmail", "sent")
            return True
        if not settings.BREVO_API_KEY:
            logger.error("Email %s to %s NOT sent (Gmail failed, no Brevo key)",
                         description, to)
            _record(description, "gmail", "failed")
            return False
        logger.warning("Gmail %s failed; sending through Brevo instead", description)
        # Brevo only sends from an address verified in it, which Gmail's
        # sender may not be.
        sender = dict(payload.get("sender") or {})
        sender["email"] = settings.BREVO_SENDER_EMAIL or sender.get("email")
        ok = _send_brevo({**payload, "sender": sender}, description)
        if ok:
            logger.info("Email %s to %s sent via Brevo after Gmail failed", description, to)
            _record(description, "brevo", "fell_back")
        else:
            logger.error("Email %s to %s NOT sent (Gmail failed, Brevo refused)",
                         description, to)
            _record(description, "brevo", "failed")
        return ok
    ok = _send_brevo(payload, description)
    if ok:
        logger.info("Email %s to %s sent via Brevo", description, to)
        _record(description, "brevo", "sent")
    else:
        logger.error("Email %s to %s NOT sent (Brevo refused)", description, to)
        _record(description, "brevo", "failed")
    return ok


def _record(description, transport, outcome):
    """One `EmailDelivery` row (no address, no text); never raises."""
    from accounts import email_delivery
    email_delivery.record(description, transport, outcome)


def _send_brevo(payload, description):
    """The Brevo half of `_post`: one HTTPS call, and one retry without the
    attachment when Brevo rejects a message that carries one."""
    request = _build_request(payload)
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT) as response:
            return response.status in (200, 201, 202)
    except urllib.error.HTTPError as exc:
        # Brevo says WHY in the response body, and a traceback does not carry
        # it: a rejected sender and a bad key both surface as "HTTP Error 400"
        # with nothing to tell them apart. Read the body and log it, or the
        # only honest answer to "why did no email arrive" is a guess.
        try:
            detail = exc.read().decode("utf-8", "replace")[:400]
        except Exception:                                        # noqa: BLE001
            detail = "(no response body)"
        logger.error("Brevo %s failed: HTTP %s — %s",
                     description, exc.code, detail)
        if exc.code == 400 and payload.get("attachment"):
            # A file Brevo will not take as written (an account that restricts
            # attachments, a type it does not allow) must not cost the person
            # the email itself: the calendar invite is the extra, the message
            # is the point. Once, and without the file.
            logger.warning("Brevo %s: sending again without the attachment", description)
            return _send_brevo({k: v for k, v in payload.items() if k != "attachment"},
                               description)
        return False
    except urllib.error.URLError:
        logger.exception("Brevo %s failed: could not reach Brevo", description)
        return False
    except Exception:
        logger.exception("Unexpected error sending Brevo %s", description)
        return False


def sign_in_url():
    """The address every email's button is built from: where people open NACC
    SYS. The site and nothing more; each email adds its own path.

    `SITE_URL` when it is set, and it is the right answer wherever it is. It
    exists because the old rule (`origin_from_cors`) fails on a local copy: the
    CORS list there is localhost only, so the link opened nowhere but the PC
    running the app, and a psychologist reading the email on a phone got a dead
    button.

    **Always from configuration, never from the request.** Building a link
    from the `Host` header is the classic password-reset poisoning hole: send
    the server a request with a forged Host and it mails a colleague a link to
    your site, in a message that really does come from the agency. Nothing
    here reads a request, and `SITE_URL` is checked when settings load
    (config/guards.py `checked_site_url`).

    Unset, the old rule stands, so a deployment that has not set it behaves
    exactly as before.
    """
    return settings.SITE_URL or origin_from_cors()


def origin_from_cors():
    """The site's address as it was worked out before `SITE_URL` existed: the
    first entry of CORS_ALLOWED_ORIGINS, which already holds the frontend's own
    origin on every hosted copy. A localhost entry is skipped when a deployed
    one exists, since the mail is read on someone else's machine.

    Kept as a function of its own for two reasons: it is `sign_in_url`'s answer
    when `SITE_URL` is unset, and it is what the calendar UIDs sent before the
    UID was stored were built from (scheduling/calendar_invite.py
    `legacy_uid`), which must not change when `SITE_URL` is set."""
    origins = [o.strip().rstrip("/") for o in settings.CORS_ALLOWED_ORIGINS
               if o and o.strip()]
    deployed = [o for o in origins
                if "localhost" not in o and "127.0.0.1" not in o]
    return (deployed or origins or [""])[0]


# Palette from the app's own stylesheet, so the mail looks like the system it
# comes from. Inline on every element on purpose: Gmail strips <style> blocks,
# and a table layout is the only thing every client agrees on.
_BRAND = "#2236c4"
_BRAND_DARK = "#1b2aa3"
_TINT = "#eef1fd"
_PAPER = "#f4f6fa"
_INK = "#101828"
_MUTED = "#667085"
_BORDER = "#e4e7ec"


def send_test_email(recipient):
    """Send a test message and RETURN what Brevo said. (ok, detail).

    Synchronous and result-returning, unlike every other send in this module.
    The others are fire-and-forget because a slow Brevo must never hold a case
    record open — but that also means a rejected send is invisible unless
    somebody reads the server log, and reading the log is not something an
    administrator can do on Render's free plan.

    So this one is for a person pressing a button and waiting for an answer,
    and it reports the answer verbatim: which sender it used, and exactly what
    Brevo replied.
    """
    transport = mail_transport()
    sender = gmail_user() if transport == GMAIL else settings.BREVO_SENDER_EMAIL
    if transport == OFF:
        return False, ("No mail service is set up on the server (GMAIL_APP_PASSWORD "
                       "or BREVO_API_KEY). Emails are switched off; passwords "
                       "must be handed over in person.")
    if not recipient:
        return False, "That account has no email address."

    payload = {
        "sender": {"name": settings.BREVO_SENDER_NAME, "email": sender},
        "to": [{"email": recipient}],
        "subject": "NACC SYS email test",
        "htmlContent": ("<p>This is a test from NACC SYS. If you are reading "
                        "it, temporary password emails will arrive.</p>"),
        "textContent": ("This is a test from NACC SYS. If you are reading it, "
                        "temporary password emails will arrive."),
    }
    if transport == GMAIL:
        ok = _send_smtp(payload, "test email")
        if ok:
            return True, (f"Gmail accepted a test message from {sender} to "
                          f"{recipient}. Check that inbox, including spam.")
        if settings.BREVO_API_KEY:
            brevo_sender = settings.BREVO_SENDER_EMAIL or sender
            if _send_brevo({**payload, "sender": {**payload["sender"],
                                                  "email": brevo_sender}},
                           "test email"):
                return True, ("Gmail could not be reached; sent through Brevo "
                              f"instead from {brevo_sender} to {recipient}. "
                              "On Render's free plan Gmail cannot be used - "
                              "remove GMAIL_APP_PASSWORD.")
        return False, ("Gmail refused the message. Check GMAIL_USER and "
                       "GMAIL_APP_PASSWORD (an app password, not the account "
                       "password; it needs 2-Step Verification on). The server "
                       "log has Gmail's own words.")
    request = _build_request(payload)
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT) as response:
            if response.status in (200, 201, 202):
                return True, (f"Brevo accepted a test message from {sender} "
                              f"to {recipient}. Check that inbox, including "
                              f"spam.")
            return False, f"Brevo replied HTTP {response.status}."
    except urllib.error.HTTPError as exc:
        try:
            detail = exc.read().decode("utf-8", "replace")[:300]
        except Exception:                                        # noqa: BLE001
            detail = "(no response body)"
        # The two that actually happen, named in words rather than codes.
        if exc.code == 401:
            hint = ("The API key on the server is not one Brevo recognises. "
                    "Check BREVO_API_KEY.")
        elif exc.code == 400 and "sender" in detail.lower():
            hint = (f"Brevo will not send from {sender}. Verify that exact "
                    f"address in Brevo, or change BREVO_SENDER_EMAIL to one "
                    f"that is verified.")
        else:
            hint = "See the message from Brevo below."
        logger.error("Brevo test email failed: HTTP %s — %s", exc.code, detail)
        return False, f"{hint}  (Brevo said: HTTP {exc.code} — {detail})"
    except urllib.error.URLError as exc:
        logger.exception("Brevo test email could not reach Brevo")
        return False, f"Could not reach Brevo: {exc}"


def build_temporary_password_payload(user, temporary_password):
    """The message itself, split out so a test can read what leaves the
    building without standing up an HTTP server.

    Carries the password and nothing else about the person — no case data, no
    caseload, nothing about a child. Brevo is a processor outside the agency's
    agreements, and the rule that keeps a child's name out of the assignment
    email applies here too.
    """
    name = html.escape(display_name(user, "there"))
    # The password is generated from a fixed alphabet, so escaping changes
    # nothing today. It is escaped anyway: the day that alphabet grows, this
    # should not become the thing that breaks the mail.
    password = html.escape(str(temporary_password))
    site = sign_in_url()
    # The sign-in page itself, never the bare site. This email follows a reset
    # or an approval: a reset ends every session the person had (tokens carry
    # the password's hash), and an approved account never had one. So any
    # session this browser holds when they click is somebody else's, and the
    # bare address would borrow it from an open tab and bring them up as that
    # colleague, not at the form the password is for. `/login` never borrows
    # (design note 2026-10-26-shared-tab-session-design.md, "Where it never
    # borrows"). The text part prints the same address: it is this email's one
    # link, so it must not differ from the button.
    url = f"{site}/login" if site else ""

    button = (
        f'<tr><td align="center" style="padding:4px 32px 28px;">'
        f'<a href="{html.escape(url)}" '
        f'style="display:inline-block;background:{_BRAND};color:#ffffff;'
        f'text-decoration:none;font-weight:700;font-size:15px;'
        f'padding:13px 30px;border-radius:8px;">Go to NACC SYS</a>'
        f"</td></tr>"
    ) if url else ""

    html_body = (
        f'<!DOCTYPE html><html><body style="margin:0;padding:0;'
        f'background:{_PAPER};">'
        f'<table role="presentation" width="100%" cellpadding="0" '
        f'cellspacing="0" style="background:{_PAPER};padding:24px 12px;">'
        f'<tr><td align="center">'
        f'<table role="presentation" width="100%" cellpadding="0" '
        f'cellspacing="0" style="max-width:560px;background:#ffffff;'
        f'border:1px solid {_BORDER};border-radius:14px;overflow:hidden;'
        f'font-family:Segoe UI,Roboto,Helvetica,Arial,sans-serif;">'

        # Header
        f'<tr><td style="background:{_BRAND};padding:22px 32px;">'
        f'<div style="color:#ffffff;font-size:17px;font-weight:700;'
        f'line-height:1.3;">NACC &ndash; RACCO 1</div>'
        f'<div style="color:#c3cbf5;font-size:12px;padding-top:3px;">'
        f'National Authority for Child Care</div></td></tr>'

        # Greeting
        f'<tr><td style="padding:30px 32px 0;">'
        f'<div style="font-size:19px;font-weight:700;color:{_INK};">'
        f'Your temporary password</div>'
        f'<p style="margin:14px 0 0;font-size:15px;line-height:1.6;'
        f'color:{_INK};">Hello {name},</p>'
        f'<p style="margin:10px 0 0;font-size:15px;line-height:1.6;'
        f'color:{_MUTED};">An administrator has set up access for you. Use the '
        f'password below to sign in for the first time.</p></td></tr>'

        # The password
        f'<tr><td style="padding:22px 32px 0;">'
        f'<div style="background:{_TINT};border:1px solid #d5dcfa;'
        f'border-radius:10px;padding:18px 20px;text-align:center;">'
        f'<div style="font-size:11px;letter-spacing:.09em;font-weight:700;'
        f'color:{_BRAND_DARK};text-transform:uppercase;">Temporary password'
        f'</div>'
        f'<div style="font-family:Consolas,Menlo,Courier New,monospace;'
        f'font-size:25px;font-weight:700;letter-spacing:.06em;color:{_INK};'
        f'padding-top:9px;word-break:break-all;">{password}</div>'
        f'</div></td></tr>'

        # Steps
        f'<tr><td style="padding:22px 32px 0;">'
        f'<div style="font-size:14px;font-weight:700;color:{_INK};">'
        f'What to do next</div>'
        f'<ol style="margin:9px 0 0;padding-left:20px;font-size:14px;'
        f'line-height:1.75;color:{_MUTED};">'
        f'<li>Open NACC SYS and sign in with this email address.</li>'
        f'<li>Enter the temporary password above.</li>'
        f'<li>Choose your own password when prompted.</li>'
        f'</ol></td></tr>'

        f'<tr><td style="padding:24px 32px 0;"></td></tr>'
        f"{button}"

        # Security note
        f'<tr><td style="padding:0 32px 26px;">'
        f'<div style="background:{_PAPER};border-left:3px solid {_BRAND};'
        f'border-radius:0 8px 8px 0;padding:13px 16px;font-size:13px;'
        f'line-height:1.65;color:{_MUTED};">'
        f'This password works once, until you set your own. Do not share it '
        f'with anyone &mdash; not even a colleague. If you were not expecting '
        f'this email, tell your administrator, and do not use the password.'
        f'</div></td></tr>'

        # Footer
        f'<tr><td style="background:{_PAPER};border-top:1px solid {_BORDER};'
        f'padding:15px 32px;font-size:11.5px;line-height:1.6;color:{_MUTED};">'
        f'Automated message from NACC SYS. Replies are not monitored.'
        f'</td></tr>'

        f"</table></td></tr></table></body></html>"
    )

    # Plain text alongside the HTML: some clients show it, and a message with
    # no text part is likelier to be filtered as spam.
    text_body = (
        f"Your temporary password\n\n"
        f"Hello {getattr(user, 'fullname', '') or 'there'},\n\n"
        f"An administrator has set up access for you.\n\n"
        f"Temporary password: {temporary_password}\n\n"
        f"1. Open NACC SYS and sign in with this email address.\n"
        f"2. Enter the temporary password above.\n"
        f"3. Choose your own password when prompted.\n\n"
        + (f"{url}\n\n" if url else "")
        + "This password works once, until you set your own. Do not share it "
          "with anyone. If you were not expecting this email, tell your "
          "administrator and do not use the password.\n\n"
          "Automated message from NACC SYS. Replies are not monitored."
    )

    return {
        "sender": {
            "name": settings.BREVO_SENDER_NAME,
            "email": settings.BREVO_SENDER_EMAIL,
        },
        "to": [{"email": user.email, "name": name}],
        "subject": "Your NACC SYS temporary password",
        "htmlContent": html_body,
        "textContent": text_body,
    }


def send_temporary_password_notification(user, temporary_password):
    """Queue a temporary password email without blocking the account change.

    True means the message was handed to a background thread, NOT that it
    arrived: the Brevo call happens after this returns and its result is not
    read back. A caller that reports this to a person must say "queued", never
    "sent" — an administrator who believes an email went out is an
    administrator who does not hand the password over.
    """
    if not getattr(user, "email", ""):
        return False
    if not mail_configured():
        logger.warning(
            "No mail service is set up; skipped temporary password email for user %s",
            user.id)
        return False

    payload = build_temporary_password_payload(user, temporary_password)
    transaction.on_commit(
        lambda: threading.Thread(
            target=_post_and_close, args=(payload, "temporary password email"),
            daemon=True).start())
    return True


def _post_and_close(payload, description):
    """Thread target: _post, then close this thread's own database connection
    (it writes an EmailDelivery row, and nothing else closes a daemon thread's
    connection). Never close inside _post: request threads call it too."""
    try:
        return _post(payload, description)
    finally:
        from django.db import connection
        connection.close()


def _role_words(role):
    """How the approval email names a role, in the words people use."""
    name = getattr(role, "role_name", None) or str(role or "")
    if name == "Staff":
        return "a Social Worker (SW)"
    if name == "Psychologist":
        return "a Psychologist"
    if name == "Officer":
        return "a Social Welfare Officer IV/OIC (RACC Officer)"
    return name


def build_account_invitation_payload(user, role, invited_by):
    """The "your account is ready" email for someone the ISA invited.

    Carries no password, no code and no link that signs anybody in: the button
    goes to the sign-in page with the address filled in (the page only reads
    it), and the person asks for a six-digit code there. Nothing about any
    child.
    """
    # Imported here: accounts.email_notifications imports this module.
    from accounts.email_notifications import SAFETY

    plain_name = entered_name(user, "there")
    name = html.escape(plain_name)
    maker = entered_name(invited_by, "An administrator")
    role_words = _role_words(role)
    address = getattr(user, "email", "") or ""
    site = sign_in_url()
    url = f"{site}/login?email={urllib.parse.quote(address)}" if site else ""
    how = ("Sign in with this Gmail address; we will email you a six-digit "
           "code. There is no password.")

    button = (
        f'<tr><td align="center" style="padding:4px 32px 12px;">'
        f'<a href="{html.escape(url)}" '
        f'style="display:inline-block;background:{_BRAND};color:#ffffff;'
        f'text-decoration:none;font-weight:700;font-size:15px;'
        f'padding:13px 30px;border-radius:8px;">Go to NACC SYS</a>'
        f"</td></tr>"
        f'<tr><td align="center" style="padding:0 32px 22px;font-size:12px;'
        f'color:{_MUTED};word-break:break-all;">{html.escape(site)}</td></tr>'
    ) if url else ""

    html_body = (
        f'<!DOCTYPE html><html><body style="margin:0;padding:0;'
        f'background:{_PAPER};">'
        f'<table role="presentation" width="100%" cellpadding="0" '
        f'cellspacing="0" style="background:{_PAPER};padding:24px 12px;">'
        f'<tr><td align="center">'
        f'<table role="presentation" width="100%" cellpadding="0" '
        f'cellspacing="0" style="max-width:560px;background:#ffffff;'
        f'border:1px solid {_BORDER};border-radius:14px;overflow:hidden;'
        f'font-family:Segoe UI,Roboto,Helvetica,Arial,sans-serif;">'

        f'<tr><td style="background:{_BRAND};padding:22px 32px;">'
        f'<div style="color:#ffffff;font-size:17px;font-weight:700;'
        f'line-height:1.3;">NACC &ndash; RACCO 1</div>'
        f'<div style="color:#c3cbf5;font-size:12px;padding-top:3px;">'
        f'National Authority for Child Care</div></td></tr>'

        f'<tr><td style="padding:30px 32px 0;">'
        f'<div style="font-size:19px;font-weight:700;color:{_INK};">'
        f'Your NACC SYS account is ready</div>'
        f'<p style="margin:14px 0 0;font-size:15px;line-height:1.6;'
        f'color:{_INK};">Hello {name},</p>'
        f'<p style="margin:10px 0 0;font-size:15px;line-height:1.6;'
        f'color:{_MUTED};">{html.escape(maker)} created an account for you on '
        f'NACC SYS as {html.escape(role_words)}.</p></td></tr>'

        f'<tr><td style="padding:22px 32px 0;">'
        f'<div style="font-size:14px;font-weight:700;color:{_INK};">'
        f'What to do next</div>'
        f'<p style="margin:9px 0 0;font-size:14px;line-height:1.75;'
        f'color:{_MUTED};">{html.escape(how)}</p>'
        f'<p style="margin:6px 0 0;font-size:14px;line-height:1.75;'
        f'color:{_MUTED};">Gmail address: {html.escape(address)}</p>'
        f'</td></tr>'

        f'<tr><td style="padding:24px 32px 0;"></td></tr>'
        f"{button}"

        f'<tr><td style="padding:0 32px 26px;">'
        f'<div style="background:{_PAPER};border-left:3px solid {_BRAND};'
        f'border-radius:0 8px 8px 0;padding:13px 16px;font-size:13px;'
        f'line-height:1.65;color:{_MUTED};">{html.escape(SAFETY)}'
        f'</div></td></tr>'

        f'<tr><td style="background:{_PAPER};border-top:1px solid {_BORDER};'
        f'padding:15px 32px;font-size:11.5px;line-height:1.6;color:{_MUTED};">'
        f'Automated message from NACC SYS. Replies are not monitored.'
        f'</td></tr>'

        f"</table></td></tr></table></body></html>"
    )

    text_body = (
        f"Your NACC SYS account is ready\n\n"
        f"Hello {plain_name},\n\n"
        f"{maker} created an account for you on NACC SYS as {role_words}.\n\n"
        f"{how}\n"
        f"Gmail address: {address}\n\n"
        + (f"{site}\n{url}\n\n" if url else "")
        + f"{SAFETY}\n\n"
          "Automated message from NACC SYS. Replies are not monitored."
    )

    return {
        "sender": {
            "name": settings.BREVO_SENDER_NAME,
            "email": settings.BREVO_SENDER_EMAIL,
        },
        "to": [{"email": address, "name": plain_name}],
        "subject": "Your NACC SYS account is ready",
        "htmlContent": html_body,
        "textContent": text_body,
    }


def send_account_invitation(user, role, invited_by):
    """Queue the invitation email. True only when queued (handed to a
    background thread, not delivered), False for no address or no mail
    service (the console line says what would have gone)."""
    if not getattr(user, "email", ""):
        return False
    payload = build_account_invitation_payload(user, role, invited_by)
    if not mail_configured():
        logger.warning("EMAIL (console) account_invitation to %s: %s",
                       user.email, payload["subject"])
        return False
    transaction.on_commit(
        lambda: threading.Thread(
            target=_post_and_close, args=(payload, "account invitation email"),
            daemon=True).start())
    return True


PASSWORD_NOTICE_WORDS = {
    "made": ("added", "A password was added to your NACC SYS account. You can now "
             "sign in with it, or with an emailed code."),
    "changed": ("changed", "The password of your NACC SYS account was changed."),
    "reset": ("reset", "The password of your NACC SYS account was reset with a "
              "code emailed to this address."),
    "removed": ("removed", "The password was removed from your NACC SYS account. "
                "You sign in with an emailed code."),
}


def build_password_notice_payload(user, what):
    """The email that says a password was added, changed or removed on the
    account (`what` is made, changed, reset or removed). Goes to the account's own
    address. Carries no password, no code, no link and nothing about any child."""
    from accounts.email_notifications import SAFETY

    word, sentence = PASSWORD_NOTICE_WORDS[what]
    plain_name = entered_name(user, "there")
    address = getattr(user, "email", "") or ""
    subject = f"Your NACC SYS password was {word}"
    warning = "Not you? Tell the ISA."
    html_body = (
        f'<div style="font-family:Segoe UI,Roboto,Helvetica,Arial,sans-serif;'
        f'max-width:480px;color:{_INK};">'
        f'<h2 style="margin:0 0 12px;">{html.escape(subject)}</h2>'
        f'<p style="margin:0 0 10px;">Hello {html.escape(plain_name)},</p>'
        f'<p style="margin:0 0 10px;color:{_MUTED};">{html.escape(sentence)}</p>'
        f'<p style="margin:0 0 14px;font-weight:700;">{html.escape(warning)}</p>'
        f'<p style="margin:0;font-size:12px;color:{_MUTED};">{html.escape(SAFETY)}</p>'
        f'</div>')
    text_body = (f"{subject}\n\nHello {plain_name},\n\n{sentence}\n\n{warning}\n\n"
                 f"{SAFETY}\n\nAutomated message from NACC SYS. Replies are not monitored.")
    return {
        "sender": {"name": settings.BREVO_SENDER_NAME,
                   "email": settings.BREVO_SENDER_EMAIL},
        "to": [{"email": address, "name": plain_name}],
        "subject": subject,
        "htmlContent": html_body,
        "textContent": text_body,
    }


def send_password_notice(user, what):
    """Queue the password notice after the transaction commits. True only when
    queued; False for no address or no mail service (the console line says
    what would have gone). Never switchable off: it is a security notice."""
    if not getattr(user, "email", ""):
        return False
    payload = build_password_notice_payload(user, what)
    if not mail_configured():
        logger.warning("EMAIL (console) password_notice to %s: %s",
                       user.email, payload["subject"])
        return False
    transaction.on_commit(
        lambda: threading.Thread(
            target=_post_and_close, args=(payload, "password notice email"),
            daemon=True).start())
    return True


def send_verification_code(email, code):
    """Mail a sign-up verification code, and say whether it was accepted.

    Sent synchronously, unlike the notifications above: the applicant is
    sitting in front of the form waiting for it, and a failure they are not
    told about is a form that appears to have worked and has not.

    With no mail service the code goes to the log instead, the same way the
    SMS console provider works — a missing key should not crash a sign-up, and
    it should not silently do nothing either.
    """
    if not email:
        return False
    if not mail_configured():
        logger.warning("EMAIL (console) verification code for %s: %s", email, code)
        return True
    payload = {
        "sender": {
            "name": settings.BREVO_SENDER_NAME,
            "email": settings.BREVO_SENDER_EMAIL,
        },
        "to": [{"email": email}],
        "subject": "Your NACC SYS verification code",
        "htmlContent": (
            "<h2>Confirm your email address</h2>"
            f"<p>Your verification code is <strong>{html.escape(code)}</strong>.</p>"
            "<p>It expires in 15 minutes.</p>"
            "<p>If you did not request access to NACC SYS, you can ignore "
            "this message.</p>"
        ),
    }
    return _post(payload, "sign-up verification code")


SAFETY_LINE = ("NACC SYS never asks for your password or a code by email "
               "except the code you asked for yourself. Nothing in this email "
               "signs you in by itself.")


def build_login_code_payload(email, code, purpose):
    """The mail that carries a code (accounts/email_codes.py).

    No link and no button: a code is typed into the page the person already has
    open, and a link in a message about signing in is what a look-alike copies.
    No name and nothing about any case."""
    signing_up = purpose == "signup"
    subject = "Confirm your email for NACC SYS" if signing_up else f"Your NACC SYS code: {code}"
    what = ("confirm your email address and finish signing up" if signing_up
            else "make your password" if purpose == "password"
            else "reset your password" if purpose == "reset" else "sign in")
    ignore = ("Not you? Ignore this; your password has not changed."
              if purpose == "reset" else
              "If you did not ask for this, ignore this email - nobody can sign "
              "in without the code.")
    safe_code = html.escape(code)
    html_body = (
        f'<div style="font-family:Segoe UI,Roboto,Helvetica,Arial,sans-serif;'
        f'max-width:480px;color:{_INK};">'
        f'<h2 style="margin:0 0 12px;">Your NACC SYS code</h2>'
        f'<p style="margin:0 0 14px;color:{_MUTED};">Use this code to {what}.</p>'
        f'<p style="margin:0 0 14px;font-family:Consolas,Menlo,Courier New,monospace;'
        f'font-size:30px;font-weight:700;letter-spacing:.18em;color:{_INK};">'
        f'{safe_code}</p>'
        f'<p style="margin:0 0 10px;color:{_MUTED};">It expires in 10 minutes. '
        f'{html.escape(ignore)}</p>'
        f'<p style="margin:0;font-size:12px;color:{_MUTED};">'
        f'{html.escape(SAFETY_LINE)}</p></div>')
    text_body = (f"Your NACC SYS code\n\nUse this code to {what}:\n\n{code}\n\n"
                 f"It expires in 10 minutes. {ignore}\n\n{SAFETY_LINE}")
    return {
        "sender": {"name": settings.BREVO_SENDER_NAME,
                   "email": settings.BREVO_SENDER_EMAIL},
        "to": [{"email": email}],
        "subject": subject,
        "htmlContent": html_body,
        "textContent": text_body,
    }


def send_login_code(email, code, purpose):
    """Mail a sign-up or sign-in code and say whether it was accepted.

    Synchronous, for the reason `send_verification_code` is. With no mail
    service the code is written to the log (the local copy's way of working),
    and that counts as sent."""
    if not email:
        return False
    if not mail_configured():
        logger.warning("EMAIL (console) %s code for %s: %s", purpose, email, code)
        return True
    return _post(build_login_code_payload(email, code, purpose),
                 f"{purpose} code")
