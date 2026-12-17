from django.core.management.base import BaseCommand

from accounts import signup_cleanup


class Command(BaseCommand):
    help = ("Delete sign-up codes a day past their expiry and set-up accounts "
            "that never finished within a week (see accounts/signup_cleanup.py). "
            "The server does the same by itself at most once an hour; this is "
            "for doing it by hand.")

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true",
                            help="Only count what would be deleted.")

    def handle(self, *args, dry_run=False, **options):
        counts = signup_cleanup.prune(dry_run=dry_run)
        verb = "Would delete" if dry_run else "Deleted"
        self.stdout.write(f"{verb} {counts['codes']:>5}  expired sign-in and sign-up codes")
        self.stdout.write(f"{verb} {counts['setup_accounts']:>5}  set-up accounts "
                          f"never finished in {signup_cleanup.SETUP_KEEP.days} days")
