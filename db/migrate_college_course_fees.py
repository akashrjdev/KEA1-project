"""Safely migrate and seed verified college course fee records."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "db" / "kcet_colleges.db"
MIGRATION_PATH = BASE_DIR / "db" / "migrations" / "001_create_college_course_fees.sql"
FEE_COLUMNS_MIGRATION_PATH = (
    BASE_DIR / "db" / "migrations" / "002_add_fee_source_status_and_total.sql"
)
FEE_DATA_MIGRATION_PATH = (
    BASE_DIR / "db" / "migrations" / "003_seed_kea_2026_27_provisional_fees.sql"
)
PRIVATE_UNIVERSITY_FEE_DATA_MIGRATION_PATH = (
    BASE_DIR
    / "db"
    / "migrations"
    / "004_seed_kea_2026_27_e235_private_university_fees.sql"
)
FEE_SOURCE_URL = (
    "https://cetonline.karnataka.gov.in/keawebentry456/ugcet2026/"
    "UGCET_FEES_2026_07072026kannada.pdf"
)


def migrate_database(
    db_path: Path = DB_PATH,
    backup_dir: Path | None = None,
) -> Path | None:
    """Back up before applying fee schema updates or source-backed fee records."""
    db_path = Path(db_path)
    if not db_path.is_file():
        raise FileNotFoundError(f"SQLite database not found: {db_path}")

    conn = sqlite3.connect(db_path)
    try:
        fee_table_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            ("college_course_fees",),
        ).fetchone()
        fee_columns = (
            {
                row[1]
                for row in conn.execute(
                    "PRAGMA table_info(college_course_fees)"
                ).fetchall()
            }
            if fee_table_exists
            else set()
        )
        e274_courses_exist = conn.execute(
            """
            SELECT EXISTS (
                SELECT 1 FROM college_courses WHERE college_code = 'E274'
            )
            """
        ).fetchone()[0]
        e235_courses_exist = conn.execute(
            """
            SELECT EXISTS (
                SELECT 1 FROM college_courses WHERE college_code = 'E235'
            )
            """
        ).fetchone()[0]
        source_fee_records_exist = (
            conn.execute(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM college_course_fees
                    WHERE college_code = 'E274' AND source_url = ?
                )
                """,
                (FEE_SOURCE_URL,),
            ).fetchone()[0]
            if fee_table_exists
            else False
        )
        e235_source_fee_records_exist = (
            conn.execute(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM college_course_fees
                    WHERE college_code = 'E235' AND source_url = ?
                )
                """,
                (FEE_SOURCE_URL,),
            ).fetchone()[0]
            if fee_table_exists
            else False
        )
    finally:
        conn.close()
    schema_needs_update = (
        not fee_table_exists
        or not {"total_fee", "source_status"} <= fee_columns
    )
    seed_e274_fees = e274_courses_exist and not source_fee_records_exist
    seed_e235_fees = e235_courses_exist and not e235_source_fee_records_exist
    fee_data_needs_update = seed_e274_fees or seed_e235_fees
    if not schema_needs_update and not fee_data_needs_update:
        return None

    backup_dir = Path(backup_dir) if backup_dir else db_path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = backup_dir / f"{db_path.stem}_before_course_fees_{timestamp}.db"
    suffix = 1
    while backup_path.exists():
        backup_path = backup_dir / (
            f"{db_path.stem}_before_course_fees_{timestamp}_{suffix}.db"
        )
        suffix += 1

    source = sqlite3.connect(db_path)
    backup = sqlite3.connect(backup_path)
    integrity = None
    try:
        source.backup(backup)
        integrity = backup.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        backup.close()
        source.close()
    if integrity != "ok":
        backup_path.unlink(missing_ok=True)
        raise sqlite3.DatabaseError(
            f"Database backup integrity check failed: {integrity}"
        )

    migration_sql_parts = []
    if not fee_table_exists:
        migration_sql_parts.append(MIGRATION_PATH.read_text(encoding="utf-8"))
    if not {"total_fee", "source_status"} <= fee_columns:
        migration_sql_parts.append(
            FEE_COLUMNS_MIGRATION_PATH.read_text(encoding="utf-8")
        )
    if seed_e274_fees:
        migration_sql_parts.append(
            FEE_DATA_MIGRATION_PATH.read_text(encoding="utf-8")
        )
    if seed_e235_fees:
        migration_sql_parts.append(
            PRIVATE_UNIVERSITY_FEE_DATA_MIGRATION_PATH.read_text(
                encoding="utf-8"
            )
        )

    with sqlite3.connect(db_path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            conn.executescript(
                "BEGIN IMMEDIATE;\n" + "\n".join(migration_sql_parts)
            )
            foreign_key_errors = conn.execute("PRAGMA foreign_key_check").fetchall()
            if foreign_key_errors:
                raise sqlite3.IntegrityError(
                    f"Foreign key validation failed: {foreign_key_errors}"
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    return backup_path


if __name__ == "__main__":
    backup = migrate_database()
    if backup is None:
        print("College course fee migration already applied; database unchanged.")
    else:
        print(f"Database backup created: {backup}")
        print("College course fee migration applied.")
