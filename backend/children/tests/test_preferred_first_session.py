"""The preferred first session on a psychologist request (owner, 20 Dec 2026).

A wish, not a booking: stored on the AssignmentRequest the save makes, shown to
the psychologist, and booked (if at all) by them through the ordinary
POST /appointments/. The clock is pinned by the shared fixture.
"""
from datetime import timedelta

from django.utils import timezone

from children.models import AssignmentRequest, Child
from children.tests.payloads import complete, planted_text
from children.tests.test_answer_email import AnswerMailBase


class PreferredBase(AnswerMailBase):
    def pref(self, **extra):
        return {"preferred_start": "2026-10-21T09:30:00", "preferred_duration": 45, **extra}

    def patch_child(self, body, child=None, by=None):
        return self._as(by or self.sw).patch(
            f"/api/children/{(child or self.child).pk}/", body, format="json")


class StoredTests(PreferredBase):
    def test_a_create_stores_it_on_the_request(self):
        res = self._as(self.sw).post(
            "/api/children/", complete(psychologist=self.psy.pk, **self.pref()), format="json")
        self.assertEqual(201, res.status_code, res.data)
        req = AssignmentRequest.objects.get(child_id=res.data["id"])
        self.assertEqual(self.start, req.preferred_start)
        self.assertEqual(45, req.preferred_duration)
        self.assertEqual(45, res.data["pending_assignment"]["preferred_duration"])

    def test_duration_defaults_to_sixty(self):
        res = self.patch_child({"psychologist": self.psy.pk,
                                "preferred_start": "2026-10-21T09:30:00"})
        self.assertEqual(200, res.status_code, res.data)
        self.assertEqual(60, AssignmentRequest.objects.get(child=self.child).preferred_duration)

    def test_an_edit_that_asks_somebody_new_stores_it(self):
        res = self.patch_child({"psychologist": self.psy2.pk, **self.pref()})
        self.assertEqual(200, res.status_code, res.data)
        req = AssignmentRequest.objects.get(child=self.child, status="pending")
        self.assertEqual((self.psy2, self.start), (req.psychologist, req.preferred_start))

    def test_ignored_when_no_request_is_made(self):
        # The holder is already assigned: nothing is asked.
        Child.objects.filter(pk=self.child.pk).update(assigned_psychologist=self.psy)
        res = self.patch_child({"psychologist": self.psy.pk, **self.pref()})
        self.assertEqual(200, res.status_code, res.data)
        self.assertFalse(AssignmentRequest.objects.filter(child=self.child).exists())
        # No psychologist at all.
        res = self._as(self.sw).post("/api/children/", complete(**self.pref()), format="json")
        self.assertEqual(201, res.status_code, res.data)
        self.assertFalse(AssignmentRequest.objects.filter(child_id=res.data["id"]).exists())

    def test_asking_the_same_pending_psychologist_again_updates_it(self):
        self.patch_child({"psychologist": self.psy.pk, **self.pref()})
        later = self.start + timedelta(days=7)
        res = self.patch_child({"psychologist": self.psy.pk,
                                "preferred_start": "2026-10-28T09:30:00",
                                "preferred_duration": 30})
        self.assertEqual(200, res.status_code, res.data)
        self.assertEqual(1, AssignmentRequest.objects.filter(child=self.child).count())
        req = AssignmentRequest.objects.get(child=self.child)
        self.assertEqual((later, 30), (req.preferred_start, req.preferred_duration))
        # Null clears it.
        self.patch_child({"psychologist": self.psy.pk, "preferred_start": None})
        req.refresh_from_db()
        self.assertEqual((None, None), (req.preferred_start, req.preferred_duration))

    def test_an_edit_that_does_not_mention_it_leaves_it_alone(self):
        self.patch_child({"psychologist": self.psy.pk, **self.pref()})
        self.patch_child({"psychologist": self.psy.pk})
        self.assertEqual(self.start,
                         AssignmentRequest.objects.get(child=self.child).preferred_start)


class ValidationTests(PreferredBase):
    def refused(self, body, field):
        res = self.patch_child({"psychologist": self.psy.pk, **body})
        self.assertEqual(400, res.status_code, res.data)
        self.assertIn(field, res.data)
        self.assertFalse(AssignmentRequest.objects.filter(child=self.child).exists())
        return str(res.data[field][0])

    def test_in_the_past(self):
        self.assertEqual("The preferred first session has to be in the future.",
                         self.refused({"preferred_start": "2026-10-18T09:30:00"},
                                      "preferred_start"))

    def test_more_than_a_year_ahead(self):
        self.refused({"preferred_start": "2027-10-21T09:30:00"}, "preferred_start")

    def test_the_last_day_of_the_window_is_fine(self):
        res = self.patch_child({"psychologist": self.psy.pk,
                                "preferred_start": "2027-10-18T09:30:00"})
        self.assertEqual(200, res.status_code, res.data)

    def test_duration_bounds(self):
        for bad in (14, 481, 0):
            self.refused({"preferred_start": "2026-10-21T09:30:00",
                          "preferred_duration": bad}, "preferred_duration")
        for good in (15, 480):
            res = self.patch_child({"psychologist": self.psy.pk,
                                    "preferred_start": "2026-10-21T09:30:00",
                                    "preferred_duration": good})
            self.assertEqual(200, res.status_code, res.data)

    def test_no_referral_is_not_a_reason_to_refuse(self):
        self.child.case_referrals.all().delete()
        res = self.patch_child({"psychologist": self.psy.pk, **self.pref()})
        self.assertEqual(200, res.status_code, res.data)


class ExposedTests(PreferredBase):
    def test_sw_child_and_psychologist_list_show_it(self):
        self.patch_child({"psychologist": self.psy.pk, **self.pref()})
        pending = self._as(self.sw).get(f"/api/children/{self.child.pk}/").data["pending_assignment"]
        self.assertEqual(45, pending["preferred_duration"])
        self.assertTrue(pending["preferred_start"])
        rows = self._as(self.psy).get("/api/assignment-requests/?status=pending").data
        self.assertEqual(1, len(rows))
        self.assertEqual(45, rows[0]["preferred_duration"])
        self.assertTrue(rows[0]["preferred_start"])

    def test_not_a_child_field_on_reads(self):
        self.patch_child({"psychologist": self.psy.pk, **self.pref()})
        data = self._as(self.sw).get(f"/api/children/{self.child.pk}/").data
        self.assertNotIn("preferred_start", data)


class EmailTests(PreferredBase):
    def test_the_case_request_email_has_the_line_and_no_name(self):
        planted = planted_text()
        Child.objects.filter(pk=self.child.pk).update(**planted)
        with self.outbox() as sent:
            res = self.patch_child({"psychologist": self.psy.pk, **self.pref()})
        self.assertEqual(200, res.status_code, res.data)
        payload = self.one(sent, self.psy)
        text = payload["textContent"]
        self.assertIn("Preferred first session: Wed 21 Oct 2026, 9:30 AM.", text)
        everything = str(payload)
        for token in (*planted.values(), "Zyxwanita", "Qorvath"):
            self.assertNotIn(token, everything)

    def test_no_line_without_a_preferred_time(self):
        with self.outbox() as sent:
            self.patch_child({"psychologist": self.psy.pk})
        self.assertNotIn("Preferred first session", self.one(sent, self.psy)["textContent"])


class BookingThePreferredTimeTests(PreferredBase):
    def test_book_it_after_accepting_keeps_the_one_email_rule(self):
        with self.outbox():
            self.patch_child({"psychologist": self.psy.pk, **self.pref(preferred_duration=60)})
        req = AssignmentRequest.objects.get(child=self.child)
        with self.outbox() as sent:
            self.assertEqual(200, self._as(self.psy).post(
                f"/api/assignment-requests/{req.pk}/accept/").status_code)
        self.assertEqual([], sent)
        with self.outbox() as sent:
            res = self.book(self.psy, start=req.preferred_start,
                            duration=req.preferred_duration)
        self.assertEqual(201, res.status_code, res.data)
        self.assertEqual(["case_accepted"], [k for k, _ in sent])
        self.assertIn("booked the first session", self.one(sent, self.sw)["subject"])

    def test_the_normal_rules_still_apply(self):
        with self.outbox():
            self.patch_child({"psychologist": self.psy.pk,
                              "preferred_start": "2026-10-21T20:00:00"})  # outside hours
        req = AssignmentRequest.objects.get(child=self.child)
        self._as(self.psy).post(f"/api/assignment-requests/{req.pk}/accept/")
        # Availability is a preference for the psychologist's own calendar, so
        # a leave day is the rule that bites.
        from scheduling.models import Unavailability
        Unavailability.objects.create(
            psychologist=self.psy, starts_on=timezone.localtime(req.preferred_start).date(),
            ends_on=timezone.localtime(req.preferred_start).date())
        res = self.book(self.psy, start=req.preferred_start, duration=60)
        self.assertEqual(400, res.status_code, res.data)
