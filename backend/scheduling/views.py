import logging
import re
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts import capabilities
from accounts.display import display_name
from accounts.permissions import UsesTheSystem
from accounts.sms_notifications import notify_custodian
from accounts.models import Role
from accounts.scoping import role_of as _role, scope_to_visible
from activity.models import ActivityLog
from activity.services import log_activity, tell_record_holder
from children.models import Child
from clinical import outcome
from clinical.models import PreAssessment
from scheduling import booking
from scheduling.lifecycle import APPOINTMENT_LIFECYCLE
from scheduling.models import (
    AvailabilityBlock, Appointment, CustodianReminder, Unavailability,
)
from scheduling.serializers import (
    AvailabilityBlockSerializer, AppointmentSerializer, BookedAhead, UnavailabilitySerializer,
)
from scheduling.session_mail import BOOKED, CANCELLED, MOVED, session_changed


logger = logging.getLogger(__name__)

# How far ahead a month can be asked for: a year, this month included.
MONTHS_AHEAD = booking.MONTHS_AHEAD


class AvailabilityBlockViewSet(viewsets.ModelViewSet):
    """Psychologists manage their own availability; admin manages all;
    staff read (to book against)."""
    # Every action - list, detail, slots, month, openings, next-slots,
    # combine, psychologists - needs a role the code lists.
    permission_classes = [IsAuthenticated, UsesTheSystem]
    pagination_class = None
    serializer_class = AvailabilityBlockSerializer

    def get_queryset(self):
        qs = AvailabilityBlock.objects.select_related("psychologist")
        if self.request.query_params.get("include_inactive") != "true":
            qs = qs.filter(active=True)
        psy = self.request.query_params.get("psychologist")
        if psy and str(psy).isdigit():
            qs = qs.filter(psychologist_id=psy)
        return qs

    def list(self, request, *args, **kwargs):
        # Read once so the "already booked" counts for every window come from
        # one query rather than one each. The list holds every active window
        # of each psychologist on it (only `active` and `psychologist` narrow
        # it), so the one-off overrides are read from it, not asked for.
        blocks = list(self.filter_queryset(self.get_queryset()))
        context = {**self.get_serializer_context(), "booked_ahead": BookedAhead(blocks, blocks_complete=True)}
        serializer = self.get_serializer_class()(blocks, many=True, context=context)
        return Response(serializer.data)

    def _assert_can_write(self, psychologist_id):
        role = _role(self.request)
        if role == Role.ADMINISTRATOR:
            return
        if role == Role.PSYCHOLOGIST and psychologist_id == self.request.user.id:
            return
        raise PermissionDenied("You can only manage your own availability.")

    def perform_create(self, serializer):
        role = _role(self.request)
        if role == Role.PSYCHOLOGIST:
            serializer.save(psychologist=self.request.user)
        else:
            psy = serializer.validated_data.get("psychologist")
            if psy is None:
                raise ValidationError({"psychologist": "Select the psychologist."})
            self._assert_can_write(psy.id)
            serializer.save()

    def perform_update(self, serializer):
        self._assert_can_write(serializer.instance.psychologist_id)
        # Whose calendar it ends up on is checked too, not only whose it was:
        # a psychologist could otherwise PATCH their own window onto a
        # colleague. Naming themselves again is fine - the pattern editor
        # resends the owner with every block it saves.
        named = serializer.validated_data.get("psychologist")
        if named is not None:
            self._assert_can_write(named.id)
        serializer.save()

    def perform_destroy(self, instance):
        self._assert_can_write(instance.psychologist_id)
        instance.delete()

    @action(detail=False, methods=["post"], url_path="combine")
    def combine(self, request):
        """Fold the several windows a day may still hold into one.

        Databases from before the one-window rule can hold two or more active
        windows on one day; they keep working and are never merged on their
        own. This is the person's way to do it: the lowest id is kept, spans
        the earliest start to the latest end, and carries the SUM of the
        capacities, so the day's total is what it was. Sessions already booked
        are untouched - removing a window never cancels what is agreed.
        """
        role = _role(request)
        if role not in capabilities.MANAGES_AVAILABILITY:
            raise PermissionDenied("You can only manage your own availability.")
        ids = request.data.get("ids") if hasattr(request.data, "get") else None
        if (not isinstance(ids, list) or len(ids) < 2
                or any(isinstance(i, bool) or not isinstance(i, int) for i in ids)):
            raise ValidationError({"ids": "Pick at least two windows to combine."})
        if len(set(ids)) != len(ids):
            raise ValidationError({"ids": "The same window was picked twice."})

        with transaction.atomic():
            blocks = list(AvailabilityBlock.objects.select_for_update()
                          .filter(pk__in=ids).order_by("id"))
            if len(blocks) != len(ids):
                raise ValidationError({"ids": "One of those windows no longer exists. "
                                              "Reload and try again."})
            for owner_id in {b.psychologist_id for b in blocks}:
                self._assert_can_write(owner_id)
            if len({b.psychologist_id for b in blocks}) != 1:
                raise ValidationError({"ids": "Those windows belong to different "
                                              "psychologists."})
            if not all(b.active for b in blocks):
                raise ValidationError({"ids": "Only active windows can be combined."})
            if len({(b.date, None if b.date else b.weekday) for b in blocks}) != 1:
                raise ValidationError({"ids": "Those windows are not on the same day."})
            keep, rest = blocks[0], blocks[1:]
            keep.start_time = min(b.start_time for b in blocks)
            keep.end_time = max(b.end_time for b in blocks)
            # The span must not swallow a window that was left out: capacity
            # would be counted twice across the pair.
            others = AvailabilityBlock.objects.filter(
                psychologist_id=keep.psychologist_id, active=True,
                date=keep.date, weekday=keep.weekday,
                start_time__lt=keep.end_time, end_time__gt=keep.start_time,
            ).exclude(pk__in=ids)
            if others.exists():
                raise ValidationError({"ids": "Another window on that day lies between "
                                              "them. Combine every window on the day."})
            keep.capacity = sum(b.capacity for b in blocks)
            keep.save()
            AvailabilityBlock.objects.filter(pk__in=[b.pk for b in rest]).delete()
        keep.refresh_from_db()
        return Response(self.get_serializer(keep).data)

    @action(detail=False, methods=["get"], url_path="openings")
    def openings(self, request):
        """The next times a child can be booked with the psychologist who
        holds them, over two weeks - what a psychologist picks from straight
        after accepting a case (children/assignment.py). Every one offered is
        bookable: booking.next_openings runs the endpoint's own rule.
        """
        child_id = request.query_params.get("child")
        if not str(child_id or "").isdigit():
            return Response({"detail": "Which child?"}, status=400)
        child = scope_to_visible(Child.objects.filter(pk=child_id), request,
                                 path=None).select_related("assigned_psychologist").first()
        if child is None:
            return Response({"detail": "Not found."}, status=404)
        psych = child.assigned_psychologist
        if psych is None:
            return Response({"detail": "This child has no assigned psychologist yet."},
                            status=400)
        try:
            duration = int(request.query_params.get("duration") or 60)
        except ValueError:
            duration = 60
        duration = max(15, min(duration, 8 * 60))
        found = booking.next_openings(psych, child, duration_minutes=duration)
        reason = ""
        if not found:
            name = display_name(psych) or "This psychologist"
            if not booking.referral_on_file(child):
                reason = booking.missing_referral_error(child)["child"]
            elif not psych.availability_blocks.filter(active=True).exists():
                reason = f"{name} has no availability posted yet."
            else:
                reason = f"{name} has no open time in the next two weeks."
        return Response({"psychologist": display_name(psych), "duration": duration,
                         "openings": found, "reason": reason})

    @action(detail=False, methods=["get"], url_path="slots")
    def slots(self, request):
        """The start times somebody can actually pick, for one psychologist
        on one day.

        The booking form used to be two blank boxes and a row of chips showing
        the START of each window, so everybody clicked 09:00 and the second
        person to try was told it was taken. This answers the question the
        form is really asking.

        `reason` matters as much as `slots`: "they do not work Wednesdays",
        "the day is full" and "a 3-hour session does not fit" are three
        different next actions, and an empty list renders all three as a blank
        panel that looks broken.
        """
        psy_id = request.query_params.get("psychologist")
        if not (psy_id or "").isdigit():
            return Response({"detail": "Which psychologist?"}, status=400)
        psy_id = int(psy_id)
        # A psychologist sees their own day and nobody else's, and an attempt
        # on a colleague 404s rather than 403s - the same "hidden, not
        # disclosed" convention next_slots and the clinical viewsets use.
        if _role(request) == Role.PSYCHOLOGIST and psy_id != request.user.id:
            return Response({"detail": "Not found."}, status=404)
        psych = get_user_model().objects.filter(pk=psy_id).first()
        if psych is None:
            return Response({"detail": "Not found."}, status=404)

        try:
            day = date.fromisoformat(request.query_params.get("date", ""))
        except ValueError:
            return Response({"detail": "A date in YYYY-MM-DD, please."}, status=400)

        child = None
        child_id = request.query_params.get("child")
        if child_id and str(child_id).isdigit():
            # Only a child the asker can see - the refusal reasons speak about
            # the child ("no case referral on file"), and nobody books one
            # they cannot see anyway (_require_own_child).
            child = scope_to_visible(Child.objects.filter(pk=child_id), request,
                                     path=None).first()
            if child is None:
                return Response({"detail": "Not found."}, status=404)
        try:
            duration = int(request.query_params.get("duration") or 60)
        except ValueError:
            duration = 60
        duration = max(15, min(duration, 8 * 60))

        # `exclude` is the appointment being moved, so its own time still shows
        # on the grid offering to move it.
        exclude = request.query_params.get("exclude")
        exclude = int(exclude) if (exclude or "").isdigit() else None
        diary = booking.Diary.load(psych, child, day, day,
                                   duration_minutes=duration, exclude_id=exclude)
        found = booking.bookable_slots(psych, child, day,
                                       duration_minutes=duration, diary=diary)
        return Response({
            "psychologist": display_name(psych),
            "date": day.isoformat(),
            "duration": duration,
            "slots": found,
            "reason": "" if found else booking.why_empty(
                psych, day, duration, child=child, exclude_id=exclude, diary=diary),
        })

    @action(detail=False, methods=["get"], url_path="month")
    def month(self, request):
        """Every day of one month for one psychologist, with the bookable
        start times of each - the booking drawer's calendar.

        The same question as `slots`, asked for a month at once: the month is
        read in a handful of queries and every candidate time goes through the
        same rule (booking.Diary), so a day shown open has times that book.
        Access follows `slots`: a psychologist asks about themselves only, a
        child must be one the asker can see, and times are returned without
        any child's name or case reference.
        """
        psy_id = request.query_params.get("psychologist")
        if not (psy_id or "").isdigit():
            return Response({"detail": "Which psychologist?"}, status=400)
        psy_id = int(psy_id)
        if _role(request) == Role.PSYCHOLOGIST and psy_id != request.user.id:
            return Response({"detail": "Not found."}, status=404)
        psych = get_user_model().objects.filter(pk=psy_id).first()
        if psych is None:
            return Response({"detail": "Not found."}, status=404)

        asked = request.query_params.get("month", "")
        match = re.fullmatch(r"(\d{4})-(\d{2})", asked)
        if not match or not 1 <= int(match.group(2)) <= 12 or int(match.group(1)) < 1:
            return Response({"detail": "A month in YYYY-MM, please."}, status=400)
        year, month = int(match.group(1)), int(match.group(2))
        today = timezone.localdate()
        ahead = (year - today.year) * 12 + (month - today.month)
        if ahead < 0:
            # `today` is the agency's date, so a browser on another clock can
            # find the month the server will take instead of getting stuck.
            return Response({"detail": "That month has already passed.",
                             "today": today.isoformat()}, status=400)
        if ahead > MONTHS_AHEAD:
            return Response({"detail": f"Months can be booked up to {MONTHS_AHEAD} "
                                       f"months ahead.",
                             "today": today.isoformat()}, status=400)

        child = None
        child_id = request.query_params.get("child")
        if child_id and str(child_id).isdigit():
            child = scope_to_visible(Child.objects.filter(pk=child_id), request,
                                     path=None).first()
            if child is None:
                return Response({"detail": "Not found."}, status=404)
        try:
            duration = int(request.query_params.get("duration") or 60)
        except ValueError:
            duration = 60
        duration = max(15, min(duration, 8 * 60))
        exclude = request.query_params.get("exclude")
        exclude = int(exclude) if (exclude or "").isdigit() else None

        found = booking.month_view(psych, child, year, month,
                                   duration_minutes=duration, exclude_id=exclude)
        return Response({
            "psychologist": display_name(psych),
            "month": f"{year:04d}-{month:02d}",
            "duration": duration,
            **found,
        })

    @action(detail=False, methods=["get"], url_path="psychologists")
    def psychologists(self, request):
        """Which psychologists the booking drawer may offer, for this child,
        length and (optionally) day - see booking.psychologist_picker.

        Staff and the administrator only: a psychologist books on their own
        calendar and has no picker. A child the asker cannot see is a 404 and
        so is an `exclude` that is not an appointment of that child; without a
        child `exclude` is ignored. Explicitly routed (`/psychologists/`), so
        the router's detail route cannot swallow it as a pk.
        """
        if _role(request) not in capabilities.KEEPS_RECORDS:
            return Response({"detail": "You do not have permission to do this."},
                            status=403)
        today = timezone.localdate()
        day = None
        asked = request.query_params.get("day")
        if asked:
            try:
                day = date.fromisoformat(asked)
            except ValueError:
                return Response({"detail": "A day in YYYY-MM-DD, please."}, status=400)
            if day < today:
                return Response({"detail": "That day has already passed.",
                                 "today": today.isoformat()}, status=400)
            if day > booking.last_bookable_day(today):   # the month endpoint's own window
                return Response({"detail": f"Days can be booked up to {MONTHS_AHEAD} "
                                           f"months ahead.",
                                 "today": today.isoformat()}, status=400)

        child = None
        child_id = request.query_params.get("child")
        if child_id:
            if not str(child_id).isdigit():
                return Response({"detail": "Which child?"}, status=400)
            child = scope_to_visible(Child.objects.filter(pk=child_id), request,
                                     path=None).first()
            if child is None:
                return Response({"detail": "Not found."}, status=404)
        try:
            duration = int(request.query_params.get("duration") or 60)
        except ValueError:
            duration = 60
        duration = max(15, min(duration, 8 * 60))

        exclude = request.query_params.get("exclude")
        if (exclude or "") and child is not None:
            if not exclude.isdigit() or not Appointment.objects.filter(
                    pk=exclude, child=child).exists():
                return Response({"detail": "Not found."}, status=404)
            exclude = int(exclude)
        else:
            exclude = None

        # The same list /api/psychologists/ gives the assign picker.
        User = get_user_model()
        people = (User.objects
                  .filter(role__role_name=Role.PSYCHOLOGIST, status=User.ACTIVE)
                  .order_by("last_name", "first_name", "id"))
        return Response(booking.psychologist_picker(
            people, child, duration_minutes=duration, day=day, exclude_id=exclude))

    @action(detail=False, methods=["get"], url_path="next-slots")
    def next_slots(self, request):
        """The next times a child can be booked with their psychologist -
        the green chips in the Records drawer.

        Every start time offered is run through errors_for (via
        booking.next_openings), the rule the booking endpoint applies. It used
        to count capacity per availability block and offer each block's START,
        so a block of four with one session at 08:00 still offered 08:00 and
        the click was refused as a clash. Leave, the case-referral rule and
        the child's own other sessions are covered the same way.
        """
        child_id = request.query_params.get("child")
        try:
            child = Child.objects.get(pk=child_id)
        except (Child.DoesNotExist, ValueError, TypeError):
            return Response({"detail": "Unknown child."}, status=400)
        # Only a child the asker may see - the Records rule
        # (accounts/scoping.py): an administrator any, a psychologist their
        # assigned children, a social worker their own records. Outside it
        # 404s rather than 403ing, the "hidden, not disclosed" convention.
        if not scope_to_visible(Child.objects.filter(pk=child.pk), request,
                                path=None).exists():
            return Response({"detail": "Not found."}, status=404)
        psych = child.assigned_psychologist
        if psych is None:
            return Response({"detail": "This child has no assigned psychologist yet."}, status=400)
        slots = booking.next_openings(psych, child, duration_minutes=60)
        reason = ""
        if not slots:
            name = display_name(psych) or "This psychologist"
            if not booking.referral_on_file(child):
                reason = booking.missing_referral_error(child)["child"]
            elif not psych.availability_blocks.filter(active=True).exists():
                reason = f"{name} has no availability posted yet."
            else:
                reason = f"{name} has no open time in the next two weeks."
        return Response({
            "psychologist": display_name(psych),
            "slots": slots,
            "reason": reason,
        })


class UnavailabilityViewSet(viewsets.ModelViewSet):
    """Leave, training, court — days somebody is not seeing children.

    Whose calendar it is decides who may write it: a psychologist declares
    their own, an administrator declares anybody's, and staff read it so the
    booking screen can explain itself. The same rule availability already
    follows, for the same reason - a diary is a person's own.

    Declaring leave over existing sessions is allowed on purpose. The person IS
    away; a calendar that refuses to record that is a calendar lying about who
    is in. The sessions are left exactly where they are and the row reports how
    many are caught, so the screen can warn rather than silently cancel.
    """

    permission_classes = [IsAuthenticated, UsesTheSystem]
    pagination_class = None
    serializer_class = UnavailabilitySerializer

    def get_queryset(self):
        qs = Unavailability.objects.select_related("psychologist")
        psy = self.request.query_params.get("psychologist")
        if psy and str(psy).isdigit():
            qs = qs.filter(psychologist_id=psy)
        upcoming = self.request.query_params.get("upcoming")
        if upcoming == "true":
            qs = qs.filter(ends_on__gte=timezone.localdate())
        return qs

    def _assert_can_write(self, psychologist_id):
        role = _role(self.request)
        if role == Role.ADMINISTRATOR:
            return
        if role == Role.PSYCHOLOGIST and psychologist_id == self.request.user.id:
            return
        raise PermissionDenied("You can only record your own leave.")

    def perform_create(self, serializer):
        role = _role(self.request)
        named = serializer.validated_data.get("psychologist")
        if role == Role.PSYCHOLOGIST:
            # Named somebody else? Refused, not quietly rewritten to
            # themselves. Substituting would create a row nobody asked for and
            # report success, which is a worse answer than "you cannot do
            # that" — the caller would never learn the colleague is still
            # marked as available.
            psychologist = named or self.request.user
        else:
            psychologist = named
            if psychologist is None:
                raise ValidationError({"psychologist": "Whose leave is this?"})
        self._assert_can_write(psychologist.id)
        obj = serializer.save(psychologist=psychologist,
                              created_by=self.request.user)
        log_activity(self.request.user, ActivityLog.CREATED, ActivityLog.RECORD,
                     entity_type="Unavailability",
                     entity_label=display_name(psychologist),
                     entity_id=obj.id, recipient=psychologist)

    def perform_update(self, serializer):
        self._assert_can_write(serializer.instance.psychologist_id)
        # As for availability: checked against whose leave it is being MADE.
        # Naming a colleague here marked them as away.
        named = serializer.validated_data.get("psychologist")
        if named is not None:
            self._assert_can_write(named.id)
        serializer.save()

    def perform_destroy(self, instance):
        self._assert_can_write(instance.psychologist_id)
        instance.delete()


def _name_columns(relation):
    return [f"{relation}__{f}" for f in ("first_name", "middle_initial", "last_name", "username")]


# What a list row reads. A field added to the serializer must be added here, or
# it costs a query per row (AppointmentListQueryCountTest pins that).
LIST_COLUMNS = [f.name for f in Appointment._meta.concrete_fields] + [
    "child__fullname", "child__social_worker",
    *_name_columns("child__social_worker"), *_name_columns("psychologist"),
    *_name_columns("booked_by"),
]


class AppointmentViewSet(viewsets.ModelViewSet):
    """Calendar appointments. Staff/admin book against a psychologist's
    availability; a psychologist may book freely on their own schedule.
    Status transitions via actions (completed / no_show / cancelled).

    There is no DELETE, and its absence is the rule rather than an omission.
    `cancel` is how an appointment ends: it keeps the row, records who did it
    in the activity log, and leaves the history of a session that was agreed
    with somebody and then called off. DELETE did none of that - it answered
    204 to anyone the queryset let through, which meant STAFF could erase an
    appointment outright while `_set_status` below deliberately allows them
    only to cancel one, and a psychologist could erase a COMPLETED session
    from last week. Nothing wrote an activity row either way.

    A rule enforced on one verb is not enforced. `perform_update` made that
    point once already - see booking.py - and this is the same point in the
    one verb nobody had written a rule for.
    """
    permission_classes = [IsAuthenticated]
    pagination_class = None
    serializer_class = AppointmentSerializer
    # 405 rather than 403: `cancel` is the route, and a caller who asks for
    # the wrong verb should be told the verb is wrong.
    http_method_names = ["get", "post", "put", "patch", "head", "options"]

    # What became of the custodian's text for this request ("queued", "off",
    # "unchanged", "limit"), or None where none was considered. queue_sms runs
    # after the response, so this is the only way the screen learns that a text
    # was held back by a limit. Set by the perform_* methods and the status
    # actions, added to the answer by finalize_response.
    custodian_text = None

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        if (request.method in ("POST", "PUT", "PATCH")
                and 200 <= response.status_code < 300
                and isinstance(response.data, dict)):
            response.data["custodian_text"] = self.custodian_text
            if self.custodian_text == "limit":
                response.data["custodian_text_detail"] = getattr(
                    self.custodian_text, "detail", "")
        return response

    def get_queryset(self):
        qs = Appointment.objects.select_related(
            "child", "child__social_worker", "psychologist", "booked_by")
        if self.action == "list":
            # The calendar asks for hundreds of rows: read only the columns
            # AppointmentSerializer and visibility.who print.
            qs = qs.only(*LIST_COLUMNS)
        role = _role(self.request)
        if role == Role.PSYCHOLOGIST:
            qs = qs.filter(psychologist=self.request.user)
        elif role in capabilities.KEEPS_RECORDS:
            # The whole calendar: a booking needs the psychologist's real day.
            # Names are still masked by shows_name for a social worker.
            pass
        else:
            # A role no branch names sees no sessions.
            qs = qs.none()
        frm = self.request.query_params.get("from")
        to = self.request.query_params.get("to")
        if frm:
            qs = qs.filter(start__date__gte=frm)
        if to:
            qs = qs.filter(start__date__lte=to)
        child = self.request.query_params.get("child")
        if child and str(child).isdigit():
            qs = qs.filter(child_id=child)
        return qs

    def _require_own_child(self, child, doing):
        """Nobody books, moves or cancels a session for a child they cannot
        see - the Records rule (accounts/scoping.py). Staff see every session
        on the calendar, other workers' children as case references, but
        since 24 Sep 2026 act only on their own records."""
        if child is None:
            return
        if not scope_to_visible(Child.objects.filter(pk=child.pk), self.request,
                                path=None).exists():
            raise PermissionDenied(
                f"You can only {doing} sessions for children in your own records.")

    def _validate_booking(self, psychologist, child, start, duration_minutes,
                          exclude_id=None):
        """Every rule about whether this booking can exist - see booking.py.

        A psychologist working outside their own posted window is their call,
        which is what own_calendar waives. It never waives the overlap rules:
        the availability window is a preference and being in one place at a
        time is not.
        """
        own = (_role(self.request) == Role.PSYCHOLOGIST
               and psychologist.id == self.request.user.id)
        errors = booking.errors_for(
            psychologist, child, start, duration_minutes,
            own_calendar=own, exclude_id=exclude_id)
        if errors:
            raise ValidationError(errors)

    def perform_create(self, serializer):
        role = _role(self.request)
        if role == Role.PSYCHOLOGIST:
            psychologist = self.request.user
        elif role in capabilities.KEEPS_RECORDS:
            psychologist = serializer.validated_data.get("psychologist")
            if psychologist is None:
                raise ValidationError({"psychologist": "Select the psychologist."})
        else:
            raise PermissionDenied("You do not have permission to book sessions.")
        self._require_own_child(serializer.validated_data.get("child"), "book")
        self._validate_booking(psychologist,
                               serializer.validated_data.get("child"),
                               serializer.validated_data["start"],
                               serializer.validated_data.get("duration_minutes", 60))
        obj = serializer.save(psychologist=psychologist, booked_by=self.request.user)
        log_activity(self.request.user, ActivityLog.CREATED, ActivityLog.RECORD,
                     entity_type="Appointment", entity_label=obj.child.fullname,
                     entity_id=obj.id, recipient=obj.psychologist)
        tell_record_holder(self.request.user, ActivityLog.CREATED, child=obj.child,
                           entity_type="Appointment", entity_label=obj.child.fullname,
                           entity_id=obj.id)
        if obj.purpose == Appointment.FOLLOW_UP:
            outcome.record_follow_up(obj.pre_assessment, self.request.user)
        # The custodian brings the child, so they hear it is booked - when
        # they agreed to texts and the number was confirmed
        # (children/custodian.py). Queued for after the save commits.
        if obj.status == Appointment.SCHEDULED and obj.start > timezone.now():
            self.custodian_text = notify_custodian(obj, "booked")
        # The psychologist whose calendar it is, and the social worker whose
        # child it is, unless either made the booking (scheduling/session_mail.py).
        session_changed(obj, BOOKED, by=self.request.user)

    def perform_update(self, serializer):
        """Moving an appointment is booking it again, and checked as such.

        This method did not exist, so every rule above was reachable simply by
        creating a valid appointment and then PATCHing it somewhere else.
        """
        instance = serializer.instance
        data = serializer.validated_data
        # Only a session still to be held has a time to change; status moves
        # have their own door (_set_status). Notes and purpose of a past
        # session stay editable.
        moves = ("psychologist" in data and data["psychologist"] != instance.psychologist) \
            or ("start" in data and data["start"] != instance.start) \
            or ("duration_minutes" in data
                and data["duration_minutes"] != instance.duration_minutes)
        if instance.status != Appointment.SCHEDULED and moves:
            raise ValidationError({"detail": (
                "Only a scheduled appointment can be moved. This one is "
                f"{instance.get_status_display().lower()}.")})
        # An appointment stays with the child it was booked for. Moving it onto
        # another child would also skip that child's referral check.
        if "child" in data and data["child"] != instance.child:
            raise ValidationError({"child": (
                "An appointment stays with the child it was booked for. "
                "Cancel it and book the other child.")})
        # A social worker changes only their own children's sessions. A
        # psychologist's own calendar is theirs to edit even for a child since
        # reassigned; a session never changes child (refused above).
        role = _role(self.request)
        if role == Role.PSYCHOLOGIST:
            pass
        elif role in capabilities.KEEPS_RECORDS:
            # scope_to_visible gives the ISA every child and a social worker
            # their own, so this is "any" for the one and "own" for the other.
            self._require_own_child(instance.child, "change")
        else:
            raise PermissionDenied("You do not have permission to change sessions.")
        psychologist = data.get("psychologist") or instance.psychologist
        if _role(self.request) == Role.PSYCHOLOGIST:
            psychologist = instance.psychologist
        # A past session's notes are not a booking, so no booking rule applies.
        if instance.status == Appointment.SCHEDULED:
            self._validate_booking(
                psychologist,
                data.get("child", instance.child),
                data.get("start", instance.start),
                data.get("duration_minutes", instance.duration_minutes),
                exclude_id=instance.pk,
            )
        was_at, was_for, was_with = (instance.start, instance.duration_minutes,
                                     instance.psychologist)
        obj = serializer.save(psychologist=psychologist)
        if timezone.localtime(obj.start).date() != timezone.localtime(was_at).date():
            # The day-before reminder is one row per appointment. One already
            # sent was for the OLD day; left in place it would stop the new
            # day ever getting its own.
            CustodianReminder.objects.filter(appointment=obj).delete()
        log_activity(self.request.user, ActivityLog.UPDATED, ActivityLog.RECORD,
                     entity_type="Appointment", entity_label=obj.child.fullname,
                     entity_id=obj.id, recipient=obj.psychologist)
        tell_record_holder(self.request.user, ActivityLog.UPDATED, child=obj.child,
                           entity_type="Appointment", entity_label=obj.child.fullname,
                           entity_id=obj.id)
        if (obj.start != was_at and obj.status == Appointment.SCHEDULED
                and obj.start > timezone.now()):
            self.custodian_text = notify_custodian(obj, "moved")
        # A change to the plan is a new time, a different length or a different
        # psychologist; notes and purpose are nobody's business by email. Only
        # for a session still to come, like the custodian's text above: one
        # that was never marked completed stays "scheduled" in the past, and an
        # invite for last week's date helps nobody.
        if obj.status == Appointment.SCHEDULED and obj.start > timezone.now() and (
                obj.start != was_at or obj.duration_minutes != was_for
                or obj.psychologist_id != was_with.pk):
            session_changed(obj, MOVED, by=self.request.user, was_start=was_at,
                            was_duration=was_for, was_psychologist=was_with)

    def _set_status(self, request, pk, new_status):
        obj = self.get_object()
        role = _role(request)
        # Any outcome on any session is the ISA's (a comparison, not a read
        # list). Whoever holds the session as its psychologist records its
        # outcome, a Staff account that holds one included (a psychologist
        # whose role was changed); the list leaves the Officer out, because
        # the Officer is never a psychologist. A social worker may otherwise
        # only cancel, and only their own child's (below).
        allowed = (role == Role.ADMINISTRATOR
                   or (role in capabilities.RECORDS_OWN_SESSION_OUTCOMES
                       and obj.psychologist_id == request.user.id)
                   or (role in capabilities.SOCIAL_WORK
                       and new_status == Appointment.CANCELLED))
        if not allowed:
            return Response({"detail": "You cannot update this appointment."},
                            status=status.HTTP_403_FORBIDDEN)
        if role in capabilities.SOCIAL_WORK:
            self._require_own_child(obj.child, "cancel")
            # An outcome the psychologist recorded is not the social worker's
            # to erase. A Staff account that holds the session as its own
            # psychologist (a psychologist whose role was changed) is that
            # psychologist and keeps the right to correct its own outcome.
            if (obj.status in (Appointment.COMPLETED, Appointment.NO_SHOW)
                    and obj.psychologist_id != request.user.id):
                return Response(
                    {"detail": "Only the psychologist can change a recorded outcome."},
                    status=status.HTTP_403_FORBIDDEN)
        # Cancelling stays available at any time - a session called off on the
        # day, or a no-show written up late, are both normal. Recording an
        # OUTCOME is different: it is a claim about something that happened.
        if not APPOINTMENT_LIFECYCLE.allows(obj.status, new_status):
            if (new_status in (Appointment.COMPLETED, Appointment.NO_SHOW)
                    and obj.status == Appointment.CANCELLED):
                detail = ("This appointment was cancelled. Book a new one rather "
                          "than recording an outcome against it.")
            else:
                detail = f"This appointment is already {obj.get_status_display().lower()}."
            return Response({"detail": detail}, status=status.HTTP_400_BAD_REQUEST)
        if new_status in (Appointment.COMPLETED, Appointment.NO_SHOW) \
                and obj.start > timezone.now():
            return Response(
                {"detail": "This appointment has not happened yet."},
                status=status.HTTP_400_BAD_REQUEST)
        was = obj.status
        # The notifications below run only for the request that made the move.
        if not APPOINTMENT_LIFECYCLE.move(obj, new_status):
            return Response(
                {"detail": "This appointment changed a moment ago. Reload to see it."},
                status=status.HTTP_409_CONFLICT)
        logged = (ActivityLog.CANCELLED if new_status == Appointment.CANCELLED
                  else ActivityLog.UPDATED)
        log_activity(request.user, logged, ActivityLog.RECORD,
                     entity_type="Appointment", entity_label=obj.child.fullname,
                     entity_id=obj.id, recipient=obj.psychologist)
        tell_record_holder(request.user, logged, child=obj.child,
                           entity_type="Appointment", entity_label=obj.child.fullname,
                           entity_id=obj.id)
        # The custodian hears of a session called off before it happens, and
        # of a no-show recorded the same day - "today's appointment" written
        # up a week late would be wrong, so a late one sends nothing.
        if was == Appointment.SCHEDULED:
            if new_status == Appointment.CANCELLED and obj.start > timezone.now():
                self.custodian_text = notify_custodian(obj, "cancelled")
                session_changed(obj, CANCELLED, by=request.user)
            elif (new_status == Appointment.NO_SHOW
                  and timezone.localtime(obj.start).date() == timezone.localdate()):
                self.custodian_text = notify_custodian(obj, "missed")
        if new_status == Appointment.NO_SHOW and was != Appointment.NO_SHOW:
            self._tell_social_worker_of_no_show(obj, request.user)
        return Response(AppointmentSerializer(obj, context={"request": request}).data)

    def _tell_social_worker_of_no_show(self, obj, by):
        """A no-show was marked by `by` (the psychologist or the ISA): the
        child's social worker gets a bell line, an email and a text, and the
        psychologist an email when somebody else marked it. Case reference and
        time only. Never raises: the status is already saved."""
        from accounts import email_notifications, sms_notifications
        from scheduling.unmarked import _sentence
        try:
            worker = obj.child.social_worker
            if worker is not None and worker.is_active and worker.pk != by.pk:
                log_activity(by, ActivityLog.FLAGGED, ActivityLog.RECORD,
                             entity_type="Appointment", entity_id=obj.id,
                             entity_label=_sentence(obj, "was marked as a no-show"),
                             recipient=worker)
                sms_notifications.notify_no_show(obj, by)
            email_notifications.session_no_show(obj, by=by)
        except Exception:                                        # noqa: BLE001
            logger.exception("Could not tell anyone about a no-show")

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        return self._set_status(request, pk, Appointment.COMPLETED)

    @action(detail=True, methods=["post"])
    def no_show(self, request, pk=None):
        return self._set_status(request, pk, Appointment.NO_SHOW)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return self._set_status(request, pk, Appointment.CANCELLED)


    @action(detail=False, methods=["post"], url_path="series")
    def series(self, request):
        """Book one session or a run of them, every 1 or 2 weeks, 2 to 12 in
        all - the follow-ups after a pre-assessment, or after a session.

        Each date is a booking in its own right: it goes through
        `booking.errors_for` exactly as a single POST would, one after the
        other inside one transaction, so a date is checked against the ones
        already placed earlier in the same series. `dry_run` does all of that
        and rolls it back, answering what each date would get. Committing books
        every date that passes and reports the ones that did not - a series is
        not all-or-nothing, because one leave day should not cost the other
        five sessions. The custodian is texted once, about the first session
        booked: the day-before reminders cover the rest, and a text per
        session would meet the per-number daily limit.
        """
        data = request.data if hasattr(request.data, "get") else {}
        errors = {}

        child = None
        child_id = data.get("child")
        if str(child_id or "").isdigit():
            child = Child.objects.filter(pk=int(child_id)).first()
        if child is None:
            errors["child"] = "Which child?"

        role = _role(request)
        psychologist = None
        if role == Role.PSYCHOLOGIST:
            psychologist = request.user
        else:
            psy_id = data.get("psychologist")
            if str(psy_id or "").isdigit():
                psychologist = get_user_model().objects.filter(
                    pk=int(psy_id), role__role_name=Role.PSYCHOLOGIST).first()
            if psychologist is None:
                errors["psychologist"] = "Select the psychologist."

        start = None
        raw_start = data.get("start")
        if isinstance(raw_start, str):
            try:
                start = parse_datetime(raw_start)
            except ValueError:
                start = None
        if start is None:
            errors["start"] = "The first session needs a date and time."
        elif timezone.is_naive(start):
            start = timezone.make_aware(start)

        def whole(name, default=None):
            value = data.get(name, default)
            if isinstance(value, bool):
                return None
            try:
                return int(value)
            except (TypeError, ValueError):
                return None

        every_weeks = whole("every_weeks")
        if every_weeks not in (1, 2):
            errors["every_weeks"] = "Sessions repeat every 1 or 2 weeks."
        count = whole("count")
        if count is None or not 2 <= count <= 12:
            errors["count"] = "A series is 2 to 12 sessions."
        duration = whole("duration_minutes", 60)
        if duration is None or not 15 <= duration <= 480:
            errors["duration_minutes"] = "A session runs 15 to 480 minutes."
        purpose = data.get("purpose") or Appointment.FOLLOW_UP
        if purpose not in (Appointment.SESSION, Appointment.FOLLOW_UP):
            errors["purpose"] = "A series is made of sessions or follow-ups."
        notes = data.get("notes") or ""
        if not isinstance(notes, str) or len(notes) > 255:
            errors["notes"] = "Notes can be up to 255 characters."
        dry_run = data.get("dry_run") in (True, "true", "True", "1", 1)

        if errors:
            return Response(errors, status=400)

        self._require_own_child(child, "book")

        pre_assessment = None
        pa_id = data.get("pre_assessment")
        if pa_id not in (None, ""):
            if str(pa_id).isdigit():
                pre_assessment = PreAssessment.objects.filter(pk=int(pa_id)).first()
            if pre_assessment is None or pre_assessment.child_id != child.pk:
                return Response(
                    {"pre_assessment": "That pre-assessment is for a different child."},
                    status=400)

        # Wall-clock time kept across the dates: built from the local time.
        local_first = timezone.localtime(start).replace(tzinfo=None)
        own = role == Role.PSYCHOLOGIST
        now = timezone.now()
        results, booked = [], []
        with transaction.atomic():
            for k in range(count):
                when = timezone.make_aware(local_first + timedelta(weeks=k * every_weeks))
                if when < now:
                    found = {"start": "Cannot book an appointment in the past."}
                else:
                    found = booking.errors_for(psychologist, child, when, duration,
                                               own_calendar=own)
                row = {"start": when.isoformat(), "ok": not found,
                       "errors": [str(m) for m in found.values()]}
                results.append(row)
                if not found:
                    booked.append(Appointment.objects.create(
                        child=child, psychologist=psychologist, start=when,
                        duration_minutes=duration, purpose=purpose, notes=notes,
                        pre_assessment=pre_assessment, booked_by=request.user))
            if dry_run:
                transaction.set_rollback(True)
            elif booked and purpose == Appointment.FOLLOW_UP:
                outcome.record_follow_up(pre_assessment, request.user)

        if dry_run:
            return Response({"sessions": results})
        if not booked:
            return Response({"detail": "None of these dates can be booked.",
                             "sessions": results}, status=400)

        for obj in booked:
            log_activity(request.user, ActivityLog.CREATED, ActivityLog.RECORD,
                         entity_type="Appointment", entity_label=obj.child.fullname,
                         entity_id=obj.id, recipient=obj.psychologist)
            tell_record_holder(request.user, ActivityLog.CREATED, child=obj.child,
                               entity_type="Appointment", entity_label=obj.child.fullname,
                               entity_id=obj.id)
            session_changed(obj, BOOKED, by=request.user)
        self.custodian_text = notify_custodian(booked[0], "booked")
        context = {"request": request}
        return Response({
            "booked": AppointmentSerializer(booked, many=True, context=context).data,
            "skipped": [{"start": r["start"], "errors": r["errors"]}
                        for r in results if not r["ok"]],
        }, status=201)
