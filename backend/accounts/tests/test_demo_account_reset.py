"""accounts 0023: the one-shot demo clean-out runs only on the demo API."""
import importlib
import os
from datetime import timedelta
from unittest.mock import patch

from django.apps import apps
from django.test import TestCase
from django.utils import timezone

from accounts.models import Role, User, UserProfile
from activity.models import ActivityLog
from children.models import AssignmentRequest, Child
from clinical.models import PreAssessment, RemarkNote
from scheduling.models import Appointment, AvailabilityBlock

migration = importlib.import_module("accounts.migrations.0023_demo_account_reset")
DEMO = {"RENDER_SERVICE_NAME": "nacc-v3-demo-api"}


def run():
    migration._reset(apps, None)


class DemoAccountResetTests(TestCase):
    def setUp(self):
        roles = {r: Role.objects.get_or_create(role_name=r)[0]
                 for r in (Role.STAFF, Role.PSYCHOLOGIST, Role.ADMINISTRATOR, Role.OFFICER)}
        make = User.objects.create_user
        self.isa = make(email="isa@t.ph", username="isa@t.ph", password="x12345678",
                        role=roles[Role.ADMINISTRATOR])
        self.sw = make(email="sw@t.ph", username="sw@t.ph", password="x12345678",
                       role=roles[Role.STAFF])
        self.psy = make(email="psy@t.ph", username="psy@t.ph", password="x12345678",
                        role=roles[Role.PSYCHOLOGIST])
        self.officer = make(email="off@t.ph", username="off@t.ph", password="x12345678",
                            role=roles[Role.OFFICER])
        self.pending = make(email="p@t.ph", username="p@t.ph", password="x12345678",
                            status=User.PENDING)
        self.setup = make(email="s@t.ph", username="s@t.ph", password="x12345678",
                          status=User.SETUP)
        self.archived = make(email="a@t.ph", username="a@t.ph", password="x12345678",
                             role=roles[Role.STAFF], status=User.ARCHIVED)
        self.child = Child.objects.create(
            first_name="Mika", last_name="Santos", birth_date="2016-01-10",
            social_worker=self.sw, assigned_psychologist=self.psy)
        self.remark = RemarkNote.objects.create(child=self.child, author=self.psy, text="n")
        self.pre = PreAssessment.objects.create(child=self.child, psychologist=self.psy)
        self.appt = Appointment.objects.create(
            child=self.child, psychologist=self.psy, start=timezone.now() + timedelta(days=1))
        AvailabilityBlock.objects.create(
            psychologist=self.psy, weekday=1, start_time="08:00", end_time="12:00")
        AssignmentRequest.objects.create(
            child=self.child, psychologist=self.psy, requested_by=self.sw)
        UserProfile.objects.get_or_create(user=self.psy)

    def kept(self):
        return set(User.objects.values_list("email", flat=True))

    def assert_untouched(self):
        self.assertEqual(User.objects.count(), 7)
        self.assertEqual(self.child.__class__.objects.get().social_worker, self.sw)
        self.assertFalse(ActivityLog.objects.filter(entity_label__startswith="Demo reset").exists())

    def test_unset_guard_changes_nothing(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("RENDER_SERVICE_NAME", None)
            run()
        self.assert_untouched()

    def test_live_service_changes_nothing(self):
        with patch.dict(os.environ, {"RENDER_SERVICE_NAME": "nacc-v3-api"}):
            run()
        self.assert_untouched()

    def test_demo_keeps_only_the_isa(self):
        with patch.dict(os.environ, DEMO):
            run()
        self.assertEqual(self.kept(), {"isa@t.ph"})
        child = Child.objects.get(pk=self.child.pk)
        self.assertIsNone(child.social_worker)
        self.assertIsNone(child.assigned_psychologist)
        self.assertEqual(RemarkNote.objects.get(pk=self.remark.pk).author, self.isa)
        self.assertEqual(PreAssessment.objects.get(pk=self.pre.pk).psychologist, self.isa)
        self.assertEqual(Appointment.objects.get(pk=self.appt.pk).psychologist, self.isa)
        self.assertEqual(AvailabilityBlock.objects.count(), 0)
        self.assertEqual(AssignmentRequest.objects.count(), 0)
        self.assertEqual(UserProfile.objects.filter(user=self.psy.pk).count(), 0)
        line = ActivityLog.objects.get(category="security", entity_label__startswith="Demo reset")
        self.assertIn("removed 6 accounts", line.entity_label)
        self.assertIsNone(line.actor)

    def test_no_administrator_deletes_nothing(self):
        User.objects.filter(pk=self.isa.pk).update(role=None)
        with patch.dict(os.environ, DEMO):
            run()
        self.assertEqual(User.objects.count(), 7)

    def test_second_run_is_harmless(self):
        with patch.dict(os.environ, DEMO):
            run()
            run()
        self.assertEqual(self.kept(), {"isa@t.ph"})


class ArchivedAdministratorTests(DemoAccountResetTests):
    test_unset_guard_changes_nothing = None
    test_live_service_changes_nothing = None
    test_demo_keeps_only_the_isa = None
    test_no_administrator_deletes_nothing = None
    test_second_run_is_harmless = None

    def test_an_archived_administrator_is_never_the_one_everything_goes_to(self):
        admin_role = self.isa.role
        old = User.objects.create_user(
            email="old@t.ph", username="old@t.ph", password="x12345678",
            role=admin_role, status=User.ARCHIVED)
        User.objects.filter(pk=old.pk).update(id=-5)  # lower id than the working ISA
        with patch.dict(os.environ, DEMO):
            run()
        self.assertTrue(RemarkNote.objects.filter(author=self.isa).exists())

    def test_only_archived_administrators_removes_nobody(self):
        User.objects.filter(pk=self.isa.pk).update(status=User.ARCHIVED)
        with patch.dict(os.environ, DEMO):
            run()
        self.assertEqual(User.objects.count(), 7)
