"""What the desk reads to offer one button per queue: who holds the stranded
records, and how many duplicate groups can really be cleared."""
from datetime import date

from django.contrib.auth import get_user_model
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APITestCase

from accounts.models import Role
from children.duplicates import removable, what_keeps_it
from children.models import AssignmentRequest, Child
from clinical.models import RemarkNote

User = get_user_model()


def person(email, role, status=User.ACTIVE):
    return User.objects.create_user(
        email=email, username=email, password="pw12345678", status=status,
        role=Role.objects.get_or_create(role_name=role)[0])


def kid(first, **extra):
    return Child.objects.create(first_name=first, last_name="Reyes",
                                case_type="Adoption", **extra)


class ShortcutsTest(APITestCase):
    URLS = ("/api/admin/overview/", "/api/casework/overview/")

    def setUp(self):
        self.isa = person("isa@t.ph", Role.ADMINISTRATOR)
        self.officer = person("o@t.ph", Role.OFFICER)
        self.client.force_authenticate(self.isa)

    def queues(self, key):
        found = []
        for user, url in zip((self.isa, self.officer), self.URLS):
            self.client.force_authenticate(user)
            needs = self.client.get(url).data["needs"]
            found.append(next(n for n in needs if n["key"] == key))
        return found

    def test_one_holder_of_each_kind_is_named_by_id(self):
        sw = person("sw@t.ph", Role.STAFF, User.ARCHIVED)
        psy = person("p@t.ph", Role.PSYCHOLOGIST, User.ARCHIVED)
        kid("A", social_worker=sw)
        kid("B", social_worker=sw, assigned_psychologist=psy)
        for queue in self.queues("archived_holder"):
            self.assertEqual({"social_worker": 2, "psychologist": 1,
                              "social_worker_id": sw.pk, "psychologist_id": psy.pk},
                             queue["holders"])

    def test_two_holders_give_no_id(self):
        kid("A", social_worker=person("a@t.ph", Role.STAFF, User.ARCHIVED))
        kid("B", social_worker=person("b@t.ph", Role.PSYCHOLOGIST))
        for queue in self.queues("archived_holder"):
            self.assertEqual({"social_worker": 2, "psychologist": 0,
                              "social_worker_id": None, "psychologist_id": None},
                             queue["holders"])

    def test_removable_counts_groups_with_a_record_that_can_go(self):
        born = date(2018, 1, 1)
        # One of this pair holds nothing.
        kept = kid("Ana", birth_date=born)
        RemarkNote.objects.create(child=kept, text="x")
        kid("Ana", birth_date=born)
        # Both of these hold something.
        for _ in range(2):
            RemarkNote.objects.create(child=kid("Ben", birth_date=born), text="x")
        for queue in self.queues("duplicates"):
            self.assertEqual((2, 1), (queue["count"], queue["removable"]))

    def test_removable_agrees_with_the_removal_rule_in_one_query(self):
        psy = person("p@t.ph", Role.PSYCHOLOGIST)
        children = [kid(n) for n in "ACDE"] + [kid("B", assigned_psychologist=psy)]
        RemarkNote.objects.create(child=children[1], text="x")
        # Only an accepted request keeps a record; a waiting one goes with it.
        for child, status in ((children[2], AssignmentRequest.PENDING),
                              (children[3], AssignmentRequest.ACCEPTED)):
            AssignmentRequest.objects.create(child=child, psychologist=psy,
                                             requested_by=self.isa, status=status)
        with CaptureQueriesContext(connection) as queries:
            free = removable([c.pk for c in children])
        self.assertEqual(1, len(queries))
        self.assertEqual({c.pk for c in children if not what_keeps_it(c)}, free)
        self.assertEqual({children[0].pk, children[2].pk}, free)
