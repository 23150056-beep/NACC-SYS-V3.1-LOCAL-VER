from django.core.management.base import BaseCommand

from accounts import isa_recovery


class Command(BaseCommand):
    help = ("Reset the Administrator's password from ISA_RECOVERY_PASSWORD (environment "
            "or .env), once per value. The hosted server does this by itself at start-up; "
            "this is for the local copy. See 'If the ISA cannot sign in' in "
            "docs/LOCAL-SETUP.md.")

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true",
                            help="Say what would happen and change nothing.")

    def handle(self, *args, dry_run=False, **options):
        if not isa_recovery.key_is_set():
            self.stdout.write(f"{isa_recovery.PASSWORD_VAR} is not set; nothing to do.")
            return
        isa_recovery.recover_from_env(self.stdout.write, dry_run=dry_run)
