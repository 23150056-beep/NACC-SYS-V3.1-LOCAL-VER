from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models, transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone

from accounts.managers import UserManager


class Role(models.Model):
    ADMINISTRATOR = "Administrator"
    PSYCHOLOGIST = "Psychologist"
    STAFF = "Staff"
    OFFICER = "Officer"
    # The role rows that must exist. Not who may use the system: that is
    # accounts.capabilities.EVERY_ROLE, which gains the Officer in a later
    # work package.
    NAMES = (ADMINISTRATOR, PSYCHOLOGIST, STAFF, OFFICER)

    role_name = models.CharField(max_length=50, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tbl_role"

    def __str__(self):
        return self.role_name


class User(AbstractUser):
    ACTIVE = "active"
    # Signed up through Google but not yet approved by an administrator. Holds
    # no role and reaches nothing: the account exists only so a human has
    # something to approve.
    PENDING = "pending"
    ARCHIVED = "archived"
    # Signed up with a Gmail address and proved it, but has not yet chosen a
    # role and filled in their details. Like PENDING it cannot authenticate
    # (is_active follows status) and holds no role; unlike PENDING nobody
    # approves it - finishing set-up is what makes it ACTIVE
    # (accounts/code_views.py SetupView).
    SETUP = "setup"
    STATUS_CHOICES = [
        (ACTIVE, "Active"), (PENDING, "Pending approval"), (ARCHIVED, "Archived"),
        (SETUP, "Setting up"),
    ]

    email = models.EmailField(unique=True)
    # What uniqueness and lookups use (accounts/gmail.py): the normalised form
    # for a Gmail address, the lowercased address for any other. Derived in
    # save(), never typed. Null only for a row whose backfill collided.
    email_key = models.CharField(
        max_length=254, unique=True, null=True, blank=True, editable=False)
    # Created through the open Gmail sign-up, not by an administrator or the
    # old request queue. The ISA's "New accounts" tile and the psychologist
    # verification read it.
    self_signup = models.BooleanField(default=False, db_default=False)
    middle_initial = models.CharField(max_length=5, blank=True)
    contact_details = models.CharField(max_length=50, blank=True)
    # The number a text message goes to, stored the way a gateway wants it
    # (+639XXXXXXXXX) rather than the way somebody typed it. contact_details
    # stays for anything else worth recording — a landline, an extension —
    # because a field that has to be machine-readable and a field that has to
    # be human-readable are not the same field.
    #
    # Never write to this directly. accounts.phone.normalise_ph_mobile is the
    # one thing that decides what a valid number is.
    phone = models.CharField(max_length=16, blank=True, default="")
    # Whether the person has proved they can receive at that number, by
    # entering a code sent to it. An unverified number is a number somebody
    # typed — texting a temporary password to a typo is worse than not
    # texting at all, so the senders check this.
    phone_verified = models.BooleanField(default=False)
    # Whether the address has been proved to exist. False for a typed
    # sign-up until a code is confirmed; true from the start for a Google
    # one, which Google already verified. Approval emails a temporary
    # password, so this is the gate on issuing a credential to a typo.
    email_verified = models.BooleanField(default=False)
    role = models.ForeignKey(
        Role, on_delete=models.PROTECT, null=True, blank=True, related_name="users"
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=ACTIVE)
    # Set whenever an admin issues a temporary password. Server-side
    # enforcement (see accounts/authentication.py) blocks all other API
    # access until the user sets their own password.
    must_change_password = models.BooleanField(default=False)
    # Single-admin handover: set when this user is created as the successor
    # Administrator while another admin is still active. Their FIRST login
    # archives every other admin account and clears the flag (see
    # accounts/serializers.py LoginSerializer).
    admin_takeover_pending = models.BooleanField(default=False)
    # Google's stable subject identifier, stored the first time this account
    # signs in with Google. Matching on `sub` rather than email from then on
    # means a Google-side email change cannot hand someone else's session to
    # this account, and cannot lock this user out of their own.
    google_sub = models.CharField(
        max_length=255, unique=True, null=True, blank=True, editable=False)
    # What the person said about themselves when they signed up with Google.
    # A CLAIM, never a grant. Nothing in the permission system may read this
    # field — only the approval endpoint does, and only to pre-fill the
    # administrator's choice. `role` stays null until a human decides.
    requested_role = models.ForeignKey(
        Role, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="access_requests", editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username"]

    objects = UserManager()

    class Meta:
        db_table = "tbl_user"

    def save(self, *args, **kwargs):
        """`status` is the domain truth; `is_active` is what actually gates
        authentication (Django's ModelBackend and SimpleJWT both check it, and
        neither has heard of `status`). Deriving one from the other here means
        the two cannot drift, and — the reason it exists — a status added
        later cannot accidentally authenticate because someone forgot to set
        `is_active` alongside it. A new account sets `status` and nothing else.

        Status moves go through accounts.lifecycle.USER_LIFECYCLE.move() with
        extra={"is_active": is_active_for(status)}. move() is a conditional
        queryset update, so it skips this method and the caller derives
        is_active itself; what it buys is that a stale copy cannot win a
        race. An edit's save leaves status out of update_fields (see
        config.lifecycle.Lifecycle.edit_fields).
        """
        from accounts.gmail import email_key

        self.is_active = self.status == self.ACTIVE
        self.email_key = email_key(self.email)
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            update_fields = set(update_fields)
            if "status" in update_fields:
                update_fields |= {"is_active"}
            if "email" in update_fields:
                update_fields |= {"email_key"}
            kwargs["update_fields"] = update_fields
        super().save(*args, **kwargs)

    def is_last_active_administrator(self):
        """Is this the only administrator left who can still sign in?

        Nothing in the product can mint a replacement: approving an access
        request refuses the role, reactivating refuses administrators outright,
        and creating one needs an administrator already signed in. The seeded
        administrator is also the Django superuser, so /admin/ goes down with
        it (is_active follows status). Deactivating this account therefore
        leaves direct database access as the only way back into the system —
        which is why both doors that could do it, archive/ and a plain status
        edit, ask here first.
        """
        if not (self.role and self.role.role_name == Role.ADMINISTRATOR):
            return False
        return not (type(self).objects
                    .filter(role__role_name=Role.ADMINISTRATOR, status=self.ACTIVE)
                    .exclude(pk=self.pk).exists())

    @property
    def fullname(self):
        parts = [self.first_name, self.middle_initial, self.last_name]
        return " ".join(p for p in parts if p)

    def __str__(self):
        return self.email


class UserProfile(models.Model):
    """The handful of things a person may say about themselves.

    Deliberately its own table rather than three more columns on User, and the
    reason is concrete: UserSerializer backs /api/users/, the directory every
    administrator opens. Anything added to User shows up there. Keeping this
    separate means profile data stays out of that screen by construction
    rather than by somebody remembering not to add it to a field list.

    Optional by definition — a row is created on first save, and an account
    without one is normal, not incomplete.

    No home address. The earlier prototype asked for one; nothing in the
    system reads a staff member's home address, and collecting personal data
    with no purpose is the thing RA 10173 asks agencies not to do. If a
    process ever needs it, add it then, with a retention rule.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    # Stored as the bare "host/path" the serializer normalises to, never as
    # raw input: people type @handles, full URLs and everything between.
    facebook = models.CharField(max_length=200, blank=True, default="")
    twitter = models.CharField(max_length=200, blank=True, default="")
    instagram = models.CharField(max_length=200, blank=True, default="")
    # When the ISA verified this account, and who. A psychologist who signed
    # up on their own is not offered to social workers until this is set
    # (accounts/verification.py); psychologists that existed when migration
    # 0021 ran were marked then.
    verified_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+")
    # The profile picture, as two WebP squares (512 and 128) made by
    # accounts/photos.py. Kept here and not on User for the reason above: the
    # directory serializer must not pick up anything by accident.
    photo = models.FileField(null=True, blank=True, max_length=200)
    photo_small = models.FileField(null=True, blank=True, max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tbl_user_profile"

    @property
    def photo_version(self):
        from accounts.photos import version_of
        return version_of(self.photo.name if self.photo else None)

    def __str__(self):
        return f"Profile for {self.user.email}"


class AgencyProfile(models.Model):
    """Who the agency is: one row, pk=1.

    Agency-wide and set by an administrator in Settings. It holds the agency's
    name, the office address that calendar invites carry, and contact details.

    Blank is a valid state - an agency that has not filled it in prints lines
    to complete by hand, as the other printed forms do.
    """

    agency_name = models.CharField(max_length=200, blank=True, default="")
    office_address = models.TextField(max_length=500, blank=True, default="")
    contact_details = models.TextField(max_length=300, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tbl_agency_profile"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self):
        return self.agency_name or "Agency profile"


class PhoneVerification(models.Model):
    """The code texted to a number and waiting to be typed back, and how
    often this account has asked for one. One row per account.

    In the database for the reason SessionReminder is: the default cache
    lives in one process's memory, and gunicorn with more than one worker
    gave each worker its own. A code stored by the worker that sent it was
    "expired" to the worker that took the reply, and each worker kept its
    own count against the resend limits - which multiplied them.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="phone_verification")
    number = models.CharField(max_length=16, blank=True, default="")
    # Blank means no code is outstanding.
    code = models.CharField(max_length=12, blank=True, default="")
    tries = models.PositiveSmallIntegerField(default=0)
    expires_at = models.DateTimeField(null=True, blank=True)
    last_sent_at = models.DateTimeField(null=True, blank=True)
    window_started_at = models.DateTimeField(null=True, blank=True)
    sent_in_window = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "tbl_phone_verification"

    def __str__(self):
        return f"Phone verification for {self.user.email}"


class EmailCode(models.Model):
    """A six-digit code mailed to a Gmail address, for signing up or signing in
    (accounts/email_codes.py). One row per (address, purpose).

    In the database for the reason EmailVerification is: the cache is per
    process and gunicorn runs several. Keyed by `email_key` and not by a user,
    because a sign-up code exists before the account does. The code itself is
    never stored, only an HMAC of it, so a copy of this table cannot sign
    anybody in. `email` is where the code was actually mailed.
    """

    SIGNUP = "signup"
    SIGNIN = "signin"
    # A signed-in person proving they can read their own inbox before making a
    # password (accounts/password_views.py).
    PASSWORD = "password"
    PURPOSES = [(SIGNUP, "Sign up"), (SIGNIN, "Sign in"), (PASSWORD, "Make a password")]

    email_key = models.CharField(max_length=254)
    purpose = models.CharField(max_length=10, choices=PURPOSES)
    email = models.EmailField()
    # Blank means no code is outstanding.
    code_hash = models.CharField(max_length=64, blank=True, default="")
    tries = models.PositiveSmallIntegerField(default=0)
    expires_at = models.DateTimeField(null=True, blank=True)
    last_sent_at = models.DateTimeField(null=True, blank=True)
    window_started_at = models.DateTimeField(null=True, blank=True)
    sent_in_window = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tbl_email_code"
        constraints = [
            models.UniqueConstraint(fields=["email_key", "purpose"],
                                    name="one_email_code_per_address_and_purpose"),
        ]

    def __str__(self):
        return f"{self.purpose} code for {self.email_key}"


class IsaRecoveryUse(models.Model):
    """One server recovery key that has been used (accounts/isa_recovery.py).

    Only an HMAC of the value is kept, never the value, so a copy of this table
    cannot sign anybody in. The unique digest is what makes a key work once: a
    variable left set on the server would otherwise reset the ISA's new password
    at every restart.
    """

    digest = models.CharField(max_length=64, unique=True)
    used_at = models.DateTimeField()
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+")

    class Meta:
        db_table = "tbl_isa_recovery_use"

    def __str__(self):
        return f"Recovery key used {self.used_at:%Y-%m-%d}"


class WeeklyDigestSent(models.Model):
    """A weekly email already claimed for one person in one ISO week
    (accounts/email_notifications.py `send_weekly_unheld`).

    The row IS the claim: the sweep that inserts it sends the email, and a
    second sweep, in this process or another, hits the unique constraint and
    sends nothing. If the email could not be queued the row is deleted again,
    so the next sweep tries. `week` is "YYYY-Www" in the agency's time zone;
    `kind` is the catalogue key, so a second weekly email can share the table.
    Holds no count and no case, only that a week was dealt with.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="weekly_digests_sent")
    week = models.CharField(max_length=8)
    kind = models.CharField(max_length=40)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "tbl_weekly_digest_sent"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "week", "kind"], name="uniq_weekly_digest_per_week"),
        ]

    def __str__(self):
        return f"{self.kind} {self.week} for user {self.user_id}"


class EmailVerification(models.Model):
    """The code mailed to a typed sign-up address and waiting to be typed
    back, and how often this request has asked for one. One row per access
    request (accounts/email_verification.py).

    In the database for the reason PhoneVerification is: the default cache
    lives in one process's memory, so under gunicorn a code stored by the
    worker that sent it was "expired" to the worker that took the reply, and
    each worker kept its own count of guesses.

    Tied to the request's User row rather than keyed by address alone, so it
    goes when the account does and no address outlives the request it was
    collected for. `email` is the address the code was mailed to: a code
    counts only while that is still the request's address, so a code mailed
    to a typo that an administrator has since corrected cannot vouch for the
    corrected one.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="email_verification")
    # Lower-cased, as accounts.email_verification.normalise writes it.
    email = models.EmailField(db_index=True)
    # Blank means no code is outstanding.
    code = models.CharField(max_length=12, blank=True, default="")
    tries = models.PositiveSmallIntegerField(default=0)
    expires_at = models.DateTimeField(null=True, blank=True)
    # The resend limits, counted here for the reason PhoneVerification counts
    # its own: a cache counter is per worker and multiplies the allowance.
    last_sent_at = models.DateTimeField(null=True, blank=True)
    window_started_at = models.DateTimeField(null=True, blank=True)
    sent_in_window = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "tbl_email_verification"

    def __str__(self):
        return f"Email verification for {self.user.email}"


class SmsSend(models.Model):
    """One line for every text the system tried to send (accounts/sms.py).

    The limits are counted from this table rather than from the cache: the
    cache is per process, so under gunicorn each worker would keep its own
    count and the allowance would multiply by the worker count, and a restart
    would forget it. It is also the spend record the console reads.

    The number is kept as a keyed hash plus its last four digits - enough to
    count sends per number without a second table of custodians' phone numbers
    - and the text is not kept at all. `credits` is an estimate (what the
    gateway bills for the route and length), not a statement from the gateway.
    """

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    # A key of accounts/sms_catalogue.
    kind = models.CharField(max_length=40)
    # "normal" or "otp": which gateway route carried it.
    route = models.CharField(max_length=10)
    credits = models.PositiveSmallIntegerField(default=0)
    # "sent", "refused", "unknown" or "limited" - see accounts/sms.SmsResult.
    outcome = models.CharField(max_length=10)
    message_id = models.CharField(max_length=40, blank=True, default="")
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+")
    # What the text was about, as a reference: "child:42", "appointment:7",
    # "user:5". Never a name.
    subject = models.CharField(max_length=40, blank=True, default="")
    number_hash = models.CharField(max_length=64, db_index=True)
    number_tail = models.CharField(max_length=4)

    class Meta:
        db_table = "tbl_sms_send"

    def __str__(self):
        return f"{self.kind} ...{self.number_tail} {self.outcome}"


class EmailOptOut(models.Model):
    """One email a person has switched off (accounts/email_notifications.py).

    **A row means OFF.** No row means on, so a kind added to the catalogue
    later starts on for everybody, and an account that never opened the
    profile card gets every email its role is sent. Storing the "on" ones
    instead would leave all of them silently off until each person found the
    card.

    A table of its own rather than a column on User, so the release still
    serving while a deploy migrates is untouched: it never asks for this
    table, and the new one never asks for a column the old one lacks. `kind`
    is a catalogue key, kept as text and not checked against the catalogue
    here, because a key that was retired must not make an old row unreadable.
    Unique on (user, kind), so switching the same email off twice is one row.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="email_opt_outs")
    kind = models.CharField(max_length=40)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tbl_email_opt_out"
        constraints = [
            models.UniqueConstraint(fields=["user", "kind"],
                                    name="one_email_opt_out_per_user_and_kind"),
        ]

    def __str__(self):
        return f"{self.user_id} opted out of {self.kind}"


class EmailDelivery(models.Model):
    """One outcome of `children.notifications._post`: how an email left the
    server, so the ISA's console can say whether mail is failing (Render cannot
    read its own log, and each gunicorn worker has its own cache).

    Deliberately holds NO address, subject, text or code: only when, which
    kind of message (the log description, e.g. "sign-up verification code"),
    which transport and whether it went. Kept 30 days
    (`accounts.email_delivery.prune`)."""

    GMAIL, BREVO, CONSOLE = "gmail", "brevo", "console"
    TRANSPORTS = [(GMAIL, "Gmail"), (BREVO, "Brevo"), (CONSOLE, "Console")]
    SENT, FELL_BACK, FAILED = "sent", "fell_back", "failed"
    OUTCOMES = [(SENT, "Sent"), (FELL_BACK, "Sent by Brevo after Gmail failed"),
                (FAILED, "Failed")]

    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    description = models.CharField(max_length=80)
    transport = models.CharField(max_length=10, choices=TRANSPORTS)
    outcome = models.CharField(max_length=10, choices=OUTCOMES)

    class Meta:
        db_table = "tbl_email_delivery"

    def __str__(self):
        return f"{self.description}: {self.outcome} via {self.transport}"


class EmailSendRecord(models.Model):
    """One notification email NACC SYS queued, and whose action caused it
    (accounts/email_notifications.py; the limit in "Round four" of the design
    note).

    A row is the sum of what the limit needs and no more: WHO caused it
    (`actor`), who it went to (`recipient`), which email of the catalogue it
    was (`kind`, or "overflow" for the notice that says more are being held)
    and when. It holds no case, no child, no subject and no text, so a copy of
    this table says how often colleagues were emailed and nothing about why.

    **Rows are kept 25 hours.** The widest window the limit looks at is the
    last 24 hours, and the extra hour is slack for a clock that ran a little
    behind. `email_notifications.prune_send_records` deletes older ones, from
    the once-a-minute sweep and from the reminder run, so the table stays as
    small as a day of mail.

    In the database and not in the cache, for the reason the SMS limits are
    rows (PhoneVerification): the cache is per process, so under gunicorn each
    worker would count only the emails it queued, and a limit of 60 would
    really be 60 times the number of workers.

    `created_at` has a default and not `auto_now_add`, so a test can place a
    row in the past; `actor` is SET_NULL so deleting an account never takes
    its colleagues' accounting with it (the row ages out on its own).
    """

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="emails_caused")
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="emails_received")
    kind = models.CharField(max_length=40)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        db_table = "tbl_email_send_record"
        indexes = [
            models.Index(fields=["actor", "created_at"],
                         name="email_send_actor_time"),
            models.Index(fields=["actor", "recipient", "created_at"],
                         name="email_send_pair_time"),
        ]

    def __str__(self):
        return f"{self.kind} from {self.actor_id} to {self.recipient_id}"


class LocalBackup(models.Model):
    """One run of `manage.py backup_local` (accounts/local_backup.py): when,
    why, whether it was made and checked. Holds no passphrase, no folder path
    and no child data; `reason` is one plain sentence. Kept 90 days."""

    SCHEDULE, START, MANUAL = "schedule", "start", "manual"
    TRIGGERS = [(SCHEDULE, "Schedule"), (START, "Start-up"), (MANUAL, "Manual")]
    OK, FAILED, SKIPPED = "ok", "failed", "skipped"
    OUTCOMES = [(OK, "Made"), (FAILED, "Failed"), (SKIPPED, "Skipped")]

    started_at = models.DateTimeField(default=timezone.now, db_index=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    trigger = models.CharField(max_length=10, choices=TRIGGERS, default=MANUAL)
    outcome = models.CharField(max_length=10, choices=OUTCOMES)
    verified = models.BooleanField(default=False)
    file_name = models.CharField(max_length=80, blank=True, default="")
    size_bytes = models.BigIntegerField(default=0)
    reason = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        db_table = "tbl_local_backup"

    def __str__(self):
        return f"{self.trigger} backup: {self.outcome}"


@receiver(post_delete, sender=UserProfile)
def _remove_photo_files(sender, instance, **kwargs):
    """An account that is deleted takes its pictures with it."""
    for field in (instance.photo, instance.photo_small):
        if field and field.name:
            name, storage = field.name, field.storage
            transaction.on_commit(lambda n=name, s=storage: s.delete(n))
