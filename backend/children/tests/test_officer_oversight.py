"""The RACC Officer oversees casework (WP4 of the Officer plan).

The Officer chooses or changes a record's social worker, moves records in bulk,
closes a case by where the child went, and removes a duplicate record: what the
ISA has been holding for want of anyone else. It still holds no record
(decision 1), is never a psychologist (no clinical closure reason) and is never
IT. Each door here is asserted for the Officer, and a social worker is still
refused every one.
"""
from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts import capabilities, email_notifications
from accounts.models import Role
from children.models import Child, TerminationRecord
from children.tests.payloads import CLOSING, complete

User = get_user_model()
BORN = date(2015, 3, 2)
REFUSAL = "Only the RACC Officer or the ISA (Administrator) can move a record to another social worker."


class OversightCase(TestCase):
    def setUp(self):
        def make(email, first, last, role, **extra):
            return User.objects.create_user(
                email=email, username=email.split("@")[0], password="pass12345",
                first_name=first, last_name=last,
                role=Role.objects.get_or_create(role_name=role)[0], **extra)
        self.editha = make("editha@t.ph", "Editha", "Pascua", Role.STAFF)
        self.rosa = make("rosa@t.ph", "Rosa", "Santos", Role.STAFF)
        self.admin = make("admin@t.ph", "Ada", "Admin", Role.ADMINISTRATOR)
        self.psy = make("psy@t.ph", "Marivic", "Bulan", Role.PSYCHOLOGIST)
        self.officer = make("officer@t.ph", "Corazon", "Dizon", Role.OFFICER)
        self.officer2 = make("officer2@t.ph", "Dolores", "Lim", Role.OFFICER)

    def child(self, first="Ana", last="Cruz", worker=None, **fields):
        return Child.objects.create(
            first_name=first, last_name=last, birth_date=BORN, social_worker=worker,
            assigned_psychologist=fields.pop("assigned_psychologist", None), **fields)

    def as_(self, user):
        client = APIClient()
        if user is not None:
            client.force_authenticate(user)
        return client

    def officer_api(self):
        return self.as_(self.officer)


class TheCapabilityTest(OversightCase):
    def test_the_officer_oversees_casework_and_holds_nothing(self):
        self.assertIn(Role.OFFICER, capabilities.OVERSEES_CASEWORK)
        self.assertIn(Role.ADMINISTRATOR, capabilities.OVERSEES_CASEWORK)
        self.assertNotIn(Role.STAFF, capabilities.OVERSEES_CASEWORK)
        self.assertNotIn(Role.OFFICER, capabilities.HOLDS_RECORDS)
        self.assertFalse(capabilities.may_hold_records(self.officer))
        self.assertTrue(capabilities.may_hold_records(self.editha))


class TheSocialWorkerFieldTest(OversightCase):
    def test_an_officer_sets_and_changes_a_records_social_worker(self):
        ana = self.child(worker=None)
        res = self.officer_api().patch(f"/api/children/{ana.id}/",
                                       {"social_worker": self.editha.id}, format="json")
        self.assertEqual(200, res.status_code, res.data)
        ana.refresh_from_db()
        self.assertEqual(self.editha, ana.social_worker)
        res = self.officer_api().patch(f"/api/children/{ana.id}/",
                                       {"social_worker": self.rosa.id}, format="json")
        self.assertEqual(200, res.status_code, res.data)
        ana.refresh_from_db()
        self.assertEqual(self.rosa, ana.social_worker)
        # And takes it away again.
        res = self.officer_api().patch(f"/api/children/{ana.id}/",
                                       {"social_worker": None}, format="json")
        self.assertEqual(200, res.status_code, res.data)
        ana.refresh_from_db()
        self.assertIsNone(ana.social_worker)

    def test_an_officer_is_refused_a_target_that_is_not_a_social_worker(self):
        ana = self.child(worker=self.editha)
        for target in (self.officer, self.officer2, self.admin, self.psy):
            res = self.officer_api().patch(f"/api/children/{ana.id}/",
                                           {"social_worker": target.id}, format="json")
            self.assertEqual(400, res.status_code, target.email)
            self.assertIn("Choose a social worker (SW) account.", str(res.data["social_worker"]))
        ana.refresh_from_db()
        self.assertEqual(self.editha, ana.social_worker)

    def test_an_archived_social_worker_cannot_be_picked_by_the_officer_or_the_isa(self):
        gone = User.objects.create_user(
            email="gone@t.ph", username="gone@t.ph", password="pass12345",
            first_name="Old", last_name="Worker", role=self.editha.role, status=User.ARCHIVED)
        for who in (self.officer, self.admin):
            ana = self.child(worker=self.editha)
            res = self.as_(who).patch(f"/api/children/{ana.id}/",
                                      {"social_worker": gone.id}, format="json")
            self.assertEqual(400, res.status_code, who.email)
            self.assertIn("not active", str(res.data["social_worker"]))
            ana.refresh_from_db()
            self.assertEqual(self.editha, ana.social_worker)
        # A record already held by an inactive account still saves unrelated edits.
        held = self.child("Ben", "Lim", worker=gone)
        res = self.officer_api().patch(f"/api/children/{held.id}/",
                                       {"social_worker": gone.id}, format="json")
        self.assertEqual(200, res.status_code, res.data)

    def test_add_record_takes_the_social_worker_the_officer_picks(self):
        res = self.officer_api().post(
            "/api/children/", complete(social_worker=self.rosa.id), format="json")
        self.assertEqual(201, res.status_code, res.data)
        self.assertEqual(self.rosa.id, Child.objects.get(pk=res.data["id"]).social_worker_id)
        # Left blank, it belongs to nobody (and never to the Officer).
        res = self.officer_api().post(
            "/api/children/", complete(first_name="Nora", last_name="Reyes"), format="json")
        self.assertEqual(201, res.status_code, res.data)
        self.assertIsNone(Child.objects.get(pk=res.data["id"]).social_worker_id)

    def test_add_record_refuses_an_officer_as_the_holder(self):
        res = self.officer_api().post(
            "/api/children/", complete(social_worker=self.officer2.id), format="json")
        self.assertEqual(400, res.status_code, res.data)
        self.assertIn("Choose a social worker (SW) account.", str(res.data["social_worker"]))

    def test_a_social_worker_still_cannot_move_a_record(self):
        ana = self.child(worker=self.editha)
        res = self.as_(self.editha).patch(f"/api/children/{ana.id}/",
                                          {"social_worker": self.rosa.id}, format="json")
        self.assertEqual(400, res.status_code)
        self.assertIn(REFUSAL, str(res.data["social_worker"]))
        ana.refresh_from_db()
        self.assertEqual(self.editha, ana.social_worker)


class TransferTest(OversightCase):
    def setUp(self):
        super().setUp()
        self.ana = self.child("Ana", "Cruz", self.rosa)
        self.ben = self.child("Ben", "Lim", self.rosa)

    def body(self, source=None, target=None, ids=None):
        return {"from_social_worker": (source or self.rosa).id,
                "to_social_worker": (target or self.editha).id,
                "children": ids or [self.ana.id, self.ben.id]}

    def post(self, user, **kw):
        return self.as_(user).post("/api/children/transfer/", self.body(**kw), format="json")

    def test_an_officer_moves_records_in_bulk(self):
        res = self.post(self.officer)
        self.assertEqual(200, res.status_code, res.data)
        self.assertEqual({self.editha.id}, {c.social_worker_id for c in Child.objects.all()})

    def test_an_officer_is_never_the_receiving_end(self):
        for target in (self.officer, self.officer2, self.psy, self.admin):
            res = self.post(self.officer, target=target)
            self.assertEqual(400, res.status_code, target.email)
            self.assertIn("to_social_worker", res.data)
        self.assertEqual({self.rosa.id}, {c.social_worker_id for c in Child.objects.all()})

    def test_an_officer_is_never_the_leaving_end(self):
        # It holds nothing, so there is nothing to move from it.
        for source in (self.officer, self.officer2, self.psy):
            res = self.post(self.officer, source=source)
            self.assertEqual(400, res.status_code, source.email)
            self.assertIn("from_social_worker", res.data)
        self.assertEqual({self.rosa.id}, {c.social_worker_id for c in Child.objects.all()})

    def test_everyone_else_is_still_refused(self):
        for user in (self.editha, self.rosa, self.psy):
            self.assertEqual(403, self.post(user).status_code, user.email)
        self.assertEqual(401, self.post(None).status_code)
        self.assertEqual({self.rosa.id}, {c.social_worker_id for c in Child.objects.all()})

    @override_settings(BREVO_API_KEY="test-key", CORS_ALLOWED_ORIGINS=["http://localhost:5173"])
    def test_the_receiving_worker_is_told_by_whom(self):
        sent = []
        with patch("accounts.email_notifications._queue",
                   side_effect=lambda payload, description: sent.append(payload)), \
                self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(200, self.post(self.officer).status_code)
        (mail,) = [p for p in sent if p["to"][0]["email"] == self.editha.email]
        self.assertIn("Corazon Dizon moved 2 records to you", mail["textContent"])

    @override_settings(BREVO_API_KEY="test-key", CORS_ALLOWED_ORIGINS=["http://localhost:5173"])
    def test_the_fallback_name_is_the_actors_role(self):
        nameless_officer = User.objects.create_user(
            email="nameless-officer@t.ph", username="nameless-officer@t.ph", password="x12345678",
            role=Role.objects.get(role_name=Role.OFFICER))
        nameless_isa = User.objects.create_user(
            email="nameless-isa@t.ph", username="nameless-isa@t.ph", password="x12345678",
            role=Role.objects.get(role_name=Role.ADMINISTRATOR))
        for actor, who in ((nameless_officer, "The RACC Officer"), (nameless_isa, "The ISA")):
            sent = []
            with patch("accounts.email_notifications._queue",
                       side_effect=lambda payload, description: sent.append(payload)), \
                    self.captureOnCommitCallbacks(execute=True):
                email_notifications.records_transferred(self.editha, self.rosa, 2, by=actor)
            (mail,) = sent
            self.assertIn(f"{who} moved 2 records to you from Rosa Santos.", mail["textContent"])
            self.assertNotIn("nameless", mail["textContent"])

    def test_the_switch_descriptions_name_the_officer(self):
        kinds = {k.key: k.description for k in email_notifications.KINDS}
        self.assertIn("the RACC Officer", kinds["case_request"])
        self.assertIn("the RACC Officer", kinds["records_transferred"])


class ClosingACaseTest(OversightCase):
    def terminate(self, user, child, reason, note="Closed."):
        return self.as_(user).post(f"/api/children/{child.id}/terminate/",
                                   {**CLOSING, "reason_category": reason, "note": note},
                                   format="json")

    def test_every_reason_offered_to_the_officer_is_accepted(self):
        ana = self.child(worker=self.editha, assigned_psychologist=self.psy)
        res = self.officer_api().get(f"/api/children/{ana.id}/closure-reasons/")
        self.assertEqual(200, res.status_code, res.data)
        offered = res.data["reasons"]
        self.assertEqual(TerminationRecord.CASE_OUTCOMES, [r["value"] for r in offered])
        self.assertTrue(all(r["available"] for r in offered))
        for i, reason in enumerate(r["value"] for r in offered):
            kid = self.child(f"Kid{i}", "Closed", self.editha, assigned_psychologist=self.psy)
            res = self.terminate(self.officer, kid, reason)
            self.assertEqual(200, res.status_code, (reason, res.data))
            kid.refresh_from_db()
            self.assertEqual(Child.INACTIVE, kid.status)
            self.assertEqual(reason, kid.terminations.get().reason_category)

    def test_a_clinical_reason_is_refused_for_the_officer(self):
        ana = self.child(worker=self.editha, assigned_psychologist=self.psy)
        for reason in TerminationRecord.CLINICAL:
            if reason in TerminationRecord.CASE_OUTCOMES:
                continue
            res = self.terminate(self.officer, ana, reason)
            self.assertEqual(400, res.status_code, reason)
            self.assertEqual("Select a termination reason.", res.data["reasons"])
        ana.refresh_from_db()
        self.assertEqual(Child.ACTIVE, ana.status)

    def test_a_psychologist_keeps_the_clinical_list_and_a_social_worker_is_refused(self):
        ana = self.child(worker=self.editha, assigned_psychologist=self.psy)
        res = self.as_(self.psy).get(f"/api/children/{ana.id}/closure-reasons/")
        self.assertEqual(TerminationRecord.CLINICAL, [r["value"] for r in res.data["reasons"]])
        self.assertEqual(403, self.terminate(self.editha, ana, "Other").status_code)
        self.assertEqual(403, self.as_(self.editha).get(
            f"/api/children/{ana.id}/closure-reasons/").status_code)
        self.assertEqual(Child.ACTIVE, Child.objects.get(pk=ana.pk).status)

    def test_the_officer_closes_a_record_it_does_not_hold_nor_is_assigned(self):
        ana = self.child(worker=self.rosa)         # no psychologist at all
        self.assertEqual(200, self.terminate(self.officer, ana, "Other").status_code)


class RemovingADuplicateTest(OversightCase):
    def setUp(self):
        super().setUp()
        self.original = self.child("Libai", "Cramm", self.editha, case_type="Adoption")
        self.twin = self.child("Libai", "Cramm", self.editha, case_type="Adoption")

    def remove(self, user):
        return self.as_(user).post(
            f"/api/children/{self.twin.id}/remove-duplicate/",
            {"duplicate_of": self.original.id, "case_reference": f"C-{self.twin.id:04d}"},
            format="json")

    def test_an_officer_removes_a_duplicate_with_the_typed_case_number(self):
        res = self.as_(self.officer).post(
            f"/api/children/{self.twin.id}/remove-duplicate/",
            {"duplicate_of": self.original.id, "case_reference": "C-9999"}, format="json")
        self.assertEqual(400, res.status_code)
        self.assertTrue(Child.objects.filter(pk=self.twin.pk).exists())
        res = self.remove(self.officer)
        self.assertEqual(200, res.status_code, res.data)
        self.assertFalse(Child.objects.filter(pk=self.twin.pk).exists())
        self.assertTrue(Child.objects.filter(pk=self.original.pk).exists())

    def test_everyone_else_is_still_refused(self):
        for user in (self.editha, self.rosa, self.psy):
            self.assertEqual(403, self.remove(user).status_code, user.email)
        self.assertEqual(401, self.remove(None).status_code)
        self.assertTrue(Child.objects.filter(pk=self.twin.pk).exists())
