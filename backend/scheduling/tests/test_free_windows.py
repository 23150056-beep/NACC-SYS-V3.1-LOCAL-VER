"""The assistant's open windows: only what the booking rule would accept."""
from datetime import date, datetime, time, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from accounts.models import Role
from children.models import Child
from scheduling import booking
from scheduling.availability import free_windows
from scheduling.models import Appointment, AvailabilityBlock, Unavailability

WEDNESDAY = date(2026, 10, 7)


class FreeWindowsTest(TestCase):
    def setUp(self):
        clock = patch("django.utils.timezone.now", return_value=timezone.make_aware(
            datetime.combine(WEDNESDAY, time(10, 0))))
        clock.start()
        self.addCleanup(clock.stop)
        role = Role.objects.create(role_name=Role.PSYCHOLOGIST)
        self.psy = get_user_model().objects.create_user(
            email="p@racco1.gov.ph", username="p", password="pass1234", role=role)
        self.child = Child.objects.create(fullname="Maria Santos")

    def _block(self, start, end, capacity=2, **when):
        return AvailabilityBlock.objects.create(
            psychologist=self.psy, start_time=start, end_time=end,
            capacity=capacity, **(when or {"date": WEDNESDAY}))

    def _session(self, at, day=WEDNESDAY, minutes=60):
        Appointment.objects.create(
            child=self.child, psychologist=self.psy, duration_minutes=minutes,
            start=timezone.make_aware(datetime.combine(day, at)))

    def _week(self):
        return free_windows(self.psy, WEDNESDAY, WEDNESDAY + timedelta(days=7))

    def test_no_day_of_a_leave_is_offered(self):
        for weekday in range(7):
            self._block(time(13), time(17), weekday=weekday)
        first, last = WEDNESDAY + timedelta(days=1), WEDNESDAY + timedelta(days=3)
        Unavailability.objects.create(psychologist=self.psy, starts_on=first, ends_on=last)
        days = {w["date"] for w in self._week()}
        for offset in (1, 2, 3):
            self.assertNotIn((WEDNESDAY + timedelta(days=offset)).isoformat(), days)
        self.assertIn(WEDNESDAY.isoformat(), days)
        self.assertIn((WEDNESDAY + timedelta(days=4)).isoformat(), days)

    def test_a_window_filled_from_outside_is_not_offered(self):
        self._block(time(13), time(14))
        self._session(time(12, 30))          # not counted in it, but in the way
        self.assertEqual([], self._week())

    def test_a_window_begun_today_needs_a_start_still_ahead(self):
        self._block(time(8), time(10, 30))   # no hour left to book
        self._block(time(9), time(12), capacity=3)
        self.assertEqual(["09:00"], [w["start"] for w in self._week()])

    def test_the_shape_and_places_left(self):
        self._block(time(13), time(17), capacity=3)
        self._session(time(13))
        self.assertEqual(
            [{"date": "2026-10-07", "weekday": "Wednesday", "start": "13:00",
              "end": "17:00", "remaining": 2}], self._week())

    def test_every_window_offered_can_be_booked(self):
        for weekday in range(7):
            self._block(time(8), time(9, 30), capacity=1, weekday=weekday)
            self._block(time(13), time(13, 30), weekday=weekday)    # too short
            self._block(time(14), time(16), weekday=weekday)
        self._session(time(8), day=WEDNESDAY + timedelta(days=1))
        self._session(time(13, 30), day=WEDNESDAY + timedelta(days=2), minutes=180)
        offered = self._week()
        self.assertTrue(offered)
        for window in offered:
            slots = booking.bookable_slots(
                self.psy, None, date.fromisoformat(window["date"]))
            self.assertTrue(
                any(window["start"] <= s["start"] < window["end"] for s in slots), window)

    def test_queries_do_not_grow_with_windows_or_days(self):
        self._block(time(13), time(17), weekday=2)
        with self.assertNumQueries(3):
            free_windows(self.psy, WEDNESDAY, WEDNESDAY + timedelta(days=1))
        for weekday in range(7):
            self._block(time(8), time(12), weekday=weekday)
        with self.assertNumQueries(3):
            free_windows(self.psy, WEDNESDAY, WEDNESDAY + timedelta(days=30))
