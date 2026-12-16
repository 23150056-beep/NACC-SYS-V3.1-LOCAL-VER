"""One Gmail inbox is one account (accounts/gmail.py, User.email_key)."""
import importlib
from unittest import mock

from django.apps import apps
from django.db import IntegrityError, transaction
from django.test import TestCase

from accounts import gmail
from accounts.models import Role, User


class NormaliseTest(TestCase):
    def test_the_table(self):
        good = {
            "jdoe123@gmail.com": "jdoe123@gmail.com",
            "  JDoe123@Gmail.com ": "jdoe123@gmail.com",
            "j.doe.123@gmail.com": "jdoe123@gmail.com",
            "jdoe123+work@gmail.com": "jdoe123@gmail.com",
            "j.d.o.e.1.2.3+a+b@gmail.com": "jdoe123@gmail.com",
            "jdoe123@googlemail.com": "jdoe123@gmail.com",
            "abcdef@gmail.com": "abcdef@gmail.com",                 # 6 is the least
            "a" * 30 + "@gmail.com": "a" * 30 + "@gmail.com",       # 30 is the most
        }
        for raw, want in good.items():
            self.assertEqual(gmail.normalise(raw), want, raw)

    def test_what_is_not_a_gmail_address(self):
        for raw in ("jdoe123@yahoo.com", "jdoe123@gmail.ph", "jdoe123@mail.gmail.com",
                    "jdoe123@gmail.com.evil.ph", "jdoe123", "@gmail.com", "",
                    "abcde@gmail.com",                               # 5 is too short
                    "a" * 31 + "@gmail.com",                         # 31 too long
                    "jdoe_123@gmail.com", "jdoe-123@gmail.com",     # not Gmail's alphabet
                    "+abcdef@gmail.com",                             # nothing before the tag
                    "j@doe123@gmail.com", "a b c d e f@gmail.com",
                    None, 12345, ["jdoe123@gmail.com"], {"a": 1}):
            self.assertIsNone(gmail.normalise(raw), repr(raw))

    def test_email_key_folds_gmail_and_lowercases_the_rest(self):
        self.assertEqual(gmail.email_key("J.Doe123@GoogleMail.com"), "jdoe123@gmail.com")
        self.assertEqual(gmail.email_key(" Admin@Racco1.gov.PH "), "admin@racco1.gov.ph")
        self.assertIsNone(gmail.email_key(""))
        self.assertIsNone(gmail.email_key(None))


class OneAccountPerInboxTest(TestCase):
    def make(self, email):
        return User.objects.create_user(email=email, username=email, password="x12345678")

    def test_save_derives_the_key_and_keeps_the_address_as_typed(self):
        user = self.make("J.Doe123@gmail.com")
        user.refresh_from_db()
        self.assertEqual(user.email_key, "jdoe123@gmail.com")
        self.assertEqual(user.email, "J.Doe123@gmail.com")

    def test_a_non_gmail_address_is_keyed_by_itself_lowercased(self):
        self.assertEqual(self.make("Admin@Racco1.gov.ph").email_key, "admin@racco1.gov.ph")

    def test_three_spellings_cannot_all_exist(self):
        self.make("jdoe123@gmail.com")
        for other in ("j.doe123@gmail.com", "jdoe123+x@googlemail.com"):
            with self.assertRaises(IntegrityError), transaction.atomic():
                self.make(other)

    def test_changing_the_address_moves_the_key_even_on_a_partial_save(self):
        user = self.make("first123@gmail.com")
        user.email = "second1.23@gmail.com"
        user.save(update_fields=["email"])
        user.refresh_from_db()
        self.assertEqual(user.email_key, "second123@gmail.com")


class BackfillTest(TestCase):
    """Migration 0020, run on rows that already exist."""

    def setUp(self):
        self.migration = importlib.import_module("accounts.migrations.0020_gmail_backfills")

    def test_the_later_of_two_colliding_rows_is_left_without_a_key(self):
        first = User.objects.create_user(email="jdoe123@gmail.com", username="a", password="x12345678")
        second = User.objects.create_user(email="other456@gmail.com", username="b", password="x12345678")
        # Make the second read as the first's inbox, the way an older row would.
        User.objects.filter(pk=second.pk).update(email="j.doe123@gmail.com", email_key=None)
        User.objects.filter(pk=first.pk).update(email_key=None)
        self.migration.fill_keys(apps, None)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.email_key, "jdoe123@gmail.com")
        self.assertIsNone(second.email_key)

    def test_every_existing_psychologist_is_marked_checked_and_others_are_not(self):
        psych_role = Role.objects.create(role_name=Role.PSYCHOLOGIST)
        staff_role = Role.objects.create(role_name=Role.STAFF)
        psych = User.objects.create_user(email="p@t.ph", username="p", password="x12345678",
                                         role=psych_role)
        staff = User.objects.create_user(email="s@t.ph", username="s", password="x12345678",
                                         role=staff_role)
        self.migration.check_existing_psychologists(apps, None)
        psych.refresh_from_db()
        self.assertIsNotNone(psych.profile.license_checked_at)
        self.assertIsNone(psych.profile.license_checked_by)
        self.assertFalse(hasattr(User.objects.get(pk=staff.pk), "profile"))

    def test_it_logs_nothing_for_a_clean_table(self):
        User.objects.create_user(email="a1b2c3@gmail.com", username="a", password="x12345678")
        with mock.patch.object(self.migration.logger, "warning") as warn:
            self.migration.fill_keys(apps, None)
        warn.assert_not_called()
