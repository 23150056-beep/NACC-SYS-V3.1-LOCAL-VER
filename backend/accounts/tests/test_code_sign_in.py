"""Gmail sign-up and emailed-code sign-in (accounts/code_views.py, design note
2026-12-16-gmail-code-sign-in-design.md)."""
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounts import code_views, email_codes
from accounts.models import EmailCode, Role, User, UserProfile
from activity.models import ActivityLog

SEND = "children.notifications.send_login_code"
ADDRESS = "new.person123@gmail.com"
KEY = "newperson123@gmail.com"


class Mailbox:
    """Stands in for the mail transport and remembers what was sent."""

    def __init__(self, ok=True):
        self.sent, self.ok = [], ok

    def __call__(self, email, code, purpose):
        if self.ok:
            self.sent.append((email, code, purpose))
        return self.ok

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
                      for r in (Role.ADMINISTRATOR, Role.STAFF, Role.PSYCHOLOGIST, Role.OFFICER)}
        self.api = APIClient()

    def start(self, email=ADDRESS, **extra):
        return self.api.post("/api/auth/signup/start/", {"email": email}, format="json", **extra)

    def confirm(self, code, email=ADDRESS):
        return self.api.post("/api/auth/signup/confirm/", {"email": email, "code": code},
                             format="json")

    def request_code(self, email=ADDRESS):
        return self.api.post("/api/auth/code/request/", {"email": email}, format="json")

    def verify(self, code, email=ADDRESS):
        return self.api.post("/api/auth/code/verify/", {"email": email, "code": code},
                             format="json")

    def setup(self, ticket, **fields):
        body = {"setup_ticket": ticket, "role": Role.STAFF, "first_name": "Ana",
                "last_name": "Cruz"}
        body.update(fields)
        return self.api.post("/api/auth/setup/", body, format="json")

    def person(self, email, role=None, status=User.ACTIVE, **extra):
        user = User(email=email, username=email, status=status,
                    role=self.roles[role] if role else None, **extra)
        user.set_unusable_password()
        user.save()
        return user

    def sign_up(self, email=ADDRESS):
        """Through the real doors: start, read the mailed code, confirm."""
        self.start(email)
        res = self.confirm(self.mail.last_code, email)
        self.assertEqual(res.status_code, 201, res.data)
        return User.objects.get(email=email.strip().lower())

    def ticket_for(self, email=ADDRESS):
        self.request_code(email)
        res = self.verify(self.mail.last_code, email)
        self.assertEqual(res.status_code, 200, res.data)
        return res.data["setup_ticket"]


class SignupStartTest(Base):
    def test_not_a_gmail_address_is_a_400_that_names_the_shape(self):
        for bad in ("someone@yahoo.com", "abcde@gmail.com", "", None, ["a@gmail.com"]):
            res = self.api.post("/api/auth/signup/start/", {"email": bad}, format="json")
            self.assertEqual(res.status_code, 400, bad)
            self.assertEqual(res.data, {"email": "Use a Gmail address (name@gmail.com)."})
        self.assertEqual(self.mail.sent, [])

    def test_a_free_address_gets_a_code_and_the_fixed_sentence(self):
        res = self.start()
        self.assertEqual(res.status_code, 202)
        self.assertEqual(res.data, {"detail": code_views.SIGNUP_SENT})
        self.assertEqual(len(self.mail.sent), 1)
        email, code, purpose = self.mail.sent[0]
        self.assertEqual((email, purpose), (ADDRESS, "signup"))
        self.assertRegex(code, r"^\d{6}$")

    def test_a_body_that_is_not_an_object_is_a_400_not_a_500(self):
        res = self.api.post("/api/auth/signup/start/", ["a@gmail.com"], format="json")
        self.assertEqual(res.status_code, 400)

    def test_no_response_differs_between_a_taken_and_a_free_address(self):
        self.person("taken123@gmail.com", Role.STAFF)
        self.person("gone4567@gmail.com", Role.STAFF, status=User.ARCHIVED)
        self.person("wait4567@gmail.com", status=User.PENDING)
        self.person("midway123@gmail.com", status=User.SETUP, self_signup=True)
        answers = []
        for email in ("free12345@gmail.com", "taken123@gmail.com", "gone4567@gmail.com",
                      "wait4567@gmail.com", "midway123@gmail.com",
                      "t.a.k.e.n123+x@googlemail.com"):
            res = self.start(email)
            answers.append((res.status_code, res.data))
        self.assertEqual(len(set(map(repr, answers))), 1, answers)
        # ... and the only one that was mailed is the free one.
        self.assertEqual([m[0] for m in self.mail.sent], ["free12345@gmail.com"])
        self.assertFalse(EmailCode.objects.filter(email_key="taken123@gmail.com").exists())

    def test_a_dotted_spelling_of_a_taken_address_sends_nothing(self):
        self.person("jdoe12345@gmail.com", Role.STAFF)
        self.start("j.doe.12345@gmail.com")
        self.assertEqual(self.mail.sent, [])

    def test_asking_again_too_soon_mails_nothing_and_answers_the_same(self):
        first = self.start()
        again = self.start()
        self.assertEqual((first.status_code, first.data), (again.status_code, again.data))
        self.assertEqual(len(self.mail.sent), 1)

    def test_the_ip_allowance_stops_the_mail_not_the_answer(self):
        with override_settings(SIGNUP_MAX_PER_IP=2):
            for i in range(4):
                res = self.start(f"person{i}abc@gmail.com")
                self.assertEqual(res.status_code, 202)
        self.assertEqual(len(self.mail.sent), 2)

    def test_the_ip_budget_is_charged_the_same_for_a_taken_address(self):
        """What the caller's own inbox shows must not depend on whether the
        address they tried first has an account."""
        self.person("taken12345@gmail.com", Role.STAFF)
        with override_settings(SIGNUP_MAX_PER_IP=3):
            self.start("taken12345@gmail.com")
            for i in range(3):
                self.start(f"mine{i}abcd@gmail.com")
        self.assertEqual(len(self.mail.sent), 2)

    def test_a_full_queue_stops_the_mail_and_counts_unfinished_sign_ups(self):
        self.person("pending123@gmail.com", status=User.SETUP, self_signup=True)
        self.person("midway123@gmail.com", status=User.SETUP, self_signup=True)
        with override_settings(SIGNUP_MAX_PENDING=2):
            res = self.start("free12345@gmail.com")
        self.assertEqual(res.status_code, 202)
        self.assertEqual(self.mail.sent, [])

    def test_a_refused_send_leaves_nothing_outstanding_and_costs_nothing(self):
        self.mail.ok = False
        self.assertEqual(self.start().status_code, 202)
        self.mail.ok = True
        self.assertEqual(self.start().status_code, 202)     # not "too soon"
        self.assertEqual(len(self.mail.sent), 1)


class CodeLifeTest(Base):
    def row(self, purpose="signup"):
        return EmailCode.objects.get(email_key=KEY, purpose=purpose)

    def test_the_code_is_hashed_at_rest(self):
        self.start()
        code = self.mail.last_code
        row = self.row()
        self.assertNotIn(code, [row.code_hash, row.email, row.email_key])
        self.assertEqual(len(row.code_hash), 64)
        dump = " ".join(str(v) for v in EmailCode.objects.values_list(
            "email_key", "purpose", "email", "code_hash"))
        self.assertNotIn(code, dump)

    def test_a_code_lives_ten_minutes(self):
        self.start()
        code = self.mail.last_code
        self.assertAlmostEqual(
            (self.row().expires_at - timezone.now()).total_seconds(), 600, delta=5)
        later = timezone.now() + timedelta(minutes=10, seconds=1)
        with mock.patch("django.utils.timezone.now", return_value=later):
            res = self.confirm(code)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data, {"detail": email_codes.REFUSAL})

    def test_the_fifth_wrong_guess_burns_the_code(self):
        self.start()
        code = self.mail.last_code
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(5):
            self.assertEqual(self.confirm(wrong).status_code, 400)
        self.assertEqual(self.confirm(code).status_code, 400)      # right, but burned
        self.assertFalse(User.objects.filter(email=ADDRESS).exists())

    def test_four_wrong_guesses_then_the_right_code_works(self):
        self.start()
        code = self.mail.last_code
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(4):
            self.confirm(wrong)
        self.assertEqual(self.confirm(code).status_code, 201)

    def test_a_code_is_used_once(self):
        self.start()
        code = self.mail.last_code
        self.assertEqual(self.confirm(code).status_code, 201)
        self.assertEqual(self.confirm(code).status_code, 400)
        self.assertFalse(EmailCode.objects.filter(email_key=KEY, purpose="signup").exists())

    def test_a_code_for_one_purpose_is_no_good_for_the_other(self):
        self.person(ADDRESS, Role.STAFF)
        self.request_code()
        code = self.mail.last_code
        self.assertEqual(self.confirm(code).status_code, 400)

    def test_a_new_code_replaces_the_old_and_resets_the_guesses(self):
        self.start()
        old = self.mail.last_code
        for _ in range(3):
            self.confirm("999999" if old != "999999" else "888888")
        later = timezone.now() + timedelta(minutes=2)
        with mock.patch("django.utils.timezone.now", return_value=later):
            self.start()
            self.assertEqual(self.row().tries, 0)
            new = self.mail.last_code
            if new != old:
                self.assertEqual(self.confirm(old).status_code, 400)
        # (the 6-digit space makes new == old a one-in-a-million; the else is fine)

    @override_settings(SIGNUP_MAX_PER_IP=100)
    def test_a_minute_apart_and_five_an_hour(self):
        base = timezone.now()
        sent = 0
        for i in range(7):
            with mock.patch("django.utils.timezone.now",
                            return_value=base + timedelta(minutes=2 * i)):
                self.start()
            sent = len(self.mail.sent)
        self.assertEqual(sent, 5)
        with mock.patch("django.utils.timezone.now", return_value=base + timedelta(hours=1, minutes=1)):
            self.start()
        self.assertEqual(len(self.mail.sent), 6)

    def test_a_guess_that_is_not_six_digits_is_refused_without_a_lookup(self):
        self.start()
        for bad in ("12345", "1234567", "abcdef", "", None, 123456, ["1"]):
            res = self.confirm(bad)
            self.assertEqual(res.status_code, 400, bad)
        self.assertEqual(self.row().tries, 0)


class SignupConfirmTest(Base):
    def test_the_right_code_creates_a_set_up_account(self):
        self.start()
        res = self.confirm(self.mail.last_code)
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data, {"detail": "Account created. Sign in to finish setting up.",
                                    "state": "created"})
        user = User.objects.get(email=ADDRESS)
        self.assertEqual((user.status, user.role, user.self_signup, user.email_verified,
                          user.username, user.email_key),
                         (User.SETUP, None, True, True, ADDRESS, KEY))
        self.assertFalse(user.has_usable_password())
        self.assertFalse(user.is_active)

    def test_it_writes_one_security_line_of_its_own_kind(self):
        user = self.sign_up()
        line = ActivityLog.objects.get(kind=ActivityLog.KIND_SELF_SIGNUP)
        self.assertEqual((line.category, line.entity_id, line.entity_label),
                         (ActivityLog.SECURITY, user.pk, f"{ADDRESS} - signed up"))

    def test_every_failure_reads_the_same(self):
        self.person("taken123@gmail.com", Role.STAFF)
        self.start("taken123@gmail.com")                       # sends nothing
        cases = [self.confirm("123456", "taken123@gmail.com"),  # no code, taken
                 self.confirm("123456", "nobody1234@gmail.com"),  # no code at all
                 self.confirm("123456", "not-gmail@yahoo.com")]
        self.start()
        cases.append(self.confirm("000000" if self.mail.last_code != "000000" else "111111"))
        for res in cases:
            self.assertEqual((res.status_code, res.data), (400, {"detail": email_codes.REFUSAL}))

    def test_an_address_taken_between_start_and_confirm_is_refused(self):
        self.start()
        code = self.mail.last_code
        self.person("n.e.w.person123@gmail.com", Role.STAFF)     # same inbox, taken meanwhile
        res = self.confirm(code)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(User.objects.filter(email_key=KEY).count(), 1)

    def test_the_dotted_spelling_the_person_typed_is_what_is_stored(self):
        self.start("New.Person123@Gmail.com")
        self.confirm(self.mail.last_code, "New.Person123@Gmail.com")
        user = User.objects.get(email_key=KEY)
        self.assertEqual(user.email, "new.person123@gmail.com")

    def test_wrong_codes_from_one_address_are_throttled_across_emails(self):
        with override_settings(SIGNUP_CONFIRM_MAX_PER_IP=3):
            for i in range(3):
                self.confirm("123456", f"nobody{i}abc@gmail.com")
            self.start()
            code = self.mail.last_code
            # Over the allowance: even the right code is refused unlooked-at.
            self.assertEqual(self.confirm(code).status_code, 400)


class CodeRequestTest(Base):
    def test_only_an_existing_active_or_set_up_account_is_mailed(self):
        self.person("staff1234@gmail.com", Role.STAFF)
        self.person("midway123@gmail.com", status=User.SETUP, self_signup=True)
        self.person("admin1234@gmail.com", Role.ADMINISTRATOR)
        self.person("gone12345@gmail.com", Role.STAFF, status=User.ARCHIVED)
        self.person("wait12345@gmail.com", status=User.PENDING)
        answers = []
        for email in ("staff1234@gmail.com", "midway123@gmail.com", "admin1234@gmail.com",
                      "gone12345@gmail.com", "wait12345@gmail.com", "nobody1234@gmail.com",
                      "nobody@yahoo.com", "", None):
            res = self.api.post("/api/auth/code/request/", {"email": email}, format="json")
            answers.append((res.status_code, res.data))
        self.assertEqual(len(set(map(repr, answers))), 1, answers)
        self.assertEqual(answers[0], (202, {"detail": code_views.CODE_SENT}))
        self.assertEqual(sorted(m[0] for m in self.mail.sent),
                         ["midway123@gmail.com", "nobody1234@gmail.com", "staff1234@gmail.com"])
        # A brand-new Gmail address is mailed a sign-up code (one door).
        self.assertEqual({m[0]: m[2] for m in self.mail.sent}["nobody1234@gmail.com"], "signup")

    def test_a_dotted_spelling_reaches_the_same_account(self):
        self.person("staff1234@gmail.com", Role.STAFF)
        self.request_code("s.t.a.f.f.1234+x@gmail.com")
        self.assertEqual([m[0] for m in self.mail.sent], ["staff1234@gmail.com"])

    def test_an_older_non_gmail_account_can_ask_for_a_code_too(self):
        self.person("someone@racco1.gov.ph", Role.STAFF)
        self.request_code("Someone@Racco1.gov.ph")
        self.assertEqual([m[0] for m in self.mail.sent], ["someone@racco1.gov.ph"])

    def test_the_isa_cannot_ask_for_a_code(self):
        self.person("admin1234@gmail.com", Role.ADMINISTRATOR)
        self.request_code("admin1234@gmail.com")
        self.assertEqual(self.mail.sent, [])

    def test_a_locked_address_is_mailed_nothing_and_answered_alike(self):
        self.person("staff1234@gmail.com", Role.STAFF)
        for _ in range(5):
            self.verify("123456", "staff1234@gmail.com")
        res = self.request_code("staff1234@gmail.com")
        self.assertEqual((res.status_code, res.data), (202, {"detail": code_views.CODE_SENT}))
        self.assertEqual(self.mail.sent, [])

    def test_the_ip_allowance_stops_the_mail_not_the_answer(self):
        self.person("staff1234@gmail.com", Role.STAFF)
        with override_settings(SIGNUP_RESEND_MAX_PER_IP=1):
            for _ in range(3):
                self.assertEqual(self.request_code("staff1234@gmail.com").status_code, 202)
        self.assertEqual(len(self.mail.sent), 1)


class CodeVerifyTest(Base):
    def test_an_active_account_gets_the_same_envelope_as_a_password_sign_in(self):
        user = self.person("staff1234@gmail.com", Role.STAFF)
        self.request_code("staff1234@gmail.com")
        res = self.verify(self.mail.last_code, "staff1234@gmail.com")
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(set(res.data), {"refresh", "access", "user", "password_ticket"})
        self.assertEqual(res.data["user"]["email"], "staff1234@gmail.com")
        token = RefreshToken(res.data["refresh"])
        self.assertEqual(token["role"], Role.STAFF)
        self.assertEqual(token["pwd"], user.get_session_auth_hash())
        api = APIClient()
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")
        self.assertEqual(api.get("/api/auth/me/").status_code, 200)
        refreshed = api.post("/api/auth/refresh/", {"refresh": res.data["refresh"]},
                             format="json")
        self.assertEqual(refreshed.status_code, 200)

    def test_every_role_but_the_administrator_signs_in_by_code(self):
        # The RACC Officer included: the code door serves whoever the system
        # admits (capabilities.EVERY_ROLE) except the ISA, who keeps the password.
        from accounts import capabilities
        for i, name in enumerate(r for r in capabilities.EVERY_ROLE
                                 if r != Role.ADMINISTRATOR):
            with self.subTest(role=name):
                email = f"someone{i}{i}{i}{i}x@gmail.com"
                self.person(email, name)
                self.request_code(email)
                res = self.verify(self.mail.last_code, email)
                self.assertEqual(res.status_code, 200, res.data)
                self.assertEqual(RefreshToken(res.data["refresh"])["role"], name)
                api = APIClient()
                api.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")
                self.assertEqual(api.get("/api/auth/me/").status_code, 200)

    def test_it_stamps_last_login_and_writes_a_login_line(self):
        user = self.person("staff1234@gmail.com", Role.STAFF)
        self.request_code("staff1234@gmail.com")
        self.verify(self.mail.last_code, "staff1234@gmail.com")
        user.refresh_from_db()
        self.assertIsNotNone(user.last_login)
        self.assertTrue(ActivityLog.objects.filter(
            actor=user, action=ActivityLog.LOGIN, category=ActivityLog.SECURITY).exists())

    def test_a_dotted_spelling_signs_in_the_one_account(self):
        self.person("staff1234@gmail.com", Role.STAFF)
        self.request_code("staff1234@gmail.com")
        res = self.verify(self.mail.last_code, "St.aff1234+z@googlemail.com")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["user"]["email"], "staff1234@gmail.com")

    def test_a_set_up_account_gets_a_ticket_and_no_token(self):
        self.sign_up()
        self.request_code()
        res = self.verify(self.mail.last_code)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(set(res.data), {"state", "setup_ticket", "email"})
        self.assertEqual((res.data["state"], res.data["email"]), ("setup_required", ADDRESS))

    def test_a_wrong_code_is_the_one_refusal(self):
        self.person("staff1234@gmail.com", Role.STAFF)
        self.request_code("staff1234@gmail.com")
        res = self.verify("000000" if self.mail.last_code != "000000" else "111111",
                          "staff1234@gmail.com")
        self.assertEqual((res.status_code, res.data), (400, {"detail": email_codes.REFUSAL}))
        # ... and the same for an account that does not exist.
        res = self.verify("123456", "nobody1234@gmail.com")
        self.assertEqual((res.status_code, res.data), (400, {"detail": email_codes.REFUSAL}))

    def test_the_isa_cannot_sign_in_by_code_even_with_a_planted_code(self):
        admin = self.person("admin1234@gmail.com", Role.ADMINISTRATOR)
        email_codes.issue(admin.email, "admin1234@gmail.com", EmailCode.SIGNIN)
        res = self.verify(self.mail.last_code, "admin1234@gmail.com")
        self.assertEqual(res.status_code, 400)

    def test_an_archived_account_cannot_sign_in_with_a_code_it_was_given_earlier(self):
        user = self.person("staff1234@gmail.com", Role.STAFF)
        self.request_code("staff1234@gmail.com")
        code = self.mail.last_code
        user.status = User.ARCHIVED
        user.save()
        self.assertEqual(self.verify(code, "staff1234@gmail.com").status_code, 400)

    def test_the_sixth_failure_locks_even_the_right_code_and_logs_the_lockout(self):
        self.person("staff1234@gmail.com", Role.STAFF)
        self.request_code("staff1234@gmail.com")
        code = self.mail.last_code
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(5):
            self.assertEqual(self.verify(wrong, "staff1234@gmail.com").status_code, 400)
        res = self.verify(code, "staff1234@gmail.com")
        self.assertEqual(res.status_code, 429)
        self.assertIn("Try again in", res.data["detail"])
        self.assertTrue(ActivityLog.objects.filter(
            entity_label="Login locked for staff1234@gmail.com after repeated failures",
            category=ActivityLog.SECURITY, actor__isnull=True).exists())

    def test_the_lock_follows_the_inbox_not_the_spelling(self):
        self.person("staff1234@gmail.com", Role.STAFF)
        for spelling in ("staff1234@gmail.com", "s.taff1234@gmail.com", "staff1234+a@gmail.com",
                         "st.aff1234@googlemail.com", "staf.f1234@gmail.com"):
            self.verify("123456", spelling)
        self.assertEqual(self.verify("123456", "staff1234@gmail.com").status_code, 429)

    def test_a_password_lockout_and_a_code_lockout_are_one_lock(self):
        user = self.person("staff1234@gmail.com", Role.STAFF)
        user.set_password("staff1234")
        user.save()
        for _ in range(5):
            self.api.post("/api/auth/login/", {"email": "staff1234@gmail.com",
                                               "password": "nope"}, format="json")
        self.assertEqual(self.verify("123456", "staff1234@gmail.com").status_code, 429)

    def test_a_non_object_body_is_a_400(self):
        res = self.api.post("/api/auth/code/verify/", ["x"], format="json")
        self.assertEqual(res.status_code, 400)


class NoTokenForASetUpAccountTest(Base):
    def test_no_door_gives_a_set_up_account_a_token(self):
        user = self.sign_up()
        # The password door: the account has none and is not active.
        res = self.api.post("/api/auth/login/", {"email": ADDRESS, "password": "anything1"},
                            format="json")
        self.assertEqual(res.status_code, 401)
        # The code door gives a ticket, not tokens (CodeVerifyTest).
        # A token minted by hand is still refused at the one door every
        # request comes through: no role.
        token = LoginSerializerToken(user)
        api = APIClient()
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        self.assertIn(api.get("/api/auth/me/").status_code, (401, 403))
        # And a refresh token is no use either.
        refreshed = self.api.post("/api/auth/refresh/", {"refresh": str(
            RefreshToken.for_user(user))}, format="json")
        self.assertEqual(refreshed.status_code, 401)


def LoginSerializerToken(user):
    from accounts.serializers import LoginSerializer
    return str(LoginSerializer.get_token(user).access_token)


class SetupTest(Base):
    def test_a_staff_account_finishes_set_up_and_gets_working_tokens(self):
        user = self.sign_up()
        res = self.setup(self.ticket_for(), first_name="Ana", middle_name="Dela",
                         last_name="Cruz", phone="0917 123 4567")
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(set(res.data), {"refresh", "access", "user"})
        user.refresh_from_db()
        self.assertEqual((user.status, user.role.role_name, user.first_name, user.last_name,
                          user.middle_initial, user.phone, user.phone_verified),
                         (User.ACTIVE, Role.STAFF, "Ana", "Cruz", "D.", "+639171234567", False))
        self.assertTrue(user.is_active)
        self.assertIsNotNone(user.last_login)
        api = APIClient()
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {res.data['access']}")
        me = api.get("/api/auth/me/")
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.data["role_name"], Role.STAFF)
        self.assertEqual(RefreshToken(res.data["refresh"])["role"], Role.STAFF)
        line = ActivityLog.objects.filter(
            kind=ActivityLog.KIND_SELF_SIGNUP, entity_label__contains="finished setting up")
        self.assertEqual(line.get().entity_label, "Ana D. Cruz - finished setting up as Staff")

    def test_the_next_sign_in_goes_straight_in(self):
        self.sign_up()
        self.setup(self.ticket_for())
        self.request_code()
        res = self.verify(self.mail.last_code)
        self.assertEqual(set(res.data), {"refresh", "access", "user", "password_ticket"})

    def test_a_ticket_is_good_for_one_set_up(self):
        self.sign_up()
        ticket = self.ticket_for()
        self.assertEqual(self.setup(ticket).status_code, 200)
        again = self.setup(ticket, role=Role.PSYCHOLOGIST)
        self.assertEqual((again.status_code, again.data["detail"]),
                         (400, code_views.SETUP_EXPIRED))

    def test_a_ticket_expires_after_thirty_minutes(self):
        self.sign_up()
        ticket = self.ticket_for()
        import time
        real = time.time()
        with mock.patch("django.core.signing.time.time", return_value=real + 30 * 60 + 5):
            res = self.setup(ticket)
        self.assertEqual((res.status_code, res.data["detail"]), (400, code_views.SETUP_EXPIRED))
        with mock.patch("django.core.signing.time.time", return_value=real + 29 * 60):
            self.assertEqual(self.setup(ticket).status_code, 200)

    def test_a_tampered_or_foreign_ticket_is_refused(self):
        self.sign_up()
        ticket = self.ticket_for()
        for bad in (ticket[:-2] + ("aa" if not ticket.endswith("aa") else "bb"),
                    "garbage", "", None, 5, ["x"], ticket + "x"):
            res = self.setup(bad)
            self.assertEqual((res.status_code, res.data["detail"]),
                             (400, code_views.SETUP_EXPIRED), bad)

    def test_a_ticket_signed_with_another_salt_is_refused(self):
        from django.core import signing
        user = self.sign_up()
        forged = signing.TimestampSigner(salt="something.else").sign(
            f"{user.pk}:{user.get_session_auth_hash()}")
        self.assertEqual(self.setup(forged).status_code, 400)

    def test_a_ticket_for_an_account_that_is_no_longer_set_up_is_refused(self):
        user = self.sign_up()
        ticket = self.ticket_for()
        user.status = User.ARCHIVED
        user.save()
        self.assertEqual(self.setup(ticket).status_code, 400)

    def test_an_active_accounts_ticket_cannot_be_used_to_change_its_role(self):
        user = self.person("staff1234@gmail.com", Role.STAFF)
        ticket = code_views._sign_ticket(user)
        res = self.setup(ticket, role=Role.PSYCHOLOGIST)
        self.assertEqual(res.status_code, 400)
        user.refresh_from_db()
        self.assertEqual(user.role.role_name, Role.STAFF)

    def test_administrator_and_anything_else_is_refused(self):
        self.sign_up()
        ticket = self.ticket_for()
        for role in (Role.ADMINISTRATOR, "Root", "", None, 3, ["Staff"], "staff"):
            res = self.setup(ticket, role=role)
            self.assertEqual(res.status_code, 400, role)
            self.assertIn("role", res.data)
        self.assertEqual(User.objects.get(email=ADDRESS).status, User.SETUP)

    def test_names_are_required_and_must_be_readable(self):
        self.sign_up()
        ticket = self.ticket_for()
        self.assertIn("first_name", self.setup(ticket, first_name=" ").data)
        self.assertIn("last_name", self.setup(ticket, last_name="").data)
        self.assertIn("first_name", self.setup(ticket, first_name="PE�A").data)
        self.assertIn("middle_name", self.setup(ticket, middle_name="�").data)
        self.assertIn("first_name", self.setup(ticket, first_name=["x"]).data)

    def test_a_bad_phone_is_refused_and_a_blank_one_is_fine(self):
        self.sign_up()
        ticket = self.ticket_for()
        res = self.setup(ticket, phone="02 8123 4567")
        self.assertEqual(res.status_code, 400)
        self.assertIn("phone", res.data)
        self.assertEqual(self.setup(ticket, phone="").status_code, 200)

    def test_no_licence_is_asked_for_and_none_is_stored(self):
        user = self.sign_up()
        res = self.setup(self.ticket_for(), role=Role.PSYCHOLOGIST,
                         license_number="PSY-123", license_valid_until="2999-12-31")
        self.assertEqual(res.status_code, 200, res.data)
        user.refresh_from_db()
        self.assertFalse(hasattr(UserProfile, "license_number"))
        self.assertFalse(UserProfile.objects.filter(user=user).exists())

    def test_a_psychologist_starts_unverified_and_a_social_worker_is_not_waiting(self):
        user = self.sign_up()
        res = self.setup(self.ticket_for(), role=Role.PSYCHOLOGIST)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertTrue(res.data["user"]["verification_pending"])
        self.assertFalse(res.data["user"]["has_password"])
        self.assertFalse(UserProfile.objects.filter(user=user, verified_at__isnull=False).exists())

    def test_staff_is_never_waiting_for_verification(self):
        self.sign_up()
        res = self.setup(self.ticket_for())
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["user"]["verification_pending"], False)

    def test_the_officer_cannot_be_chosen_here(self):
        self.sign_up()
        ticket = self.ticket_for()
        res = self.setup(ticket, role=Role.OFFICER)
        self.assertEqual(res.status_code, 400)
        self.assertIn("role", res.data)
        self.assertEqual(User.objects.get(email=ADDRESS).status, User.SETUP)

    def test_nothing_is_written_when_the_body_is_refused(self):
        self.sign_up()
        ticket = self.ticket_for()
        self.setup(ticket, last_name="")
        user = User.objects.get(email=ADDRESS)
        self.assertEqual((user.status, user.role, user.first_name), (User.SETUP, None, ""))
        self.assertFalse(UserProfile.objects.filter(user=user).exists())

    def test_a_non_object_body_is_a_400(self):
        res = self.api.post("/api/auth/setup/", ["x"], format="json")
        self.assertEqual(res.status_code, 400)


class BackgroundSendTest(Base):
    """The two open doors must not take longer for an address that is mailed
    than for one that is not, so the mail goes out after the answer."""

    def _capture(self):
        started = []

        class FakeThread:
            def __init__(self, target=None, daemon=None):
                started.append(target)

            def start(self):
                pass

        for target, new in (("accounts.email_codes.threading.Thread", FakeThread),
                            ("accounts.email_codes.connection", mock.Mock())):
            p = mock.patch(target, new)
            p.start()
            self.addCleanup(p.stop)
        return started

    def test_code_request_answers_before_the_mail_is_sent(self):
        self.person("staff1234@gmail.com", Role.STAFF)
        started = self._capture()
        with self.settings(EMAIL_CODE_SEND_IN_BACKGROUND=True):
            res = self.request_code("staff1234@gmail.com")
            stranger = self.request_code("nobody1234@gmail.com")
        self.assertEqual((res.status_code, res.data), (stranger.status_code, stranger.data))
        self.assertEqual(self.mail.sent, [])
        # Both the sign-in and the new-address sign-up code go out in the
        # background, so the two answers cost the same.
        self.assertEqual(len(started), 2)
        for send in started:
            send()
        self.assertEqual(sorted(m[0] for m in self.mail.sent),
                         ["nobody1234@gmail.com", "staff1234@gmail.com"])

    def test_signup_start_answers_before_the_mail_is_sent(self):
        started = self._capture()
        with self.settings(EMAIL_CODE_SEND_IN_BACKGROUND=True):
            res = self.start()
        self.assertEqual(res.status_code, 202)
        self.assertEqual(self.mail.sent, [])
        self.assertEqual(len(started), 1)
        started[0]()
        self.assertEqual(len(self.mail.sent), 1)

    def test_a_refused_background_send_gives_the_claim_back(self):
        self.person("staff1234@gmail.com", Role.STAFF)
        started = self._capture()
        with self.settings(EMAIL_CODE_SEND_IN_BACKGROUND=True):
            self.request_code("staff1234@gmail.com")
        row = EmailCode.objects.get(email_key="staff1234@gmail.com")
        self.assertTrue(row.code_hash)
        with mock.patch(SEND, return_value=False):
            started[0]()
        row.refresh_from_db()
        self.assertEqual(row.code_hash, "")
        self.assertIsNone(row.last_sent_at)


class SelfSignupColumnDefaultTest(TestCase):
    def test_the_column_has_a_database_default(self):
        """The release still serving during a deploy inserts users without
        this column; without a database default that is a NOT NULL error."""
        field = User._meta.get_field("self_signup")
        self.assertIsNotNone(field.db_default)
        self.assertIs(field.db_default, False)


class NotMailedLogTest(Base):
    """A sign-up that mails nothing says why in the server log, and the answer
    a stranger gets is the same bytes either way."""

    def test_a_taken_address_is_logged_and_answers_like_a_free_one(self):
        self.person("alreadytaken@gmail.com", Role.STAFF)
        with self.assertLogs("accounts.code_views", level="INFO") as logs:
            taken = self.start("alreadytaken@gmail.com")
        self.assertIn("not mailed: an account already uses this address", "\n".join(logs.output))
        free = self.start("freeaddress@gmail.com")
        self.assertEqual(taken.status_code, free.status_code)
        self.assertEqual(taken.content, free.content)
        self.assertEqual(len(self.mail.sent), 1)

    def test_a_sign_in_for_no_account_is_logged(self):
        with self.assertLogs("accounts.code_views", level="INFO") as logs:
            self.request_code("nobody@yahoo.com")
        self.assertIn("not mailed", "\n".join(logs.output))
