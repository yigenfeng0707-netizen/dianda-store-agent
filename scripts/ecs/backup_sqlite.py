#!/usr/bin/env python3
"""Create and retain online SQLite backups without stopping the application."""

import argparse
import datetime as dt
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import uuid

VOLUME_NAME = "dianda_backend_data"
VOLUME_DB = "/data/dianda.db"
HOST_DB = Path("/var/lib/docker/volumes") / VOLUME_NAME / "_data" / "dianda.db"
DEFAULT_BACKUP_DIR = Path("/opt/dianda/backups/database")
BACKUP_PREFIX = "dianda-"

# Executed in the running backend container. The database is opened read-only;
# SQLite's online backup API includes committed WAL content without stopping it.
CONTAINER_BACKUP = r"""
import os
import sqlite3
import sys
import tempfile

source = sys.argv[1]
if not os.path.isfile(source):
    raise SystemExit("database file not found: " + source)
fd, temporary = tempfile.mkstemp(prefix="dianda-backup-", suffix=".db")
os.close(fd)
try:
    source_connection = sqlite3.connect(
        "file:" + source + "?mode=ro", uri=True, timeout=60
    )
    try:
        destination_connection = sqlite3.connect(temporary)
        try:
            source_connection.backup(destination_connection)
            result = destination_connection.execute("PRAGMA quick_check").fetchone()
            if result != ("ok",):
                raise SystemExit("SQLite quick_check failed")
        finally:
            destination_connection.close()
    finally:
        source_connection.close()
    with open(temporary, "rb") as backup:
        sys.stdout.buffer.write(backup.read())
finally:
    try:
        os.unlink(temporary)
    except FileNotFoundError:
        pass
"""


def log(message):
    print(f"[{dt.datetime.now(dt.timezone.utc).isoformat()}] {message}", file=sys.stderr)


def fail(message):
    log(f"ERROR: {message}")
    raise SystemExit(1)


def compose_backup(release_dir, destination):
    command = [
        "docker",
        "compose",
        "--project-directory",
        str(release_dir),
        "-f",
        str(release_dir / "docker-compose.yml"),
        "exec",
        "-T",
        "backend",
        "python",
        "-c",
        CONTAINER_BACKUP,
        VOLUME_DB,
    ]
    try:
        with destination.open("wb") as output:
            result = subprocess.run(
                command,
                stdout=output,
                stderr=subprocess.PIPE,
                timeout=300,
                check=False,
                env={**os.environ, "COMPOSE_PROJECT_NAME": "dianda"},
            )
    except (OSError, subprocess.TimeoutExpired) as error:
        log(f"Container backup unavailable: {error}")
        return False
    if result.returncode != 0 or destination.stat().st_size == 0:
        log("Container backup failed; trying the read-only host fallback.")
        return False
    return True


def host_backup(destination):
    if not HOST_DB.is_file():
        fail(f"Database not found in volume {VOLUME_NAME}: {HOST_DB}")
    source = None
    target = None
    try:
        # mode=ro is essential: never create or modify the production database.
        source = sqlite3.connect(HOST_DB.as_uri() + "?mode=ro", uri=True, timeout=60)
        target = sqlite3.connect(destination)
        source.backup(target)
        result = target.execute("PRAGMA quick_check").fetchone()
        if result != ("ok",):
            fail("SQLite quick_check failed")
    except (sqlite3.Error, OSError) as error:
        fail(f"Read-only online backup failed: {error}")
    finally:
        if target is not None:
            target.close()
        if source is not None:
            source.close()


def retain_backups(backup_dir, keep, current):
    candidates = []
    for path in backup_dir.glob(f"{BACKUP_PREFIX}*.db"):
        if path == current or not path.is_file() or path.is_symlink():
            continue
        candidates.append(path)
    candidates.sort(key=lambda path: (path.stat().st_mtime_ns, path.name), reverse=True)
    for path in candidates[keep:]:
        path.unlink()
        log(f"Removed old backup: {path.name}")


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-dir", required=True, type=Path)
    parser.add_argument("--keep", type=int, default=10)
    args = parser.parse_args()
    if not 1 <= args.keep <= 10:
        parser.error("--keep must be between 1 and 10")
    if not args.release_dir.is_dir():
        parser.error("--release-dir must be an existing directory")
    return args


def main():
    args = parse_args()
    release_dir = args.release_dir.resolve()
    backup_dir = DEFAULT_BACKUP_DIR
    backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    if backup_dir.is_symlink() or not backup_dir.is_dir():
        fail(f"Unsafe backup directory: {backup_dir}")
    os.chmod(backup_dir, 0o700)

    timestamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    final_path = backup_dir / f"{BACKUP_PREFIX}{timestamp}-{uuid.uuid4().hex}.db"
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=".backup-", suffix=".tmp", dir=backup_dir
    )
    os.close(descriptor)
    temporary_path = Path(temporary_name)
    try:
        if not compose_backup(release_dir, temporary_path):
            host_backup(temporary_path)
        with temporary_path.open("rb") as database:
            header = database.read(16)
        if header != b"SQLite format 3\x00":
            fail("Backup is not a SQLite database")
        os.chmod(temporary_path, 0o600)
        with temporary_path.open("rb") as database:
            os.fsync(database.fileno())
        os.replace(temporary_path, final_path)
    finally:
        try:
            temporary_path.unlink()
        except FileNotFoundError:
            pass

    retain_backups(backup_dir, args.keep, final_path)
    log(f"Backup complete: {final_path}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        fail("Backup interrupted")
