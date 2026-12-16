import os
import sys
import shutil
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pyodbc
import structlog
from app.core.config import get_settings
from urllib.parse import quote_plus

logger = structlog.get_logger(__name__)
settings = get_settings()

BACKUP_DIR = os.getenv("BACKUP_DIR") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backups")
FULL_RETENTION_DAYS = 7
DIFF_RETENTION_HOURS = 48
DIFF_INTERVAL_HOURS = 4


def _get_connection() -> pyodbc.Connection:
    conn_str = settings.build_connection_string()
    return pyodbc.connect(conn_str, autocommit=True)


def _ensure_backup_dir() -> str:
    os.makedirs(BACKUP_DIR, exist_ok=True)
    return BACKUP_DIR


def _db_name() -> str:
    conn = _get_connection()
    try:
        row = conn.execute("SELECT DB_NAME()").fetchone()
        return row[0]
    finally:
        conn.close()


def _compression_clause(conn) -> str:
    try:
        edition = conn.execute("SELECT CAST(SERVERPROPERTY('EngineEdition') AS INT)").fetchone()[0]
    except Exception:
        return ""
    return "" if edition == 4 else ", COMPRESSION"


def _run(conn, sql: str) -> None:
    cur = conn.execute(sql)
    while cur.nextset():
        pass


def verify_backup(filepath: str) -> None:
    conn = _get_connection()
    try:
        _run(conn, f"RESTORE VERIFYONLY FROM DISK = N'{filepath}'")
        logger.info("backup_verified", file=filepath)
    finally:
        conn.close()


def run_restore(full_path: str, diff_path: str | None = None) -> None:
    db_name = _db_name()
    conn = _get_connection()
    try:
        _run(conn, "USE master")
        _run(conn, f"ALTER DATABASE [{db_name}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE")
        try:
            _run(conn, f"RESTORE DATABASE [{db_name}] FROM DISK = N'{full_path}' WITH REPLACE, "
                       f"{'NORECOVERY' if diff_path else 'RECOVERY'}")
            if diff_path:
                _run(conn, f"RESTORE DATABASE [{db_name}] FROM DISK = N'{diff_path}' WITH RECOVERY")
        finally:
            _run(conn, f"ALTER DATABASE [{db_name}] SET MULTI_USER")
        logger.info("restore_completed", db=db_name, full=full_path, diff=diff_path)
    finally:
        conn.close()


def _backup_filename(prefix: str, ext: str = ".bak") -> str:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{prefix}_{ts}{ext}"


def run_full_backup() -> str:
    db_name = _db_name()
    backup_dir = _ensure_backup_dir()
    filename = _backup_filename("full")
    filepath = os.path.join(backup_dir, filename)

    logger.info("starting_full_backup", db=db_name, file=filepath)

    conn = _get_connection()
    try:
        sql = f"BACKUP DATABASE [{db_name}] TO DISK = N'{filepath}' WITH INIT, CHECKSUM{_compression_clause(conn)}"
        _run(conn, sql)
        logger.info("full_backup_completed", db=db_name, file=filepath)
    except Exception as e:
        logger.error("full_backup_failed", db=db_name, error=str(e))
        raise
    finally:
        conn.close()
    verify_backup(filepath)
    return filepath


def run_diff_backup() -> str:
    db_name = _db_name()
    backup_dir = _ensure_backup_dir()
    filename = _backup_filename("diff")
    filepath = os.path.join(backup_dir, filename)

    logger.info("starting_diff_backup", db=db_name, file=filepath)

    conn = _get_connection()
    try:
        sql = (
            f"BACKUP DATABASE [{db_name}] TO DISK = N'{filepath}' "
            f"WITH DIFFERENTIAL, INIT, CHECKSUM{_compression_clause(conn)}"
        )
        _run(conn, sql)
        logger.info("diff_backup_completed", db=db_name, file=filepath)
        return filepath
    except Exception as e:
        logger.error("diff_backup_failed", db=db_name, error=str(e))
        raise
    finally:
        conn.close()


def cleanup_old_backups() -> None:
    backup_dir = _ensure_backup_dir()
    if not os.path.isdir(backup_dir):
        return

    now = datetime.now()
    full_cutoff = now - timedelta(days=FULL_RETENTION_DAYS)
    diff_cutoff = now - timedelta(hours=DIFF_RETENTION_HOURS)

    removed = 0
    for fname in os.listdir(backup_dir):
        fpath = os.path.join(backup_dir, fname)
        if not os.path.isfile(fpath):
            continue

        try:
            mtime = datetime.fromtimestamp(os.path.getmtime(fpath))
        except OSError:
            continue

        if fname.startswith("full_") and mtime < full_cutoff:
            os.remove(fpath)
            removed += 1
            logger.info("removed_old_full_backup", file=fname)
        elif fname.startswith("diff_") and mtime < diff_cutoff:
            os.remove(fpath)
            removed += 1
            logger.info("removed_old_diff_backup", file=fname)

    logger.info("cleanup_completed", removed=removed)


def main() -> None:
    if len(sys.argv) > 1:
        command = sys.argv[1].lower()
    else:
        command = "all"

    if command == "full":
        run_full_backup()
    elif command == "diff":
        run_diff_backup()
    elif command == "cleanup":
        cleanup_old_backups()
    elif command == "restore" and len(sys.argv) >= 3:
        run_restore(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
    elif command == "all":
        run_full_backup()
        run_diff_backup()
        cleanup_old_backups()
    else:
        print(f"Невідома команда: {command}")
        print("Використання: python scripts/db_backup.py [full|diff|cleanup|all|restore <full.bak> [diff.bak]]")
        sys.exit(1)


if __name__ == "__main__":
    main()
