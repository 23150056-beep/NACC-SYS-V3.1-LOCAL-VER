"""A forgotten password, for every kind of account (design note
2026-12-24-forgot-password-rebuild-design.md)."""
import json
from datetime import timedelta
from unittest import mock

from django.core import signing
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts import code_views, email_codes, lockout, reset_views, signup_cleanup
from accounts.models import EmailCode, Role, User
from accounts.password_rules import EDGE_SPACE
from activity.models import ActivityLog
from children import notifications

SEND = "children.notifications.send_login_code"
ADDRESS = "j.doe.nacc@gmail.com"
SPELLING = "JDoeNacc+x@Googlemail.com"
ISA = "admin.nacc1@gmail.com"
OLD = "Old-Pass-4321"
GOOD = "Tr1cky-Horizon-77"
FORGOT = "/api/auth/password/forgot/"
VERIFY = "/api/auth/password/forgot/verify/"
RESET = "/api/auth/password/reset/"
MINE = "/api/auth/me/password/"


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.sent = []

        def send(email, code, purpose):
            self.sent.append((email, code, purpose))
            return True

        patcher = mock.patch(SEND, send)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.roles = {r: Role.objects.get_or_create(role_name=r)[0]
                      for r in Role.NAMES}
        self.api = APIClient()

    def person(self, email=ADDRESS, role=Role.STAFF, password=OLD, status=User.ACTIVE,
               **extra):
        user = User(email=email, username=email, status=status,
                    role=self.roles[role] if role else None,
                    first_name="Ana", last_name="Cruz", **extra)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save()
        return user

    def post(self, url, client=None, **body):
        return (client or self.api).post(url, body, format="json")

    def login(self, email=ADDRESS, password=OLD):
        return self.post("/api/auth/login/", APIClient(), email=email, password=password)

    def signed_in(self, email=ADDRESS, password=OLD):
        res = self.login(email, password)
        self.assertEqual(res.status_code, 200, res.data)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")
        return client, res.data

    def ticket(self, email=ADDRESS):
        self.assertEqual(self.post(FORGOT, email=email).status_code, 202)
        res = self.post(VERIFY, email=email, code=self.sent[-1][1])
        self.assertEqual(res.status_code, 200, res.data)
        return res.data["reset_ticket"]

    def reset(self, ticket, new=GOOD, confirm=None):
        return self.post(RESET, reset_ticket=ticket, new_password=new,
                         confirm=new if confirm is None else confirm)

    def lock(self, email=ADDRESS):
        for _ in range(5):
            self.login(email, "wrong-wrong-1")
        self.assertEqual(self.login(email).status_code, 429)


class ForgotTest(Base):
    def test_the_administrator_resets_by_code_and_still_cannot_sign_in_by_one(self):
        self.person(ISA, Role.ADMINISTRATOR)
        ticket = self.ticket(ISA)
        self.assertEqual(self.sent[-1][2], EmailCode.RESET)
        res = self.reset(ticket)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(set(res.data), {"detail", "email"})
        self.assertEqual((res.data["detail"], res.data["email"]), (reset_views.RESET_DONE, ISA))
        self.assertEqual(self.login(ISA, GOOD).status_code, 200)
        before = len(self.sent)
        self.post("/api/auth/code/request/", email=ISA)
        self.assertEqual(len(self.sent), before)

    def test_a_reset_code_is_no_use_at_the_sign_in_door(self):
        self.person(ISA, Role.ADMINISTRATOR)
        self.post(FORGOT, email=ISA)
        res = self.post("/api/auth/code/verify/", email=ISA, code=self.sent[-1][1])
        self.assertEqual(res.status_code, 400)
        self.assertNotIn("access", res.data)

    def test_a_locked_account_resets_and_signs_in_at_once(self):
        self.person()
        self.lock()
        res = self.reset(self.ticket())
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(self.login(ADDRESS, GOOD).status_code, 200)

    def test_wrong_reset_codes_do_not_lock_sign_in(self):
        self.person()
        self.post(FORGOT, email=ADDRESS)
        for _ in range(6):
            self.post(VERIFY, email=ADDRESS, code="000000")
        self.assertEqual(self.login().status_code, 200)

    def test_nobody_else_is_mailed_and_every_answer_is_the_same(self):
        self.person("gone.person1@gmail.com", status=User.ARCHIVED)
        self.person("half.person1@gmail.com", None, None, status=User.SETUP)
        self.person("wait.person1@gmail.com", status=User.PENDING)
        self.person("norole.person1@gmail.com", None)
        bodies = []
        for email in ("nobody12345@gmail.com", "gone.person1@gmail.com",
                      "half.person1@gmail.com", "wait.person1@gmail.com",
                      "norole.person1@gmail.com", "", "not an address", ["a"]):
            with self.assertLogs("accounts.reset_views", "INFO") as logs:
                res = self.post(FORGOT, email=email)
            self.assertEqual(len(logs.records), 1, email)
            bodies.append((res.status_code, res.data))
        self.assertEqual(self.sent, [])
        self.assertEqual(bodies, [(202, {"detail": reset_views.RESET_SENT})] * len(bodies))
        self.person()
        self.assertEqual(self.post(FORGOT, email=ADDRESS).data, {"detail": reset_views.RESET_SENT})
        self.assertEqual(len(self.sent), 1)

    def test_every_refused_code_reads_the_same(self):
        self.person()
        refusal = (400, {"detail": email_codes.REFUSAL})
        read = lambda res: (res.status_code, res.data)   # noqa: E731
        self.assertEqual(read(self.post(VERIFY, email="nobody12345@gmail.com",
                                        code="000000")), refusal)
        self.assertEqual(read(self.post(VERIFY, email=ADDRESS, code="000000")), refusal)
        self.post(FORGOT, email=ADDRESS)
        code = self.sent[-1][1]
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(5):
            self.assertEqual(read(self.post(VERIFY, email=ADDRESS, code=wrong)), refusal)
        # Burned: the right code is now refused too.
        self.assertEqual(read(self.post(VERIFY, email=ADDRESS, code=code)), refusal)
        EmailCode.objects.all().delete()
        self.post(FORGOT, email=ADDRESS)
        EmailCode.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(read(self.post(VERIFY, email=ADDRESS, code=self.sent[-1][1])),
                         refusal)

    def test_a_gmail_spelling_finds_the_account(self):
        self.person()
        res = self.reset(self.ticket(SPELLING))
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(self.sent[-1][0], ADDRESS)
        self.assertEqual(res.data["email"], ADDRESS)

    def test_an_address_that_is_not_gmail_works(self):
        self.person("ana.cruz@racco1.gov.ph")
        self.assertEqual(self.reset(self.ticket("Ana.Cruz@racco1.gov.ph")).status_code, 200)

    def test_the_officer_and_a_code_only_account_work(self):
        self.person("officer.nacc1@gmail.com", Role.OFFICER)
        self.assertEqual(self.reset(self.ticket("officer.nacc1@gmail.com")).status_code, 200)
        self.person(password=None)
        self.assertEqual(self.reset(self.ticket()).status_code, 200)
        self.assertEqual(self.login(ADDRESS, GOOD).status_code, 200)

    def test_old_sessions_end_and_the_temporary_flag_clears(self):
        user = self.person(must_change_password=True)
        client, data = self.signed_in()
        res = self.reset(self.ticket())
        self.assertNotIn("access", res.data)
        self.assertEqual(client.get("/api/auth/me/").status_code, 401)
        self.assertEqual(self.post("/api/auth/refresh/", APIClient(),
                                   refresh=data["refresh"]).status_code, 401)
        user.refresh_from_db()
        self.assertFalse(user.must_change_password)
        self.assertEqual(self.login().status_code, 401)

    def test_the_takeover_waits_for_the_login_after_the_reset(self):
        old = self.person("old.admin1@gmail.com", Role.ADMINISTRATOR)
        new = self.person(ISA, Role.ADMINISTRATOR, admin_takeover_pending=True)
        self.assertEqual(self.reset(self.ticket(ISA)).status_code, 200)
        old.refresh_from_db()
        new.refresh_from_db()
        self.assertEqual((old.status, new.admin_takeover_pending), (User.ACTIVE, True))
        self.assertEqual(self.login(ISA, GOOD).status_code, 200)
        old.refresh_from_db()
        new.refresh_from_db()
        self.assertEqual((old.status, new.admin_takeover_pending), (User.ARCHIVED, False))


class ResetTicketTest(Base):
    def test_it_dies_with_its_use(self):
        self.person()
        ticket = self.ticket()
        self.assertEqual(self.reset(ticket).status_code, 200)
        again = self.reset(ticket, GOOD + "9")
        self.assertEqual(again.data, {"reset_ticket": [reset_views.RESET_EXPIRED]})

    def test_a_refused_password_keeps_it_alive(self):
        self.person()
        ticket = self.ticket()
        self.assertIn("new_password", self.reset(ticket, "123").data)
        self.assertIn("new_password", self.reset(ticket, "").data)
        self.assertEqual(self.reset(ticket, GOOD, GOOD + "x").data,
                         {"confirm": ["The two passwords do not match."]})
        self.assertEqual(self.reset(ticket, OLD).data,
                         {"new_password": [reset_views.SAME_AS_OLD]})
        self.assertEqual(self.reset(ticket).status_code, 200)

    def test_it_expires_and_dies_when_the_account_is_archived(self):
        user = self.person()
        ticket = self.ticket()
        later = timezone.now() + timedelta(seconds=code_views.RESET_TICKET_MAX_AGE + 5)
        with mock.patch("time.time", return_value=later.timestamp()):
            self.assertIn("reset_ticket", self.reset(ticket).data)
        User.objects.filter(pk=user.pk).update(status=User.ARCHIVED, is_active=False)
        self.assertIn("reset_ticket", self.reset(ticket).data)
        self.assertIn("reset_ticket", self.reset(None).data)

    def test_the_locked_row_is_checked_again(self):
        user = self.person()
        ticket = self.ticket()
        other = "Another-Pass-881"

        def meanwhile(*args, **kwargs):
            row = User.objects.get(pk=user.pk)
            row.set_password(other)
            row.save(update_fields=["password"])

        with mock.patch.object(reset_views, "validate_password", meanwhile):
            res = self.reset(ticket)
        self.assertEqual(res.data, {"reset_ticket": [reset_views.RESET_EXPIRED]})
        user.refresh_from_db()
        self.assertTrue(user.check_password(other))

    def test_the_three_tickets_are_not_interchangeable(self):
        user = self.person()
        client, _ = self.signed_in()
        for salt in (code_views.TICKET_SALT, code_views.PASSWORD_TICKET_SALT):
            forged = signing.TimestampSigner(salt=salt).sign(
                f"{user.pk}:{user.get_session_auth_hash()}")
            self.assertIn("reset_ticket", self.reset(forged).data, salt)
        ticket = code_views.sign_reset_ticket(user)
        self.assertIsNone(code_views.read_password_ticket(ticket))
        self.assertIsNone(code_views._read_ticket(ticket))
        res = self.post(MINE, client, new_password=GOOD, confirm=GOOD, ticket=ticket)
        self.assertIn("ticket", res.data)


class SignedInWithoutTheOldPasswordTest(Base):
    def change_by_code(self, client, new=GOOD):
        self.assertEqual(client.post(MINE + "code/").status_code, 202)
        self.assertEqual(self.sent[-1][2], EmailCode.PASSWORD)
        return self.post(MINE, client, new_password=new, confirm=new, code=self.sent[-1][1])

    def test_change_by_code_with_a_password_the_administrator_included(self):
        for email, role in ((ADDRESS, Role.STAFF), (ISA, Role.ADMINISTRATOR)):
            user = self.person(email, role)
            client, _ = self.signed_in(email)
            res = self.change_by_code(client)
            self.assertEqual(res.status_code, 200, res.data)
            user.refresh_from_db()
            self.assertTrue(user.check_password(GOOD), role)
            row = ActivityLog.objects.filter(kind=ActivityLog.KIND_PASSWORD,
                                             actor=user).get()
            self.assertTrue(row.entity_label.endswith(" - changed their password"))

    def test_the_temporary_password_gate_has_a_way_out_by_code(self):
        user = self.person(must_change_password=True)
        client, _ = self.signed_in()
        res = self.change_by_code(client)
        self.assertEqual(res.status_code, 200, res.data)
        user.refresh_from_db()
        self.assertFalse(user.must_change_password)

    def test_the_lock_does_not_stop_a_code(self):
        self.person()
        client, _ = self.signed_in()
        self.lock()
        self.assertEqual(self.post(MINE, client, new_password=GOOD, confirm=GOOD,
                                   current_password=OLD).status_code, 429)
        self.assertEqual(self.change_by_code(client).status_code, 200)
        self.assertEqual(self.login(ADDRESS, GOOD).status_code, 200)

    def test_the_current_password_again_is_refused_and_the_code_kept(self):
        self.person()
        client, _ = self.signed_in()
        res = self.change_by_code(client, OLD)
        self.assertIn("new_password", res.data)
        res = self.post(MINE, client, new_password=GOOD, confirm=GOOD, code=self.sent[-1][1])
        self.assertEqual(res.status_code, 200, res.data)

    def test_a_wrong_code_does_not_say_whether_the_password_is_current(self):
        self.person()
        client, _ = self.signed_in()
        res = self.post(MINE, client, new_password=OLD, confirm=OLD, code="000000")
        self.assertEqual(list(res.data), ["code"])


class ResetWordsTest(Base):
    def test_the_audit_line_and_the_security_log(self):
        from accounts import admin_overview
        user = self.person()
        self.reset(self.ticket())
        row = ActivityLog.objects.get(kind=ActivityLog.KIND_PASSWORD)
        self.assertEqual((row.category, row.actor_id), (ActivityLog.SECURITY, user.pk))
        self.assertEqual(admin_overview._security_text(row),
                         ("password", "Ana Cruz reset their password with an emailed code"))

    def test_the_code_mail(self):
        payload = notifications.build_login_code_payload(ADDRESS, "123456", "reset")
        for body in (payload["textContent"], payload["htmlContent"]):
            self.assertIn("reset your password", body)
            self.assertIn("10 minutes", body)
            self.assertIn("Not you? Ignore this; your password has not changed.", body)
            self.assertNotIn("http", body)

    def test_the_notice_goes_in_the_background_after_commit(self):
        self.person()
        ticket = self.ticket()
        with override_settings(BREVO_API_KEY="k", GMAIL_APP_PASSWORD=""):
            with mock.patch("threading.Thread") as thread:
                with self.captureOnCommitCallbacks(execute=True):
                    self.assertEqual(self.reset(ticket).status_code, 200)
        self.assertEqual(thread.call_count, 1)
        payload = thread.call_args.kwargs["args"][0]
        self.assertEqual(payload["subject"], "Your NACC SYS password was reset")
        self.assertIn("Not you? Tell the ISA.", payload["textContent"])
        self.assertNotIn(GOOD, payload["textContent"] + payload["htmlContent"])


# A fixed instant, so no test depends on when it is run.
NOW = timezone.now().replace(2026, 12, 2, 1, 30, 0, 0)


class Clocked(Base):
    def setUp(self):
        super().setUp()
        self.now = NOW
        for target, value in (("django.utils.timezone.now", lambda: self.now),
                              ("time.time", lambda: self.now.timestamp())):
            patcher = mock.patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def later(self, **delta):
        self.now += timedelta(**delta)


class OldLockTest(Base):
    """Locks die with the old password, in every process. The second process is
    stood in for by a reset whose lock clearing never happens: its cache
    entries stay where they were."""

    def reset_leaving_the_cache(self):
        with mock.patch.object(reset_views, "clear_failures"):
            self.assertEqual(self.reset(self.ticket()).status_code, 200)

    def test_a_lock_set_before_the_reset_is_not_in_the_way(self):
        self.person()
        self.lock()
        self.reset_leaving_the_cache()
        self.assertEqual(self.login(ADDRESS, GOOD).status_code, 200)
        self.assertEqual(self.login(SPELLING, GOOD).status_code, 200)

    def test_the_count_starts_again_too(self):
        self.person()
        for _ in range(4):
            self.login(ADDRESS, "wrong-wrong-1")
        self.reset_leaving_the_cache()
        self.assertEqual(self.login(ADDRESS, "wrong-wrong-1").status_code, 401)
        self.assertEqual(self.login(ADDRESS, GOOD).status_code, 200)

    def test_the_new_password_locks_as_before(self):
        self.person()
        self.reset_leaving_the_cache()
        for _ in range(5):
            self.login(ADDRESS, "wrong-wrong-1")
        self.assertEqual(self.login(ADDRESS, GOOD).status_code, 429)

    @override_settings(LOGIN_IP_MAX_ATTEMPTS=3)
    def test_the_address_wide_lock_stays(self):
        self.person()
        self.lock_address()
        self.reset_leaving_the_cache()
        self.assertEqual(self.login(ADDRESS, GOOD).status_code, 429)

    def lock_address(self):
        for n in range(3):
            self.login(f"nobody{n}@gmail.com", "wrong-wrong-1")

    def test_no_key_holds_the_password_hash(self):
        user = self.person()
        with mock.patch.object(lockout.cache, "set", wraps=lockout.cache.set) as put:
            self.login(ADDRESS, "wrong-wrong-1")
        for call in put.call_args_list:
            self.assertNotIn(user.password, call.args[0])


class EdgeSpaceTest(Base):
    """Sign-in trims the typed password, so no door may set one with a space at
    either end."""

    SPACED = (" " + GOOD, GOOD + " ")

    def test_reset_refuses_it_and_keeps_the_ticket(self):
        self.person()
        ticket = self.ticket()
        for new in self.SPACED:
            self.assertEqual(self.reset(ticket, new).data, {"new_password": [EDGE_SPACE]})
        self.assertEqual(self.reset(ticket, "Spaces inside 77 are fine").status_code, 200)
        self.assertEqual(self.login(ADDRESS, "Spaces inside 77 are fine").status_code, 200)

    def test_what_was_typed_at_the_reset_signs_in(self):
        self.person()
        self.assertEqual(self.reset(self.ticket()).status_code, 200)
        self.assertEqual(self.login(ADDRESS, GOOD).status_code, 200)

    def test_my_password_refuses_it_and_keeps_the_code(self):
        self.person()
        client, _ = self.signed_in()
        self.assertEqual(client.post(MINE + "code/").status_code, 202)
        code = self.sent[-1][1]
        for new in self.SPACED:
            res = self.post(MINE, client, new_password=new, confirm=new, code=code)
            self.assertEqual(res.data, {"new_password": [EDGE_SPACE]})
        res = self.post(MINE, client, new_password=GOOD, confirm=GOOD, code=code)
        self.assertEqual(res.status_code, 200, res.data)

    def test_the_old_change_door_refuses_it_untrimmed(self):
        user = self.person()
        client, _ = self.signed_in()
        for new in self.SPACED:
            res = self.post("/api/auth/change-password/", client,
                            current_password=OLD, new_password=new)
            self.assertEqual((res.status_code, res.data), (400, {"new_password": [EDGE_SPACE]}))
        user.refresh_from_db()
        self.assertTrue(user.check_password(OLD))

    def test_set_up_refuses_it_and_keeps_the_ticket(self):
        user = self.person(role=None, password=None, status=User.SETUP)
        body = dict(setup_ticket=code_views._sign_ticket(user), role=Role.STAFF,
                    first_name="Ana", last_name="Cruz")
        for new in self.SPACED:
            res = self.post("/api/auth/setup/", password=new, password_confirm=new, **body)
            self.assertEqual((res.status_code, res.data), (400, {"password": [EDGE_SPACE]}))
        res = self.post("/api/auth/setup/", password=GOOD, password_confirm=GOOD, **body)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(self.login(ADDRESS, GOOD).status_code, 200)

    def test_the_current_password_may_be_pasted_with_a_stray_space(self):
        self.person()
        client, _ = self.signed_in()
        res = self.post(MINE, client, new_password=GOOD, confirm=GOOD,
                        current_password=f" {OLD} ")
        self.assertEqual(res.status_code, 200, res.data)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")
        res = client.delete(MINE, {"current_password": f"{GOOD} "}, format="json")
        self.assertEqual(res.status_code, 200, res.data)

    def test_a_stored_password_with_a_space_still_works_as_typed(self):
        self.person(password=f"{OLD} ")
        user = User.objects.get()
        client = APIClient()
        client.force_authenticate(user)
        res = self.post(MINE, client, new_password=OLD, confirm=OLD,
                        current_password=f"{OLD} ")
        self.assertEqual(res.status_code, 200, res.data)


class AdministratorCodeCapTest(Clocked):
    def ask(self, email):
        cache.clear()   # the per-address throttle is not what is under test
        res = self.post(FORGOT, email=email)
        self.assertEqual((res.status_code, res.data), (202, {"detail": reset_views.RESET_SENT}))

    def test_five_per_window_for_the_administrator_through_resets_and_pruning(self):
        self.person(ISA, Role.ADMINISTRATOR)
        for n in range(5):
            self.later(hours=2)
            self.ask(ISA)
            # A finished reset must not start the count again.
            self.assertEqual(self.post(VERIFY, email=ISA, code=self.sent[-1][1]).status_code, 200)
            signup_cleanup.prune(self.now)
        self.assertEqual(len(self.sent), 5)
        self.later(hours=15, minutes=59)
        signup_cleanup.prune(self.now)
        self.ask(ISA)
        self.assertEqual(len(self.sent), 5)
        self.later(minutes=2)
        self.ask(ISA)
        self.assertEqual(len(self.sent), 6)

    def test_everyone_else_is_five_an_hour(self):
        self.person()
        for _ in range(6):
            self.later(minutes=2)
            self.ask(ADDRESS)
        self.assertEqual(len(self.sent), 5)
        self.later(hours=1)
        self.ask(ADDRESS)
        self.assertEqual(len(self.sent), 6)


class BackgroundForgotTest(Base):
    def test_nothing_is_looked_up_before_the_answer(self):
        self.person()
        started = []

        class FakeThread:
            def __init__(self, target, args=(), daemon=None):
                self.run = lambda: target(*args)

            def start(self):
                started.append(self.run)

        with mock.patch.object(reset_views.threading, "Thread", FakeThread), \
                mock.patch.object(reset_views, "connection") as connection, \
                override_settings(EMAIL_CODE_SEND_IN_BACKGROUND=True):
            with mock.patch.object(reset_views, "_account", wraps=reset_views._account) as look:
                self.assertEqual(self.post(FORGOT, email=ADDRESS).status_code, 202)
                self.assertEqual(self.post(FORGOT, email="nobody1@gmail.com").status_code, 202)
                look.assert_not_called()
            self.assertEqual((self.sent, len(started)), ([], 2))
            for run in started:
                run()
        self.assertEqual([m[0] for m in self.sent], [ADDRESS])
        self.assertEqual(connection.close.call_count, 2)


class HalfSurrogateTest(Base):
    """JSON can carry one; nothing downstream can encode it."""

    def test_no_open_door_answers_500(self):
        self.person()
        ticket = self.ticket()
        bad = "a\ud800b"
        bodies = [
            (FORGOT, {"email": bad}),
            (FORGOT, {"email": bad + "@gmail.com"}),
            (VERIFY, {"email": bad + "@gmail.com", "code": "000000"}),
            (VERIFY, {"email": ADDRESS, "code": bad}),
            (RESET, {"reset_ticket": bad, "new_password": GOOD, "confirm": GOOD}),
            (RESET, {"reset_ticket": ticket, "new_password": bad + GOOD, "confirm": bad + GOOD}),
            ("/api/auth/code/request/", {"email": bad + "@gmail.com"}),
            ("/api/auth/code/verify/", {"email": bad + "@gmail.com", "code": "000000"}),
            ("/api/auth/code/verify/", {"email": ADDRESS, "code": bad}),
            ("/api/auth/login/", {"email": bad, "password": bad}),
            ("/api/auth/login/", {"email": "a\x00b@gmail.com", "password": bad}),
        ]
        for url, body in bodies:
            # Sent as written, so the escape reaches the parser as JSON.
            res = APIClient().post(url, json.dumps(body), content_type="application/json")
            self.assertLess(res.status_code, 500, (url, body))


    def test_set_up_answers_400_for_every_field(self):
        user = self.person(role=None, password=None, status=User.SETUP)
        good = dict(setup_ticket=code_views._sign_ticket(user), role=Role.STAFF,
                    first_name="Ana", last_name="Cruz", password=GOOD,
                    password_confirm=GOOD)
        for name in ("setup_ticket", "role", "first_name", "last_name", "middle_name",
                     "middle_initial", "phone", "password", "password_confirm"):
            # A NUL is accepted by SQLite and refused by PostgreSQL.
            for bad in ("a\ud800b", "ab\x00cd"):
                res = APIClient().post("/api/auth/setup/",
                                       json.dumps({**good, name: bad}),
                                       content_type="application/json")
                self.assertEqual(res.status_code, 400, (name, bad))
        user.refresh_from_db()
        self.assertEqual(user.status, User.SETUP)


class TicketAddressTest(Base):
    def test_changing_the_address_kills_an_outstanding_reset(self):
        user = self.person()
        ticket = self.ticket()
        user.email = user.username = "moved.person@gmail.com"
        user.save()
        self.assertEqual(self.reset(ticket).data, {"reset_ticket": [reset_views.RESET_EXPIRED]})


class OldChangeDoorTest(Base):
    URL = "/api/auth/change-password/"

    def change(self, client, current=OLD):
        return self.post(self.URL, client, current_password=current, new_password=GOOD)

    def test_wrong_current_passwords_lock_it(self):
        self.person()
        client, _ = self.signed_in()
        for _ in range(5):
            res = self.change(client, "wrong-wrong-1")
            self.assertEqual((res.status_code, list(res.data)), (400, ["current_password"]))
        self.assertEqual(self.change(client).status_code, 429)
        self.assertEqual(self.login().status_code, 429)

    def test_it_leaves_the_same_line_and_notice_and_the_same_answer(self):
        user = self.person()
        client, _ = self.signed_in()
        with mock.patch("accounts.password_views.send_password_notice") as notice:
            res = self.change(client)
        self.assertEqual(res.data, {"detail": "Password changed.", "reauthenticate": True})
        row = ActivityLog.objects.get(kind=ActivityLog.KIND_PASSWORD)
        self.assertEqual((row.actor_id, row.entity_label), (user.pk, "Ana Cruz - changed their password"))
        self.assertEqual(notice.call_args.args[1], "changed")


class OwnTemporaryPasswordTest(Base):
    def test_the_isa_cannot_issue_one_to_their_own_account(self):
        isa = self.person(ISA, Role.ADMINISTRATOR)
        client, _ = self.signed_in(ISA)
        res = client.post(f"/api/users/{isa.pk}/reset-password/")
        self.assertEqual((res.status_code, res.data),
                         (400, {"detail": "Change your own password from My Profile."}))
        self.assertEqual(client.get("/api/auth/me/").status_code, 200)
        isa.refresh_from_db()
        self.assertFalse(isa.must_change_password)
