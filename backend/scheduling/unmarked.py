"""Sessions nobody marked (owner's decision, 20 Dec 2026).

A session is UNMARKED when it is still "scheduled" and its end plus a grace of
`GRACE` has passed. It is never marked for anybody: a no-show is the
psychologist's word about something that happened, so the system only FLAGS it,
and tells the people on the case - the psychologist and the child's social
worker - once. The ISA and the custodian are not told (the custodian already
gets the same-day "missed" text when a no-show is marked).

`flag_unmarked_sessions` is the one sweep, run from the activity feed's
once-a-minute hook, from `send_session_reminders` and from
`manage.py flag_unmarked_sessions`. It is safe to run any number of times: each
appointment is claimed by one conditional UPDATE of `unmarked_flagged_at`, so
whoever wins notifies and nobody else does.
"""
import logging
from datetime import timedelta

from django.utils import timezone

from activity.models import ActivityLog
from activity.services import log_activity
from scheduling.models import Appointment
from scheduling.visibility import case_ref

logger = logging.getLogger(__name__)

# How long after a session ends before it counts as unmarked.
GRACE = timedelta(minutes=30)
# A session that ended longer ago than this is flagged but nobody is told: the
# demo data has months of past sessions, and a real backlog is not news.
NOTIFY_WITHIN = timedelta(hours=48)


def is_unmarked(appointment, now=None):
    """The rule for one appointment, which the calendar screen mirrors."""
    now = now or timezone.now()
    return (appointment.status == Appointment.SCHEDULED
            and appointment.start + timedelta(minutes=appointment.duration_minutes) + GRACE <= now)


def _candidates(now):
    """Scheduled sessions that STARTED at least the grace ago: a superset of the
    unmarked ones, narrowed in Python by `is_unmarked`. The end is start plus a
    per-row length, and arithmetic of an integer column on a duration is not
    portable across the databases this runs on."""
    return Appointment.objects.filter(status=Appointment.SCHEDULED,
                                      start__lte=now - GRACE)


def _sentence(appointment, tail):
    from accounts.sms_notifications import custodian_when
    return (f"Session on {custodian_when(appointment.start)} for case "
            f"{case_ref(appointment.child_id)} {tail}")


def _tell(appointment):
    """The bell line and the email for each of the two people on the case.
    Never raises."""
    from accounts import email_notifications
    try:
        psychologist = appointment.psychologist
        worker = appointment.child.social_worker
        told = psychologist is not None and psychologist.is_active
        if told:
            log_activity(None, ActivityLog.FLAGGED, ActivityLog.RECORD,
                         entity_type="Appointment", entity_id=appointment.pk,
                         entity_label=_sentence(appointment,
                                                "is not marked - was it held?"),
                         recipient=psychologist)
        if worker is not None and worker.is_active and worker.pk != getattr(
                psychologist, "pk", None):
            log_activity(None, ActivityLog.FLAGGED, ActivityLog.RECORD,
                         entity_type="Appointment", entity_id=appointment.pk,
                         entity_label=_sentence(appointment, "is not marked yet"),
                         recipient=worker,
                         # A second line about the same session: the ISA's and
                         # the Officer's streams show the psychologist's only.
                         kind=ActivityLog.KIND_HOLDER_COPY if told else "")
        email_notifications.session_unmarked(appointment)
    except Exception:                                            # noqa: BLE001
        logger.exception("Could not tell anyone about an unmarked session")


def flag_unmarked_sessions(now=None, *, dry_run=False):
    """Flag every unmarked session not flagged yet, and tell the people on the
    case about those that ended within the last 48 hours. Returns
    {"flagged": n, "notified": n}; a dry run counts and changes nothing.
    Never raises."""
    result = {"flagged": 0, "notified": 0}
    try:
        now = now or timezone.now()
        old, recent = [], []
        for pk, start, minutes in (_candidates(now)
                                   .filter(unmarked_flagged_at__isnull=True)
                                   .values_list("pk", "start", "duration_minutes")):
            ended = start + timedelta(minutes=minutes)
            if ended + GRACE > now:
                continue
            (recent if ended >= now - NOTIFY_WITHIN else old).append(pk)
        if dry_run:
            result["flagged"], result["notified"] = len(old) + len(recent), len(recent)
            return result
        # The old backlog: flagged, nobody told.
        for i in range(0, len(old), 500):
            result["flagged"] += Appointment.objects.filter(
                pk__in=old[i:i + 500], status=Appointment.SCHEDULED,
                unmarked_flagged_at__isnull=True,
            ).update(unmarked_flagged_at=now)
        for appointment in (Appointment.objects.filter(pk__in=recent)
                            .select_related("child", "child__social_worker", "psychologist")
                            .order_by("start", "pk")):
            # The claim: a conditional UPDATE, so two sweeps never tell twice.
            if not Appointment.objects.filter(
                    pk=appointment.pk, status=Appointment.SCHEDULED,
                    unmarked_flagged_at__isnull=True,
            ).update(unmarked_flagged_at=now):
                continue
            result["flagged"] += 1
            result["notified"] += 1
            _tell(appointment)
    except Exception:                                            # noqa: BLE001
        logger.exception("Could not look for unmarked sessions")
    return result
