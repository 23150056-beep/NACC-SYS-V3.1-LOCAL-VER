"""Deterministic care-gap alerts (AI feature A4 — no LLM, free, reliable).

Each rule is a plain queryset/date check. Every alert names the child and the
gap so the dashboard list is directly actionable.

Two rule sets since 3 Oct 2026, because a gap is only worth listing for
somebody who can close it. `compute_alerts` is the clinical set (the
psychologist's, and the ISA's agency-wide); `compute_staff_alerts` is a social
worker's. `alerts_for` picks between them by role, and the Dashboard card and
the assistant's list_care_gaps both go through it, so they name the same
children.
"""
from datetime import timedelta

from django.db.models import Count, prefetch_related_objects
from django.utils import timezone

from accounts import capabilities
from accounts.models import Role
from accounts.scoping import role_of
from children.models import AssignmentRequest, Child, live_open_pre_assessments
from clinical.models import (CaseReferral, ConsentRecord, OpinionnaireInvite,
                             PreAssessment, PsychologicalReport, SelfReportFlag)
from clinical.survey_lifecycle import INVITE_DAYS
from scheduling.models import Appointment
from scheduling.unmarked import GRACE

# Thresholds — confirm with RACCO I; kept here so they are easy to tune.
FOLLOW_UP_OVERDUE_DAYS = 30      # no completed session in this long
PRE_ASSESSMENT_LAG_DAYS = 14     # intake without a completed pre-assessment
REPORT_LAG_DAYS = 14             # completed pre-assessment without a report
SURVEY_UNANSWERED_DAYS = INVITE_DAYS   # a link sent and not answered this long; it expires then too
ASSIGNMENT_ANSWER_DAYS = 7       # a psychologist asked and silent this long

SEVERITY_RANK = {"danger": 0, "warning": 1, "info": 2}


def _alert(child, gap_type, message, severity="warning"):
    return {
        "type": gap_type, "severity": severity,
        "child_id": child.id, "child_name": child.fullname,
        "message": message,
    }


def _unreviewed_flags(ids):
    """Children with an unacknowledged self-report flag. Reads persisted rows —
    no text analysis happens here, because this runs on every page load."""
    return dict(SelfReportFlag.objects
                .filter(child_id__in=ids, reviewed_at__isnull=True)
                .values_list("child_id")
                .annotate(n=Count("id")))


def _self_report_gap(child, waiting):
    # The child said something worth reading. This asserts nothing
    # about the case notes — they are never read — only that her own
    # words are waiting. The message deliberately does not quote her:
    # her words belong on her page beside the notes, not in a caseload
    # list that gets skimmed.
    return _alert(child, "self_report_concern",
                  f"{waiting} self-report answer{'s' if waiting > 1 else ''} "
                  f"awaiting review.", "danger")


def _booking_state(ids, now):
    """(start of each child's latest completed session, children with a session
    still to come) — what the two booking rules read."""
    last_completed_appt = {}
    has_upcoming = set()
    for child_id, status, start in (Appointment.objects.filter(child_id__in=ids)
                                    .order_by("start")
                                    .values_list("child_id", "status", "start")):
        if status == Appointment.COMPLETED:
            last_completed_appt[child_id] = start
        if status == Appointment.SCHEDULED and start >= now:
            has_upcoming.add(child_id)
    return last_completed_appt, has_upcoming


def _booking_gaps(child, last_completed_appt, has_upcoming, now):
    """The two booking rules, shared by both rule sets: a psychologist sees them
    for their children and a social worker, whose job the booking is, for theirs."""
    gaps = []
    # Overdue follow-up: last completed session too long ago.
    last = last_completed_appt.get(child.id)
    if last and (now - last).days > FOLLOW_UP_OVERDUE_DAYS and child.id not in has_upcoming:
        gaps.append(_alert(child, "follow_up_overdue",
                           f"Last completed session over {FOLLOW_UP_OVERDUE_DAYS} days ago."))
    # Active child with no upcoming appointment at all.
    if child.id not in has_upcoming:
        gaps.append(_alert(child, "no_upcoming_appointment",
                           "Active case with no upcoming appointment.", "info"))
    return gaps


def _unmarked_gap(child, rows):
    """`rows` are (start, duration_minutes) of this child's unmarked sessions.
    One gap per child, the count and the oldest date, never repeated per
    session. It goes when the sessions are marked."""
    oldest = min(start for start, _ in rows)
    day = timezone.localtime(oldest)
    n = len(rows)
    return _alert(child, "session_unmarked",
                  f"{n} session{'s' if n > 1 else ''} not marked as held or missed, "
                  f"the oldest on {day:%b} {day.day}.")


def _unmarked_state(ids, now):
    """child id -> [(start, duration)] of sessions still 'scheduled' whose end
    plus the grace has passed (the rule in scheduling/unmarked.py)."""
    rows = {}
    for child_id, start, minutes in (Appointment.objects
                                     .filter(child_id__in=ids,
                                             status=Appointment.SCHEDULED,
                                             start__lte=now - GRACE)
                                     .values_list("child_id", "start", "duration_minutes")):
        if start + timedelta(minutes=minutes) + GRACE <= now:
            rows.setdefault(child_id, []).append((start, minutes))
    return rows


def _repeated_no_show(ids, now):
    """Children whose last two past, non-cancelled sessions were both no-shows."""
    recent = {}
    for child_id, status in (Appointment.objects
                             .filter(child_id__in=ids, start__lte=now)
                             .exclude(status=Appointment.CANCELLED)
                             .order_by("child_id", "-start", "-id")
                             .values_list("child_id", "status")):
        seen = recent.setdefault(child_id, [])
        if len(seen) < 2:
            seen.append(status)
    return {c for c, seen in recent.items()
            if seen == [Appointment.NO_SHOW, Appointment.NO_SHOW]}


def _sorted(alerts):
    alerts.sort(key=lambda a: (SEVERITY_RANK.get(a["severity"], 3), a["child_name"]))
    return alerts


def compute_alerts(children_qs, active_children=None, *, sessions=False):
    """Compute care-gap alerts for the given (already role-scoped) children.

    `active_children` is the caller's own list of the same active rows with
    every pre-assessment prefetched into `pre_assessments`; given, the rows
    are not read a second time.

    `sessions` adds the unmarked-session gap, which is the psychologist's: the
    ISA reads this same list agency-wide and does not get it (20 Dec 2026)."""
    today = timezone.localdate()
    now = timezone.now()
    children = (active_children if active_children is not None
                else list(children_qs.filter(status=Child.ACTIVE)
                          .prefetch_related("pre_assessments")))
    ids = [c.id for c in children]

    last_completed_appt, has_upcoming = _booking_state(ids, now)

    signed_consent = set(ConsentRecord.objects.filter(
        child_id__in=ids, status=ConsentRecord.SIGNED).values_list("child_id", flat=True))
    has_report = set(PsychologicalReport.objects.filter(
        child_id__in=ids).values_list("child_id", flat=True))

    flagged = _unreviewed_flags(ids)
    unmarked = _unmarked_state(ids, now) if sessions else {}

    alerts = []

    def add(child, gap_type, message, severity="warning"):
        alerts.append(_alert(child, gap_type, message, severity))

    for c in children:
        pas = list(c.pre_assessments.all())
        completed_pas = [p for p in pas if p.status == PreAssessment.COMPLETED]
        # An open row older than the newest completed one is abandoned.
        open_pas = live_open_pre_assessments(pas)

        # 1. Consent missing on an open pre-assessment (no signed consent on file).
        if open_pas and c.id not in signed_consent:
            add(c, "consent_missing",
                "Pre-assessment in progress without a signed consent.", "danger")

        # 2. No completed pre-assessment too long after intake.
        if not completed_pas and c.created_at and \
                (today - c.created_at.date()).days > PRE_ASSESSMENT_LAG_DAYS:
            add(c, "pre_assessment_overdue",
                f"No completed pre-assessment {PRE_ASSESSMENT_LAG_DAYS}+ days after intake.")

        # 3. No report uploaded after a completed pre-assessment.
        if completed_pas and c.id not in has_report:
            oldest = min(p.completed_at or now for p in completed_pas)
            if (now - oldest).days > REPORT_LAG_DAYS:
                add(c, "report_missing",
                    "Completed pre-assessment but no psychological report uploaded.")

        # 4 and 5. Overdue follow-up, and no upcoming appointment at all.
        alerts.extend(_booking_gaps(c, last_completed_appt, has_upcoming, now))

        # 6. The child said something worth reading.
        waiting = flagged.get(c.id)
        if waiting:
            alerts.append(_self_report_gap(c, waiting))

        # 7. Sessions that ended and nobody marked.
        if c.id in unmarked:
            alerts.append(_unmarked_gap(c, unmarked[c.id]))

    return _sorted(alerts)


def compute_staff_alerts(children_qs, active_children=None):
    """A social worker's gaps, over their own (already scoped) records.

    These are what stops a case moving that is theirs to close. They cannot
    start a pre-assessment or upload a psychological report, so those two
    rules are not here; booking is their job, so the booking rules are.
    docs/superpowers/specs/2026-09-27-assistant-role-access-design.md, next
    step 2.
    """
    now = timezone.now()
    children = (active_children if active_children is not None
                else list(children_qs.filter(status=Child.ACTIVE)))
    ids = [c.id for c in children]

    has_referral = set(CaseReferral.objects.filter(
        child_id__in=ids).values_list("child_id", flat=True))
    # Child.needs_consent reads these two relations; fetched once for the
    # list (a no-op for rows the caller already prefetched).
    prefetch_related_objects(children, "consents", "pre_assessments")
    asked_at = dict(AssignmentRequest.objects.filter(
        child_id__in=ids, status=AssignmentRequest.PENDING
    ).values_list("child_id", "created_at"))
    # Values only, so the answers JSON is never loaded: this runs on every app load.
    latest_survey = {}
    for child_id, state, sent in (OpinionnaireInvite.objects.filter(child_id__in=ids)
                                  .order_by("created_at", "id")
                                  .values_list("child_id", "status", "created_at")):
        latest_survey[child_id] = (state, sent)   # oldest first, so the newest stays
    last_completed_appt, has_upcoming = _booking_state(ids, now)
    flagged = _unreviewed_flags(ids)
    unmarked = _unmarked_state(ids, now)
    missed_twice = _repeated_no_show(ids, now)

    alerts = []
    for c in children:
        if c.id not in has_referral:
            alerts.append(_alert(
                c, "no_case_referral",
                "No case referral on file, so no session can be booked.", "danger"))

        # A pending request is the social worker's job done, and the Records
        # row already says "Awaiting X". It becomes a gap again only when it
        # has gone unanswered for a week, because a psychologist who never
        # answers is the one way a child can sit unassigned for good (a
        # decline needs a reason and reappears here at once).
        if c.assigned_psychologist_id is None:
            asked = asked_at.get(c.id)
            if asked is None:
                alerts.append(_alert(
                    c, "no_psychologist",
                    "No psychologist yet, and nobody is being asked."))
            elif (now - asked).days >= ASSIGNMENT_ANSWER_DAYS:
                alerts.append(_alert(
                    c, "no_psychologist",
                    f"No psychologist yet. One was asked {ASSIGNMENT_ANSWER_DAYS}+ "
                    f"days ago and has not answered."))

        # A child with a completed pre-assessment is skipped: completing one
        # required a signed consent (PreAssessmentViewSet.complete).
        if c.needs_consent():
            alerts.append(_alert(c, "no_signed_consent", "No signed consent on file."))

        # Booking is a social worker's job, so they keep the two booking rules
        # exactly as the psychologist's list has them.
        alerts.extend(_booking_gaps(c, last_completed_appt, has_upcoming, now))

        # Only the newest survey link counts: a newer one, open or answered,
        # supersedes an old unanswered one.
        survey = latest_survey.get(c.id)
        if survey and survey[0] != OpinionnaireInvite.SUBMITTED \
                and (now - survey[1]).days >= SURVEY_UNANSWERED_DAYS:
            alerts.append(_alert(
                c, "survey_unanswered",
                f"Survey link not answered after {SURVEY_UNANSWERED_DAYS} days.", "info"))

        # Kept because they are the child's own words, not a psychologist's
        # process. A social worker can acknowledge them
        # (SelfReportFlagViewSet.acknowledge), and they are danger severity.
        waiting = flagged.get(c.id)
        if waiting:
            alerts.append(_self_report_gap(c, waiting))

        # What happened at the sessions: ones nobody marked, and a child who
        # has now missed two in a row, which is theirs to follow up.
        if c.id in unmarked:
            alerts.append(_unmarked_gap(c, unmarked[c.id]))
        if c.id in missed_twice:
            alerts.append(_alert(c, "repeated_no_show",
                                 "The last two sessions were both missed.", "danger"))

    return _sorted(alerts)


def alerts_for(request, children_qs, active_children=None):
    """The care gaps for whoever is asking, over children already scoped to them.

    The Dashboard's card and the assistant's list_care_gaps both call this, so
    they name the same children. A psychologist keeps the clinical rules and the
    ISA keeps them agency-wide; a role no branch names gets [].

    `active_children` lets a caller that already holds the active rows hand
    them over. It is used for a social worker (the rules read no
    pre-assessment) and for the ISA, whose prefetch is the whole set; a
    psychologist's own prefetch hides a colleague's history, which these
    rules must still see, so theirs is read again.
    """
    role = role_of(request)
    if role in capabilities.SOCIAL_WORK:
        return compute_staff_alerts(children_qs, active_children)
    if role == Role.PSYCHOLOGIST:
        return compute_alerts(children_qs, None, sessions=True)
    if role in capabilities.SEES_EVERY_RECORD:
        return compute_alerts(children_qs, active_children)
    # A role no branch names has no care gaps to act on.
    return []
