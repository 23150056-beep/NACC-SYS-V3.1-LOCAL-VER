"""Moving a psychologist's whole caseload to another psychologist, in one step
(owner's request, 16 Dec 2026; `POST /api/children/reassign-psychologist/`).

A psychologist who leaves keeps their children assigned, and until now the ISA
or the RACC Officer had to ask somebody else about each child through the record
form. This is the same question put for many children at once.

It is still ASKING (children/assignment.py): nothing here writes
`assigned_psychologist`. Each child gets an ordinary pending request to the new
psychologist, who accepts or declines each one, and until then the child stays
with the psychologist who holds them. Asking again for a child already waiting
on the same psychologist changes nothing (it counts as "already waiting"), and
a child with an open request to a third psychologist has that request withdrawn,
as it does through the record form.

The structure is children/transfer.py's, and so are the guarantees: every id
must be an ACTIVE child held by the psychologist they leave, or the whole
request is refused (409, with the case numbers) and nothing is asked. The rows
are locked in id order and re-checked inside one transaction. A database that
gives the transaction up because another got there first is the same 409.

The new psychologist is told ONCE, after the commit: one email and one text for
all the children, with the count and never a name. Asked about exactly one
child, they get the ordinary single email and text instead.
"""
from collections import Counter

from django.contrib.auth import get_user_model
from django.db import IntegrityError, OperationalError, transaction

from accounts import email_notifications, sms_notifications, verification
from accounts.display import display_name, name_or_number
from activity.models import ActivityLog
from children import assignment
from children.models import AssignmentRequest, Child
from children.transfer import (CHANGED_UNDERFOOT, LABEL_MAX, ACTOR_MAX, MAX_RECORDS, NAMED_IN_A_SENTENCE,
                               Refused, _lost_a_race, _named, _whole_number)
from scheduling.visibility import case_ref

User = get_user_model()

NOT_A_PSYCHOLOGIST = "Choose a psychologist who can be asked to take children."


def parse(data):
    """(from_id, to_id, ids, carry_history) out of a request body, or Refused.
    Shapes only; nothing here reads the database."""
    if not hasattr(data, "get") or isinstance(data, (str, bytes)):
        raise Refused({"detail": "Send the psychologist the children are moving from, the one "
                                 "to ask, and the children."})
    from_id, to_id = data.get("from_psychologist"), data.get("to_psychologist")
    if not _whole_number(from_id):
        raise Refused({"from_psychologist": "Choose the psychologist the children are moving from."})
    if not _whole_number(to_id):
        raise Refused({"to_psychologist": "Choose the psychologist to ask."})
    ids = data.get("children")
    if not isinstance(ids, list) or not ids:
        raise Refused({"children": "Choose the children to move."})
    if len(ids) > MAX_RECORDS:
        raise Refused({"children": f"Move at most {MAX_RECORDS:,} children at a time."})
    if not all(_whole_number(i) for i in ids):
        raise Refused({"children": "Choose the children by their id."})
    if len(set(ids)) != len(ids):
        repeated = sorted(i for i, n in Counter(ids).items() if n > 1)
        raise Refused({"children": f"{_named([case_ref(i) for i in repeated])} "
                                   f"{'is' if len(repeated) == 1 else 'are'} listed more than once."})
    carry = data.get("carry_history", True)
    if not isinstance(carry, bool):
        raise Refused({"carry_history": "Say yes or no: should the new psychologist see the earlier notes?"})
    return from_id, to_id, ids, carry


def _who(user):
    """A person as the sentences an Officer may read name them: what was typed
    into the account, never its email address."""
    return name_or_number(user)


def _held(row, source):
    return (row is not None and row["status"] == Child.ACTIVE
            and row["assigned_psychologist_id"] == source.pk)


def _why_not(row, target, holders):
    if row is None:
        return "no longer exists"
    if row["status"] != Child.ACTIVE:
        return "closed"
    held = row["assigned_psychologist_id"]
    if held == target.pk:
        return f"already with {_who(target)}"
    if held is None:
        return "has no psychologist"
    return f"held by {_who(holders.get(held))}"


def _stale(ids, rows, source, target):
    """The 409 for ids that are not the source's active children, or None."""
    bad = [pk for pk in sorted(ids) if not _held(rows.get(pk), source)]
    if not bad:
        return None
    holders = {u.pk: u for u in User.objects.filter(pk__in={
        rows[pk]["assigned_psychologist_id"] for pk in bad if pk in rows} - {None})}
    problems = [{"id": pk, "case": case_ref(pk), "why": _why_not(rows.get(pk), target, holders)}
                for pk in bad]
    shown = "; ".join(f"{p['case']} ({p['why']})" for p in problems[:NAMED_IN_A_SENTENCE])
    if len(problems) > NAMED_IN_A_SENTENCE:
        shown += f"; and {len(problems) - NAMED_IN_A_SENTENCE} more"
    return Refused({
        "detail": f"These are not {_who(source)}'s active children any more: {shown}. "
                  "Nobody was asked - check the list and try again.",
        "problems": problems}, status=409)


def _target(to_id, lock=False):
    """The psychologist to ask, or Refused. Locked inside the transaction, so a
    change of their role or status waits for this move and is seen by it."""
    if lock:
        # Only this account's row: PostgreSQL will not lock a nullable join side.
        list(User.objects.select_for_update(of=("self",)).filter(pk=to_id).values_list("pk"))
    target = User.objects.select_related("role", "profile").filter(pk=to_id).first()
    if target is None or not verification.is_offerable_psychologist(target):
        if target is not None and target.is_active and target.self_signup:
            raise Refused({"to_psychologist": verification.NOT_VERIFIED})
        raise Refused({"to_psychologist": NOT_A_PSYCHOLOGIST})
    return target


def _summary(by, target, asked):
    """The ONE feed sentence for the move, to the psychologist asked. The line
    for each child is the audit trail's and the feeds leave it out."""
    count = f"{asked} child{'ren' if asked != 1 else ''}"
    return ActivityLog(
        actor=by, recipient=target, actor_label=display_name(by, "System")[:ACTOR_MAX],
        action=ActivityLog.TRANSFERRED, category=ActivityLog.RECORD, entity_type="Child",
        entity_label=f"Asked {_who(target)} to take {count}"[:LABEL_MAX])


def ask(by, from_id, to_id, ids, carry_history=True):
    """Ask the psychologist `to_id` to take the children `ids`, all held by
    `from_id`. Returns the response body; raises Refused, having asked nobody,
    when it cannot."""
    source = User.objects.select_related("role").filter(pk=from_id).first()
    if source is None:
        raise Refused({"from_psychologist": "Choose the psychologist the children are moving from."})
    _target(to_id)
    if source.pk == int(to_id):
        raise Refused({"to_psychologist": "Choose a different psychologist to ask."})

    asked, waiting, last = 0, 0, None
    try:
        with transaction.atomic():
            target = _target(to_id, lock=True)
            # Locked in id order, like a transfer, so two moves that overlap queue
            # up instead of each holding what the other wants.
            locked = list(Child.objects.select_for_update().filter(pk__in=ids).order_by("pk"))
            rows = {c.pk: {"id": c.pk, "status": c.status,
                           "assigned_psychologist_id": c.assigned_psychologist_id}
                    for c in locked}
            stale = _stale(ids, rows, source, target)
            if stale:
                raise stale
            # Every open request in one read, so the loop asks the database
            # nothing about them; the activity lines go in with one insert.
            open_requests = {}
            for req in AssignmentRequest.objects.filter(
                    child_id__in=ids, status=AssignmentRequest.PENDING):
                open_requests[req.child_id] = req
            lines = []
            for child in locked:
                current = open_requests.get(child.pk)
                if current is not None:
                    current.child = child
                if current is not None and current.psychologist_id == target.pk:
                    waiting += 1
                else:
                    asked += 1
                    last = child
                assignment.request_assignment(
                    child, target, by=by, carry_history=carry_history, quiet=True,
                    current=current, lines=lines, offerable_checked=True)
            if asked:
                lines.append(_summary(by, target, asked))
            ActivityLog.objects.bulk_create(lines)
    except assignment.AssignmentError as exc:
        raise Refused({"to_psychologist": exc.message}) from exc
    except IntegrityError as exc:
        # The record form asked somebody else about one of these children at
        # the same moment (one open request a child).
        raise Refused({"detail": CHANGED_UNDERFOOT}, status=409) from exc
    except OperationalError as exc:
        if not _lost_a_race(exc):
            raise
        raise Refused({"detail": CHANGED_UNDERFOOT}, status=409) from exc

    # Only a request that was made gets here. The senders wait for the commit
    # themselves, so a wrapping transaction that fails later tells nobody.
    if asked == 1:
        email_notifications.case_request(last, target, by=by)
        sms_notifications.notify_new_assignment(last, target)
    elif asked > 1:
        email_notifications.cases_request_many(target, asked, by=by)
        sms_notifications.notify_many_assignments(target, asked)
    return {"asked": asked, "already_waiting": waiting,
            "to": {"id": target.pk, "name": _who(target)}}
