"""Assigning is asking (owner's request, 28 Sep 2026).

Picking a psychologist on a record no longer puts the child in their records.
It writes an AssignmentRequest, and `Child.assigned_psychologist` changes
only when the psychologist accepts. Every scoping rule reads that one field
(accounts/scoping.py), so leaving it untouched until then is the whole of
"not added to their records": a pending child is absent from their Records,
Monitoring, calendar and assistant without any of those learning a new rule.

Every change of state is a conditional UPDATE on status='pending', so a
request answered in one tab and withdrawn in another is settled once, and the
second caller is told what happened rather than overwriting it.

Design: docs/superpowers/specs/2026-09-28-assignment-acceptance-design.md
"""
from django.db import transaction
from django.utils import timezone

from accounts import email_notifications, verification
from accounts.display import display_name
from accounts.models import Role
from accounts.sms_notifications import notify_case_answer, notify_new_assignment
from activity.models import ActivityLog
from activity.services import log_activity
from children.models import AssignmentRequest, Child

PENDING = AssignmentRequest.PENDING

# Long enough for a real reason, short enough that it is not a case note.
REASON_MAX = 1000

DEFAULT_PREFERRED_MINUTES = 60


class AssignmentError(Exception):
    """A refusal the API passes on as-is: `status` 400, 403 or 409."""

    def __init__(self, message, status=400, field="detail"):
        super().__init__(message)
        self.message = message
        self.status = status
        self.field = field


def is_active_psychologist(user):
    return (user is not None and user.is_active
            and getattr(getattr(user, "role", None), "role_name", None) == Role.PSYCHOLOGIST)


def pending_for(child):
    return child.assignment_requests.filter(status=PENDING).first()


def _log(actor, action, req, recipient, *, kind="", lines=None):
    """Write the activity line, or, given a list, add it to the list for the
    caller to insert in one go (a caseload move writes up to a thousand)."""
    if lines is None:
        log_activity(actor, action, ActivityLog.RECORD,
                     entity_type="Assignment", entity_label=req.child.fullname,
                     entity_id=req.child_id, recipient=recipient, kind=kind)
        return
    lines.append(ActivityLog(
        actor=actor, recipient=recipient,
        actor_label=display_name(actor, "System")[:_LABEL_MAX["actor_label"]],
        action=action, category=ActivityLog.RECORD, entity_type="Assignment",
        entity_label=(req.child.fullname or "")[:_LABEL_MAX["entity_label"]],
        entity_id=req.child_id, kind=kind))


_LABEL_MAX = {name: ActivityLog._meta.get_field(name).max_length
              for name in ("actor_label", "entity_label")}
_NOT_READ = object()


def _record_holder(req):
    """Who hears the answer: the social worker whose record it is, or
    whoever asked where the record has none yet."""
    return req.child.social_worker or req.requested_by


UNSET = object()


def request_assignment(child, psychologist, *, by, carry_history=None, quiet=False,
                       current=_NOT_READ, lines=None, offerable_checked=False,
                       preferred_start=UNSET, preferred_duration=None):
    """Ask `psychologist` to take `child`, and tell them.

    Returns the open request, or None when there is nothing to ask: the
    psychologist already holds the child, which also settles any question
    left open about somebody else. Asking a second psychologist withdraws the
    first request - one question per child at a time.

    `carry_history` None means "not said": a new request carries the history
    (the model's default), and an open one keeps the choice it was made with.

    `quiet` leaves out this child's own email and text. Moving a whole caseload
    (children/caseload.py) asks about many children at once and sends the
    psychologist one email and one text for all of them; everything else here
    - the activity line, withdrawing another open request - is unchanged,
    except that a quiet line is written as `KIND_MOVE_DETAIL`: the audit trail
    keeps it, the feeds leave it out (activity/views.py), so a caseload of a
    thousand does not fill every bell.

    A caller doing many at once also passes what it already read, so nothing is
    read twice: `current` (the child's open request, or None), `lines` (a list
    that collects the activity lines instead of inserting each) and
    `offerable_checked` (the psychologist was just checked).
    `preferred_start` (UNSET = not said) is a wish for the first session. It is
    stored only on a request this call creates, except that asking the same
    pending psychologist again updates it (None clears it). It books nothing.
    """
    if psychologist.pk == child.assigned_psychologist_id:
        withdraw_pending(child, by=by)
        return None
    if current is _NOT_READ:
        current = pending_for(child)
    kind = ActivityLog.KIND_MOVE_DETAIL if quiet else ""
    if current is not None and current.psychologist_id == psychologist.pk:
        if carry_history is not None and current.carry_history != carry_history:
            current.carry_history = carry_history
            current.save(update_fields=["carry_history"])
        if preferred_start is not UNSET:
            current.preferred_start = preferred_start
            current.preferred_duration = (
                (preferred_duration or DEFAULT_PREFERRED_MINUTES)
                if preferred_start is not None else None)
            current.save(update_fields=["preferred_start", "preferred_duration"])
        return current
    if not offerable_checked and not verification.is_offerable_psychologist(psychologist):
        raise AssignmentError(verification.NOT_VERIFIED, field="psychologist")
    if current is not None:
        withdraw(current, by=by, kind=kind, lines=lines)
    req = AssignmentRequest.objects.create(
        child=child, psychologist=psychologist, requested_by=by,
        previous_psychologist_id=child.assigned_psychologist_id,
        carry_history=True if carry_history is None else carry_history,
        preferred_start=None if preferred_start is UNSET else preferred_start,
        preferred_duration=((preferred_duration or DEFAULT_PREFERRED_MINUTES)
                            if preferred_start not in (UNSET, None) else None))
    _log(by, ActivityLog.REQUESTED, req, psychologist, kind=kind, lines=lines)
    # An email and a text, each saying there is a question to answer. Neither
    # carries the child's name.
    if not quiet:
        extra = {"preferred_start": req.preferred_start} if req.preferred_start else {}
        email_notifications.case_request(child, psychologist, by=by, **extra)
        notify_new_assignment(child, psychologist)
    return req


def _settle(req, status, by, **fields):
    """Move a pending request to `status`, once. False when somebody else
    got there first."""
    return bool(AssignmentRequest.objects
                .filter(pk=req.pk, status=PENDING)
                .update(status=status, decided_at=timezone.now(),
                        decided_by=by, **fields))


def _already(req):
    req.refresh_from_db()
    who = display_name(req.decided_by) if req.decided_by else ""
    verb = {AssignmentRequest.ACCEPTED: "accepted",
            AssignmentRequest.DECLINED: "declined",
            AssignmentRequest.WITHDRAWN: "withdrawn"}.get(req.status, req.status)
    return AssignmentError(
        f"This request was already {verb}{f' by {who}' if who else ''}.", status=409)


def accept(req, *, by):
    """The psychologist takes the child: from here on it is in their records."""
    with transaction.atomic():
        child = Child.objects.select_for_update().get(pk=req.child_id)
        if child.status == Child.INACTIVE:
            raise AssignmentError(
                "This case was closed after you were asked, so there is nothing "
                "to accept.", status=409)
        if not _settle(req, AssignmentRequest.ACCEPTED, by):
            raise _already(req)
        child.assigned_psychologist = req.psychologist
        child.assignee_sees_history = req.carry_history
        child.save(update_fields=["assigned_psychologist", "assignee_sees_history",
                                  "updated_at"])
    req.refresh_from_db()
    # One row. A social worker's feed already carries every Assignment event
    # on their own records (activity/views.py), so the recipient only matters
    # to a psychologist - and on a transfer that is the one who held the
    # child, who would otherwise lose them with nothing said. A second row
    # for them showed the social worker the same acceptance twice.
    moved_from = (req.previous_psychologist
                  if req.previous_psychologist_id not in (None, req.psychologist_id) else None)
    _log(by, ActivityLog.ACCEPTED, req, moved_from or _record_holder(req))
    # No email yet, on purpose (24 Oct 2026): the next thing the psychologist
    # does is usually book the first session, and the social worker should get
    # one email for both. `answer_mailed_at` stays NULL, which means the
    # acceptance is still owed, and the first of three things sends it:
    #   1. the psychologist books (scheduling/session_mail.py),
    #   2. the dialog ends without a booking (POST .../mail-answer/),
    #   3. ten minutes pass (email_notifications.mail_overdue_answers).
    #
    # Except when the child has no case referral on file (28 Oct 2026): nothing
    # can be booked without one, so there is nothing to combine the answer with
    # and waiting only leaves the social worker untold. Claim it now with the
    # same conditional UPDATE, so the dialog's call, pagehide and the sweep find
    # it taken and send nothing more. Queued after the commit like the rest.
    if not req.child.case_referrals.exists():
        if email_notifications.claim_answer_mail(req):
            email_notifications.case_answered(req, by=by)
            email_notifications.text_answer(req)
    return req


def decline(req, *, by, reason):
    reason = (reason or "").strip()
    if not reason:
        raise AssignmentError("Say why, so the social worker knows whom to ask next.",
                              field="reason")
    if len(reason) > REASON_MAX:
        raise AssignmentError(f"Keep the reason under {REASON_MAX} characters.",
                              field="reason")
    if not _settle(req, AssignmentRequest.DECLINED, by, reason=reason):
        raise _already(req)
    req.refresh_from_db()
    _log(by, ActivityLog.DECLINED, req, _record_holder(req))
    # A decline is mailed at once - nothing follows it that could be combined
    # with - and stamped, so the column means the same for every answer: dealt
    # with. The conditional update is the claim an acceptance makes.
    claimed = AssignmentRequest.objects.filter(
        pk=req.pk, status=AssignmentRequest.DECLINED, answer_mailed_at__isnull=True,
    ).update(answer_mailed_at=timezone.now())
    email_notifications.case_answered(req, by=by)
    # A record nobody holds has no social worker to be told; the Officer is.
    email_notifications.declined_unheld(req, by=by)
    # The text follows the same claim and is independent of the email's switch
    # and limit (28 Oct 2026); never the reason.
    if claimed:
        notify_case_answer(req, "case_declined")
    return req


def withdraw(req, *, by, kind="", lines=None):
    if not _settle(req, AssignmentRequest.WITHDRAWN, by):
        raise _already(req)
    req.refresh_from_db()
    # To the psychologist, so the request does not vanish from their panel
    # with nothing to say why.
    _log(by, ActivityLog.WITHDRAWN, req, req.psychologist, kind=kind, lines=lines)
    email_notifications.request_withdrawn(req.psychologist, req.child, by=by)
    return req


def withdraw_pending(child, *, by):
    """Withdraw whatever is open on this child, if anything. Quietly a no-op
    when the question was settled a moment ago by somebody else."""
    req = pending_for(child)
    if req is None:
        return None
    try:
        return withdraw(req, by=by)
    except AssignmentError:
        return None
