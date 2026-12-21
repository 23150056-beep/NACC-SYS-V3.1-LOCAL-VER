"""Encrypted backups of the local copy (accounts/local_backup.py).

Temp directories only: a test never touches the real database or media. The
database the commands see is a throwaway SQLite file made here, by patching
`database_path`. Time is pinned with a patch on django.utils.timezone.now.
"""
import io
import os
import sqlite3
import tempfile
from datetime import datetime, timedelta, timezone as dt_tz
from pathlib import Path
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts import local_backup as lb
from accounts.models import LocalBackup, Role, User

PASS = "correct horse battery"
NOW = datetime(2026, 12, 21, 4, 30, tzinfo=dt_tz.utc)      # 12:30 PM Manila


def make_db(path, rows=3):
    con = sqlite3.connect(str(path))
    con.execute("CREATE TABLE tbl_children (id INTEGER PRIMARY KEY)")
    con.executemany("INSERT INTO tbl_children VALUES (?)", [(i,) for i in range(rows)])
    con.commit()
    con.close()


def count_rows(path):
    con = sqlite3.connect(str(path))
    try:
        return con.execute("SELECT COUNT(*) FROM tbl_children").fetchone()[0]
    finally:
        con.close()


class Base(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.db = root / "data" / "db.sqlite3"
        self.media = root / "data" / "media"
        self.dest = root / "dest"
        self.db.parent.mkdir()
        self.media.mkdir()
        make_db(self.db)
        (self.media / "reports").mkdir()
        (self.media / "reports" / "a.pdf").write_bytes(b"%PDF planted" * 100)
        (self.media / "b.bin").write_bytes(os.urandom(5000))
        self.patches = [
            patch.object(lb, "database_path", lambda: self.db),
            patch.object(lb, "media_root", lambda: self.media),
            patch.object(lb, "default_engine", lambda: "django.db.backends.sqlite3"),
            patch.object(lb, "_counts", lambda f: {"children": count_rows(f)}),
            patch("django.utils.timezone.now", lambda: NOW),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)
        ov = override_settings(BACKUP_DIR=str(self.dest), BACKUP_PASSPHRASE=PASS,
                               USE_S3=False)
        ov.enable()
        self.addCleanup(ov.disable)
        for name in ("RENDER", "RENDER_SERVICE_NAME"):
            self.addCleanup(os.environ.pop, name, None)
            os.environ.pop(name, None)

    def backup(self, **kw):
        return lb.run_backup(**kw)


class RoundTrip(Base):
    def test_module_imports_cryptography(self):
        import cryptography  # noqa: F401
        self.assertTrue(hasattr(lb, "AESGCM"))

    def test_round_trip_with_planted_media(self):
        row = self.backup(trigger="manual")
        self.assertEqual((row.outcome, row.verified), ("ok", True))
        self.assertRegex(row.file_name, r"^nacc-backup-\d{8}-\d{6}\.naccbak$")
        manifest = lb.check_backup(self.dest / row.file_name)
        names = {f["name"] for f in manifest["files"]}
        self.assertEqual(names, {"db.sqlite3", "media/reports/a.pdf", "media/b.bin"})
        self.assertEqual(manifest["counts"], {"children": 3})
        self.assertEqual(manifest["created_at"], "2026-12-21T12:30:00+08:00")
        self.assertEqual(os.listdir(self.dest), [row.file_name])      # no .part, no work dir

    def test_large_file_crosses_chunk_boundaries(self):
        big = Path(self.tmp.name) / "big"
        data = os.urandom(lb.CHUNK * 2 + 17)
        big.write_bytes(data)
        enc, out = Path(self.tmp.name) / "e", Path(self.tmp.name) / "o"
        lb.encrypt_file(big, enc, PASS)
        lb.decrypt_file(enc, out, PASS)
        self.assertEqual(out.read_bytes(), data)

    def test_exact_chunk_multiple_and_empty(self):
        for size in (0, lb.CHUNK):
            src = Path(self.tmp.name) / f"s{size}"
            src.write_bytes(b"x" * size)
            enc, out = Path(self.tmp.name) / "e", Path(self.tmp.name) / "o"
            lb.encrypt_file(src, enc, PASS)
            lb.decrypt_file(enc, out, PASS)
            self.assertEqual(out.stat().st_size, size)

    def test_wrong_passphrase_is_one_sentence(self):
        row = self.backup()
        with override_settings(BACKUP_PASSPHRASE="another long passphrase"):
            with self.assertRaises(lb.BackupError) as ctx:
                lb.check_backup(self.dest / row.file_name)
        self.assertIn("passphrase is wrong", str(ctx.exception))
        with override_settings(BACKUP_PASSPHRASE="another long passphrase"):
            with self.assertRaises(CommandError):
                call_command("restore_local", str(self.dest / row.file_name), "--check")

    def test_flipped_byte_fails(self):
        row = self.backup()
        path = self.dest / row.file_name
        data = bytearray(path.read_bytes())
        data[len(data) // 2] ^= 1
        path.write_bytes(bytes(data))
        with self.assertRaises(lb.BackupError):
            lb.check_backup(path)

    def test_truncated_file_fails(self):
        big = Path(self.tmp.name) / "big"
        big.write_bytes(os.urandom(lb.CHUNK * 2 + 5))
        enc, out = Path(self.tmp.name) / "e", Path(self.tmp.name) / "o"
        lb.encrypt_file(big, enc, PASS)
        whole = enc.read_bytes()
        for cut in (len(whole) - 10, lb.HEADER_LEN + lb.CHUNK + lb.TAG):   # mid-chunk, on a boundary
            enc.write_bytes(whole[:cut])
            with self.assertRaises(lb.BackupError):
                lb.decrypt_file(enc, out, PASS)

    def test_not_a_backup(self):
        junk = Path(self.tmp.name) / "junk"
        junk.write_bytes(b"hello")
        with self.assertRaises(lb.BackupError):
            lb.check_backup(junk)


class Refusals(Base):
    def assertRefused(self, text=None):
        with self.assertRaises(CommandError) as ctx:
            call_command("backup_local")
        self.assertEqual(LocalBackup.objects.count(), 0)
        self.assertFalse(self.dest.exists())
        if text:
            self.assertIn(text, str(ctx.exception))

    def test_without_a_passphrase(self):
        with override_settings(BACKUP_PASSPHRASE=""):
            self.assertRefused("No backup passphrase")

    def test_short_passphrase(self):
        with override_settings(BACKUP_PASSPHRASE="short"):
            self.assertRefused("too short")

    def test_postgres_config(self):
        with patch.object(lb, "default_engine", lambda: "django.db.backends.postgresql"):
            self.assertRefused("not SQLite")

    def test_render_environment(self):
        for name in ("RENDER", "RENDER_SERVICE_NAME"):
            with patch.dict(os.environ, {name: "1"}):
                self.assertRefused("hosted copy")

    def test_object_storage(self):
        with override_settings(USE_S3=True):
            self.assertRefused("object storage")

    def test_restore_refuses_hosted_and_keeps_data(self):
        row = self.backup()
        with patch.dict(os.environ, {"RENDER": "1"}):
            with self.assertRaises(CommandError):
                call_command("restore_local", str(self.dest / row.file_name), "--apply", "--yes")


class Scheduling(Base):
    def test_if_older_skips_when_recent(self):
        first = self.backup()
        again = self.backup(if_older=24, trigger="start")
        self.assertEqual(again.outcome, "skipped")
        self.assertEqual(len(lb.backup_files(self.dest)), 1)
        self.assertEqual(first.outcome, "ok")

    def test_if_older_runs_when_old(self):
        self.backup()
        later = NOW + timedelta(hours=25)
        with patch("django.utils.timezone.now", lambda: later):
            row = self.backup(if_older=24, trigger="start")
        self.assertEqual(row.outcome, "ok")

    def test_dry_run_writes_nothing(self):
        self.assertIsNone(self.backup(dry_run=True))
        self.assertFalse(self.dest.exists())
        self.assertEqual(LocalBackup.objects.count(), 0)

    def test_failure_is_recorded_and_command_exits_non_zero(self):
        with patch.object(lb, "snapshot_database", side_effect=lb.BackupError("The database file was not found.")):
            with self.assertRaises(CommandError):
                call_command("backup_local")
        row = LocalBackup.objects.get()
        self.assertEqual((row.outcome, row.verified), ("failed", False))
        self.assertNotIn(PASS, row.reason)

    def test_old_rows_are_pruned(self):
        old = LocalBackup.objects.create(started_at=NOW - timedelta(days=91), outcome="ok")
        self.backup()
        self.assertFalse(LocalBackup.objects.filter(pk=old.pk).exists())


class Rotation(Base):
    def name(self, dt):
        return f"nacc-backup-{dt:%Y%m%d-%H%M%S}.naccbak"

    def test_keeps_newest_14_and_one_per_recent_week_and_only_matching_names(self):
        self.dest.mkdir()
        today = datetime(2026, 12, 21, 12, 30)                     # a Monday
        made = [today - timedelta(days=d) for d in range(0, 70)]
        for dt in made:
            (self.dest / self.name(dt)).write_bytes(b"x")
        (self.dest / "notes.txt").write_text("keep me")
        (self.dest / "nacc-backup-latest.naccbak").write_bytes(b"x")   # not the pattern
        lb.rotate(self.dest, NOW)
        left = lb.backup_files(self.dest)
        for dt in made[:14]:
            self.assertIn(self.name(dt), left)
        # Each of the last 8 weeks still has its newest file.
        monday = today.date() - timedelta(days=today.weekday())
        for w in range(8):
            wk = monday - timedelta(weeks=w)
            week_files = [dt for dt in made if wk <= dt.date() < wk + timedelta(days=7)]
            self.assertIn(self.name(max(week_files)), left, w)
        self.assertLess(len(left), 30)
        self.assertNotIn(self.name(made[-1]), left)                 # 69 days old, not newest of its week
        self.assertTrue((self.dest / "notes.txt").exists())
        self.assertTrue((self.dest / "nacc-backup-latest.naccbak").exists())

    def test_never_deletes_the_one_just_made(self):
        row = self.backup()
        lb.rotate(self.dest, NOW, protect=(row.file_name,))
        self.assertIn(row.file_name, lb.backup_files(self.dest))

    def test_failed_backup_does_not_rotate(self):
        self.dest.mkdir()
        for d in range(20):
            (self.dest / self.name(datetime(2026, 11, 1) + timedelta(days=d))).write_bytes(b"x")
        with patch.object(lb, "encrypt_file", side_effect=lb.BackupError("boom")):
            self.backup()
        self.assertEqual(len(lb.backup_files(self.dest)), 20)


class Restore(Base):
    def test_check_prints_summary_and_changes_nothing(self):
        row = self.backup()
        import io as _io
        out = _io.StringIO()
        call_command("restore_local", str(self.dest / row.file_name), "--check", stdout=out)
        text = out.getvalue()
        self.assertIn("2026-12-21T12:30:00+08:00", text)
        self.assertIn("Children: 3", text)
        self.assertIn("Files:  3", text)
        self.assertNotIn(PASS, text)

    def test_apply_restores_db_and_media_and_makes_a_safety_backup(self):
        row = self.backup()
        # Change the live state after the backup.
        con = sqlite3.connect(str(self.db))
        con.execute("INSERT INTO tbl_children VALUES (99)")
        con.commit()
        con.close()
        (self.media / "b.bin").write_bytes(b"changed")
        (self.media / "new.txt").write_text("added later")
        later = NOW + timedelta(minutes=5)
        with patch("django.utils.timezone.now", lambda: later):
            call_command("restore_local", str(self.dest / row.file_name), "--apply", "--yes")
        self.assertEqual(count_rows(self.db), 3)
        self.assertFalse((self.media / "new.txt").exists())
        self.assertEqual((self.media / "reports" / "a.pdf").read_bytes(), b"%PDF planted" * 100)
        self.assertNotEqual((self.media / "b.bin").read_bytes(), b"changed")
        self.assertEqual(len(lb.backup_files(self.dest)), 2)          # original + safety
        self.assertEqual([p for p in self.db.parent.iterdir() if p.name.startswith(".restore-")], [])

    def test_restored_db_holds_no_unfinished_backup_row(self):
        table = LocalBackup._meta.db_table
        con = sqlite3.connect(str(self.db))
        con.execute(f'CREATE TABLE "{table}" (id INTEGER PRIMARY KEY, started_at TEXT, finished_at TEXT)')
        con.execute(f'INSERT INTO "{table}" VALUES (1, ?, NULL)', (NOW.isoformat(),))
        con.execute(f'INSERT INTO "{table}" VALUES (2, ?, ?)', (NOW.isoformat(), NOW.isoformat()))
        con.commit()
        con.close()
        row = self.backup()
        later = NOW + timedelta(minutes=5)
        with patch("django.utils.timezone.now", lambda: later):
            call_command("restore_local", str(self.dest / row.file_name), "--apply", "--yes")
        con = sqlite3.connect(str(self.db))
        try:
            ids = [r[0] for r in con.execute(f'SELECT id FROM "{table}" ORDER BY id')]
        finally:
            con.close()
        self.assertEqual(ids, [2])

    def test_apply_with_a_bad_file_changes_nothing(self):
        row = self.backup()
        path = self.dest / row.file_name
        data = bytearray(path.read_bytes())
        data[-5] ^= 1
        path.write_bytes(bytes(data))
        before = (self.media / "b.bin").read_bytes()
        with self.assertRaises(CommandError):
            call_command("restore_local", str(path), "--apply", "--yes")
        self.assertEqual(count_rows(self.db), 3)
        self.assertEqual((self.media / "b.bin").read_bytes(), before)

    def test_apply_refuses_when_database_is_in_use(self):
        row = self.backup()
        holder = sqlite3.connect(str(self.db))
        holder.execute("BEGIN EXCLUSIVE")
        try:
            with self.assertRaises(CommandError) as ctx:
                call_command("restore_local", str(self.dest / row.file_name), "--apply", "--yes")
        finally:
            holder.rollback()
            holder.close()
        self.assertIn("in use", str(ctx.exception))

    def test_missing_file(self):
        with self.assertRaises(CommandError):
            call_command("restore_local", str(self.dest / "nope.naccbak"), "--check")

    def test_media_swap_failure_puts_everything_back(self):
        row = self.backup()
        con = sqlite3.connect(str(self.db))
        con.execute("INSERT INTO tbl_children VALUES (99)")
        con.commit()
        con.close()
        (self.media / "new.txt").write_text("added later")
        real = os.replace
        calls = {"n": 0}

        def flaky(src, dst, *a, **k):
            if Path(str(dst)) == self.media and Path(str(src)).name == "new":
                raise PermissionError("in use")
            return real(src, dst, *a, **k)

        later = NOW + timedelta(minutes=5)
        with patch("django.utils.timezone.now", lambda: later), patch.object(lb.os, "replace", flaky):
            with self.assertRaises(CommandError):
                call_command("restore_local", str(self.dest / row.file_name), "--apply", "--yes")
        self.assertEqual(count_rows(self.db), 4)                    # old database back
        self.assertEqual((self.media / "new.txt").read_text(), "added later")   # old files back
        self.assertTrue((self.media / "reports" / "a.pdf").exists())

    def test_database_replace_failure_changes_nothing(self):
        row = self.backup()
        (self.media / "new.txt").write_text("added later")
        real = os.replace

        def flaky(src, dst, *a, **k):
            if Path(str(dst)) == self.db:
                raise PermissionError("in use")
            return real(src, dst, *a, **k)

        later = NOW + timedelta(minutes=5)
        with patch("django.utils.timezone.now", lambda: later), patch.object(lb.os, "replace", flaky):
            with self.assertRaises(CommandError) as ctx:
                call_command("restore_local", str(self.dest / row.file_name), "--apply", "--yes")
        self.assertIn("in use", str(ctx.exception))
        self.assertEqual((self.media / "new.txt").read_text(), "added later")
        self.assertEqual(count_rows(self.db), 3)

    def test_apply_keeps_the_safety_backups_record(self):
        row = self.backup()
        later = NOW + timedelta(minutes=5)
        with patch("django.utils.timezone.now", lambda: later):
            call_command("restore_local", str(self.dest / row.file_name), "--apply", "--yes")
        self.assertEqual(LocalBackup.objects.filter(outcome="ok").count(), 2)


class Details(Base):
    def test_bytes_after_the_final_chunk_are_refused(self):
        row = self.backup()
        path = self.dest / row.file_name
        path.write_bytes(path.read_bytes() + b"x")
        with self.assertRaises(lb.BackupError):
            lb.check_backup(path)

    def test_checksum_failure_names_no_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            plain = Path(tmp) / "x"
            plain.write_bytes(b"x")
            with patch.object(lb, "_sha256", lambda p: "0" * 64):
                row = self.backup()
        self.assertEqual(row.outcome, "failed")
        self.assertNotIn("media/", row.reason)
        self.assertNotIn("a.pdf", row.reason)

    def test_dry_run_with_if_older_writes_nothing(self):
        self.backup()
        before = LocalBackup.objects.count()
        lb.run_backup(if_older=24, dry_run=True)
        self.assertEqual(LocalBackup.objects.count(), before)

    def test_relative_folder_is_anchored_to_the_program(self):
        with override_settings(BACKUP_DIR="rel-backups"):
            self.assertTrue(lb.backup_dir().is_absolute())
            self.assertEqual(lb.backup_dir().name, "rel-backups")


class ConsoleRow(Base):
    def setUp(self):
        super().setUp()
        role, _ = Role.objects.get_or_create(role_name=Role.ADMINISTRATOR)
        self.isa = User.objects.create_user(username="isa@example.com", email="isa@example.com",
                                            password="x", role=role)
        self.client = APIClient()
        self.client.force_authenticate(self.isa)
        # A different st_dev for the "other disk" cases is faked below.
        self.other_disk = patch.object(lb, "same_disk", lambda: False)

    def row(self):
        r = self.client.get("/api/admin/overview/")
        self.assertEqual(r.status_code, 200)
        data = next(h for h in r.data["health"] if h["key"] == "backups")
        self.assertNotIn(PASS, str(r.data))
        self.assertNotIn(self.tmp.name, str(data))
        return data

    def make(self, **kw):
        defaults = dict(started_at=NOW, finished_at=NOW, trigger="schedule", outcome="ok",
                        verified=True, file_name="x.naccbak")
        defaults.update(kw)
        return LocalBackup.objects.create(**defaults)

    def test_no_passphrase_is_red(self):
        with override_settings(BACKUP_PASSPHRASE=""):
            data = self.row()
        self.assertEqual(data["status"], "bad")
        self.assertIn("No backup is being made", data["detail"])

    def test_hosted_is_neutral(self):
        with patch.dict(os.environ, {"RENDER": "1"}):
            data = self.row()
        self.assertEqual(data["status"], "off")
        self.assertIn("hosted copy is backed up by its database provider", data["detail"])

    def test_never_made_is_red(self):
        self.assertEqual(self.row()["status"], "bad")

    def test_newest_failed_is_red(self):
        self.make(started_at=NOW - timedelta(hours=30), finished_at=NOW - timedelta(hours=30))
        self.make(outcome="failed", verified=False, reason="The backup folder could not be written to (OSError).")
        data = self.row()
        self.assertEqual(data["status"], "bad")
        self.assertIn("could not be written", data["detail"])

    def test_no_good_backup_in_three_days_is_red(self):
        old = NOW - timedelta(days=4)
        self.make(started_at=old, finished_at=old)
        self.assertEqual(self.row()["status"], "bad")

    def test_stale_is_amber(self):
        old = NOW - timedelta(hours=27)
        self.make(started_at=old, finished_at=old)
        self.dest.mkdir()
        with self.other_disk:
            data = self.row()
        self.assertEqual(data["status"], "warn")
        self.assertIn("over a day old", data["detail"])

    def test_same_disk_is_amber(self):
        self.make()
        self.dest.mkdir()
        data = self.row()                                   # dest is beside the db: same st_dev
        self.assertEqual(data["status"], "warn")
        self.assertIn("same disk", data["detail"])
        self.assertIn("'dest'", data["detail"])

    def test_folder_not_set_is_amber(self):
        self.make()
        with override_settings(BACKUP_DIR=""), patch.object(lb, "folder_reachable", lambda: True), self.other_disk:
            data = self.row()
        self.assertEqual(data["status"], "warn")
        self.assertIn("folder not set", data["detail"])

    def test_unreachable_folder_is_amber(self):
        self.make()
        with self.other_disk:
            data = self.row()                               # dest was never created
        self.assertEqual(data["status"], "warn")
        self.assertIn("cannot be reached", data["detail"])

    def test_ok_is_green(self):
        run = self.backup()
        self.assertEqual(run.outcome, "ok")
        with self.other_disk:
            data = self.row()
        self.assertEqual(data["status"], "ok")
        self.assertTrue(data["detail"].startswith("Last backup today at 12:30 PM (verified), 1 kept"))

    def test_a_running_backup_is_not_a_failure(self):
        self.make(started_at=NOW - timedelta(hours=2), finished_at=NOW - timedelta(hours=2))
        self.make(started_at=NOW - timedelta(minutes=2), finished_at=None, outcome="failed",
                  verified=False)
        with self.other_disk:
            data = self.row()
        self.assertNotIn("failed", data["detail"])
        self.assertIn("running now", data["detail"])

    def test_an_old_unfinished_run_reads_as_interrupted(self):
        self.make(started_at=NOW - timedelta(hours=5), finished_at=None, outcome="failed",
                  verified=False)
        data = self.row()
        self.assertEqual(data["status"], "bad")
        self.assertIn("interrupted", data["detail"])

    def test_a_missing_table_does_not_break_the_console(self):
        from django.db import DatabaseError
        with patch("accounts.admin_overview.LocalBackup.objects") as objs:
            objs.exclude.side_effect = DatabaseError("no such table")
            data = self.row()
        self.assertEqual(data["status"], "warn")
        self.assertIn("unavailable", data["detail"])
