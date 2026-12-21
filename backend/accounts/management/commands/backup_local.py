from django.core.management.base import BaseCommand, CommandError

from accounts import local_backup
from accounts.models import LocalBackup


class Command(BaseCommand):
    help = ("Make an encrypted, verified backup of the local copy (database and uploaded "
            "files) into BACKUP_DIR. Local only; needs BACKUP_PASSPHRASE.")

    def add_arguments(self, parser):
        parser.add_argument("--if-older", type=float, metavar="HOURS", default=None,
                            help="Skip when the newest good backup is newer than this many hours.")
        parser.add_argument("--trigger", choices=[t for t, _ in LocalBackup.TRIGGERS],
                            default=LocalBackup.MANUAL)
        parser.add_argument("--dry-run", action="store_true",
                            help="Say what would happen; write nothing.")

    def handle(self, *args, **options):
        try:
            row = local_backup.run_backup(trigger=options["trigger"],
                                          if_older=options["if_older"],
                                          dry_run=options["dry_run"])
        except local_backup.BackupError as exc:
            raise CommandError(str(exc))
        if row is None:
            self.stdout.write(f"Dry run: would back up to a folder named "
                              f"'{local_backup.backup_dir().name}'. Nothing was written.")
            return
        if row.outcome == LocalBackup.SKIPPED:
            self.stdout.write(f"Skipped. {row.reason}")
        elif row.outcome == LocalBackup.OK:
            self.stdout.write(f"Backup made and verified: {row.file_name} ({row.size_bytes:,} bytes).")
        else:
            raise CommandError(f"Backup failed. {row.reason}")
