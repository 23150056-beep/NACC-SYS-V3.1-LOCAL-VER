"""A psychologist who signed up on their own is not offered cases until the ISA
verifies them (accounts/verification.py)."""
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts import verification
from accounts.models import Role, UserProfile
from activity.models import ActivityLog
from children.assignment import AssignmentError, request_assignment
from children.models import AssignmentRequest, Child

User = get_user_model()


class Base(TestCase):
    def setUp(self):
        roles = {r: Role.objects.get_or_create(role_name=r)[0]
                 for r in (Role.STAFF, Role.PSYCHOLOGIST, Role.ADMINISTRATOR, Role.OFFICER)}
        make = lambda email, first, last, role, **kw: User.objects.create_user(  # noqa: E731
            email=email, username=email.split("@")[0], password="pass12345",
            first_name=first, last_name=last, role=roles[role], **kw)
        self.sw = make("sw@t.ph", "Editha", "Pascua", Role.STAFF)
        self.officer = make("officer@t.ph", "Corazon", "Dizon", Role.OFFICER)
        self.admin = make("admin@t.ph", "Ada", "Admin", Role.ADMINISTRATOR)
        # Added by an administrator, or here before verification existed.
        self.old = make("old@t.ph", "Marivic", "Bulan", Role.PSYCHOLOGIST)
        # Signed up on their own.
        self.fresh = make("fresh@t.ph", "Nena", "Reyes", Role.PSYCHOLOGIST, self_signup=True)
        self.child = Child.objects.create(
            first_name="Ana", last_name="Cruz", fullname="Ana Cruz",
            birth_date=timezone.localdate() - timedelta(days=9 * 366),
            case_type="Foster Care", case_category="Neglected", social_worker=self.sw)

    def as_user(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def verify(self, user, by=None):
        return self.as_user(by or self.admin).post(f"/api/users/{user.id}/verify/")


class OfferableTest(Base):
    def test_the_helper_and_the_picker_agree(self):
        res = self.as_user(self.sw).get("/api/psychologists/")
        self.assertEqual([p["id"] for p in res.data], [self.old.id])
        self.assertTrue(verification.is_offerable_psychologist(self.old))
        self.assertFalse(verification.is_offerable_psychologist(self.fresh))
        self.assertEqual(list(verification.offerable_psychologists()), [self.old])

    def test_once_verified_the_psychologist_is_offered(self):
        self.assertEqual(self.verify(self.fresh).status_code, 200)
        res = self.as_user(self.sw).get("/api/psychologists/")
        self.assertEqual(sorted(p["id"] for p in res.data), sorted([self.old.id, self.fresh.id]))
        self.assertTrue(verification.is_offerable_psychologist(User.objects.get(pk=self.fresh.pk)))

    def test_the_pending_flag_follows_the_verification(self):
        self.assertTrue(self.as_user(self.fresh).get("/api/auth/me/").data["verification_pending"])
        self.verify(self.fresh)
        self.assertFalse(self.as_user(self.fresh).get("/api/auth/me/").data["verification_pending"])
        self.assertFalse(self.as_user(self.old).get("/api/auth/me/").data["verification_pending"])
        self.assertFalse(self.as_user(self.sw).get("/api/auth/me/").data["verification_pending"])


class ServerRefusesTest(Base):
    def ask(self, user, by=None):
        return self.as_user(by or self.sw).patch(
            f"/api/children/{self.child.id}/", {"psychologist": user.id}, format="json")

    def test_asking_an_unverified_psychologist_is_a_400_with_the_sentence(self):
        res = self.ask(self.fresh)
        self.assertEqual(res.status_code, 400, res.data)
        self.assertEqual(res.data["psychologist"], [verification.NOT_VERIFIED])
        self.assertEqual(verification.NOT_VERIFIED,
                         "This psychologist has not been verified by the ISA yet.")
        self.assertFalse(AssignmentRequest.objects.exists())

    def test_the_isa_is_refused_too(self):
        self.assertEqual(self.ask(self.fresh, by=self.admin).status_code, 400)

    def test_the_officer_is_refused_too(self):
        self.assertEqual(self.ask(self.fresh, by=self.officer).status_code, 400)

    def test_a_new_record_naming_one_is_refused(self):
        from children.tests.payloads import complete
        res = self.as_user(self.sw).post("/api/children/", complete(psychologist=self.fresh.id),
                                         format="json")
        self.assertEqual(res.status_code, 400, res.data)
        self.assertIn("psychologist", res.data)

    def test_the_assignment_function_refuses_on_its_own(self):
        with self.assertRaises(AssignmentError) as caught:
            request_assignment(self.child, self.fresh, by=self.sw)
        self.assertEqual(caught.exception.message, verification.NOT_VERIFIED)

    def test_after_verification_the_same_ask_goes_through(self):
        self.verify(self.fresh)
        self.assertEqual(self.ask(User.objects.get(pk=self.fresh.pk)).status_code, 200)
        self.assertEqual(AssignmentRequest.objects.get().psychologist_id, self.fresh.id)

    def test_an_ordinary_psychologist_is_unaffected(self):
        self.assertEqual(self.ask(self.old).status_code, 200)

    def test_a_psychologist_already_asked_passes_an_edit_that_resends_them(self):
        self.verify(self.fresh)
        self.ask(User.objects.get(pk=self.fresh.pk))
        # Verification cannot be taken back, but the same rule holds if the row
        # is edited by hand: the edit form resends who it already asked.
        UserProfile.objects.filter(user=self.fresh).update(verified_at=None)
        self.assertEqual(self.ask(self.fresh).status_code, 200)


class VerifyEndpointTest(Base):
    def test_only_the_isa_may(self):
        for user in (self.sw, self.old, self.fresh, self.officer):
            self.assertEqual(self.verify(self.fresh, by=user).status_code, 403)
        self.assertEqual(APIClient().post(f"/api/users/{self.fresh.id}/verify/").status_code, 401)
        self.assertFalse(UserProfile.objects.filter(user=self.fresh, verified_at__isnull=False).exists())

    def test_it_records_when_and_who_and_logs_a_line_of_its_own_kind(self):
        res = self.verify(self.fresh)
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.data["verification_pending"])
        profile = UserProfile.objects.get(user=self.fresh)
        self.assertIsNotNone(profile.verified_at)
        self.assertEqual(profile.verified_by_id, self.admin.id)
        line = ActivityLog.objects.get(kind=ActivityLog.KIND_VERIFIED)
        self.assertEqual((line.actor_id, line.entity_id, line.entity_label),
                         (self.admin.id, self.fresh.id, "Nena Reyes - verified"))

    def test_it_is_idempotent(self):
        self.verify(self.fresh)
        first = UserProfile.objects.get(user=self.fresh).verified_at
        later = timezone.now() + timedelta(hours=1)
        with mock.patch("django.utils.timezone.now", return_value=later):
            self.assertEqual(self.verify(self.fresh).status_code, 200)
        self.assertEqual(UserProfile.objects.get(user=self.fresh).verified_at, first)
        self.assertEqual(ActivityLog.objects.filter(kind=ActivityLog.KIND_VERIFIED).count(), 1)

    def test_only_a_psychologist_can_be_verified(self):
        self.assertEqual(self.verify(self.sw).status_code, 400)
        self.assertEqual(self.verify(self.officer).status_code, 400)
        self.assertFalse(UserProfile.objects.filter(user=self.sw, verified_at__isnull=False).exists())

    def test_an_added_psychologist_with_no_profile_can_be_verified(self):
        self.assertEqual(self.verify(self.old).status_code, 200)
        self.assertIsNotNone(UserProfile.objects.get(user=self.old).verified_at)

    def test_the_directory_carries_the_flags(self):
        rows = {r["id"]: r for r in self.as_user(self.admin).get("/api/users/").data}
        self.assertTrue(rows[self.fresh.id]["verification_pending"])
        self.assertTrue(rows[self.fresh.id]["self_signup"])
        self.assertTrue(rows[self.sw.id]["has_password"])
        self.assertNotIn("license", str(rows))
