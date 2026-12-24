"""A password made inside NACC SYS beside the emailed code (design note
2026-12-18-password-or-code-sign-in-design.md)."""
from datetime import timedelta
from unittest import mock

from django.core import signing
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts import admin_overview, code_views
from accounts.models import EmailCode, Role, User
from activity.models import ActivityLog
from children import notifications

SEND = "children.notifications.send_login_code"
ADDRESS = "j.doe.nacc@gmail.com"
SPELLING = "jdoenacc@gmail.com"
KEY = "jdoenacc@gmail.com"
GOOD = "Tr1cky-Horizon-77"
URL = "/api/auth/me/password/"


class Mailbox:
    def __init__(self):
        self.sent = []

    def __call__(self, email, code, purpose):
        self.sent.append((email, code, purpose))
        return True

    @property
    def last_code(self):
        return self.sent[-1][1]


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.mail = Mailbox()
        patcher = mock.patch(SEND, self.mail)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.roles = {r: Role.objects.get_or_create(role_name=r)[0]
                      for r in (Role.ADMINISTRATOR, Role.STAFF, Role.PSYCHOLOGIST)}
        self.api = APIClient()

    def person(self, email=ADDRESS, role=Role.STAFF, password=None, **extra):
        user = User(email=email, username=email, status=User.ACTIVE,
                    role=self.roles[role], first_name="Ana", last_name="Cruz", **extra)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save()
        return user

    def login(self, email, password):
        return APIClient().post("/api/auth/login/", {"email": email, "password": password},
                                format="json")

    def code_in(self, email=ADDRESS):
        self.api.post("/api/auth/code/request/", {"email": email}, format="json")
        res = self.api.post("/api/auth/code/verify/",
                            {"email": email, "code": self.mail.last_code}, format="json")
        self.assertEqual(res.status_code, 200, res.data)
        return res.data

    def signed_in(self, user):
        client = APIClient()
        res = client.post("/api/auth/login/", {"email": user.email, "password": "Old-Pass-4321"},
                          format="json")
        self.assertEqual(res.status_code, 200, res.data)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")
        return client

    def via_code(self, user):
        """A client signed in by the code door, plus the ticket it was given."""
        data = self.code_in(user.email)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {data['access']}")
        return client, data


class SetupPasswordTest(Base):
    def ticket(self, email="new.person123@gmail.com"):
        self.api.post("/api/auth/code/request/", {"email": email}, format="json")
        res = self.api.post("/api/auth/code/verify/",
                            {"email": email, "code": self.mail.last_code}, format="json")
        return res.data["setup_ticket"]

    def setup(self, ticket, **fields):
        body = {"setup_ticket": ticket, "role": Role.STAFF, "first_name": "Ana",
                "last_name": "Cruz"}
        body.update(fields)
        return self.api.post("/api/auth/setup/", body, format="json")

    def test_without_a_password_the_account_is_code_only(self):
        res = self.setup(self.ticket())
        self.assertEqual(res.status_code, 200, res.data)
        user = User.objects.get(email="new.person123@gmail.com")
        self.assertFalse(user.has_usable_password())

    def test_with_a_password_it_is_set_and_the_session_matches_it(self):
        res = self.setup(self.ticket(), password=GOOD, password_confirm=GOOD)
        self.assertEqual(res.status_code, 200, res.data)
        user = User.objects.get(email="new.person123@gmail.com")
        self.assertTrue(user.check_password(GOOD))
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")
        self.assertEqual(client.get("/api/auth/me/").status_code, 200)
        self.assertEqual(self.login("new.person123@gmail.com", GOOD).status_code, 200)

    def test_a_mismatch_is_a_password_error_and_finishes_nothing(self):
        ticket = self.ticket()
        res = self.setup(ticket, password=GOOD, password_confirm=GOOD + "x")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data, {"password": ["The two passwords do not match."]})
        self.assertEqual(User.objects.get(email="new.person123@gmail.com").status, User.SETUP)
        self.assertEqual(self.setup(ticket).status_code, 200)

    def test_weak_passwords_are_refused_with_the_validators_words(self):
        ticket = self.ticket()
        for weak in ("short1", "12345678901", "password1234", "newperson123"):
            res = self.setup(ticket, password=weak, password_confirm=weak)
            self.assertEqual(res.status_code, 400, weak)
            self.assertEqual(list(res.data), ["password"], weak)
            self.assertTrue(res.data["password"], weak)
        self.assertEqual(User.objects.get(email="new.person123@gmail.com").status, User.SETUP)


class PasswordDoorTest(Base):
    def test_a_gmail_spelling_reaches_the_same_account(self):
        self.person(password="Old-Pass-4321")
        for typed in (ADDRESS, SPELLING, "JDoeNacc+x@Googlemail.com"):
            self.assertEqual(self.login(typed, "Old-Pass-4321").status_code, 200, typed)

    def test_the_wrong_password_and_a_code_only_account_read_the_same(self):
        self.person(password="Old-Pass-4321")
        self.person("code.only99@gmail.com")
        wrong = self.login(ADDRESS, "nope-nope-1")
        code_only = self.login("code.only99@gmail.com", "nope-nope-1")
        nobody = self.login("nobody123@gmail.com", "nope-nope-1")
        self.assertEqual({wrong.status_code, code_only.status_code, nobody.status_code}, {401})
        self.assertEqual(wrong.data, code_only.data)
        self.assertEqual(wrong.data, nobody.data)

    def test_both_doors_share_one_lock_per_inbox(self):
        self.person(password="Old-Pass-4321")
        for typed in (ADDRESS, SPELLING, ADDRESS, SPELLING, ADDRESS):
            self.assertEqual(self.login(typed, "wrong-wrong-1").status_code, 401)
        # Locked now, for the right password and for the code door alike.
        self.assertEqual(self.login(SPELLING, "Old-Pass-4321").status_code, 429)
        self.api.post("/api/auth/code/request/", {"email": ADDRESS}, format="json")
        res = self.api.post("/api/auth/code/verify/", {"email": ADDRESS, "code": "000000"},
                            format="json")
        self.assertEqual(res.status_code, 429)


class PasswordTicketTest(Base):
    def test_a_flagged_account_can_reset_with_its_ticket(self):
        user = self.person(password="Old-Pass-4321", must_change_password=True)
        client, data = self.via_code(user)
        res = client.post(URL, {"new_password": GOOD, "confirm": GOOD,
                                "ticket": data["password_ticket"]}, format="json")
        self.assertEqual(res.status_code, 200, res.data)
        user.refresh_from_db()
        self.assertFalse(user.must_change_password)
        self.assertTrue(user.check_password(GOOD))

    def test_a_ticket_reset_to_the_same_password_is_refused(self):
        user = self.person(password=GOOD)
        client, data = self.via_code(user)
        res = client.post(URL, {"new_password": GOOD, "confirm": GOOD,
                                "ticket": data["password_ticket"]}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("new_password", res.data)

    def test_a_key_less_account_still_signs_in_as_itself(self):
        b = self.person("du.p.one@gmail.com", password="Old-Pass-4321")
        User.objects.filter(pk=b.pk).update(email_key=None)
        self.person("dup.one@gmail.com", password="Old-Pass-4321")
        self.assertEqual(self.login("du.p.one@gmail.com", "Old-Pass-4321").status_code, 200)

    def test_an_active_account_gets_a_ticket_with_its_session(self):
        user = self.person()
        data = self.code_in()
        self.assertIn("password_ticket", data)
        self.assertEqual(code_views.read_password_ticket(data["password_ticket"]), user)

    def test_the_administrator_gets_none_and_the_door_is_closed_to_them(self):
        admin = self.person("admin.nacc1@gmail.com", Role.ADMINISTRATOR, password="Old-Pass-4321")
        self.assertIsNone(code_views._signin_user(admin.email_key))
        self.assertIsNone(code_views.read_password_ticket(
            code_views.sign_password_ticket(admin)))

    def test_an_expired_ticket_is_refused(self):
        user = self.person()
        ticket = code_views.sign_password_ticket(user)
        later = timezone.now() + timedelta(seconds=code_views.PASSWORD_TICKET_MAX_AGE + 5)
        with mock.patch("time.time", return_value=later.timestamp()):
            self.assertIsNone(code_views.read_password_ticket(ticket))
        self.assertEqual(code_views.read_password_ticket(ticket), user)

    def test_a_ticket_is_not_a_setup_ticket_and_the_reverse(self):
        user = self.person()
        raw = signing.TimestampSigner(salt=code_views.TICKET_SALT).sign(
            f"{user.pk}:{user.get_session_auth_hash()}")
        self.assertIsNone(code_views.read_password_ticket(raw))

    def test_it_dies_when_the_password_changes(self):
        user = self.person()
        client, data = self.via_code(user)
        res = client.post(URL, {"new_password": GOOD, "confirm": GOOD,
                                "ticket": data["password_ticket"]}, format="json")
        self.assertEqual(res.status_code, 200, res.data)
        client2 = APIClient()
        client2.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")
        again = client2.post(URL, {"new_password": GOOD + "9", "confirm": GOOD + "9",
                                   "ticket": data["password_ticket"]}, format="json")
        self.assertEqual(again.status_code, 400)
        self.assertIn("ticket", again.data)


class MyPasswordTest(Base):
    def test_get_says_what_the_account_needs(self):
        user = self.person()
        client, _ = self.via_code(user)
        self.assertEqual(client.get(URL).data,
                         {"has_password": False, "can_remove": False, "needs": "code"})
        user.set_password("Old-Pass-4321")
        user.save()
        client = self.signed_in(user)
        self.assertEqual(client.get(URL).data,
                         {"has_password": True, "can_remove": True, "needs": "current"})
        admin = self.person("admin.nacc1@gmail.com", Role.ADMINISTRATOR, password="Old-Pass-4321")
        self.assertEqual(self.signed_in(admin).get(URL).data["can_remove"], False)

    def test_signed_out_is_refused(self):
        self.assertEqual(APIClient().get(URL).status_code, 401)
        self.assertEqual(APIClient().post(URL, {}, format="json").status_code, 401)
        self.assertEqual(APIClient().delete(URL).status_code, 401)

    def test_make_one_with_an_emailed_code(self):
        user = self.person()
        client, _ = self.via_code(user)
        before = len(self.mail.sent)
        res = client.post(URL + "code/")
        self.assertEqual(res.status_code, 202)
        self.assertEqual(self.mail.sent[before][2], "password")
        self.assertEqual(self.mail.sent[before][0], ADDRESS)
        res = client.post(URL, {"new_password": GOOD, "confirm": GOOD,
                                "code": self.mail.last_code}, format="json")
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(set(res.data), {"access", "refresh", "user"})
        self.assertTrue(res.data["user"]["has_password"])
        user.refresh_from_db()
        self.assertTrue(user.check_password(GOOD))
        # The code was used once.
        self.assertFalse(EmailCode.objects.filter(purpose="password", email_key=KEY).exists())

    def test_a_wrong_code_is_refused_by_field(self):
        user = self.person()
        client, _ = self.via_code(user)
        client.post(URL + "code/")
        res = client.post(URL, {"new_password": GOOD, "confirm": GOOD, "code": "000000"},
                          format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("code", res.data)
        none = client.post(URL, {"new_password": GOOD, "confirm": GOOD}, format="json")
        self.assertIn("code", none.data)
        user.refresh_from_db()
        self.assertFalse(user.has_usable_password())

    def test_make_one_with_the_ticket(self):
        user = self.person()
        client, data = self.via_code(user)
        res = client.post(URL, {"new_password": GOOD, "confirm": GOOD,
                                "ticket": data["password_ticket"]}, format="json")
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(self.login(ADDRESS, GOOD).status_code, 200)

    def test_a_ticket_for_somebody_else_is_refused(self):
        other = self.person("other.person9@gmail.com")
        mine = self.person()
        ticket = code_views.sign_password_ticket(other)
        client, _ = self.via_code(mine)
        res = client.post(URL, {"new_password": GOOD, "confirm": GOOD, "ticket": ticket},
                          format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("ticket", res.data)

    def test_mismatch_and_weak_new_passwords(self):
        user = self.person(password="Old-Pass-4321")
        client = self.signed_in(user)
        res = client.post(URL, {"new_password": GOOD, "confirm": "other-one-1",
                                "current_password": "Old-Pass-4321"}, format="json")
        self.assertEqual(res.data, {"confirm": ["The two passwords do not match."]})
        res = client.post(URL, {"new_password": "123", "confirm": "123",
                                "current_password": "Old-Pass-4321"}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("new_password", res.data)
        user.refresh_from_db()
        self.assertTrue(user.check_password("Old-Pass-4321"))

    def test_change_with_the_current_password_returns_a_working_session(self):
        user = self.person(password="Old-Pass-4321")
        client = self.signed_in(user)
        old_refresh = client.post("/api/auth/login/", {"email": ADDRESS,
                                  "password": "Old-Pass-4321"}, format="json").data["refresh"]
        res = client.post(URL, {"new_password": GOOD, "confirm": GOOD,
                                "current_password": "Old-Pass-4321"}, format="json")
        self.assertEqual(res.status_code, 200, res.data)
        fresh = APIClient()
        fresh.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")
        self.assertEqual(fresh.get("/api/auth/me/").status_code, 200)
        self.assertEqual(fresh.post("/api/auth/refresh/", {"refresh": res.data["refresh"]},
                                    format="json").status_code, 200)
        # The sessions under the old password are over, this one's included.
        self.assertEqual(client.get("/api/auth/me/").status_code, 401)
        self.assertEqual(APIClient().post("/api/auth/refresh/", {"refresh": old_refresh},
                                          format="json").status_code, 401)
        self.assertEqual(self.login(ADDRESS, "Old-Pass-4321").status_code, 401)
        self.assertEqual(self.login(ADDRESS, GOOD).status_code, 200)

    def test_a_wrong_current_password_counts_toward_the_lockout(self):
        user = self.person(password="Old-Pass-4321")
        client = self.signed_in(user)
        for _ in range(5):
            res = client.post(URL, {"new_password": GOOD, "confirm": GOOD,
                                    "current_password": "wrong-wrong-1"}, format="json")
            self.assertEqual(res.status_code, 400)
            self.assertEqual(res.data, {"current_password": ["Current password is incorrect."]})
        locked = client.post(URL, {"new_password": GOOD, "confirm": GOOD,
                                   "current_password": "Old-Pass-4321"}, format="json")
        self.assertEqual(locked.status_code, 429)
        self.assertEqual(self.login(ADDRESS, "Old-Pass-4321").status_code, 429)

    def test_remove(self):
        user = self.person(password="Old-Pass-4321")
        client = self.signed_in(user)
        bad = client.delete(URL, {"current_password": "wrong-wrong-1"}, format="json")
        self.assertEqual(bad.status_code, 400)
        res = client.delete(URL, {"current_password": "Old-Pass-4321"}, format="json")
        self.assertEqual(res.status_code, 200, res.data)
        self.assertFalse(res.data["user"]["has_password"])
        user.refresh_from_db()
        self.assertFalse(user.has_usable_password())
        fresh = APIClient()
        fresh.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")
        self.assertEqual(fresh.get("/api/auth/me/").status_code, 200)
        # Nothing left to remove.
        self.assertEqual(fresh.delete(URL, {"current_password": "x"}, format="json").status_code, 400)

    def test_the_administrator_cannot_remove_but_can_ask_for_a_code(self):
        admin = self.person("admin.nacc1@gmail.com", Role.ADMINISTRATOR, password="Old-Pass-4321")
        client = self.signed_in(admin)
        res = client.delete(URL, {"current_password": "Old-Pass-4321"}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data["detail"], "The ISA's account always signs in with a password.")
        # For a forgotten current password (owner, 24 Dec 2026).
        self.assertEqual(client.post(URL + "code/").status_code, 202)
        self.assertEqual(self.mail.sent[-1][2], "password")
        admin.refresh_from_db()
        self.assertTrue(admin.has_usable_password())
        # They can still change it with the current one.
        res = client.post(URL, {"new_password": GOOD, "confirm": GOOD,
                                "current_password": "Old-Pass-4321"}, format="json")
        self.assertEqual(res.status_code, 200, res.data)


class PasswordAuditAndNoticeTest(Base):
    def test_each_write_leaves_one_security_line_of_kind_password(self):
        user = self.person()
        client, data = self.via_code(user)
        client.post(URL, {"new_password": GOOD, "confirm": GOOD,
                          "ticket": data["password_ticket"]}, format="json")
        rows = ActivityLog.objects.filter(kind=ActivityLog.KIND_PASSWORD)
        self.assertEqual(rows.count(), 1)
        row = rows.get()
        self.assertEqual((row.category, row.actor_id), (ActivityLog.SECURITY, user.pk))
        self.assertTrue(row.entity_label.endswith(" - made a password"))

    def test_the_security_log_words_it_by_kind(self):
        user = self.person()
        row = ActivityLog.objects.create(
            actor=user, actor_label="Ana Cruz", action=ActivityLog.UPDATED,
            category=ActivityLog.SECURITY, entity_type="User", entity_id=user.pk,
            entity_label="Ana Cruz - changed their password",
            kind=ActivityLog.KIND_PASSWORD)
        self.assertEqual(admin_overview._security_text(row),
                         ("password", "Ana Cruz changed their password"))
        # The same words with no kind are not trusted as this line.
        row.kind = ""
        self.assertNotEqual(admin_overview._security_text(row)[1],
                            "Ana Cruz changed their password")

    def test_the_notice_is_queued_after_commit_and_holds_no_child(self):
        user = self.person()
        client, data = self.via_code(user)
        with override_settings(BREVO_API_KEY="k", GMAIL_APP_PASSWORD=""):
            with mock.patch("threading.Thread") as thread:
                with self.captureOnCommitCallbacks(execute=True):
                    res = client.post(URL, {"new_password": GOOD, "confirm": GOOD,
                                            "ticket": data["password_ticket"]}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(thread.call_count, 1)
        payload = thread.call_args.kwargs["args"][0]
        self.assertEqual(payload["to"][0]["email"], ADDRESS)
        self.assertEqual(payload["subject"], "Your NACC SYS password was added")
        body = payload["htmlContent"] + payload["textContent"]
        self.assertIn("Not you? Tell the ISA.", body)
        self.assertIn("never asks for your password or a code by email", body)
        self.assertNotIn(GOOD, body)

    def test_the_three_notices_and_a_planted_child_name(self):
        from children.models import Child
        Child.objects.create(first_name="Plantedchild", last_name="Zzname",
                             birth_date="2016-01-01")
        user = self.person()
        for what in ("made", "changed", "removed"):
            payload = notifications.build_password_notice_payload(user, what)
            body = payload["subject"] + payload["htmlContent"] + payload["textContent"]
            self.assertNotIn("Plantedchild", body)
            self.assertNotIn("Zzname", body)
            self.assertIn("Not you? Tell the ISA.", body)
