"""Mail leaves by Gmail's SMTP when an app password is set, else Brevo, else
the log (children/notifications.py mail_transport)."""
import base64
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts import email_notifications
from accounts.models import Role
from children import notifications

User = get_user_model()

GMAIL = dict(GMAIL_USER="racco1nacc@gmail.com", GMAIL_APP_PASSWORD="abcd efgh ijkl mnop",
             BREVO_API_KEY="")
ICS = ("BEGIN:VCALENDAR\r\nMETHOD:REQUEST\r\nBEGIN:VEVENT\r\nUID:x\r\n"
       "END:VEVENT\r\nEND:VCALENDAR\r\n")


def payload(**extra):
    base = {"sender": {"name": "NACC RACCO1", "email": "racco1nacc@gmail.com"},
            "to": [{"email": "psy@gmail.com", "name": "Marivic Bulan"}],
            "subject": "A case is waiting for your answer",
            "htmlContent": "<p>Hello</p>", "textContent": "Hello"}
    base.update(extra)
    return base


class TransportChoiceTest(TestCase):
    def test_the_order_is_gmail_then_brevo_then_off(self):
        with override_settings(GMAIL_USER="", GMAIL_APP_PASSWORD="", BREVO_API_KEY=""):
            self.assertEqual(notifications.mail_transport(), "off")
            self.assertFalse(email_notifications.sending())
        with override_settings(GMAIL_USER="", GMAIL_APP_PASSWORD="", BREVO_API_KEY="k"):
            self.assertEqual(notifications.mail_transport(), "brevo")
            self.assertTrue(email_notifications.sending())
        with override_settings(**GMAIL):
            self.assertEqual(notifications.mail_transport(), "gmail")
            self.assertTrue(email_notifications.sending())
        with override_settings(GMAIL_USER="", GMAIL_APP_PASSWORD="x", BREVO_API_KEY="k"):
            # The sender falls back to the Brevo sender address.
            self.assertEqual(notifications.mail_transport(), "gmail")
        with override_settings(GMAIL_USER="a@gmail.com", GMAIL_APP_PASSWORD="", BREVO_API_KEY="k"):
            self.assertEqual(notifications.mail_transport(), "brevo")

    def test_settings_carry_gmails_smtp_door(self):
        from django.conf import settings
        self.assertEqual((settings.EMAIL_HOST, settings.EMAIL_PORT, settings.EMAIL_USE_TLS,
                          settings.EMAIL_TIMEOUT), ("smtp.gmail.com", 587, True, 15))


@override_settings(**GMAIL)
class GmailSmtpTest(TestCase):
    def test_a_message_goes_out_with_both_parts_and_the_gmail_sender(self):
        self.assertTrue(notifications._post(payload(), "test"))
        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertEqual(msg.subject, "A case is waiting for your answer")
        self.assertEqual(msg.from_email, "NACC RACCO1 <racco1nacc@gmail.com>")
        self.assertEqual(msg.to, ["Marivic Bulan <psy@gmail.com>"])
        self.assertEqual(msg.body, "Hello")
        self.assertEqual(msg.alternatives[0][0], "<p>Hello</p>")
        self.assertEqual(msg.alternatives[0][1], "text/html")

    def test_the_invite_stays_a_calendar_part_with_its_method(self):
        encoded = base64.b64encode(ICS.encode()).decode("ascii")
        self.assertTrue(notifications._post(
            payload(attachment=[{"name": "session.ics", "content": encoded}]), "test"))
        raw = mail.outbox[0].message()
        parts = [p for p in raw.walk() if p.get_content_type() == "text/calendar"]
        self.assertEqual(len(parts), 1)
        self.assertEqual(parts[0].get_param("method"), "REQUEST")
        self.assertEqual(parts[0].get_filename(), "session.ics")
        self.assertIn("BEGIN:VCALENDAR", parts[0].get_payload(decode=True).decode())

    def test_a_cancel_keeps_its_own_method(self):
        encoded = base64.b64encode(ICS.replace("REQUEST", "CANCEL").encode()).decode("ascii")
        notifications._post(payload(attachment=[{"name": "s.ics", "content": encoded}]), "t")
        part = [p for p in mail.outbox[0].message().walk()
                if p.get_content_type() == "text/calendar"][0]
        self.assertEqual(part.get_param("method"), "CANCEL")

    def test_a_text_part_is_made_when_only_html_was_given(self):
        notifications._post(payload(textContent=""), "t")
        self.assertEqual(mail.outbox[0].body, "Hello")

    def test_a_refusal_returns_false_and_never_raises(self):
        with mock.patch("django.core.mail.backends.locmem.EmailBackend.send_messages",
                        side_effect=OSError("smtp down")):
            self.assertFalse(notifications._post(payload(), "test"))

    def test_brevo_is_not_called(self):
        with mock.patch("urllib.request.urlopen") as brevo:
            notifications._post(payload(), "t")
        brevo.assert_not_called()

    def test_the_test_email_says_gmail_and_names_the_sender(self):
        ok, detail = notifications.send_test_email("isa@gmail.com")
        self.assertTrue(ok)
        self.assertIn("Gmail accepted", detail)
        self.assertIn("racco1nacc@gmail.com", detail)
        self.assertEqual(mail.outbox[0].to, ["isa@gmail.com"])

    def test_a_failed_test_email_points_at_the_app_password(self):
        with mock.patch("django.core.mail.backends.locmem.EmailBackend.send_messages", side_effect=OSError):
            ok, detail = notifications.send_test_email("isa@gmail.com")
        self.assertFalse(ok)
        self.assertIn("GMAIL_APP_PASSWORD", detail)

    def test_the_temporary_password_goes_by_gmail_too(self):
        role = Role.objects.create(role_name=Role.STAFF)
        user = User.objects.create_user(email="n@gmail.com", username="n", password="x12345678",
                                        role=role)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertTrue(notifications.send_temporary_password_notification(user, "Pw123456789"))
        # on a daemon thread: give it its moment
        import time
        for _ in range(50):
            if mail.outbox:
                break
            time.sleep(0.05)
        self.assertEqual(mail.outbox[0].subject, "Your NACC SYS temporary password")

    def test_the_email_endpoint_and_the_console_name_the_transport(self):
        admin = User.objects.create_user(
            email="admin@t.ph", username="admin", password="x12345678",
            role=Role.objects.create(role_name=Role.ADMINISTRATOR))
        client = APIClient()
        client.force_authenticate(admin)
        res = client.post("/api/email-test/")
        self.assertEqual((res.data["ok"], res.data["transport"], res.data["sender"],
                          res.data["key_configured"]),
                         (True, "Gmail", "racco1nacc@gmail.com", True))
        health = {h["key"]: h for h in client.get("/api/admin/overview/").data["health"]}
        self.assertEqual(health["email"]["detail"], "Gmail · sends from racco1nacc@gmail.com")
        self.assertEqual(health["email"]["status"], "ok")


class LoginCodeMailTest(TestCase):
    def test_the_payload_has_the_code_the_wording_and_no_link(self):
        for purpose, subject in (("signin", "Your NACC SYS code: 123456"),
                                 ("signup", "Confirm your email for NACC SYS")):
            built = notifications.build_login_code_payload("a@gmail.com", "123456", purpose)
            self.assertEqual(built["subject"], subject)
            for body in (built["htmlContent"], built["textContent"]):
                self.assertIn("123456", body)
                self.assertIn("10 minutes", body)
                self.assertIn("If you did not ask for this, ignore this email - nobody can "
                              "sign in without the code.", body)
                self.assertNotIn("href", body)
                self.assertNotIn("http", body)
            self.assertIn("never asks for your password", built["textContent"])

    @override_settings(GMAIL_USER="", GMAIL_APP_PASSWORD="", BREVO_API_KEY="")
    def test_with_no_mail_service_the_code_is_one_log_line_and_counts_as_sent(self):
        with self.assertLogs("children.notifications", "WARNING") as logged:
            self.assertTrue(notifications.send_login_code("a@gmail.com", "123456", "signin"))
        self.assertIn("EMAIL (console) signin code for a@gmail.com: 123456", logged.output[0])

    @override_settings(**GMAIL)
    def test_by_gmail_it_is_really_mailed(self):
        self.assertTrue(notifications.send_login_code("a@gmail.com", "654321", "signin"))
        self.assertEqual(mail.outbox[0].subject, "Your NACC SYS code: 654321")
        self.assertEqual(mail.outbox[0].to, ["a@gmail.com"])


BOTH = dict(GMAIL, BREVO_API_KEY="brevo-key", BREVO_SENDER_EMAIL="verified@brevo.example")


class GmailFallsBackToBrevoTest(TestCase):
    """Render's free plan blocks SMTP, so Gmail can only fail there; with a
    Brevo key set the same message goes through Brevo (notifications._post)."""

    def test_gmail_failing_with_brevo_set_sends_once_through_brevo(self):
        with override_settings(**BOTH), \
                mock.patch.object(notifications, "_send_smtp", return_value=False) as smtp, \
                mock.patch.object(notifications, "_send_brevo", return_value=True) as brevo, \
                self.assertLogs("children.notifications", "WARNING") as logged:
            self.assertTrue(notifications._post(payload(), "sign-in code"))
        smtp.assert_called_once()
        brevo.assert_called_once()
        sent = brevo.call_args.args[0]
        self.assertEqual(sent["subject"], payload()["subject"])
        self.assertEqual(sent["sender"]["email"], "verified@brevo.example")
        self.assertIn("Gmail sign-in code failed; sending through Brevo instead",
                      logged.output[0])

    def test_a_failed_close_after_delivery_is_not_sent_again_by_brevo(self):
        import socket
        smtp = mock.MagicMock()
        smtp.sendmail.return_value = {}
        smtp.quit.side_effect = socket.timeout("closing")
        with override_settings(**BOTH, EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend"), \
                mock.patch("smtplib.SMTP", return_value=smtp), \
                mock.patch.object(notifications, "_send_brevo") as brevo:
            self.assertTrue(notifications._post(payload(), "sign-in code"))
        smtp.sendmail.assert_called_once()
        brevo.assert_not_called()

    def test_gmail_failing_with_no_brevo_key_is_false_and_brevo_is_not_called(self):
        with override_settings(**GMAIL), \
                mock.patch.object(notifications, "_send_smtp", return_value=False), \
                mock.patch.object(notifications, "_send_brevo") as brevo:
            self.assertFalse(notifications._post(payload(), "t"))
        brevo.assert_not_called()

    def test_gmail_succeeding_never_calls_brevo(self):
        with override_settings(**BOTH), \
                mock.patch.object(notifications, "_send_smtp", return_value=True), \
                mock.patch.object(notifications, "_send_brevo") as brevo:
            self.assertTrue(notifications._post(payload(), "t"))
        brevo.assert_not_called()

    def test_the_fallback_reaches_the_brevo_endpoint_with_the_message(self):
        with override_settings(**BOTH), \
                mock.patch.object(notifications, "_send_smtp", return_value=False), \
                mock.patch("urllib.request.urlopen") as opened:
            opened.return_value.__enter__.return_value.status = 201
            self.assertTrue(notifications._post(payload(), "t"))
        opened.assert_called_once()

    def test_a_test_email_that_gmail_fails_but_brevo_sends_says_so(self):
        with override_settings(**BOTH), \
                mock.patch.object(notifications, "_send_smtp", return_value=False), \
                mock.patch.object(notifications, "_send_brevo", return_value=True):
            ok, detail = notifications.send_test_email("isa@gmail.com")
        self.assertTrue(ok)
        self.assertIn("Gmail could not be reached; sent through Brevo instead", detail)
        self.assertIn("remove GMAIL_APP_PASSWORD", detail)

    def test_a_test_email_that_both_fail_keeps_the_gmail_advice(self):
        with override_settings(**BOTH), \
                mock.patch.object(notifications, "_send_smtp", return_value=False), \
                mock.patch.object(notifications, "_send_brevo", return_value=False):
            ok, detail = notifications.send_test_email("isa@gmail.com")
        self.assertFalse(ok)
        self.assertIn("GMAIL_APP_PASSWORD", detail)
        self.assertNotIn("sent through Brevo", detail)


class DeliveryRecordTest(TestCase):
    """Every `_post` outcome is one log line and one `EmailDelivery` row, and
    the row holds no address, subject, text or code."""

    def rows(self):
        from accounts.models import EmailDelivery
        return list(EmailDelivery.objects.values_list("transport", "outcome"))

    def run_post(self, **kw):
        with self.assertLogs("children.notifications", level="INFO") as logs:
            ok = notifications._post(payload(), "test mail")
        return ok, "\n".join(logs.output)

    @override_settings(**GMAIL)
    def test_gmail_sent(self):
        ok, log = self.run_post()
        self.assertTrue(ok)
        self.assertEqual(self.rows(), [("gmail", "sent")])
        self.assertIn("Email test mail to Marivic Bulan <psy@gmail.com> sent via Gmail", log)

    @override_settings(**{**GMAIL, "BREVO_API_KEY": "k", "BREVO_SENDER_EMAIL": "b@t.ph"})
    def test_gmail_fails_brevo_ok_is_fell_back(self):
        with mock.patch.object(notifications, "_send_smtp", return_value=False), \
                mock.patch.object(notifications, "_send_brevo", return_value=True):
            ok, log = self.run_post()
        self.assertTrue(ok)
        self.assertEqual(self.rows(), [("brevo", "fell_back")])
        self.assertIn("sent via Brevo after Gmail failed", log)

    @override_settings(**GMAIL)
    def test_gmail_fails_without_brevo_is_failed(self):
        with mock.patch.object(notifications, "_send_smtp", return_value=False):
            ok, log = self.run_post()
        self.assertFalse(ok)
        self.assertEqual(self.rows(), [("gmail", "failed")])
        self.assertIn("NOT sent (Gmail failed, no Brevo key)", log)

    @override_settings(**{**GMAIL, "BREVO_API_KEY": "k"})
    def test_both_fail(self):
        with mock.patch.object(notifications, "_send_smtp", return_value=False), \
                mock.patch.object(notifications, "_send_brevo", return_value=False):
            ok, log = self.run_post()
        self.assertFalse(ok)
        self.assertEqual(self.rows(), [("brevo", "failed")])
        self.assertIn("NOT sent (Gmail failed, Brevo refused)", log)

    @override_settings(GMAIL_USER="", GMAIL_APP_PASSWORD="", BREVO_API_KEY="k")
    def test_brevo_only(self):
        with mock.patch.object(notifications, "_send_brevo", return_value=True):
            ok, log = self.run_post()
        self.assertEqual(self.rows(), [("brevo", "sent")])
        self.assertIn("sent via Brevo", log)
        with mock.patch.object(notifications, "_send_brevo", return_value=False):
            ok, log = self.run_post()
        self.assertFalse(ok)
        self.assertEqual(self.rows()[-1], ("brevo", "failed"))
        self.assertIn("NOT sent (Brevo refused)", log)

    @override_settings(**GMAIL)
    def test_a_database_error_writing_the_row_does_not_break_the_send(self):
        from django.db import DatabaseError
        with mock.patch("accounts.models.EmailDelivery.objects.create",
                        side_effect=DatabaseError("down")):
            with self.assertLogs("accounts.email_delivery", level="ERROR"):
                self.assertTrue(notifications._post(payload(), "test mail"))
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(GMAIL_USER="", GMAIL_APP_PASSWORD="", BREVO_API_KEY="")
    def test_the_console_path_writes_no_row(self):
        notifications.send_login_code("a@gmail.com", "123456", "signin")
        self.assertEqual(self.rows(), [])

    def test_the_model_has_no_field_that_could_hold_an_address(self):
        from accounts.models import EmailDelivery
        self.assertEqual({f.name for f in EmailDelivery._meta.get_fields()},
                         {"id", "created_at", "description", "transport", "outcome"})

    def test_rows_older_than_30_days_are_pruned(self):
        from datetime import timedelta
        from django.utils import timezone
        from accounts import email_delivery
        from accounts.models import EmailDelivery
        now = timezone.now()
        EmailDelivery.objects.create(description="x", transport="gmail", outcome="sent",
                                     created_at=now - timedelta(days=31))
        EmailDelivery.objects.create(description="x", transport="gmail", outcome="sent",
                                     created_at=now - timedelta(days=29))
        email_notifications.prune_send_records(now)
        self.assertEqual(EmailDelivery.objects.count(), 1)
        self.assertEqual(email_delivery.prune(now + timedelta(days=2)), 1)


class ThreadTargetsCloseTheirConnection(TestCase):
    def test_post_and_close_closes_even_when_post_raises(self):
        with mock.patch.object(notifications, "_post", side_effect=RuntimeError("boom")), \
                mock.patch("django.db.connection.close") as close:
            with self.assertRaises(RuntimeError):
                notifications._post_and_close({}, "x")
        close.assert_called_once_with()

    def test_post_and_close_returns_posts_result_and_closes(self):
        with mock.patch.object(notifications, "_post", return_value=True) as post, \
                mock.patch("django.db.connection.close") as close:
            self.assertTrue(notifications._post_and_close({"a": 1}, "x"))
        post.assert_called_once_with({"a": 1}, "x")
        close.assert_called_once_with()

    def _targets(self, call):
        with mock.patch("threading.Thread") as thread:
            with self.captureOnCommitCallbacks(execute=True):
                call()
        return [c.kwargs["target"] for c in thread.call_args_list]

    def test_queue_uses_it(self):
        targets = self._targets(lambda: email_notifications._queue(payload(), "d"))
        self.assertEqual(targets, [notifications._post_and_close])

    def test_temporary_password_and_invitation_use_it(self):
        user = User.objects.create_user(username="tp@example.com", email="tp@example.com",
                                        password="x-pass-1234")
        with override_settings(BREVO_API_KEY="k", GMAIL_APP_PASSWORD=""):
            targets = self._targets(
                lambda: notifications.send_temporary_password_notification(user, "Temp-1234"))
            self.assertEqual(targets, [notifications._post_and_close])
            role = Role.objects.create(role_name="Staff")
            targets = self._targets(
                lambda: notifications.send_account_invitation(user, role, user))
            self.assertEqual(targets, [notifications._post_and_close])
