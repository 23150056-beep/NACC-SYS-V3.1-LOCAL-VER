import logging
import secrets
import string

from rest_framework import generics, permissions, viewsets, status
from rest_framework.decorators import action
from rest_framework.exceptions import AuthenticationFailed, ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import DatabaseError, transaction
from django.core.files.base import ContentFile
from django.db.models import Count, Q
from django.utils import timezone

from accounts.google_auth import (
    NoAccountForGoogle, link_google_account, resolve_google_user,
    verify_google_credential,
)
from accounts.display import display_name
from accounts import email_notifications, gmail, verification
from accounts.lockout import client_ip, clear_failures, is_locked
from accounts.code_views import _posted
from accounts.password_views import count_wrong_password, lock_refusal, record_change
from accounts.lockout_log import locked_message, register_sign_in_failure
from accounts.lifecycle import LOST_RACE, USER_LIFECYCLE, is_active_for
from accounts.models import AgencyProfile, EmailOptOut, Role, UserProfile
from accounts import photos
from accounts.permissions import IsAdministrator, KeepsRecords
from children.models import Child
from accounts.serializers import (
    LoginSerializer, UserSerializer, UserWriteSerializer, RoleSerializer,
    AgencyProfileSerializer, ChangePasswordSerializer, UserProfileSerializer,
)
from activity.models import ActivityLog
from activity.serializers import ActivityLogSerializer
from activity.services import log_activity
from children.notifications import (
    send_account_invitation, send_temporary_password_notification)
from accounts.sms_notifications import (
    TooManyCodes, notify_temporary_password, start_phone_verification,
    confirm_phone_verification)
from accounts import sms_catalogue
from accounts.sms import UNKNOWN, check_gateway, send_sms
from accounts.phone import (normalise_ph_mobile, InvalidPhilippineMobile,
                            as_typed as phone_as_typed)

logger = logging.getLogger(__name__)

User = get_user_model()

# Unambiguous alphabet for admin-issued temporary passwords — excludes
# characters that are easy to mis-key/mis-read: 0/O, 1/l/I.
_AMBIGUOUS_CHARS = set("0O1lI")
_TEMP_PASSWORD_ALPHABET = "".join(
    c for c in string.ascii_letters + string.digits if c not in _AMBIGUOUS_CHARS)


def _generate_temp_password(length=12):
    return "".join(secrets.choice(_TEMP_PASSWORD_ALPHABET) for _ in range(length))


class LoginView(TokenObtainPairView):
    serializer_class = LoginSerializer

    def post(self, request, *args, **kwargs):
        # What was typed is only used to key the lock and to word its audit
        # line, so anything that is not text counts as blank. The serializer
        # turns the same request away with a 400, and a 400 is no failed
        # attempt, so nothing is counted against anyone.
        typed = _posted(request, "email")
        # Keyed by the inbox, not the spelling, so this door and the code door
        # share one lock per address (a non-address is lowercased as typed).
        email = (gmail.email_key(typed) or "") if isinstance(typed, str) else ""
        shown = typed.strip().lower() if isinstance(typed, str) else ""
        ip = client_ip(request)

        # Locked means locked — don't even attempt authentication, correct
        # credentials or not, and never reveal whether the account exists.
        locked, retry_after = is_locked(email, ip)
        if locked:
            return Response({"detail": locked_message(retry_after)},
                            status=status.HTTP_429_TOO_MANY_REQUESTS)

        try:
            response = super().post(request, *args, **kwargs)
        except AuthenticationFailed:
            self._register_failure(email, ip, shown)
            raise

        clear_failures(email, ip)
        return response

    def _register_failure(self, email, ip, shown=None):
        register_sign_in_failure(email, ip, shown)


class GoogleLoginView(generics.GenericAPIView):
    """Exchange a Google ID token for this system's own JWT pair.

    Returns the same {refresh, access, user} shape as LoginView, so the
    frontend stores the session identically however the user signed in.
    """

    # No authenticators on purpose: a stale or expired access token sitting in
    # the browser must not stop someone from signing in again. The cost is
    # that DRF would render AuthenticationFailed as 403 (it downgrades 401
    # when a view exposes no WWW-Authenticate scheme), so the 401 is returned
    # explicitly below — this is an authentication endpoint and callers, the
    # frontend included, branch on that status.
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    serializer_class = None

    def post(self, request):
        try:
            claims = verify_google_credential(request.data.get("credential"))
            user = resolve_google_user(
                claims, request.data.get("requested_role"), ip=client_ip(request))
        except NoAccountForGoogle as exc:
            # 403, not 401: Google authenticated them fine, this system has no
            # account for them. The login page sends them to sign up.
            return Response({"detail": exc.detail},
                            status=status.HTTP_403_FORBIDDEN)
        except AuthenticationFailed as exc:
            return Response({"detail": exc.detail},
                            status=status.HTTP_401_UNAUTHORIZED)

        newly_linked = link_google_account(user, claims)

        # Reuse LoginSerializer.get_token so the access token carries the same
        # role claim as a password login — anything reading it downstream
        # cannot tell the two paths apart.
        refresh = LoginSerializer.get_token(user)

        if newly_linked:
            log_activity(
                user, ActivityLog.UPDATED, ActivityLog.SECURITY,
                entity_type="User", entity_id=user.id,
                entity_label="Linked Google account for sign-in")
        log_activity(user, ActivityLog.LOGIN, ActivityLog.SECURITY)

        return Response({
            "refresh": str(refresh),
            "access": str(refresh.access_token),
            "user": UserSerializer(user).data,
        }, status=status.HTTP_200_OK)


class EmailConfigTestView(generics.GenericAPIView):
    """Send a test email and report exactly what Brevo said.

    Every other send here is fire-and-forget, so a rejected message is
    invisible unless someone reads the server log — and on Render's free plan
    an administrator cannot. Diagnosing "no email arrived" therefore meant
    guessing at settings one at a time. This turns that into one button and a
    sentence.

    Administrator only, and it sends to the caller's own address: it must not
    become a way to send mail to anyone from inside the app.
    """

    permission_classes = [IsAdministrator]
    serializer_class = None

    def post(self, request):
        from children.notifications import (
            GMAIL, gmail_user, mail_configured, mail_transport, send_test_email)

        ok, detail = send_test_email(getattr(request.user, "email", ""))
        transport = mail_transport()
        return Response({
            "ok": ok,
            "detail": detail,
            "transport": {GMAIL: "Gmail", "brevo": "Brevo"}.get(transport, "off"),
            "sender": gmail_user() if transport == GMAIL else settings.BREVO_SENDER_EMAIL,
            "recipient": getattr(request.user, "email", ""),
            "key_configured": mail_configured(),
        })


class GoogleAuthConfigView(generics.GenericAPIView):
    """Tells the login page whether to render the Google button.

    The client ID is public by design (it ships in the page anyway), but
    serving it from here means the frontend does not need a rebuild to turn
    Google Sign-In on or off — only the API's environment changes.
    """

    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    serializer_class = None

    def get(self, request):
        from django.conf import settings as django_settings
        client_id = django_settings.GOOGLE_OAUTH_CLIENT_ID
        return Response({
            "enabled": bool(client_id),
            "client_id": client_id,
            "allowed_domains": django_settings.GOOGLE_ALLOWED_DOMAINS,
        })


class MeView(generics.RetrieveAPIView):
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        return self.request.user


class ChangePasswordView(generics.GenericAPIView):
    serializer_class = ChangePasswordSerializer
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        user = request.user
        refused = lock_refusal(user, request)
        if refused is not None:
            return refused
        serializer = self.get_serializer(data=request.data, context={"request": request})
        if not serializer.is_valid():
            if "current_password" in serializer.errors and _posted(request, "current_password"):
                count_wrong_password(user, request)
            raise ValidationError(serializer.errors)
        serializer.save()
        record_change(user, "changed", request)
        # Every token minted under the old password stopped working the moment
        # it changed - see accounts/token_auth.py. Saying so here means the two
        # screens that change a password do not each decide for themselves
        # whether to sign the person out.
        return Response({"detail": "Password changed.", "reauthenticate": True},
                        status=status.HTTP_200_OK)


class MyProfileView(generics.RetrieveUpdateAPIView):
    """A person's own optional details. Theirs, and only theirs.

    There is deliberately no id in the URL and no way to name another
    account: get_object returns request.user's row and nothing else, which is
    the same rule ChangePasswordView follows. An endpoint that took an id
    would need a permission check, and a permission check is a thing that can
    be got wrong.

    The row is created on first write rather than with the account, so an
    account that never opens this page never gets one.
    """

    serializer_class = UserProfileSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        profile, _ = UserProfile.objects.get_or_create(user=self.request.user)
        return profile


def _photo_response(request, profile):
    """The picture's bytes with the caching rules, or 404.

    The version is in the address (`?v=`), so a copy fetched for the current
    version can be kept for a year: a new photo is a new address. Without a
    matching `v` the browser must ask again (the ETag makes that cheap). It is
    `private` because the image is somebody's face behind a sign-in; a shared
    cache must never keep it.
    """
    from django.http import FileResponse, HttpResponse
    version = profile.photo_version if profile else None
    if not version:
        return Response({"detail": "No photo."}, status=status.HTTP_404_NOT_FOUND)
    small = request.query_params.get("size") == str(photos.SMALL)
    field = profile.photo_small if small else profile.photo
    etag = f'"{version}"'
    if request.headers.get("If-None-Match") == etag:
        response = HttpResponse(status=304)
    else:
        try:
            handle = field.open("rb")
        except (FileNotFoundError, ValueError):
            return Response({"detail": "No photo."}, status=status.HTTP_404_NOT_FOUND)
        response = FileResponse(handle, content_type="image/webp")
    current = request.query_params.get("v") == version
    response["Cache-Control"] = (
        "private, max-age=31536000, immutable" if current else "private, no-cache")
    response["ETag"] = etag
    response["X-Content-Type-Options"] = "nosniff"
    return response


class PeoplePhotosView(APIView):
    """Which active accounts have a picture, and which version of it.

    The answer is only `{"<user id>": "<version>"}`: no names, no roles. A
    screen already knows whom it is showing; this says which face to fetch, so
    no payload has to carry a photo field. One query whatever the number of
    users. Pending, archived and declined accounts are left out, matching the
    per-user route.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        rows = (UserProfile.objects
                .filter(user__status=User.ACTIVE)
                .exclude(photo="").exclude(photo__isnull=True)
                .values_list("user_id", "photo"))
        out = {}
        for user_id, name in rows:
            version = photos.version_of(name)
            if version:
                out[str(user_id)] = version
        return Response(out)


class MyPhotoView(APIView):
    """Your own profile picture. No id, the `auth/me/` rule.

    GET reads either rendition, PUT replaces it, DELETE removes it. Only the
    two writes are throttled: reading is cheap and the screen reads often.
    """
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser]
    throttle_scope = "profile_photo"

    def get_throttles(self):
        return [] if self.request.method in ("GET", "HEAD", "OPTIONS") else super().get_throttles()

    def get(self, request):
        profile = UserProfile.objects.filter(user=request.user).first()
        return _photo_response(request, profile)

    def put(self, request):
        upload = request.FILES.get("photo")
        if upload is None:
            return Response({"detail": "Choose a picture to upload."},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            large, small = photos.process(upload)
        except photos.PhotoError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        name_large, name_small = photos.new_names()
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        old = [f.name for f in (profile.photo, profile.photo_small) if f and f.name]
        storage = profile.photo.storage
        saved = []
        try:
            with transaction.atomic():
                for name, data in ((name_large, large), (name_small, small)):
                    saved.append(storage.save(name, ContentFile(data)))
                profile.photo, profile.photo_small = saved
                profile.save(update_fields=["photo", "photo_small", "updated_at"])
                # Old files go only once the new row is really committed: a
                # rollback must not leave a profile pointing at deleted files.
                transaction.on_commit(lambda: [storage.delete(n) for n in old])
        except Exception:
            for name in saved:
                storage.delete(name)
            raise
        return Response({"photo_version": profile.photo_version})

    def delete(self, request):
        profile = UserProfile.objects.filter(user=request.user).first()
        if profile is None or not profile.photo:
            return Response({"photo_version": None})
        old = [f.name for f in (profile.photo, profile.photo_small) if f and f.name]
        storage = profile.photo.storage
        with transaction.atomic():
            profile.photo = None
            profile.photo_small = None
            profile.save(update_fields=["photo", "photo_small", "updated_at"])
            transaction.on_commit(lambda: [storage.delete(n) for n in old])
        return Response({"photo_version": None})


class AgencyProfileView(generics.RetrieveUpdateAPIView):
    """The agency's own details, as printed on its reports.

    One row, so no id in the path. Anyone signed in may read it - a printed
    report is assembled in the reader's browser and needs the agency's
    name and address - but only an administrator writes it, the same split as the rest of
    Settings. Nothing here is about a child or a person's account.
    """

    serializer_class = AgencyProfileSerializer

    def get_permissions(self):
        if self.request.method in permissions.SAFE_METHODS:
            return [permissions.IsAuthenticated()]
        return [IsAdministrator()]

    def get_object(self):
        return AgencyProfile.load()


class AgencyContactView(APIView):
    """The office address and contact details, for the public homepage.

    No sign-in and no authentication at all, so it can never send a visitor to
    the sign-in page. Only those two fields, and it reads without creating the
    row (AgencyProfile.load() would write one).
    """

    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_scope = "agency_contact"

    def get(self, request):
        profile = AgencyProfile.objects.filter(pk=1).first()
        return Response({
            "office_address": profile.office_address if profile else "",
            "contact_details": profile.contact_details if profile else "",
        })


class MyPhoneView(generics.GenericAPIView):
    """Your own mobile number: set it, and prove it is yours.

    Bound to request.user and taking no id, like the profile endpoint beside
    it. POST starts verification by texting a code; PUT confirms one.

    Kept off the ordinary user-edit path on purpose. An administrator can type
    a number into somebody's record, but only the person holding the handset
    can mark it verified, and only a verified number ever gets a message.
    """

    permission_classes = [permissions.IsAuthenticated]
    serializer_class = None

    def get(self, request):
        user = request.user
        return Response({
            "phone": user.phone,
            "phone_display": phone_as_typed(user.phone),
            "phone_verified": user.phone_verified,
        })

    def post(self, request):
        """Send a code to the number supplied."""
        try:
            number = normalise_ph_mobile(request.data.get("phone"))
        except InvalidPhilippineMobile as exc:
            return Response({"phone": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        if not number:
            return Response({"phone": "Enter your mobile number."},
                            status=status.HTTP_400_BAD_REQUEST)

        if request.user.phone_verified and request.user.phone == number:
            # Nothing to prove: a code here is two paid credits to confirm
            # what is already confirmed.
            return Response({"detail": "This number is already verified.",
                             "already_verified": True},
                            status=status.HTTP_200_OK)
        try:
            result = start_phone_verification(request.user, number)
        except TooManyCodes as exc:
            return Response({"detail": str(exc)},
                            status=status.HTTP_429_TOO_MANY_REQUESTS)
        if result.outcome == UNKNOWN:
            # The gateway's answer was lost: the code may be on the handset
            # and it is kept, so the person types it if it comes.
            return Response({"detail": "We could not confirm that the code was "
                                       "sent. It may still arrive; if it does "
                                       "not within a minute or two, ask again.",
                             "unconfirmed": True},
                            status=status.HTTP_200_OK)
        if not result.ok:
            # The gateway's own words. A code that never arrives with no
            # explanation is how the mail integration cost a day.
            return Response({"detail": result.detail},
                            status=status.HTTP_502_BAD_GATEWAY)
        return Response({"detail": f"We sent a code to {phone_as_typed(number)}. "
                                   f"It expires in 10 minutes."},
                        status=status.HTTP_200_OK)

    def put(self, request):
        """Confirm the code, which is what marks the number usable."""
        ok, message = confirm_phone_verification(
            request.user, request.data.get("code"))
        if not ok:
            return Response({"code": message}, status=status.HTTP_400_BAD_REQUEST)
        log_activity(request.user, ActivityLog.UPDATED, ActivityLog.SECURITY,
                     entity_type="User", entity_label="Verified own mobile number",
                     entity_id=request.user.id)
        return Response({"detail": message,
                         "phone": request.user.phone,
                         "phone_display": phone_as_typed(request.user.phone),
                         "phone_verified": True}, status=status.HTTP_200_OK)

    def delete(self, request):
        """Stop texts without waiting for an administrator."""
        user = request.user
        user.phone = ""
        user.phone_verified = False
        user.save(update_fields=["phone", "phone_verified", "updated_at"])
        return Response({"detail": "Number removed. You will not get text "
                                   "notifications.", "phone": "",
                         "phone_verified": False}, status=status.HTTP_200_OK)


class MyEmailNotificationsView(generics.GenericAPIView):
    """Which emails you get: one switch per email, for your own role.

    Bound to request.user and taking no id, like the phone endpoint beside it.
    Only the caller's role's emails are listed (an administrator has none), and
    only those can be changed: a psychologist cannot switch off, or on, a
    social worker's email, and a key outside the catalogue is refused rather
    than stored. A row in EmailOptOut means OFF, so an account that never
    opened the card is on for everything (accounts/email_notifications.py).
    """

    permission_classes = [permissions.IsAuthenticated]
    serializer_class = None

    def _state(self, user):
        off = set(EmailOptOut.objects.filter(user=user).values_list("kind", flat=True))
        return {
            "address": user.email,
            "sending": email_notifications.sending(),
            "kinds": [{"key": k.key, "label": k.label, "description": k.description,
                       "enabled": k.key not in off}
                      for k in email_notifications.kinds_for(user)],
        }

    def get(self, request):
        return Response(self._state(request.user))

    def put(self, request):
        """Change only the emails named. Everything is checked before anything
        is written, so a request with one bad entry changes none of them."""
        user = request.user
        wanted = request.data.get("enabled") if hasattr(request.data, "get") else None
        if not isinstance(wanted, dict):
            return Response({"enabled": "Send which emails to turn on or off, like "
                                        '{"enabled": {"case_request": false}}.'},
                            status=status.HTTP_400_BAD_REQUEST)
        yours = {k.key for k in email_notifications.kinds_for(user)}
        for key, value in wanted.items():
            if key not in yours:
                return Response({"enabled": f'"{key}" is not one of your email '
                                            "notifications."},
                                status=status.HTTP_400_BAD_REQUEST)
            if not isinstance(value, bool):
                return Response({"enabled": f'"{key}" must be true or false.'},
                                status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            for key, value in wanted.items():
                if value:
                    EmailOptOut.objects.filter(user=user, kind=key).delete()
                else:
                    EmailOptOut.objects.get_or_create(user=user, kind=key)
        return Response(self._state(user))


class SmsConfigTestView(generics.GenericAPIView):
    """Ask the gateway, and print exactly what it says.

    The mirror of the email test button, and it exists for the same reason:
    every SMS send is fire-and-forget on a background thread, so a refused
    message looks precisely like a delivered one from the outside. This is
    synchronous, and it reports the gateway's own words.

    Sends only to the administrator's own verified number — a diagnostic that
    can text arbitrary numbers is a diagnostic somebody will point at a
    stranger.
    """

    permission_classes = [IsAdministrator]
    serializer_class = None

    def get(self, request):
        """Confirm the key and the balance without spending a message.

        GET asks, POST sends - which is the ordinary meaning of both verbs and
        also the order somebody should do them in. PhilSMS ships five free
        credits and has no sandbox, so the key has to be diagnosable without
        burning one, and this needs no verified handset either: requiring one
        first is what made a bad key hard to tell from a bad number.
        """
        result = check_gateway()
        return Response({
            "ok": result.ok,
            "detail": result.detail,
            "provider": settings.SMS_PROVIDER or "console",
            "sender": settings.SMS_SENDER_NAME or "(the gateway default)",
        }, status=status.HTTP_200_OK)

    def post(self, request):
        user = request.user
        # Verified, not merely present. Migration 0008 copied numbers out of
        # contact_details unverified, so an administrator can have a number
        # nobody has proved - and a typo there is a stranger's handset.
        if not user.phone or not user.phone_verified:
            return Response(
                {"ok": False,
                 "detail": "Add and verify your own mobile number first, "
                           "under your profile (the account menu, top right "
                           "> See your profile > Mobile number). This sends "
                           "the test to you, not to anyone else."},
                status=status.HTTP_400_BAD_REQUEST)
        # A different reference each time. The gateway's own guidance is that
        # repeatedly sending nearly identical text to one number is classified
        # as spam by the telcos, and this is the single message an
        # administrator sends over and over while getting the key right.
        reference = f"{secrets.randbelow(1_000_000):06d}"
        result = send_sms(
            user.phone,
            sms_catalogue.render("config_test", reference=reference),
            "config_test",
            requested_by=user)
        return Response({
            "ok": result.ok,
            "detail": result.detail,
            "provider": settings.SMS_PROVIDER,
            "sender": settings.SMS_SENDER_NAME or "(the gateway default)",
            "recipient": phone_as_typed(user.phone),
        }, status=status.HTTP_200_OK)


class UserViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdministrator]
    # No DELETE. `archive` is how an account ends - it keeps the row, and
    # keeping it is what stops a declined address registering again.
    #
    # The sharp end: archive refuses to touch the last active administrator,
    # because an agency with no administrator has no way to make one. DELETE
    # answered 204 to that same request and left zero administrators behind.
    # A guard on one verb is not a guard.
    http_method_names = ["get", "post", "put", "patch", "head", "options"]

    # Unpaginated on purpose, and this is the reasoning rather than an
    # oversight. RACCO I is one regional office: a handful of psychologists,
    # perhaps a dozen staff, one administrator. That set does not grow with
    # caseload the way children and activity entries do, and the directory
    # filters and sorts client-side so the whole list is what the screen wants
    # anyway.
    #
    # What DOES grow without bound is declined Google sign-ups. They are
    # archived rather than deleted — that is what stops a refused address
    # asking again — and the directory asks for include_archived=true, so they
    # accumulate in every page load. At a few a month that is invisible; at a
    # few thousand it is not.
    #
    # The threshold to act on: when declined requests pass roughly 500, add
    # server-side pagination and move search into the queryset. Until then this
    # is one query returning a few dozen rows, and pagination would be
    # machinery around a list that fits on a screen.
    pagination_class = None

    def get_queryset(self):
        # The profile rides along for `photo_version`: without it the directory
        # asks one more question per account.
        qs = (User.objects.select_related("role", "requested_role", "profile")
              .order_by("last_name", "first_name"))
        # Hiding archived users is a *list* concern only. Detail routes have to
        # reach a deactivated account by id — otherwise reactivate/ is
        # unreachable for exactly the users it exists to serve.
        if self.action == "list" and self.request.query_params.get("include_archived") != "true":
            qs = qs.exclude(status=User.ARCHIVED)
        return qs

    def get_serializer_class(self):
        if self.action in ("create", "update", "partial_update"):
            return UserWriteSerializer
        return UserSerializer

    # What the label says after the name, for the updates the ISA's console has
    # to tell apart from an ordinary edit (see ActivityLog.kind). A reset and a
    # reactivation are both saves of the account with the same action, so
    # without a kind they read as a changed phone number.
    _KIND_NOTES = {
        ActivityLog.KIND_RESET: "password reset",
        ActivityLog.KIND_REACTIVATE: "account reactivated",
    }

    def _log(self, user, action_name, kind=""):
        name = user.fullname or user.email
        note = self._KIND_NOTES.get(kind)
        log_activity(
            self.request.user, action_name, ActivityLog.USER,
            entity_type="User",
            entity_label=f"{name} — {note}" if note else name,
            entity_id=user.id, kind=kind)

    def create(self, request, *args, **kwargs):
        """Invite someone, or add an Administrator.

        Anyone but an Administrator is invited by Gmail address: the account is
        created active with that role and no password, and they sign in with a
        code mailed to the address (the first sign-in proves the inbox). The
        response is the user plus `invitation_queued`.

        An Administrator signs in with a password (the code door never serves
        one), so that path still issues a server-generated temporary password,
        returned exactly once with `email_queued` and `sms_queued`. Any
        client-supplied password is ignored by the serializer."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role = serializer.validated_data["role"]
        if role.role_name != Role.ADMINISTRATOR:
            return self._invite(request, serializer, role)
        user = serializer.save()
        temp_password = _generate_temp_password()
        user.set_password(temp_password)
        user.must_change_password = True
        update_fields = ["password", "must_change_password", "updated_at"]
        # Single-admin handover: a new Administrator created while another
        # admin is active takes over at first login (accounts/serializers.py).
        if (User.objects.filter(role__role_name=Role.ADMINISTRATOR,
                                status=User.ACTIVE).exclude(pk=user.pk).exists()):
            user.admin_takeover_pending = True
            update_fields.append("admin_takeover_pending")
        user.save(update_fields=update_fields)
        email_queued = send_temporary_password_notification(user, temp_password)
        # The password travels by email only. This says one is waiting.
        sms_queued = notify_temporary_password(user)
        self._log(user, ActivityLog.CREATED)
        data = UserSerializer(user).data
        data["temp_password"] = temp_password
        data["email_queued"] = email_queued
        data["sms_queued"] = sms_queued
        return Response(data, status=status.HTTP_201_CREATED)

    def _invite(self, request, serializer, role):
        with transaction.atomic():
            user = serializer.save()
            # The code sign-in proves the inbox, so nothing is claimed here.
            user.must_change_password = False
            user.save(update_fields=["must_change_password", "updated_at"])
            if role.role_name == Role.PSYCHOLOGIST:
                # The ISA vetted them by inviting them.
                profile, _ = UserProfile.objects.get_or_create(user=user)
                profile.verified_at = timezone.now()
                profile.verified_by = request.user
                profile.save(update_fields=["verified_at", "verified_by", "updated_at"])
            self._log(user, ActivityLog.CREATED)
            invitation_queued = send_account_invitation(user, role, request.user)
        data = UserSerializer(user).data
        data["invitation_queued"] = invitation_queued
        return Response(data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        # One transaction around the check and the save: a change of role locks
        # the account's row while it counts the records it holds
        # (UserWriteSerializer.validate_role), and the lock must last until the
        # save, or a transfer could move a record in between.
        with transaction.atomic():
            return super().update(request, *args, **kwargs)

    def perform_update(self, serializer):
        # What the form sent and what was held, so the log can tell a change of
        # role from an edit. A change of role writes its own line, which names
        # both roles (UserWriteSerializer.update); a second "edited" line for
        # the same save would only say less. The edit form resends every field,
        # so it is what CHANGED besides the role that earns the ordinary line.
        before = {k: getattr(serializer.instance, k, None) for k in serializer.validated_data}
        user = serializer.save()
        changed = {k for k, v in before.items() if getattr(user, k, None) != v}
        if changed - {"role"} or not changed:
            self._log(user, ActivityLog.UPDATED)

    @action(detail=True, methods=["get"], url_path="photo",
            permission_classes=[permissions.IsAuthenticated])
    def photo(self, request, pk=None):
        """An account's picture. Any signed-in account may see an ACTIVE
        account's; one that is pending, archived or declined belongs to its
        owner and the ISA only, so a stranger's sign-up cannot put a face in
        front of staff. Everything else is 404, not 403: whether somebody has
        a photo is not something to confirm."""
        # The router takes any text as a pk; a non-number is simply not found
        # (it would otherwise raise inside the query for an administrator).
        if not str(pk).isdigit():
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        role = getattr(getattr(request.user, "role", None), "role_name", None)
        if str(request.user.pk) != str(pk) and role != Role.ADMINISTRATOR:
            if not User.objects.filter(pk=pk, status=User.ACTIVE).exists():
                return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        profile = UserProfile.objects.filter(user_id=pk).first()
        return _photo_response(request, profile)

    @action(detail=True, methods=["post"])
    def archive(self, request, pk=None):
        self.get_object()  # permission and 404, as for every detail route
        with transaction.atomic():
            # Locked and re-read: two moves arriving together must not both
            # win.
            user = User.objects.select_for_update().get(pk=pk)
            if user.status == User.ARCHIVED:
                return Response({"detail": "This account is already deactivated."},
                                status=status.HTTP_400_BAD_REQUEST)
            if user.is_last_active_administrator():
                return Response(
                    {"detail": "This is the only administrator account. Create the "
                               "replacement administrator first — that hands over "
                               "properly — then deactivate this one."},
                    status=status.HTTP_400_BAD_REQUEST)
            # A queryset update skips User.save, so is_active is passed along.
            if not USER_LIFECYCLE.move(
                    user, User.ARCHIVED,
                    extra={"is_active": is_active_for(User.ARCHIVED)}):
                return Response({"detail": LOST_RACE}, status=status.HTTP_409_CONFLICT)
            self._log(user, ActivityLog.ARCHIVED)
        return Response({"status": "archived"}, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"])
    def reactivate(self, request, pk=None):
        """Undo a deactivation. Administrators are deliberately excluded: a
        deactivated administrator can only come back through a brand-new
        account (product decision 2026-07-18), and a reactivate route would
        quietly reopen the handover path that decision closed.

        The old password is left working — an account is usually deactivated
        when someone leaves, so it is flagged for a forced change instead:
        whoever comes back signs in once with the old credentials and has to
        set a new password before they reach any case data.

        That flag is set only where there is a password to change. An account
        created through the Google door has `set_unusable_password()`, and the
        gate the flag raises asks for the CURRENT password and checks it with
        `check_password()` — which no value can satisfy on an unusable one. So
        flagging a Google colleague on the way back in forced nothing and shut
        them out for good; the only route back was a new account. They
        re-authenticate with Google, which is the credential they actually
        have."""
        user = self.get_object()
        if user.status != User.ARCHIVED:
            return Response({"detail": "This account is already active."},
                            status=status.HTTP_400_BAD_REQUEST)
        if user.role and user.role.role_name == Role.ADMINISTRATOR:
            return Response(
                {"detail": "A deactivated administrator cannot be reactivated. "
                           "Create a new administrator account instead."},
                status=status.HTTP_400_BAD_REQUEST)
        # A declined old request is also an archived account, and it has no
        # role because it was never approved. Reactivating one would turn a
        # refused stranger into an active account — this route is the undo for
        # a deactivated colleague, not a second chance.
        if user.role_id is None:
            return Response(
                {"detail": "This account was never approved, so there is "
                           "nothing to restore. They can sign up again with "
                           "Gmail only if the address is not blocked."},
                status=status.HTTP_400_BAD_REQUEST)
        # The status moves first; a lost race changes nothing else.
        with transaction.atomic():
            if not USER_LIFECYCLE.move(
                    user, User.ACTIVE, expected=User.ARCHIVED,
                    extra={"is_active": is_active_for(User.ACTIVE),
                           "must_change_password": user.has_usable_password()}):
                return Response({"detail": LOST_RACE}, status=status.HTTP_409_CONFLICT)
        self._log(user, ActivityLog.UPDATED, ActivityLog.KIND_REACTIVATE)
        return Response(
            {"status": user.status,
             "must_change_password": user.must_change_password},
            status=status.HTTP_200_OK)

    @action(detail=True, methods=["get"])
    def activity(self, request, pk=None):
        """This account's recent history, both directions.

        What they DID answers the question an agency accountable under RA
        10173 actually has to answer — who opened this child's record. What was
        done TO the account is the other half of the same story: who issued
        them a password, who approved them, who deactivated them. Either alone
        leaves a gap someone could hide in, so the two streams are merged and
        each entry says which it is.
        """
        user = self.get_object()
        entries = list(
            ActivityLog.objects
            .filter(Q(actor=user) | Q(entity_type="User", entity_id=user.id))
            # A move of records writes a line for each record and a sentence
            # for each worker told (children/transfer.py): 25 lines of one
            # move would be the whole drawer, and its sentence twice. The
            # drawer keeps the sentence once; the rest is in the table.
            # A copy written for a record's social worker repeats the line
            # the actor's own entry already shows.
            .exclude(kind__in=[ActivityLog.KIND_MOVE_DETAIL, ActivityLog.KIND_MOVE_COPY,
                               ActivityLog.KIND_HOLDER_COPY])
            .order_by("-created_at")[:25])
        data = ActivityLogSerializer(entries, many=True).data
        for row, entry in zip(data, entries):
            # The drawer has to distinguish "she archived a case" from "her
            # account was archived" — same verb, opposite meaning.
            row["by_them"] = entry.actor_id == user.id
        return Response(data)

    @action(detail=True, methods=["post"], url_path="verify")
    def verify(self, request, pk=None):
        """The ISA verifies a psychologist: from now on social workers may ask
        them to take a case (accounts/verification.py).

        Idempotent: an account already verified answers 200 and writes nothing
        more. Only a psychologist is verified."""
        user = self.get_object()
        if not (user.role and user.role.role_name == Role.PSYCHOLOGIST):
            return Response({"detail": "Only a psychologist is verified."},
                            status=status.HTTP_400_BAD_REQUEST)
        profile, _ = UserProfile.objects.get_or_create(user=user)
        if profile.verified_at is None:
            profile.verified_at = timezone.now()
            profile.verified_by = request.user
            profile.save(update_fields=["verified_at", "verified_by", "updated_at"])
            log_activity(
                request.user, ActivityLog.UPDATED, ActivityLog.USER,
                entity_type="User", entity_id=user.id,
                entity_label=f"{user.fullname or user.email} - verified",
                kind=ActivityLog.KIND_VERIFIED)
        return Response(UserSerializer(user).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="reset-password")
    def reset_password(self, request, pk=None):
        """Admin-issued temporary password. Never accepts a password from the
        request — always generated server-side and returned exactly once."""
        user = self.get_object()
        # It would end the session asking, and hand the one account that runs
        # the system a password nobody else can help it recover.
        if user.pk == request.user.pk:
            return Response({"detail": "Change your own password from My Profile."},
                            status=status.HTTP_400_BAD_REQUEST)
        # Deliberately "not ACTIVE" rather than "is ARCHIVED": a pending
        # account has no role yet, and issuing it a password would hand out a
        # working credential before anyone approved the person.
        if user.status != User.ACTIVE:
            return Response(
                {"detail": "Cannot reset the password for an inactive or archived user."},
                status=status.HTTP_400_BAD_REQUEST)
        temp_password = _generate_temp_password()
        user.set_password(temp_password)
        user.must_change_password = True
        user.save(update_fields=["password", "must_change_password", "updated_at"])
        email_queued = send_temporary_password_notification(user, temp_password)
        # The password travels by email only. This says one is waiting.
        sms_queued = notify_temporary_password(user)
        self._log(user, ActivityLog.UPDATED, ActivityLog.KIND_RESET)
        return Response({"temp_password": temp_password,
                         "email_queued": email_queued,
                         "sms_queued": sms_queued},
                        status=status.HTTP_200_OK)


class RoleListView(generics.ListAPIView):
    permission_classes = [IsAdministrator]
    pagination_class = None
    serializer_class = RoleSerializer

    def get_queryset(self):
        # Only the rows the code knows (Role.NAMES): a row added by hand is not
        # a role anybody can be given.
        return Role.objects.filter(role_name__in=Role.NAMES).order_by("role_name")


class PsychologistListView(generics.GenericAPIView):
    """Active psychologists + current caseload (active assigned children).
    Admin + Staff so Staff can populate the assign picker and gauge workload."""
    permission_classes = [KeepsRecords]
    pagination_class = None

    def get(self, request):
        # Only the ones a case may be sent to: a psychologist who signed up on
        # their own waits for the ISA to verify them (accounts/verification.py).
        qs = (verification.offerable_psychologists()
              .annotate(caseload=Count("assigned_children",
                                       filter=Q(assigned_children__status=Child.ACTIVE)))
              .order_by("last_name", "first_name"))
        return Response([
            # Not `fullname or p.email`: this list is rendered as a dropdown
            # of names, and a psychologist who has not filled in their name
            # should not have their address shown to everyone who opens it.
            {"id": p.id, "name": display_name(p), "caseload": p.caseload}
            for p in qs
        ])
