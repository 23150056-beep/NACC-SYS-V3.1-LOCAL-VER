"""What came after a pre-assessment was completed (the outcome fields).

Set by the server from what actually happens - a follow-up booked against it,
the case closed - and never written by a client. Conditional UPDATEs, so two
requests racing cannot overwrite a closure with a follow-up.
"""
from django.utils import timezone

from clinical.models import PreAssessment


def record_follow_up(pre_assessment, by):
    """A follow-up was booked against this pre-assessment. Only a COMPLETED one
    with no outcome yet takes it, so "closed" is never overwritten."""
    if pre_assessment is None:
        return False
    return bool(PreAssessment.objects.filter(
        pk=pre_assessment.pk, status=PreAssessment.COMPLETED,
        outcome=PreAssessment.OUTCOME_NONE,
    ).update(outcome=PreAssessment.OUTCOME_FOLLOW_UP, outcome_at=timezone.now(),
             outcome_by=by))


def record_closed(child, by):
    """The case was terminated: the child's newest completed pre-assessment
    reads "closed", whatever it said before."""
    newest = (PreAssessment.objects.filter(child=child, status=PreAssessment.COMPLETED)
              .order_by("-completed_at", "-id").first())
    if newest is None:
        return False
    return bool(PreAssessment.objects.filter(pk=newest.pk).update(
        outcome=PreAssessment.OUTCOME_CLOSED, outcome_at=timezone.now(), outcome_by=by))
