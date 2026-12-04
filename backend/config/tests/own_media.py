"""A media folder that belongs to one test class in one test run.

Why: under `manage.py test --parallel`, Django hands each TestCase class to
whichever worker process is free, so classes from one module run at the same
moment. Modules used to name one fixed media folder and remove it in tearDown,
so one class's tearDown could delete a file another class had just saved,
before the code under test read it (`check_reports` once reported "Text read
from 0 file(s)"). A fixed folder also meant two test runs at the same time
(two sessions, a worker beside a developer) shared it, and the ones under
BASE_DIR wrote into the working copy, which `config.test_runner` exists to
prevent.

`OwnMediaRoot` makes a fresh folder INSIDE the run's own isolated media folder
(the one the runner made), so it is unique per run and per class and is
removed with the run. Put it first in the bases:

    class UploadTest(OwnMediaRoot, TestCase):

`cls.media_root` is the folder as a Path. A test that wants a clean slate
after each test can `shutil.rmtree(self.media_root, ignore_errors=True)`;
FileSystemStorage creates the folder again on the next save.

`override_settings`, never assignment: the assignment sends no
`setting_changed` signal and the storage keeps writing to its cached location.
The override is enabled before `super().setUpClass()` so it is active for
`setUpTestData` and every test, and its cleanup is registered first so a
failure in `super().setUpClass()` still disables it.
"""
import shutil
import tempfile
from pathlib import Path

from django.conf import settings
from django.test import override_settings


class OwnMediaRoot:
    media_root: Path

    @classmethod
    def setUpClass(cls):
        folder = tempfile.mkdtemp(prefix=f"{cls.__name__}-", dir=settings.MEDIA_ROOT)
        cls.media_root = Path(folder)
        override = override_settings(MEDIA_ROOT=folder)
        override.enable()
        # Cleanups run last in, first out: disable the override, then remove.
        cls.addClassCleanup(shutil.rmtree, folder, ignore_errors=True)
        cls.addClassCleanup(override.disable)
        super().setUpClass()
