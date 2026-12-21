"""Flag the sessions that ended and that nobody marked held or missed, and tell
the psychologist and the child's social worker about those that ended within
the last 48 hours (scheduling/unmarked.py).

    manage.py flag_unmarked_sessions
    manage.py flag_unmarked_sessions --dry-run   # count, change nothing

Safe to run twice: a session already flagged is not told about again. Nothing
is ever marked as a no-show by this command.
"""
from django.core.management.base import BaseCommand

from accounts import email_notifications
from scheduling.unmarked import flag_unmarked_sessions


class Command(BaseCommand):
    help = "Flag past sessions nobody marked and tell the people on the case."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true",
                            help="Count what would be flagged and change nothing.")

    def handle(self, *args, **options):
        found = flag_unmarked_sessions(dry_run=options["dry_run"])
        # Emails go out on daemon threads that die with this process.
        email_notifications.wait_for_queued()
        verb = "would flag" if options["dry_run"] else "flagged"
        self.stdout.write(self.style.SUCCESS(
            f"{verb} {found['flagged']} unmarked session(s); "
            f"{found['notified']} within the last 48 hours."))
