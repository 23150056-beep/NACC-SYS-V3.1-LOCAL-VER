"""Encrypted backups of the LOCAL copy: one SQLite file plus the uploaded files.

Local only. A hosted copy is backed up by its database provider, so every entry
point refuses (one plain sentence, nothing written) when the default database
is not SQLite, when RENDER / RENDER_SERVICE_NAME is set, or when uploads go to
object storage. The decision is made before anything is opened.

A backup is one `.naccbak` file:

    header   b"NACCBAK1" + 16-byte scrypt salt + 8-byte nonce prefix
    chunks   1 MiB of plaintext each, AES-256-GCM, nonce = prefix + 4-byte
             counter, associated data = header + counter + final-chunk flag

so a flipped byte, a reordered chunk or a file cut short all fail to decrypt.
The plaintext is a zip: `db.sqlite3` (a consistent snapshot taken with
sqlite3's own backup API, safe while the server runs), `media/...` and
`manifest.json` (sha256 of every file, counts only for the tables - no names).

The passphrase is read from settings.BACKUP_PASSPHRASE and is never printed,
logged or stored.
"""
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import struct
import tempfile
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from django.conf import settings
from django.utils import timezone

MAGIC = b"NACCBAK1"
SALT_LEN = 16
PREFIX_LEN = 8
HEADER_LEN = len(MAGIC) + SALT_LEN + PREFIX_LEN
CHUNK = 1024 * 1024
TAG = 16
FORMAT_VERSION = 1
MIN_PASSPHRASE = 12

NAME_RE = re.compile(r"^nacc-backup-(\d{8})-(\d{6})\.naccbak$")
KEEP_DAILY = 14
KEEP_WEEKS = 8
ROW_KEEP_DAYS = 90
DB_ENTRY = "db.sqlite3"
MEDIA_PREFIX = "media/"
MANIFEST = "manifest.json"


class BackupError(Exception):
    """A failure whose message is one plain sentence fit for the screen."""


# --- guards ------------------------------------------------------------------

def default_engine():
    return settings.DATABASES["default"]["ENGINE"]


def database_path():
    return Path(str(settings.DATABASES["default"]["NAME"]))


def hosted_reason():
    """Why this is not a local copy, or '' when it is. Decided from settings
    and the environment only; nothing is opened."""
    if os.environ.get("RENDER") or os.environ.get("RENDER_SERVICE_NAME"):
        return "Backups are only for the local copy; this is a hosted copy."
    if getattr(settings, "USE_S3", False):
        return "Backups are only for the local copy; uploads here go to object storage."
    if "sqlite3" not in default_engine():
        return "Backups are only for the local copy, which uses SQLite; this database is not SQLite."
    return ""


def media_root():
    return Path(settings.MEDIA_ROOT)


def passphrase():
    return getattr(settings, "BACKUP_PASSPHRASE", "") or ""


def passphrase_problem():
    value = passphrase()
    if not value:
        return "No backup passphrase is set. Put BACKUP_PASSPHRASE (12 or more characters) in backend/.env."
    if len(value) < MIN_PASSPHRASE:
        return f"The backup passphrase is too short; it needs at least {MIN_PASSPHRASE} characters."
    return ""


def folder_is_set():
    return bool((getattr(settings, "BACKUP_DIR", "") or "").strip())


def backup_dir():
    value = (getattr(settings, "BACKUP_DIR", "") or "").strip()
    if value:
        path = Path(value).expanduser()
        # A relative folder means the same place whichever folder a run starts in.
        return path if path.is_absolute() else Path(settings.BASE_DIR) / path
    return Path(settings.BASE_DIR).parent / "backups"


def refusal():
    """The one sentence that stops a run before anything is written, or ''."""
    return hosted_reason() or passphrase_problem()


# --- encryption --------------------------------------------------------------

def _key(salt, secret):
    kdf = Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1)
    return kdf.derive(secret.encode("utf-8"))


def _nonce(prefix, counter):
    return prefix + struct.pack(">I", counter)


def _aad(header, counter, final):
    return header + struct.pack(">I", counter) + (b"\x01" if final else b"\x00")


def encrypt_file(src, dst, secret):
    salt, prefix = os.urandom(SALT_LEN), os.urandom(PREFIX_LEN)
    header = MAGIC + salt + prefix
    aes = AESGCM(_key(salt, secret))
    with open(src, "rb") as fin, open(dst, "wb") as fout:
        fout.write(header)
        counter = 0
        prev = fin.read(CHUNK)
        while True:
            nxt = fin.read(CHUNK) if len(prev) == CHUNK else b""
            final = not nxt
            fout.write(aes.encrypt(_nonce(prefix, counter), prev, _aad(header, counter, final)))
            if final:
                break
            counter += 1
            prev = nxt
        fout.flush()
        os.fsync(fout.fileno())


def decrypt_file(src, dst, secret):
    try:
        fin = open(src, "rb")
    except OSError:
        raise BackupError("The backup file could not be opened.")
    with fin:
        header = fin.read(HEADER_LEN)
        if len(header) != HEADER_LEN or not header.startswith(MAGIC):
            raise BackupError("This is not a NACC SYS backup file.")
        salt = header[len(MAGIC):len(MAGIC) + SALT_LEN]
        prefix = header[len(MAGIC) + SALT_LEN:]
        aes = AESGCM(_key(salt, secret))
        with open(dst, "wb") as fout:
            counter = 0
            cur = fin.read(CHUNK + TAG)
            while True:
                nxt = fin.read(CHUNK + TAG) if len(cur) == CHUNK + TAG else b""
                final = not nxt
                try:
                    plain = aes.decrypt(_nonce(prefix, counter), cur, _aad(header, counter, final))
                except (InvalidTag, ValueError):
                    if counter == 0:
                        raise BackupError("The passphrase is wrong, or the backup file is damaged.")
                    raise BackupError("The backup file is damaged or incomplete.")
                fout.write(plain)
                if final:
                    if fin.read(1):
                        raise BackupError("The backup file is damaged or incomplete.")
                    break
                counter += 1
                cur = nxt


# --- building and verifying --------------------------------------------------

def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def _count_tables():
    from accounts.models import User
    from children.models import Child
    from clinical.models import PsychologicalReport
    from scheduling.models import Appointment
    return {"children": Child._meta.db_table, "users": User._meta.db_table,
            "appointments": Appointment._meta.db_table,
            "reports": PsychologicalReport._meta.db_table}


def _counts(db_file):
    counts = {}
    con = sqlite3.connect(str(db_file))
    try:
        for label, table in _count_tables().items():
            try:
                counts[label] = con.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
            except sqlite3.DatabaseError:
                counts[label] = None
    finally:
        con.close()
    return counts


def _media_files():
    root = media_root()
    found = []
    if root.is_dir():
        for folder, _dirs, names in os.walk(root):
            for name in names:
                full = Path(folder) / name
                if full.is_symlink() or not full.is_file():
                    continue
                found.append((full, full.relative_to(root).as_posix()))
    return sorted(found, key=lambda pair: pair[1])


def _commit():
    try:
        from accounts.admin_overview import _git_commit
        return _git_commit()
    except Exception:
        return None


def _drop_unfinished_runs(con):
    """Remove the backup rows still running (finished_at NULL) from the
    COPY: this very run's row is one, and a restore would otherwise bring back
    a false "a backup is running now". The live database is untouched."""
    from accounts.models import LocalBackup
    table = LocalBackup._meta.db_table
    try:
        con.execute(f'DELETE FROM "{table}" WHERE finished_at IS NULL')
        con.commit()
    except sqlite3.OperationalError:
        pass    # no such table yet (database not migrated): nothing to drop


def snapshot_database(dest):
    source = database_path()
    if not source.is_file():
        raise BackupError("The database file was not found.")
    src = sqlite3.connect(str(source), timeout=30)
    try:
        dst = sqlite3.connect(str(dest))
        try:
            src.backup(dst)
            _drop_unfinished_runs(dst)
        finally:
            dst.close()
    finally:
        src.close()


def build_zip(workdir, now):
    snap = workdir / DB_ENTRY
    snapshot_database(snap)
    files = [{"name": DB_ENTRY, "size": snap.stat().st_size, "sha256": _sha256(snap)}]
    media = _media_files()
    for full, rel in media:
        files.append({"name": MEDIA_PREFIX + rel, "size": full.stat().st_size, "sha256": _sha256(full)})
    manifest = {
        "format": FORMAT_VERSION,
        "created_at": timezone.localtime(now).isoformat(),
        "app_commit": _commit(),
        "counts": _counts(snap),
        "files": files,
    }
    out = workdir / "plain.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(snap, DB_ENTRY)
        for full, rel in media:
            zf.write(full, MEDIA_PREFIX + rel)
        zf.writestr(MANIFEST, json.dumps(manifest, indent=1))
    snap.unlink()
    return out


def _safe_name(name):
    parts = name.split("/")
    return not (name.startswith("/") or "\\" in name or ".." in parts or ":" in parts[0])


def verify_backup(path, secret, workdir, extract_to=None):
    """Decrypt `path` into `workdir`, check every manifest hash and the db's
    integrity. Returns the manifest. With `extract_to`, leaves the verified
    files there (db.sqlite3 and media/...). Raises BackupError."""
    workdir = Path(workdir)
    plain = workdir / "check.zip"
    decrypt_file(path, plain, secret)
    try:
        zf = zipfile.ZipFile(plain)
    except zipfile.BadZipFile:
        raise BackupError("The backup file is damaged or incomplete.")
    with zf:
        names = zf.namelist()
        if MANIFEST not in names:
            raise BackupError("The backup has no manifest.")
        try:
            manifest = json.loads(zf.read(MANIFEST))
        except ValueError:
            raise BackupError("The backup's manifest cannot be read.")
        if manifest.get("format") != FORMAT_VERSION:
            raise BackupError("This backup was made by a newer version of NACC SYS.")
        listed = {entry["name"]: entry for entry in manifest.get("files", [])}
        if set(names) - {MANIFEST} != set(listed) or DB_ENTRY not in listed:
            raise BackupError("The backup's contents do not match its manifest.")
        target = Path(extract_to) if extract_to else workdir / "unpacked"
        for name, entry in listed.items():
            if not _safe_name(name):
                raise BackupError("The backup holds an unsafe file name.")
            dest = target / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256()
            with zf.open(name) as src, open(dest, "wb") as out:
                for block in iter(lambda: src.read(CHUNK), b""):
                    digest.update(block)
                    out.write(block)
            if digest.hexdigest() != entry["sha256"] or dest.stat().st_size != entry["size"]:
                raise BackupError("A file inside the backup does not match its checksum.")
    plain.unlink()
    con = sqlite3.connect(str(target / DB_ENTRY))
    try:
        result = con.execute("PRAGMA integrity_check").fetchone()
    except sqlite3.DatabaseError:
        result = None
    finally:
        con.close()
    if not result or result[0] != "ok":
        raise BackupError("The database inside the backup failed its integrity check.")
    return manifest


# --- rotation ----------------------------------------------------------------

def _stamp(name):
    match = NAME_RE.match(name)
    if not match:
        return None
    day, clock_ = match.groups()
    return datetime.strptime(day + clock_, "%Y%m%d%H%M%S")


def backup_files(folder):
    try:
        names = [p.name for p in Path(folder).iterdir() if p.is_file() and NAME_RE.match(p.name)]
    except OSError:
        return []
    return sorted(names, reverse=True)


def rotate(folder, now, protect=()):
    """Keep the newest 14 plus the newest of each of the last 8 ISO weeks.
    Touches only files whose names match the backup pattern."""
    names = backup_files(folder)
    keep = set(names[:KEEP_DAILY]) | set(protect)
    today = timezone.localtime(now).date()
    monday = today - timedelta(days=today.weekday())
    seen = set()
    for name in names:                                      # newest first
        moment = _stamp(name)
        week_monday = moment.date() - timedelta(days=moment.date().weekday())
        age = (monday - week_monday).days // 7
        if 0 <= age < KEEP_WEEKS and week_monday not in seen:
            seen.add(week_monday)
            keep.add(name)
    removed = []
    for name in names:
        if name not in keep:
            try:
                (Path(folder) / name).unlink()
                removed.append(name)
            except OSError:
                pass
    return removed


# --- running -----------------------------------------------------------------

def newest_good_run():
    from accounts.models import LocalBackup
    return (LocalBackup.objects.filter(outcome=LocalBackup.OK, verified=True)
            .order_by("-finished_at").first())


def _prune_rows(now):
    from accounts.models import LocalBackup
    LocalBackup.objects.filter(started_at__lt=now - timedelta(days=ROW_KEEP_DAYS)).delete()


def run_backup(trigger="manual", if_older=None, dry_run=False):
    """Make, verify and rotate one backup. Returns the LocalBackup row, or None
    for a dry run. Raises BackupError (nothing written) when refused."""
    from accounts.models import LocalBackup

    problem = refusal()
    if problem:
        raise BackupError(problem)
    now = timezone.now()
    folder = backup_dir()

    if if_older is not None:
        last = newest_good_run()
        if last and last.finished_at and now - last.finished_at < timedelta(hours=if_older):
            reason = f"The newest backup is under {if_older} hours old."
            if dry_run:
                return LocalBackup(started_at=now, finished_at=now, trigger=trigger,
                                   outcome=LocalBackup.SKIPPED, reason=reason)   # not saved
            return LocalBackup.objects.create(
                started_at=now, finished_at=now, trigger=trigger, outcome=LocalBackup.SKIPPED,
                reason=reason)
    if dry_run:
        return None

    row = LocalBackup.objects.create(started_at=now, trigger=trigger, outcome=LocalBackup.FAILED)
    final = None
    work = None
    try:
        folder.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix=".work-", dir=folder))
        plain = build_zip(work, now)
        stamp = timezone.localtime(now).strftime("%Y%m%d-%H%M%S")
        final = folder / f"nacc-backup-{stamp}.naccbak"
        part = folder / (final.name + ".part")
        encrypt_file(plain, part, passphrase())
        os.replace(part, final)
        plain.unlink()
        verify_backup(final, passphrase(), work)
        row.outcome, row.verified = LocalBackup.OK, True
        row.file_name, row.size_bytes = final.name, final.stat().st_size
        rotate(folder, now, protect=(final.name,))
    except BackupError as exc:
        row.reason = str(exc)[:300]
        _discard(final)
    except OSError as exc:
        row.reason = f"The backup folder could not be written to ({type(exc).__name__})."
        _discard(final)
    except Exception as exc:                                 # never leak detail
        row.reason = f"The backup failed ({type(exc).__name__})."
        _discard(final)
    finally:
        if work:
            shutil.rmtree(work, ignore_errors=True)
        row.finished_at = timezone.now()
        row.save()
        _prune_rows(row.finished_at)
    return row


def _discard(path):
    if path:
        for p in (path, path.with_name(path.name + ".part")):
            try:
                p.unlink()
            except OSError:
                pass


# --- restoring ---------------------------------------------------------------

def check_backup(path):
    """Decrypt and verify only. Returns the manifest."""
    problem = passphrase_problem()
    if problem:
        raise BackupError(problem)
    with tempfile.TemporaryDirectory(prefix="nacc-check-") as tmp:
        return verify_backup(path, passphrase(), tmp)


def _require_exclusive(db_file):
    con = sqlite3.connect(str(db_file), timeout=0)
    try:
        con.execute("BEGIN EXCLUSIVE")
        con.execute("ROLLBACK")
    except sqlite3.OperationalError:
        raise BackupError(IN_USE)
    finally:
        con.close()


IN_USE = "The database is in use. Close the NACC API window (run-local.bat) and try again."


def _migrate():
    from django.core.management import call_command
    call_command("migrate", interactive=False, verbosity=0)


def apply_restore(path):
    """Replace the database and the uploaded files with what `path` holds,
    after making a safety backup of the current state. The database goes
    first, so a database that is in use fails with nothing changed; if the
    files cannot then be swapped, the old database and files are put back."""
    from django.db import connections
    from accounts.models import LocalBackup

    problem = refusal()
    if problem:
        raise BackupError(problem)
    db_file = database_path()
    media = media_root()
    work = Path(tempfile.mkdtemp(prefix=".restore-", dir=db_file.parent))
    media.parent.mkdir(parents=True, exist_ok=True)
    side = Path(tempfile.mkdtemp(prefix=".restore-media-", dir=media.parent))
    keep_side = False
    safety_row = None
    try:
        staged = work / "staged"
        verify_backup(path, passphrase(), work, extract_to=staged)
        connections.close_all()
        if db_file.is_file():
            _require_exclusive(db_file)
            safety = run_backup(trigger="manual")
            if safety.outcome != "ok":
                raise BackupError("The safety backup of the current data failed, so nothing was restored. "
                                  + (safety.reason or ""))
            safety_row = {f: getattr(safety, f) for f in
                          ("started_at", "finished_at", "trigger", "outcome", "verified",
                           "file_name", "size_bytes", "reason")}
        connections.close_all()

        # 1. The database. Nothing else has changed yet, so a failure here is clean.
        old_db = work / "old.sqlite3"
        had_db = db_file.is_file()
        try:
            if had_db:
                shutil.copy2(db_file, old_db)
            os.replace(staged / DB_ENTRY, db_file)
        except OSError:
            raise BackupError(IN_USE)

        # 2. The files, staged beside MEDIA_ROOT so the swap never crosses a drive.
        try:
            new_dir = side / "new"
            staged_media = staged / "media"
            staged_media.mkdir(exist_ok=True)
            shutil.move(str(staged_media), str(new_dir))
            old_dir = side / "old"
            had_media = media.exists()
            if had_media:
                os.replace(media, old_dir)
            try:
                os.replace(new_dir, media)
            except OSError:
                if had_media:
                    os.replace(old_dir, media)
                raise
        except OSError:
            try:                                            # put the old database back too
                if had_db:
                    os.replace(old_db, db_file)
            except OSError:
                keep_side = True
                raise BackupError("The restore stopped half way and could not be undone. "
                                  "Your previous data is in the newest backup in the backup folder.")
            raise BackupError("The uploaded files could not be replaced, so nothing was restored. "
                              "Close anything that has the uploads open and try again.")
        for suffix in ("-wal", "-shm", "-journal"):
            try:
                (db_file.parent / (db_file.name + suffix)).unlink()
            except OSError:
                pass
    finally:
        shutil.rmtree(work, ignore_errors=True)
        if not keep_side:
            shutil.rmtree(side, ignore_errors=True)

    # The restored database may be older than this version: bring it up to date,
    # then put the safety backup's record into the history it now holds.
    connections.close_all()
    _migrate()
    if safety_row and not LocalBackup.objects.filter(file_name=safety_row["file_name"]).exists():
        LocalBackup.objects.create(**safety_row)
    return True


# --- console -----------------------------------------------------------------

def same_disk():
    """True when the backup folder shares a disk with the database; None when
    the folder (or any parent of it) cannot be reached."""
    folder = backup_dir()
    probe = folder
    while not probe.exists():
        if probe.parent == probe:
            return None
        probe = probe.parent
    try:
        return os.stat(probe).st_dev == os.stat(database_path().parent).st_dev
    except OSError:
        return None


def folder_reachable():
    folder = backup_dir()
    return folder.is_dir() and os.access(folder, os.W_OK)
