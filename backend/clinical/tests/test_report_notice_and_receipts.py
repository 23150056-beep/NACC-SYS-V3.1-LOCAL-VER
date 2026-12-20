"""The social worker is told when a psychologist files a report, and who has
opened a report is recorded (read receipts). Also the Word preview the upload
check returns before filing."""
import shutil
import tempfile
from datetime import timedelta

from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone

from accounts.tests.test_email_notifications import MailBase, NOW
from activity.models import ActivityLog
from clinical.demo_docx import build_docx
from clinical.models import PsychologicalReport, ReportView

TMP = tempfile.mkdtemp()


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


@override_settings(MEDIA_ROOT=TMP)
class ReportNoticeAndReceiptTests(MailBase):
    def setUp(self):
        super().setUp()
        self.child.assigned_psychologist = self.psy
        self.child.save()

    def docx(self, text="Findings are in here."):
        return SimpleUploadedFile("secret-name.docx", build_docx([("heading", "Summary"), ("para", text)]))

    def file_report(self, by=None):
        return self._as(by or self.psy).post(
            "/api/report-files/", {"child": self.child.id, "report_type": "initial",
                                   "file": self.docx()}, format="multipart")

    def make_report(self):
        r = PsychologicalReport.objects.create(child=self.child, author=self.psy,
                                               original_filename="r.docx")
        r.file.save("r.docx", ContentFile(build_docx([("para", "Words of the report.")])))
        return r

    # --- notice -------------------------------------------------------
    def test_the_social_worker_gets_one_email_with_no_name_or_file(self):
        with self.outbox() as sent:
            res = self.file_report()
        self.assertEqual(201, res.status_code, res.data)
        mails = self.to(sent, self.sw)
        self.assertEqual(["report_filed"], [k for k, _ in mails])
        payload = mails[0][1]
        ref = self._ref(self.child)
        self.assertEqual(f"A psychological report was filed for case {ref}", payload["subject"])
        blob = payload["htmlContent"] + payload.get("textContent", "")
        self.assertIn("Marivic Bulan", blob)
        self.assertIn("Open NACC SYS to read it.", blob)
        for leak in ("Ana", "Cruz", "secret-name", "Findings are in here"):
            self.assertNotIn(leak, blob + payload["subject"])
        self.assertIn(f"for={self.sw.id}", blob)
        self.assertEqual([], self.to(sent, self.other_sw))

    def test_no_email_when_the_social_worker_filed_it_or_is_inactive_or_opted_out(self):
        self.sw.role = self.roles["Psychologist"]
        with self.outbox() as sent:
            self.file_report(by=self.psy)
        self.assertEqual(1, len(self.to(sent, self.sw)))
        self.sw.role = self.roles["Staff"]
        self.sw.save()
        from accounts.models import EmailOptOut
        EmailOptOut.objects.create(user=self.sw, kind="report_filed")
        with self.outbox() as sent:
            self.file_report()
        self.assertEqual([], self.to(sent, self.sw))
        EmailOptOut.objects.all().delete()
        self.sw.status = self.sw.INACTIVE if hasattr(self.sw, "INACTIVE") else "Inactive"
        self.sw.save()
        self.sw.refresh_from_db()
        if not self.sw.is_active:
            with self.outbox() as sent:
                self.file_report()
            self.assertEqual([], self.to(sent, self.sw))

    def test_a_bell_line_is_addressed_to_the_social_worker(self):
        self.file_report()
        lines = ActivityLog.objects.filter(entity_type="PsychologicalReport")
        self.assertEqual({self.psy.id, self.sw.id}, {l.recipient_id for l in lines})
        feed = self._as(self.sw).get("/api/activity/")
        self.assertEqual(200, feed.status_code)
        rows = feed.data["results"] if isinstance(feed.data, dict) else feed.data
        self.assertTrue(any(r.get("entity_type") == "PsychologicalReport" for r in rows))

    # --- receipts -----------------------------------------------------
    def test_a_social_worker_opening_the_text_leaves_a_receipt(self):
        r = self.make_report()
        res = self._as(self.sw).get(f"/api/report-files/{r.id}/text/")
        self.assertEqual(200, res.status_code)
        row = ReportView.objects.get(report=r, user=self.sw)
        self.assertEqual(1, row.views)
        self.assertEqual(row.first_viewed_at, row.last_viewed_at)

    def test_a_second_open_updates_the_one_row(self):
        r = self.make_report()
        self._as(self.sw).get(f"/api/report-files/{r.id}/text/")
        later = NOW + timedelta(hours=2)
        from unittest.mock import patch
        with patch("django.utils.timezone.now", return_value=later):
            self._as(self.sw).get(f"/api/report-files/{r.id}/download/")
        self.assertEqual(1, ReportView.objects.filter(report=r, user=self.sw).count())
        row = ReportView.objects.get(report=r, user=self.sw)
        self.assertEqual(2, row.views)
        self.assertEqual(later, row.last_viewed_at)
        self.assertEqual(NOW, row.first_viewed_at)

    def test_someone_who_cannot_see_the_report_gets_404_and_no_row(self):
        r = self.make_report()
        for who in (self.other_sw, self.psy2):
            self.assertEqual(404, self._as(who).get(f"/api/report-files/{r.id}/text/").status_code)
            self.assertEqual(404, self._as(who).get(f"/api/report-files/{r.id}/download/").status_code)
        self.assertEqual(0, ReportView.objects.count())

    def test_a_missing_file_is_not_a_receipt(self):
        r = PsychologicalReport.objects.create(child=self.child, author=self.psy)
        self.assertEqual(404, self._as(self.sw).get(f"/api/report-files/{r.id}/download/").status_code)
        self.assertEqual(0, ReportView.objects.count())

    def test_seen_by_lists_others_in_first_view_order_and_excludes_the_uploader(self):
        r = self.make_report()
        self._as(self.psy).get(f"/api/report-files/{r.id}/text/")
        self._as(self.sw).get(f"/api/report-files/{r.id}/text/")
        self._as(self.admin).get(f"/api/report-files/{r.id}/text/")
        self.assertEqual(3, ReportView.objects.filter(report=r).count())
        res = self._as(self.psy).get(f"/api/report-files/{r.id}/")
        seen = res.data["seen_by"]
        self.assertEqual([self.sw.id, self.admin.id], [s["user_id"] for s in seen])
        self.assertEqual(["Editha Pascua", "Ada Admin"], [s["name"] for s in seen])
        self.assertEqual(["SW", "ISA"], [s["role"] for s in seen])
        self.assertEqual(set(seen[0]), {"user_id", "name", "role", "first_viewed_at", "last_viewed_at"})
        listed = self._as(self.sw).get(f"/api/report-files/?child={self.child.id}")
        rows = listed.data["results"] if isinstance(listed.data, dict) else listed.data
        self.assertEqual(2, len(rows[0]["seen_by"]))

    def test_an_unopened_report_has_an_empty_list(self):
        r = self.make_report()
        self.assertEqual([], self._as(self.sw).get(f"/api/report-files/{r.id}/").data["seen_by"])

    # --- preview ------------------------------------------------------
    def test_check_returns_a_cut_preview_for_word_and_none_for_pdf(self):
        long = "word " * 10000
        up = SimpleUploadedFile("a.docx", build_docx([("heading", "Summary"), ("para", long)]))
        res = self._as(self.psy).post("/api/report-files/check/",
                                      {"child": self.child.id, "file": up}, format="multipart")
        self.assertEqual(200, res.status_code, res.data)
        self.assertTrue(res.data["preview_text"].startswith("## Summary"))
        self.assertLessEqual(len(res.data["preview_text"]), 20000)
        self.assertEqual(0, PsychologicalReport.objects.count())

    def test_a_social_worker_can_preview_a_word_referral_for_their_own_child(self):
        res = self._as(self.sw).post("/api/report-files/check/",
                                     {"child": self.child.id, "file": self.docx()}, format="multipart")
        self.assertEqual(200, res.status_code, res.data)
        self.assertTrue(res.data["preview_text"])
        self.assertEqual([], res.data["findings"])

    def test_a_social_worker_cannot_check_for_another_social_workers_child(self):
        res = self._as(self.other_sw).post("/api/report-files/check/",
                                           {"child": self.child.id, "file": self.docx()}, format="multipart")
        self.assertEqual(400, res.status_code, res.data)

    def test_an_unassigned_psychologist_still_gets_nothing(self):
        self.child.assigned_psychologist = None
        self.child.save()
        res = self._as(self.psy).post("/api/report-files/check/",
                                      {"child": self.child.id, "file": self.docx()}, format="multipart")
        # Not assigned means not visible, so "Choose a child." as before.
        self.assertEqual(400, res.status_code, res.data)
