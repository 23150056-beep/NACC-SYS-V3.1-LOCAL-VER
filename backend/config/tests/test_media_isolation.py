"""A test run must not write into the developer's media directory.

Django isolates the database for a test run and does NOT isolate file
storage. `MEDIA_ROOT` stays pointed at `backend/media`, so every test that
saves a FileField writes a real file there and nothing ever removes it.

Found by counting: 1,527 files under `media/case-referrals` for 42 rows —
1,485 orphans, every one of them left by a test. It ran for months because
the directory is gitignored, so the growth was invisible to `git status`, and
because a leak is not a failure: nothing goes red, the disk just fills.

Six test modules had already noticed and each made its own temporary
directory with `override_settings`. None of them cleaned it up, and the
modules that write the most files — the referral seeders — were never among
them. A guard applied per file is a guard somebody forgets, so this is done
once for the whole run in `config.test_runner`.
"""
import re
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import SimpleTestCase, TestCase

REPO_MEDIA = Path(settings.BASE_DIR) / "media"


class MediaRootIsIsolatedTest(SimpleTestCase):
    def test_it_is_not_the_working_copys_media_directory(self):
        self.assertNotEqual(REPO_MEDIA.resolve(),
                            Path(settings.MEDIA_ROOT).resolve())

    def test_a_saved_file_lands_outside_the_working_copy(self):
        name = default_storage.save("isolation-probe.txt", ContentFile(b"probe"))
        try:
            written = Path(default_storage.path(name)).resolve()
            self.assertFalse(
                written.is_relative_to(REPO_MEDIA.resolve()),
                f"a test wrote into the repository: {written}")
        finally:
            default_storage.delete(name)


class TheReferralSeederWritesOutsideTheWorkingCopyTest(TestCase):
    """The specific path that leaked, kept honest by going through it."""

    def test_seeded_referrals_do_not_land_in_the_repository(self):
        from accounts.models import Role
        from children.models import Child
        from clinical import demo_referrals
        from clinical.models import CaseReferral
        from django.contrib.auth import get_user_model

        psy = get_user_model().objects.create_user(
            email="p@racco1.gov.ph", username="p", password="pass1234",
            role=Role.objects.create(role_name=Role.PSYCHOLOGIST))
        child = Child.objects.create(fullname="Ana Lopez", assigned_psychologist=psy)
        demo_referrals.install_referrals([child])

        written = Path(CaseReferral.objects.get(child=child).file.path).resolve()
        self.assertFalse(
            written.is_relative_to(REPO_MEDIA.resolve()),
            f"the seeder wrote into the repository: {written}")


BACKEND = Path(settings.BASE_DIR)
# Where a test class's media folder may be chosen: the helper, and this file
# (whose patterns would match themselves). The runner lives outside tests/.
CHOOSES_MEDIA = {"own_media.py", "test_media_isolation.py"}
SETS_MEDIA_ROOT = re.compile(r"MEDIA_ROOT\s*=(?!=)")
FIXED_MEDIA_NAME = re.compile(
    r"test-media|/tmp/[\w./-]*media|gettempdir\(\)\)?\s*/\s*[\"'][\w-]*media")


def _test_modules():
    for path in sorted(BACKEND.glob("*/tests/*.py")):
        rel = path.relative_to(BACKEND)
        if any(part in (".venv", "venv", "node_modules") for part in rel.parts):
            continue
        if path.name in CHOOSES_MEDIA:
            continue
        yield path, rel


class NoTestChoosesItsOwnMediaFolderTest(SimpleTestCase):
    """A fixed media folder is shared by every class that names it and by
    every test run at the same moment: parallel workers delete each other's
    files, and one under BASE_DIR writes into the working copy. A test class
    takes `OwnMediaRoot` (config/tests/own_media.py) instead."""

    def test_only_the_helper_sets_media_root(self):
        found = []
        for path, rel in _test_modules():
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                code = line.split("#", 1)[0]
                if SETS_MEDIA_ROOT.search(code):
                    found.append(f"{rel}:{number}: sets MEDIA_ROOT: {line.strip()}")
                elif FIXED_MEDIA_NAME.search(code):
                    found.append(f"{rel}:{number}: hard-coded media folder: {line.strip()}")
        self.assertEqual(
            [], found,
            "Use OwnMediaRoot from config.tests.own_media instead of naming a media folder.")
