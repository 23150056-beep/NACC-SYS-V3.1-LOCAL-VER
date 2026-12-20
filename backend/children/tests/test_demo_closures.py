"""The seeder closes four demo cases through the endpoint's own rule."""
import shutil
import tempfile
from io import StringIO

from django.core.management import call_command
from django.test import override_settings
from rest_framework.test import APITestCase

from accounts.models import Role, User
from children import termination
from children.models import AssignmentRequest, Child, TerminationRecord
from clinical.models import PreAssessment
from scheduling.models import Appointment
from locations.models import Barangay, Municipality, Province


MEDIA = tempfile.mkdtemp(prefix="demo-closures-")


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
