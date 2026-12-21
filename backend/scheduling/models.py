from datetime import timedelta

from django.conf import settings
from django.db import models

from children.models import Child
from clinical.models import PreAssessment


class AvailabilityBlock(models.Model):
    """A psychologist's bookable window: either a recurring weekday block or a
    one-off dated block. Staff/admin book appointments against these."""
    WEEKDAYS = [(0, "Monday"), (1, "Tuesday"), (2, "Wednesday"),
                (3, "Thursday"), (4, "Friday"), (5, "Saturday"), (6, "Sunday")]

    psychologist = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="availability_blocks")
    weekday = models.PositiveSmallIntegerField(choices=WEEKDAYS, null=True, blank=True)
    date = models.DateField(null=True, blank=True)
    start_time = models.TimeField()
    end_time = models.TimeField()
    capacity = models.PositiveSmallIntegerField(default=1)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tbl_availability_block"
        ordering = ["weekday", "date", "start_time"]

    def covers(self, dt):
        """Does this block cover local datetime `dt`?"""
        if not self.active:
            return False
        d, t = dt.date(), dt.time()
        if self.date is not None and self.date != d:
            return False
        if self.date is None and self.weekday is not None and self.weekday != d.weekday():
            return False
        if self.date is None and self.weekday is None:
            return False
        return self.start_time <= t < self.end_time


class Appointment(models.Model):
    PRE_ASSESSMENT = "pre_assessment"
    SESSION = "session"
    FOLLOW_UP = "follow_up"
    PURPOSE_CHOICES = [
        (PRE_ASSESSMENT, "Pre-Assessment"),
        (SESSION, "Session"),
        (FOLLOW_UP, "Follow-up"),
    ]

    SCHEDULED = "scheduled"
    COMPLETED = "completed"
    NO_SHOW = "no_show"
    CANCELLED = "cancelled"
    STATUS_CHOICES = [(SCHEDULED, "Scheduled"), (COMPLETED, "Completed"),
                      (NO_SHOW, "No-show"), (CANCELLED, "Cancelled")]

    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="appointments")
    psychologist = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="appointments")
    start = models.DateTimeField()
    duration_minutes = models.PositiveSmallIntegerField(default=60)
    purpose = models.CharField(max_length=20, choices=PURPOSE_CHOICES, default=SESSION)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=SCHEDULED)
    pre_assessment = models.ForeignKey(
        PreAssessment, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="appointments")
    notes = models.CharField(max_length=255, blank=True)
    booked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="appointments_booked")
    # What the child's custodian was last TOLD by a booked or moved text (the
    # start that text named, and when it was queued). "Moved" is sent only
    # when the start now differs from this, so a drag that lands back where it
    # began costs nothing, and the day-before reminder skips an appointment
    # the custodian heard about in the last few hours. Written with a queryset
    # update, never save(): they are bookkeeping, not an edit of the booking.
    custodian_told_start = models.DateTimeField(null=True, blank=True)
    custodian_told_at = models.DateTimeField(null=True, blank=True)
    # When the sweep (scheduling/unmarked.py) flagged this session as past its
    # end with nobody having said whether it was held. Written by a queryset
    # update only, as the claim that stops a second notice; a session marked
    # afterwards keeps it, because it is a record of the flag and not a state.
    unmarked_flagged_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tbl_appointment"
        ordering = ["start"]


class Unavailability(models.Model):
    """A range of dates when a psychologist is not seeing children.

    AvailabilityBlock can only express presence, so the only way to say
    somebody was away was to delete the weekday window and add it back
    afterwards - which loses whatever capacity had been tuned and silently
    strands every session already booked into it.

    A date RANGE rather than a weekday, because that is the shape leave
    actually takes: "the 12th to the 16th", not "Tuesdays". Inclusive at both
    ends, which is how anybody writing it down means it.

    Leave, a training day and a court appearance are the same thing to this
    model - somebody is not there - so `reason` is free text rather than a
    choice list nobody would agree on.

    Declaring one never cancels an appointment. Those were agreed with
    somebody, and quietly dropping them as a side effect of recording leave
    would be worse than the gap this closes; the screen warns instead.
    """

    psychologist = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="unavailability")
    starts_on = models.DateField()
    ends_on = models.DateField()
    reason = models.CharField(max_length=140, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="unavailability_declared")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tbl_unavailability"
        ordering = ["starts_on", "id"]

    def covers(self, day):
        return self.starts_on <= day <= self.ends_on


class SessionReminder(models.Model):
    """The record that a psychologist was texted about one day's sessions.

    One row per psychologist per day, and the database's unique constraint is
    what stops a second text. It used to be a cache key, and the cache is the
    default in-memory one - per process - so `manage.py
    send_session_reminders`, a fresh process every run, always found it empty
    and would have texted everybody again; and two overlapping runs could both
    pass a check-then-set.

    A row is claimed before sending and stamped `sent_at` once the gateway
    accepts; a refusal deletes it, so the next run retries. A claim never
    stamped - the process died mid-send - is taken over by a later run once
    it is older than CLAIM_LEASE, rather than read as "already told" forever.
    """

    # Comfortably longer than a send can take (a twenty-second timeout), so
    # a claim this old belongs to a run that is gone, not one still sending.
    CLAIM_LEASE = timedelta(minutes=10)

    psychologist = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="session_reminders")
    day = models.DateField()
    session_count = models.PositiveSmallIntegerField()
    claimed_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "tbl_session_reminder"
        ordering = ["-day", "psychologist_id"]
        constraints = [
            models.UniqueConstraint(fields=["psychologist", "day"],
                                    name="one_session_reminder_per_day"),
        ]


class SwReminder(models.Model):
    """The record that a social worker was emailed tomorrow's sessions for
    their own children (kind `sessions_tomorrow`). One row per social worker
    per day, claimed before the email is built, so a second run the same day
    sends nothing. Unlike SessionReminder there is no lease: an email is queued
    on a thread and nothing here learns whether Brevo took it, so a claim is
    final."""

    social_worker = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="sw_reminders")
    day = models.DateField()
    session_count = models.PositiveSmallIntegerField(default=0)
    claimed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tbl_sw_reminder"
        ordering = ["-day", "social_worker_id"]
        constraints = [
            models.UniqueConstraint(fields=["social_worker", "day"],
                                    name="one_sw_reminder_per_day"),
        ]


class CustodianReminder(models.Model):
    """The record that a child's custodian was texted about one appointment
    (29 Sep 2026). One row per appointment, and the unique constraint is what
    stops a second text - claimed before sending, stamped once the gateway
    accepts, deleted on a refusal, the same as SessionReminder above."""

    appointment = models.OneToOneField(
        "scheduling.Appointment", on_delete=models.CASCADE,
        related_name="custodian_reminder")
    claimed_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "tbl_custodian_reminder"


class CalendarInvite(models.Model):
    """The record that one person was sent a calendar invite for one
    appointment (scheduling/calendar_invite.py, scheduling/session_mail.py).

    One row per (appointment, attendee), and its EXISTENCE is what "already
    sent an invite" means: a psychologist who moves or cancels a session they
    were sent an invite for is mailed an update, because the event in their
    Google Calendar would otherwise stay at the old time; one who never was
    is not, because there is nothing out there to correct.

    `sequence` is RFC 5545's SEQUENCE. A calendar applies an invite only when
    its sequence is higher than the one it holds, so every re-send must go up
    by one. It is bumped when an invite is actually queued and not before, so
    a copy with no mail service set up (the local one) records nothing and an
    opted-out psychologist's counter does not run ahead of what they hold.
    `cancelled` says the last invite sent was a cancellation. `sent_at` is
    stamped on every save, which is every send.

    `uid` is the event's identity in everybody's calendar, STORED so that it
    cannot change: the same string goes to every attendee and in every move
    or cancellation of one appointment (scheduling/session_mail.py draws it
    with the first invite). It used to be worked out from the site's address
    each time, and changing that address would then have given every booked
    session a second event. Empty on a row from before the column; the next
    send writes the value those invites were given into it.
    `db_default` lets a release that predates the column keep inserting rows
    during a deploy.
    """

    appointment = models.ForeignKey(
        Appointment, on_delete=models.CASCADE, related_name="calendar_invites")
    attendee = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="calendar_invites")
    sequence = models.PositiveIntegerField(default=0)
    cancelled = models.BooleanField(default=False)
    uid = models.CharField(max_length=120, blank=True, default="", db_default="")
    sent_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tbl_calendar_invite"
        constraints = [
            models.UniqueConstraint(fields=["appointment", "attendee"],
                                    name="one_calendar_invite_per_attendee"),
        ]

    def __str__(self):
        return f"Invite for appointment {self.appointment_id} to {self.attendee_id}"
