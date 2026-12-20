"""The seeder closes four demo cases through the endpoint's own rule."""
import shutil
import tempfile
from datetime import datetime, timedelta, timezone as dt_tz
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import Role, User
from children import termination
from children.models import AssignmentRequest, Child, TerminationRecord
from clinical.models import CaseReferral, OpinionnaireInvite, PreAssessment, RemarkNote
from scheduling.models import Appointment
from locations.models import Barangay, Municipality, Province


MEDIA = tempfile.mkdtemp(prefix="demo-closures-")
# Mid-morning Manila time, so no day boundary is near.
NOW = datetime(2026, 12, 15, 2, 0, tzinfo=dt_tz.utc)


@override_settings(DEBUG=True, MEDIA_ROOT=MEDIA)
class DemoClosuresTest(APITestCase):
    @classmethod
    def setUpTestData(cls):
        province = Province.objects.create(psgc_code="012800000", name="Ilocos Norte")
        town = Municipality.objects.create(psgc_code="012812000", name="Laoag City",
                                           province=province)
        Barangay.objects.create(psgc_code="012812001", name="Barangay 1", municipality=town)
        role, _ = Role.objects.get_or_create(role_name=Role.ADMINISTRATOR)
        cls.admin = User.objects.create_user(
            email="admin@racco1.gov.ph", username="admin@racco1.gov.ph",
            password="pass1234", role=role)
        cls.out = StringIO()
        with patch("django.utils.timezone.now", return_value=NOW):
            call_command("seed_demo_data", children=30, stdout=cls.out)
        cls.closed = list(Child.objects.filter(status=Child.INACTIVE))

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def test_four_cases_are_closed_and_reported(self):
        self.assertEqual(len(self.closed), 4)
        self.assertIn("Closed 4 demo cases:", self.out.getvalue())

    def test_every_reason_is_accepted_by_the_rule_for_its_closer(self):
        for child in self.closed:
            rec = TerminationRecord.objects.get(child=child)
            role = rec.terminated_by.role.role_name
            for reason in rec.all_reasons:
                self.assertIsNone(termination.refusal(role, child, reason), (child.pk, reason))
            self.assertTrue(rec.referral_where and rec.referral_who and rec.referral_when)
            self.assertTrue(rec.note)

    def test_two_by_psychologists_two_by_the_isa(self):
        roles = sorted(TerminationRecord.objects.get(child=c).terminated_by.role.role_name
                       for c in self.closed)
        self.assertEqual(roles, [Role.ADMINISTRATOR, Role.ADMINISTRATOR,
                                 Role.PSYCHOLOGIST, Role.PSYCHOLOGIST])
        bulan = [c for c in self.closed if c.assigned_psychologist.email == "m.bulan@racco1.gov.ph"
                 and TerminationRecord.objects.get(child=c).terminated_by_id == c.assigned_psychologist_id]
        self.assertTrue(bulan)

    def test_each_social_worker_holds_a_closed_case(self):
        holders = {c.social_worker.email for c in self.closed}
        self.assertEqual(holders, {"e.pascua@racco1.gov.ph", "r.santos@racco1.gov.ph"})

    def test_nothing_is_left_open_on_a_closed_case(self):
        for child in self.closed:
            self.assertFalse(AssignmentRequest.objects.filter(
                child=child, status=AssignmentRequest.PENDING).exists())
            self.assertFalse(Appointment.objects.filter(
                child=child, status=Appointment.SCHEDULED).exists())

    def test_a_psychologists_closure_marks_the_pre_assessment_closed(self):
        for child in self.closed:
            rec = TerminationRecord.objects.get(child=child)
            if rec.terminated_by.role.role_name != Role.PSYCHOLOGIST:
                continue
            pa = (PreAssessment.objects.filter(child=child, status=PreAssessment.COMPLETED)
                  .order_by("-completed_at", "-pk").first())
            self.assertEqual(pa.outcome, "closed")

    def test_the_social_worker_can_reopen_and_the_psychologist_is_asked_again(self):
        child = next(c for c in self.closed
                     if c.assigned_psychologist and c.assigned_psychologist.status == User.ACTIVE)
        psych = child.assigned_psychologist
        self.client.force_authenticate(child.social_worker)
        resp = self.client.post(f"/api/children/{child.id}/reopen/", {}, format="json")
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertTrue(AssignmentRequest.objects.filter(
            child=child, psychologist=psych, status=AssignmentRequest.PENDING).exists())

    def test_the_two_psychologist_closures_are_by_two_psychologists(self):
        closers = [TerminationRecord.objects.get(child=c).terminated_by_id for c in self.closed
                   if TerminationRecord.objects.get(child=c).terminated_by.role.role_name
                   == Role.PSYCHOLOGIST]
        self.assertEqual(len(closers), 2)
        self.assertEqual(len(set(closers)), 2)

    def test_a_closure_is_after_everything_the_child_has_on_file(self):
        now = NOW
        today = timezone.localtime(NOW).date()
        day = lambda dt: timezone.localtime(dt).date()
        for child in self.closed:
            closed_on = TerminationRecord.objects.get(child=child).date
            seen = [day(child.created_at)]
            seen += [day(a.start) for a in Appointment.objects.filter(child=child, start__lt=now)
                     .exclude(status=Appointment.CANCELLED)]
            seen += list(RemarkNote.objects.filter(child=child).values_list("date", flat=True))
            seen += [day(i.submitted_at) for i in OpinionnaireInvite.objects.filter(
                child=child, submitted_at__isnull=False)]
            for pa in PreAssessment.objects.filter(child=child):
                seen.append(pa.date)
                if pa.completed_at:
                    seen.append(day(pa.completed_at))
            seen += [day(r.created_at) for r in CaseReferral.objects.filter(child=child)]
            self.assertGreaterEqual(closed_on, max(seen), child.pk)
            self.assertLessEqual(closed_on, today, child.pk)
            rec = TerminationRecord.objects.get(child=child)
            self.assertEqual(rec.referral_when, closed_on + timedelta(days=3))

    def test_every_seeded_referral_is_dated_after_intake_and_before_any_closure(self):
        now = NOW
        refs = CaseReferral.objects.all()
        self.assertTrue(refs.exists())
        for ref in refs:
            self.assertGreaterEqual(ref.created_at, ref.child.created_at)
            self.assertLessEqual(ref.created_at, now)
        for child in self.closed:
            closed_on = TerminationRecord.objects.get(child=child).date
            for ref in CaseReferral.objects.filter(child=child):
                self.assertLess(timezone.localtime(ref.created_at).date(), closed_on)
