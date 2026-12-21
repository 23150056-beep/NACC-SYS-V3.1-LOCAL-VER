from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from accounts import local_backup


class Command(BaseCommand):
    help = ("Check or restore an encrypted backup of the local copy. --check decrypts and "
            "verifies only; --apply replaces the database and uploaded files.")

    def add_arguments(self, parser):
        parser.add_argument("file", help="A .naccbak file.")
        group = parser.add_mutually_exclusive_group(required=True)
        group.add_argument("--check", action="store_true")
        group.add_argument("--apply", action="store_true")
        parser.add_argument("--yes", action="store_true",
                            help="Skip the typed RESTORE question (for tests).")

    def handle(self, *args, **options):
        path = Path(options["file"])
        if not path.is_file():
            raise CommandError("That backup file was not found.")
        try:
            if options["check"]:
                manifest = local_backup.check_backup(path)
                self.stdout.write("Backup is readable and every file matches its checksum.")
                self.stdout.write(f"  Made:   {manifest['created_at']}")
                self.stdout.write(f"  Files:  {len(manifest['files'])}")
                for label, value in manifest["counts"].items():
                    self.stdout.write(f"  {label.capitalize()}: {value}")
                return
            problem = local_backup.refusal()
            if problem:
                raise CommandError(problem)
            if not options["yes"]:
                self.stdout.write("This replaces ALL current records and files with the backup's.\n"
                                  "Close the run-local.bat windows first. A safety backup of the "
                                  "current data is made before anything changes.")
                if input("Type RESTORE to continue: ").strip() != "RESTORE":
                    raise CommandError("Not restored.")
            local_backup.apply_restore(path)
        except local_backup.BackupError as exc:
            raise CommandError(str(exc))
        self.stdout.write("Restored. Start run-local.bat again.")
