import logging

from accounts.display import display_name
from activity.models import ActivityLog

logger = logging.getLogger(__name__)


def log_activity(actor, action, category, *, entity_type="", entity_label="", entity_id=None,
                 recipient=None, kind=""):
    """Record an activity event. Never raises — logging must not break the request.

    `recipient` directs the event at a specific user (used for psychologist
    notifications, e.g. a newly assigned child). `kind` says what a USER line
    is where its action does not (see ActivityLog.kind).
    """
    try:
        is_user = bool(getattr(actor, "is_authenticated", False))
        label = display_name(actor, "System") if is_user else "System"
        ActivityLog.objects.create(
            actor=actor if is_user else None,
            recipient=recipient if getattr(recipient, "is_authenticated", False) else None,
            actor_label=label,
            action=action,
            category=category,
            entity_type=entity_type,
            entity_label=entity_label or "",
            entity_id=entity_id,
            kind=kind,
        )
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to write activity log")


def tell_record_holder(actor, action, *, child, entity_type, entity_label="", entity_id=None):
    """Tell the social worker who holds `child` that the RACC Officer or the ISA
    worked on their record, in their notification bell.

    Write it beside the main log line, for lines about an appointment, a
    referral or a survey: those are addressed to the psychologist, so the
    worker's bell never shows them. Lines about the child itself already reach
    the worker and must not call this, or they would show twice. Nothing is
    written when the child has no social worker, when the worker is the actor,
    or when the actor is not one of `capabilities.OVERSEES_CASEWORK`. Never
    raises, like `log_activity`.
    """
    try:
        from accounts import capabilities
        from accounts.scoping import role_of_user

        holder = getattr(child, "social_worker", None)
        if holder is None or holder.pk == getattr(actor, "pk", None):
            return
        if role_of_user(actor) not in capabilities.OVERSEES_CASEWORK:
            return
        log_activity(actor, action, ActivityLog.RECORD, entity_type=entity_type,
                     entity_label=entity_label, entity_id=entity_id,
                     recipient=holder, kind=ActivityLog.KIND_HOLDER_COPY)
    except Exception:  # pragma: no cover - defensive
        logger.exception("Failed to tell the record's social worker")
