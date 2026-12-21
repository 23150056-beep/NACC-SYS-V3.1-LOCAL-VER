"""The typed case referral as a Word or PDF form (21 Dec 2026)."""
import io
import unicodedata
import zipfile
from datetime import datetime, timezone as dt_tz
from unittest.mock import patch

import fitz
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile

from accounts.models import AgencyProfile
from clinical import referral_document
from clinical.models import CaseReferral
from clinical.services import extract_docx_text
from clinical.tests.test_typed_referral import TypedBase

NOW = datetime(2026, 12, 21, 4, 0, tzinfo=dt_tz.utc)   # 12:00 PM in Manila


class DocumentTest(TypedBase):
    def setUp(self):
        super().setUp()
        self.staff.first_name, self.staff.last_name = "Rosa", "Santos"
        self.staff.save()
        self.child.fullname = "Ana Peñaloza"
        self.child.referral_source = "LGU"
        self.child.referral_reason = "Neglect & <abandonment>\nSecond line"
        self.child.case_type = "Adoption"
        self.child.type_of_adoption = "Regular"
        self.child.save()
        AgencyProfile.objects.update_or_create(pk=1, defaults={
            "agency_name": "RACCO I", "office_address": "San Fernando, La Union",
            "contact_details": "072-000-0000"})
        with patch("django.utils.timezone.now", return_value=NOW):
            self.ref = CaseReferral.objects.create(
                child=self.child, uploaded_by=self.staff, referrer_name="Maria D'Santos Ñ",
                referrer_role="SW", referrer_office="A&B <Office>",
                referred_on="2026-12-01")
        self.url = f"/api/case-referrals/{self.ref.pk}/document/"

    def get(self, user, fmt=None):
        url = self.url + (f"?format={fmt}" if fmt else "")
        return self.as_user(user).get(url)

    def docx_text(self, res):
        zipfile.ZipFile(io.BytesIO(res.content)).testzip()
        return extract_docx_text(ContentFile(res.content))

    def pdf_text(self, res):
        raw = "".join(p.get_text() for p in fitz.open(stream=res.content, filetype="pdf"))
        return unicodedata.normalize("NFKC", raw)     # the font joins "ffi" into one glyph

    def test_access_per_role(self):
        for user, code in ((self.staff, 200), (self.other_sw, 404), (self.officer, 200),
                           (self.admin, 200), (self.psy, 200), (self.other, 404)):
            self.assertEqual(code, self.get(user).status_code, user.email)
        from rest_framework.test import APIClient
        self.assertEqual(401, APIClient().get(self.url).status_code)

    def test_bad_format_is_400(self):
        res = self.get(self.staff, "odt")
        self.assertEqual(400, res.status_code)
        self.assertEqual({"format": ["Choose docx or pdf."]}, res.json())

    def test_file_only_referral_is_404(self):
        row = CaseReferral.objects.create(
            child=self.child, file=SimpleUploadedFile("r.pdf", b"%PDF-1.4"),
            original_filename="r.pdf")
        res = self.as_user(self.staff).get(f"/api/case-referrals/{row.pk}/document/")
        self.assertEqual(404, res.status_code)
        self.assertEqual("This referral has no typed details to put in a form.",
                         res.json()["detail"])

    def test_docx_holds_the_facts_and_round_trips(self):
        res = self.get(self.staff, "docx")
        self.assertEqual(200, res.status_code)
        self.assertIn("wordprocessingml.document", res["Content-Type"])
        text = self.docx_text(res)
        for needle in ("C-%04d" % self.child.pk, "Ana Peñaloza", "Maria D'Santos Ñ",
                       "SW (Social Worker)", "A&B <Office>", "Neglect & <abandonment>",
                       "Second line", "RACCO I", "San Fernando, La Union", "LGU",
                       "Adoption (Regular)", "December 1, 2026",
                       "Entered by", "on December 21, 2026",
                       "Referred by (signature over printed name)",
                       "Social worker (signature over printed name)"):
            self.assertIn(needle, text)

    def test_pdf_holds_the_facts(self):
        res = self.get(self.staff)            # default is pdf
        self.assertEqual(200, res.status_code)
        self.assertEqual("application/pdf", res["Content-Type"])
        self.assertTrue(res.content.startswith(b"%PDF"))
        text = self.pdf_text(res)
        for needle in ("C-%04d" % self.child.pk, "Ana Peñaloza", "Maria D'Santos Ñ",
                       "SW (Social Worker)", "A&B <Office>", "Neglect & <abandonment>",
                       "RACCO I", "December 21, 2026", "Case Referral"):
            self.assertIn(needle, text)
        self.assertEqual(1, len(fitz.open(stream=res.content, filetype="pdf")))

    def test_blank_everything_still_renders(self):
        AgencyProfile.objects.all().delete()
        self.child.referral_reason = ""
        self.child.save()
        CaseReferral.objects.filter(pk=self.ref.pk).update(referred_on=None, referrer_office="")
        for fmt in ("docx", "pdf"):
            res = self.get(self.staff, fmt)
            self.assertEqual(200, res.status_code, fmt)
            text = self.docx_text(res) if fmt == "docx" else self.pdf_text(res)
            self.assertIn("____", text)

    def test_filename_and_headers(self):
        for fmt in ("docx", "pdf"):
            res = self.get(self.staff, fmt)
            disp = res["Content-Disposition"]
            self.assertIn(f'filename="Case referral C-{self.child.pk:04d}.{fmt}"', disp)
            self.assertNotIn("Ana", disp)
            self.assertIn("attachment", disp)
            self.assertEqual("no-store", res["Cache-Control"])

    def test_one_collector_feeds_both(self):
        form = referral_document.collect(CaseReferral.objects.get(pk=self.ref.pk))
        self.assertEqual("Case Referral", form["title"])
        self.assertEqual(2, len(form["signatures"]))

    # Typed text that looks like an entity prints as typed in both formats
    # (insert_htmlbox decodes entities twice); a nameless uploader is never
    # named by their address.
    def test_entity_shaped_text_is_kept_in_both(self):
        self.child.referral_reason = "Ref &amp; &#65; &lt;b&gt; &nbsp;| end"
        self.child.save()
        self.ref.referrer_office = "Office &amp; Co"
        self.ref.save()
        for fmt, read in (("docx", self.docx_text), ("pdf", self.pdf_text)):
            text = read(self.get(self.staff, fmt))
            flat = " ".join(text.split())
            for needle in ("&amp; &#65; &lt;b&gt;", "Office &amp; Co"):
                self.assertIn(needle, flat, fmt)

    def test_nameless_uploader_is_not_named_by_address(self):
        self.staff.first_name = ""
        self.staff.last_name = ""
        self.staff.middle_initial = ""
        self.staff.save()
        for fmt, read in (("docx", self.docx_text), ("pdf", self.pdf_text)):
            text = read(self.get(self.staff, fmt))
            self.assertNotIn(self.staff.email, text, fmt)
            self.assertIn("Entered on December 21, 2026", text, fmt)

    def test_file_plus_typed_referral_has_a_document(self):
        row = CaseReferral.objects.create(
            child=self.child, uploaded_by=self.staff, referrer_name="Pia Lim",
            referrer_role="SW", file=SimpleUploadedFile("r.pdf", b"%PDF-1.4"),
            original_filename="r.pdf")
        res = self.as_user(self.staff).get(f"/api/case-referrals/{row.pk}/document/?format=docx")
        self.assertEqual(200, res.status_code)
        self.assertIn("Pia Lim", self.docx_text(res))
