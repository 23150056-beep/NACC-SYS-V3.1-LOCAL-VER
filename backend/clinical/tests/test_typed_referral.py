"""A case referral can be typed details of who referred the child (21 Dec 2026).

A file, or a name AND a role, or both. A typed one is a CaseReferral row with
no file, so every rule that asks "is a referral on file" counts it: booking,
care gaps, Needs booking, the child's `has_case_referral`, the brief facts.
"""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Role
from assistant.models import AssistantJob
from children.models import Child
from clinical import demo_referrals
from clinical.care_gaps import alerts_for
from clinical.models import CaseReferral
from scheduling import booking
from scheduling.models import AvailabilityBlock
from scheduling.tests.test_api import SchedulingBase, next_weekday

User = get_user_model()
URL = "/api/case-referrals/"


class TypedBase(SchedulingBase):
    def setUp(self):
        super().setUp()
        CaseReferral.objects.all().delete()          # the fixture's file one
        self.child.birth_date = "2016-01-10"
        self.child.save()
        self.officer = User.objects.create_user(
            email="of@racco1.gov.ph", username="of", password="pass1234",
            role=Role.objects.get_or_create(role_name=Role.OFFICER)[0])
        self.other_sw = User.objects.create_user(
            email="s2@racco1.gov.ph", username="s2", password="pass1234", role=self.staff_role)

    def as_user(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def typed(self, user=None, child=None, **over):
        body = {"child": (child or self.child).pk, "referrer_name": "Maria Santos",
                "referrer_role": "SW", "referrer_office": "MSWDO Agoo", **over}
        return self.as_user(user or self.staff).post(URL, body, format="json")


class CreateTest(TypedBase):
    def test_a_social_worker_files_typed_details_on_their_own_child(self):
        res = self.typed(referred_on="2026-12-01")
        self.assertEqual(201, res.status_code, res.data)
        self.assertEqual("typed", res.data["kind"])
        self.assertEqual("SW (Social Worker)", res.data["referrer_role_label"])
        self.assertEqual("", res.data["original_filename"])
        row = CaseReferral.objects.get()
        self.assertFalse(row.file)
        self.assertEqual(("", None), (row.extracted_text, row.ai_summary))
        self.assertEqual(self.staff, row.uploaded_by)

    def test_the_drawer_sends_a_null_date_and_an_empty_office(self):
        res = self.typed(referred_on=None, referrer_office="")
        self.assertEqual(201, res.status_code, res.data)
        self.assertIsNone(res.data["referred_on"])

    def test_the_officer_and_the_isa_may(self):
        self.assertEqual(201, self.typed(self.officer).status_code)
        self.assertEqual(201, self.typed(self.admin).status_code)

    def test_a_psychologist_and_another_social_worker_may_not(self):
        self.assertEqual(403, self.typed(self.psy).status_code)
        self.assertIn(self.typed(self.other_sw).status_code, (400, 403))
        self.assertEqual(0, CaseReferral.objects.count())

    def test_a_file_alone_still_works_and_is_kind_file(self):
        res = self.as_user(self.staff).post(URL, {
            "child": self.child.pk,
            "file": SimpleUploadedFile("r.pdf", b"%PDF-1.4 x")}, format="multipart")
        self.assertEqual(201, res.status_code, res.data)
        self.assertEqual("file", res.data["kind"])

    def test_a_file_with_typed_details_is_kind_file(self):
        res = self.as_user(self.staff).post(URL, {
            "child": self.child.pk, "referrer_name": "Maria Santos", "referrer_role": "SW",
            "file": SimpleUploadedFile("r.pdf", b"%PDF-1.4 x")}, format="multipart")
        self.assertEqual(201, res.status_code, res.data)
        self.assertEqual("file", res.data["kind"])
        self.assertEqual("Maria Santos", res.data["referrer_name"])

    def test_typed_details_in_a_multipart_body(self):
        res = self.as_user(self.staff).post(URL, {
            "child": self.child.pk, "referrer_name": " Maria Santos ", "referrer_role": "Guardian",
            "referred_on": "", "referrer_office": ""}, format="multipart")
        self.assertEqual(201, res.status_code, res.data)
        self.assertEqual("Maria Santos", res.data["referrer_name"])
        self.assertIsNone(res.data["referred_on"])

    def test_neither_a_file_nor_details(self):
        res = self.as_user(self.staff).post(URL, {"child": self.child.pk}, format="json")
        self.assertEqual(400, res.status_code)
        self.assertEqual({"file": ["Attach the case referral file or type who referred the child."]},
                         res.data)

    def test_a_name_without_a_role_and_a_role_without_a_name(self):
        res = self.as_user(self.staff).post(
            URL, {"child": self.child.pk, "referrer_name": "Maria"}, format="json")
        self.assertEqual(["Choose the role of who referred the child."], res.data["referrer_role"])
        res = self.as_user(self.staff).post(
            URL, {"child": self.child.pk, "referrer_role": "SW"}, format="json")
        self.assertEqual(["Type the full name of who referred the child."], res.data["referrer_name"])
        res = self.as_user(self.staff).post(
            URL, {"child": self.child.pk, "referrer_office": "MSWDO"}, format="json")
        self.assertIn("referrer_name", res.data)

    def test_a_role_outside_the_four(self):
        self.assertEqual(400, self.typed(referrer_role="Teacher").status_code)
        for role in ("SW", "Psychologist", "SWO", "Guardian"):
            CaseReferral.objects.all().delete()
            self.assertEqual(201, self.typed(referrer_role=role).status_code, role)

    def test_dates(self):
        tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()
        res = self.typed(referred_on=tomorrow)
        self.assertEqual(["The date of the referral cannot be in the future."],
                         res.data["referred_on"])
        res = self.typed(referred_on="2015-12-31")
        self.assertEqual(["The date of the referral cannot be before the child was born."],
                         res.data["referred_on"])
        self.assertEqual(201, self.typed(referred_on=timezone.localdate().isoformat()).status_code)

    def test_a_replacement_character_is_refused(self):
        self.assertEqual(400, self.typed(referrer_name="Mar\ufffda Santos").status_code)
        self.assertEqual(400, self.typed(referrer_office="MSWDO \ufffd").status_code)

    def test_length_limits(self):
        self.assertEqual(201, self.typed(referrer_name="a" * 150).status_code)
        self.assertEqual(400, self.typed(referrer_name="a" * 151).status_code)
        self.assertEqual(400, self.typed(referrer_office="a" * 151).status_code)

    def test_details_cannot_be_edited_after_filing(self):
        pk = self.typed().data["id"]
        res = self.as_user(self.staff).patch(f"{URL}{pk}/", {"referrer_name": "Someone Else"},
                                             format="json")
        self.assertEqual(400, res.status_code)
        res = self.as_user(self.staff).patch(f"{URL}{pk}/", {"child": self.child.pk,
                                                            "referrer_name": "Maria Santos"},
                                             format="json")
        self.assertEqual(200, res.status_code, res.data)

    def test_resending_the_same_details_with_stray_spaces_passes(self):
        pk = self.typed().data["id"]
        res = self.as_user(self.staff).patch(f"{URL}{pk}/", {"referrer_name": "  Maria Santos ",
                                                            "referrer_office": " MSWDO Agoo  "},
                                             format="json")
        self.assertEqual(200, res.status_code, res.data)

    def test_no_name_in_the_activity_line(self):
        from activity.models import ActivityLog
        self.typed()
        line = ActivityLog.objects.filter(entity_type="CaseReferral").first()
        self.assertNotIn("Maria", line.entity_label)


class FileReadersTest(TypedBase):
    def setUp(self):
        super().setUp()
        self.pk = self.typed().data["id"]

    def test_download_is_a_404_with_a_sentence(self):
        res = self.as_user(self.staff).get(f"{URL}{self.pk}/download/")
        self.assertEqual(404, res.status_code)
        self.assertEqual("This referral has no file.", res.data["detail"])

    def test_summarise_is_refused_and_asks_no_model(self):
        with patch("assistant.views.run_job") as run_job:
            res = self.as_user(self.staff).post(
                f"/api/assistant/summarize-case-referral/{self.pk}/")
        self.assertEqual(400, res.status_code, res.data)
        self.assertIn("no file", res.data["detail"])
        run_job.assert_not_called()
        self.assertEqual(0, AssistantJob.objects.count())

    def test_confirm_is_refused_on_a_typed_referral(self):
        res = self.as_user(self.staff).post(
            f"/api/assistant/confirm-case-referral-summary/{self.pk}/", {"text": "x"}, format="json")
        self.assertEqual(400, res.status_code, res.data)
        self.assertIsNone(CaseReferral.objects.get(pk=self.pk).ai_summary)

    def test_the_child_page_and_list_carry_it(self):
        res = self.as_user(self.staff).get(f"/api/reports/child/{self.child.pk}/")
        self.assertEqual(200, res.status_code)
        self.assertEqual("typed", res.data["case_referrals"][0]["kind"])

    def test_check_reports_skips_it(self):
        from io import StringIO
        from django.core.management import call_command
        call_command("check_reports", stdout=StringIO())


class EveryRuleCountsItTest(TypedBase):
    def test_the_child_says_it_has_a_referral(self):
        self.assertFalse(self.as_user(self.staff).get(
            f"/api/children/{self.child.pk}/").data["has_case_referral"])
        self.typed()
        self.assertTrue(self.as_user(self.staff).get(
            f"/api/children/{self.child.pk}/").data["has_case_referral"])

    def test_booking_slots_and_the_month_unlock(self):
        day = next_weekday(2, 9).date()
        self.assertFalse(booking.referral_on_file(self.child))
        self.assertEqual([], booking.bookable_slots(self.psy, self.child, day))
        self.typed()
        self.assertTrue(booking.bookable_slots(self.psy, self.child, day))
        month = self.as_user(self.staff).get("/api/availability/month/", {
            "month": day.strftime("%Y-%m"), "psychologist": self.psy.id, "child": self.child.id})
        self.assertEqual(200, month.status_code)
        self.assertFalse(month.data["blocked"])
        self.assertNotEqual("referral", month.data["reason_kind"])

    def test_the_endpoint_books(self):
        self.typed()
        start = next_weekday(2, 9)
        res = self.as_user(self.staff).post("/api/appointments/", {
            "child": self.child.pk, "psychologist": self.psy.pk,
            "start": start.isoformat(), "duration_minutes": 60}, format="json")
        self.assertEqual(201, res.status_code, res.data)

    def test_the_care_gap_clears(self):
        def gaps():
            request = type("R", (), {"user": self.staff})()
            return {a["type"] for a in alerts_for(request, Child.objects.filter(pk=self.child.pk))}
        self.assertIn("no_case_referral", gaps())
        self.typed()
        self.assertNotIn("no_case_referral", gaps())

    def test_needs_booking_has_referral(self):
        def row():
            res = self.as_user(self.staff).get("/api/schedule/needs-booking/")
            return next((r for r in res.data if r["child_id"] == self.child.pk), None)
        self.assertFalse(row()["has_referral"])
        self.typed()
        self.assertTrue(row()["has_referral"])
        self.assertTrue(row()["bookable"])

    def test_brief_facts_name_the_referrer_and_no_file_summary(self):
        self.typed(referred_on="2026-12-01")
        res = self.as_user(self.staff).get(f"/api/assistant/brief/child/{self.child.pk}/facts/")
        self.assertEqual(200, res.status_code)
        referral = res.data["facts"]["case_referral"] if "facts" in res.data else res.data["case_referral"]
        self.assertEqual("typed", referral["latest_kind"])
        self.assertEqual("Maria Santos", referral["referred_by"]["name"])
        self.assertEqual("SW (Social Worker)", referral["referred_by"]["role_label"])
        self.assertFalse(referral["summary_confirmed"])

    def test_the_acceptance_path_sees_it(self):
        from children.assignment import request_assignment  # noqa: F401
        self.typed()
        self.assertTrue(self.child.case_referrals.exists())


class RemoveDuplicateTest(TypedBase):
    def test_a_typed_referral_goes_along(self):
        twin = Child.objects.create(
            first_name="Ana", last_name="Twin", birth_date="2016-01-10",
            case_type="Foster Care", social_worker=self.staff)
        original = Child.objects.create(
            first_name="Ana", last_name="Twin", birth_date="2016-01-10",
            case_type="Foster Care", social_worker=self.staff)
        self.typed(child=twin)
        res = self.as_user(self.admin).post(
            f"/api/children/{twin.pk}/remove-duplicate/",
            {"duplicate_of": original.pk, "case_reference": f"C-{twin.pk:04d}"}, format="json")
        self.assertEqual(200, res.status_code, res.data)
        self.assertEqual(0, CaseReferral.objects.count())


class SeededTypedChildrenTest(TypedBase):
    def test_every_seventh_is_typed_and_bookable(self):
        children = []
        while len(children) < 7:
            c = Child.objects.create(fullname=f"Demo {len(children)}",
                                     assigned_psychologist=self.psy, social_worker=self.staff)
            children.append(c)
        typed = [c for c in children if c.pk % 7 == 0]
        self.assertTrue(typed)
        demo_referrals.install_referrals(children, uploaded_by=self.staff, typed_every=7)
        day = next_weekday(2, 9).date()
        for c in children:
            row = CaseReferral.objects.get(child=c)
            self.assertEqual("typed" if c in typed else "file", row.kind)
            self.assertTrue(booking.bookable_slots(self.psy, c, day), c)
        # A second run adds nothing and leaves the typed ones typed.
        self.assertEqual(0, demo_referrals.install_referrals(
            children, uploaded_by=self.staff, typed_every=7))
        for c in typed:
            self.assertEqual("typed", CaseReferral.objects.get(child=c).kind)


class UpdateKeepsTheEitherOrRuleTest(TypedBase):
    def test_a_null_file_cannot_gut_a_filed_referral(self):
        res = self.as_user(self.staff).post(URL, {
            "child": self.child.pk,
            "file": SimpleUploadedFile("r.pdf", b"%PDF-1.4 x")}, format="multipart")
        self.assertEqual(201, res.status_code, res.data)
        pk = res.data["id"]
        res = self.as_user(self.staff).patch(f"{URL}{pk}/", {"file": None}, format="json")
        self.assertEqual(400, res.status_code, res.data)
        self.assertTrue(CaseReferral.objects.get(pk=pk).file)
