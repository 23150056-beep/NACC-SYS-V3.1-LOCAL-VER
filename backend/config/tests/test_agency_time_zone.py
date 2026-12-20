"""The browser's agency zone, pinned to the server's.

frontend/src/utils/agencyTime.js carries the zone as one fixed statement,
`export const AGENCY_TIME_ZONE = 'Asia/Manila';`. The zone is a deploy
constant, not an API answer: serving it would leave a window before the answer
arrives in which screens render in the wrong zone. So this test is what keeps
the two copies equal. Like test_cross_stack_roles, the reading is a regex over
one statement shape; if the file changes shape the test fails, on purpose.
"""
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

AGENCY_TIME_JS = Path(__file__).resolve().parents[3] / "frontend" / "src" / "utils" / "agencyTime.js"
PIN = re.compile(r"^export const AGENCY_TIME_ZONE = '([A-Za-z_/]+)';$", re.MULTILINE)


class AgencyTimeZonePinTest(SimpleTestCase):
    def test_the_pin_is_one_statement(self):
        found = PIN.findall(AGENCY_TIME_JS.read_text(encoding="utf-8"))
        self.assertEqual(len(found), 1, "agencyTime.js must hold exactly one AGENCY_TIME_ZONE statement")

    def test_it_equals_the_servers_zone(self):
        found = PIN.findall(AGENCY_TIME_JS.read_text(encoding="utf-8"))
        self.assertEqual(found, [settings.TIME_ZONE])

    def test_the_pin_means_something(self):
        self.assertNotEqual(settings.TIME_ZONE, "UTC")
