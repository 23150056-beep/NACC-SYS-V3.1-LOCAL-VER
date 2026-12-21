"""Why a case is closed, and which reasons the record bears out (28 Sep 2026).

The ISA closes a case for where the child went - reunified, adopted,
transferred: `TerminationRecord.CASE_OUTCOMES`, unchanged. A psychologist
closes one for where the clinical work ended, and each of those reasons is
offered only when the child's record shows it happened. There is no
counseling case stage (removed 2 Nov 2026); the reasons are about sessions on
the calendar and nothing else (renamed from "Counseling ..." on 2 Nov 2026):

- "Sessions completed" needs a session marked completed;
- the two pre-assessment reasons need a completed pre-assessment and no
  session held;
- "Sessions discontinued" needs sessions to have been started;
- a referral elsewhere, and Other, are always open.

The dialog asks `ChildViewSet.closure_reasons` for this list and the terminate
endpoint refuses by the same function, so the two cannot disagree about which
reasons exist. Design:
docs/superpowers/specs/2026-09-28-interview-upload-and-closure-reasons-design.md
"""
from accounts import capabilities
from accounts.models import Role
from children.models import Child, TerminationRecord

SESSIONS_COMPLETED = "Sessions completed"
FAVORABLE_PRE_ASSESSMENT = "Favorable pre-assessment, no sessions needed"
PRE_ASSESSMENT_ONLY = "Pre-assessment only, evaluation completed"
DISCONTINUED = "Sessions discontinued"
REFERRED = "Referred to another specialist or service"
OTHER = "Other"

# What each clinical reason means, for the dialog.
HINTS = {
    SESSIONS_COMPLETED: "Sessions are finished and the goals were met.",
    FAVORABLE_PRE_ASSESSMENT: "The pre-assessment found the child adjusting well; sessions are not needed.",
    PRE_ASSESSMENT_ONLY: "The referral asked for an evaluation, and it is done.",
    DISCONTINUED: "Sessions started but stopped - the child or family stopped attending or declined.",
    REFERRED: "The child needs a psychiatrist, another specialist or another service.",
    OTHER: "Anything else. The closing summary says what.",
}


def record_facts(child):
    """What the record shows about the clinical work, for the reasons below
    and for the dialog to show beside them."""
    from clinical.models import PreAssessment
    from scheduling.models import Appointment

    counseling = Appointment.objects.filter(
        child=child, purpose__in=[Appointment.SESSION, Appointment.FOLLOW_UP])
    held = counseling.filter(status=Appointment.COMPLETED).count()
    return {
        "pre_assessment_completed": PreAssessment.objects.filter(
            child=child, status=PreAssessment.COMPLETED).exists(),
        "sessions_held": held,
        "counseling_started": (held > 0
                               or counseling.exclude(status=Appointment.CANCELLED).exists()),
    }


def _why_not(reason, facts):
    """'' when the record bears the reason out, else what is missing."""
    no_counseling = facts["sessions_held"] == 0
    if reason == SESSIONS_COMPLETED and facts["sessions_held"] == 0:
        return "No session is marked completed on the calendar yet."
    if reason in (FAVORABLE_PRE_ASSESSMENT, PRE_ASSESSMENT_ONLY):
        if not facts["pre_assessment_completed"]:
            return "The pre-assessment is not completed yet."
        if not no_counseling:
            return "Sessions have started on this case - choose a sessions reason."
    if reason == DISCONTINUED and not facts["counseling_started"]:
        return "No session was started on this case."
    return ""


REPORT_REQUIRED_MESSAGE = "Upload the psychological report before closing this case."


def report_on_file(child, user):
    """True when `user` can see at least one psychological report for this
    child - through the same carry-history rule the report endpoints apply
    (accounts.scoping.hide_earlier_history_for, author field "author"), so a
    previous psychologist's report does not count when the history is hidden
    from this one. Never a second copy of that rule."""
    from accounts.scoping import hide_earlier_history_for
    from clinical.models import PsychologicalReport

    if user is None:
        return False
    qs = PsychologicalReport.objects.filter(child=child)
    return hide_earlier_history_for(qs, user, "author").exists()


def report_required(role):
    """Only the psychologist's closure waits on a report (owner, 21 Dec 2026);
    the ISA and the RACC Officer close by outcome without one."""
    return role == Role.PSYCHOLOGIST


def reasons_for(role, child, user=None):
    """The reasons this role chooses from for this child, in order, each with
    whether the record bears it out and why not. For a psychologist `facts`
    also carries `report_on_file` (for `user`)."""
    if role == Role.PSYCHOLOGIST:
        facts = record_facts(child)
        facts["report_on_file"] = report_on_file(child, user)
        return [{"value": r, "hint": HINTS.get(r, ""), "why": _why_not(r, facts),
                 "available": not _why_not(r, facts)}
                for r in TerminationRecord.CLINICAL], facts
    if role in capabilities.OVERSEES_CASEWORK:
        return [{"value": r, "hint": "", "why": "", "available": True}
                for r in TerminationRecord.CASE_OUTCOMES], None
    # A role no branch names is offered nothing.
    return [], None


def refusal(role, child, reason):
    """Why this reason cannot close this case, or None when it can."""
    if role == Role.PSYCHOLOGIST:
        listed = TerminationRecord.CLINICAL
    elif role in capabilities.OVERSEES_CASEWORK:
        listed = TerminationRecord.CASE_OUTCOMES
    else:
        listed = ()
    if reason not in listed:
        return "Select a termination reason."
    if role == Role.PSYCHOLOGIST:
        return _why_not(reason, record_facts(child)) or None
    return None


REFERRAL_DAYS = 365
LOST_RACE_FLAG = "_lost_race"


def check_closure(role, child, data, user=None):
    """Validate a closure request. Returns (cleaned, errors); errors is a
    {field: sentence} dict holding every failing field at once.

    `reasons` is a list; an older caller sending `reason_category` alone is
    read as a list of one. Every reason must pass `refusal()`. Where, who and
    when are required on every closure (owner, 20 Dec 2026). A psychologist's
    closure also needs a report they can see (`report_on_file`, 21 Dec 2026):
    errors["report"]."""
    from datetime import date, timedelta

    from django.utils import timezone

    errors = {}
    raw = data.get("reasons")
    if raw is None or raw == "":
        raw = data.get("reason_category")
    if isinstance(raw, str):
        raw = [raw]
    elif not isinstance(raw, (list, tuple)):
        raw = []
    reasons = list(dict.fromkeys(r.strip() for r in raw if isinstance(r, str) and r.strip()))
    if not reasons:
        errors["reasons"] = "Select at least one termination reason."
    else:
        for r in reasons:
            refused = refusal(role, child, r)
            if refused:
                errors["reasons"] = refused
                break

    if report_required(role) and not report_on_file(child, user):
        errors["report"] = REPORT_REQUIRED_MESSAGE

    cleaned = {"reasons": reasons, "note": (data.get("note") or "").strip()}
    if not cleaned["note"]:
        errors["note"] = "A reason note is required to terminate a case."
    for field, message in (("referral_where", "Say where the child is going next."),
                           ("referral_who", "Say who is receiving them.")):
        value = data.get(field)
        value = value.strip() if isinstance(value, str) else ""
        if not value or len(value) > 200:
            errors[field] = message if not value else "Keep this to 200 characters or fewer."
        cleaned[field] = value

    when = data.get("referral_when")
    parsed = None
    if isinstance(when, str) and len(when.strip()) == 10:
        try:
            parsed = date.fromisoformat(when.strip())
        except ValueError:
            parsed = None
    if parsed is None:
        errors["referral_when"] = "Give the date of the referral or hand-over."
    elif abs((parsed - timezone.localdate()).days) > REFERRAL_DAYS:
        errors["referral_when"] = "That date is more than a year away - check it."
    cleaned["referral_when"] = parsed
    return cleaned, errors


def close(child, *, by, role, data, notify=True):
    """Close a case: the one path the terminate endpoint AND the demo seeder
    use, so a closure can only exist if it passed `check_closure`.

    Returns (record, errors). On errors nothing was changed (a lost race is
    errors with LOST_RACE_FLAG set, which the endpoint answers 409). Creates the
    TerminationRecord, makes the child inactive and terminated, writes the
    Archived activity line (addressed to the assigned psychologist), withdraws
    an open assignment request, marks the pre-assessment outcome closed and,
    when `notify`, emails the record's social worker if somebody else closed it.
    """
    from accounts import email_notifications
    from activity.models import ActivityLog
    from activity.services import log_activity
    from children import assignment
    from clinical import outcome
    from children.lifecycle import CHILD_LIFECYCLE, LOST_RACE
    from django.db import transaction

    cleaned, errors = check_closure(role, child, data, user=by)
    if errors:
        return None, errors
    # The record is made only after the move wins, in the same block, so a
    # double press leaves one record and one set of side effects.
    with transaction.atomic():
        moved = CHILD_LIFECYCLE.move(
            child, Child.INACTIVE, extra={"case_status": Child.STAGE_TERMINATED})
        if moved:
            record = TerminationRecord.objects.create(
                child=child, terminated_by=by,
                reason_category=cleaned["reasons"][0], reasons=cleaned["reasons"],
                referral_where=cleaned["referral_where"], referral_who=cleaned["referral_who"],
                referral_when=cleaned["referral_when"], note=cleaned["note"])
    if not moved:
        return None, {"detail": LOST_RACE, LOST_RACE_FLAG: True}
    log_activity(
        by, ActivityLog.ARCHIVED, ActivityLog.RECORD,
        entity_type="Child", entity_label=getattr(child, "fullname", ""),
        entity_id=child.id, recipient=child.assigned_psychologist)
    # A closed case has nobody left to ask.
    assignment.withdraw_pending(child, by=by)
    # The pre-assessment it followed reads "closed" (clinical/outcome.py).
    outcome.record_closed(child, by)
    # The record's social worker is told when someone else closes it.
    sw = child.social_worker
    if notify and sw is not None and sw.pk != by.pk and sw.status == sw.ACTIVE:
        email_notifications.case_closed(child, sw, by=by, on=record.date)
    return record, {}
