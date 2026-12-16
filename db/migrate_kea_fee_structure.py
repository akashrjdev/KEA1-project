"""Safely migrate and seed KEA 2026-27 provisional fee structure tables."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "db" / "kcet_colleges.db"
META_PATH = BASE_DIR / "db" / "verified_metadata.json"
MIGRATION_PATH = (
    BASE_DIR / "db" / "migrations" / "005_create_kea_fee_structures_and_mappings.sql"
)

SOURCE_PDF = "ugcet_2026_feesbreakupkannada.pdf"
SOURCE_PAGE = 1
ACADEMIC_YEAR = "2026-27"

GOVT_COLLEGES = {
    "E002", "E154", "E155", "E156", "E157", "E161", "E162", "E163", "E164",
    "E194", "E272", "E273", "E274", "E281", "E291", "E292", "E310",
}
VTU_CONSTITUENT_COLLEGES = {"E278", "E279", "E289", "E290", "E308", "E309", "E315"}
UOM_ENGINEERING_COLLEGES = {"E283"}
UBDTCE_AMBIGUOUS_COLLEGES = {"E061", "E066"}
BPLAN_ONLY_COLLEGES = {"E263"}

KEA_FEE_STRUCTURE_ROWS = [
    (
        ACADEMIC_YEAR,
        "Government",
        "Other Engineering Courses",
        47100,
        22910,
        0,
        22950,
        12320,
        "Includes Rs.10,590 (10,000 + 590 miscellaneous) other fees and Rs.12,320 university fees.",
        "General column covers GM, 2A, 2B, 3A, 3B, SC/ST (annual income above Rs.10.00 Lakhs), and Category-1 (annual income above Rs.2.5 Lakhs). SC/ST fee applies up to Rs.10.00 Lakhs annual income; Category-1 fee applies up to Rs.2.5 Lakhs annual income.",
        SOURCE_PDF,
        SOURCE_PAGE,
    ),
    (
        ACADEMIC_YEAR,
        "Government",
        "Mechanical / Textile / Silk Technology / Civil / Automobile Engineering",
        29985,
        17910,
        0,
        17910,
        12320,
        "Includes Rs.10,590 (10,000 + 590 miscellaneous) other fees and Rs.12,320 university fees.",
        "Applies to specified Mechanical, Textile, Silk Technology, Civil, and Automobile Engineering courses in Government colleges (100% Government quota seats). General covers GM, 2A, 2B, 3A, 3B, SC/ST > Rs.10.00 Lakhs, and Cat-1 > Rs.2.5 Lakhs.",
        SOURCE_PDF,
        SOURCE_PAGE,
    ),
    (
        ACADEMIC_YEAR,
        "Private Aided (Aided Courses)",
        "Aided Engineering Courses",
        47100,
        None,
        0,
        22950,
        12320,
        "Includes Rs.10,590 (10,000 + 590 miscellaneous) other fees and Rs.12,320 university fees.",
        "Applies only to Aided courses in Aided colleges. SNQ fee is marked '-' in the KEA PDF. Unaided courses in Aided colleges follow Type-1 or Type-2 Unaided fee rates.",
        SOURCE_PDF,
        SOURCE_PAGE,
    ),
    (
        ACADEMIC_YEAR,
        "UVCE",
        "Engineering Courses",
        56500,
        None,
        0,
        22900,
        12320,
        "Includes Rs.12,320 university fees.",
        "SNQ fee is marked '-' in the KEA PDF. SC/ST Rs.0 applies up to Rs.10.00 Lakhs annual income; Category-1 Rs.22,900 applies up to Rs.2.5 Lakhs annual income.",
        SOURCE_PDF,
        SOURCE_PAGE,
    ),
    (
        ACADEMIC_YEAR,
        "VTU Constituent / University of Mysore (50% Lower Limit Seats)",
        "Engineering Courses (50% Lower Limit Seats)",
        110910,
        22910,
        0,
        86760,
        12320,
        "50% Seats of University of Mysore and 50% Seats of Constituent Colleges of VTU (including University Fees + Other Fees).",
        "Applies to the 50% Lower Limit fee seats. The remaining 50% seats follow Government fee rates (Rs.47,100 / Rs.29,985).",
        SOURCE_PDF,
        SOURCE_PAGE,
    ),
    (
        ACADEMIC_YEAR,
        "Private Unaided Type-1",
        "Unaided Engineering Courses (incl. Minority & Unaided in Aided)",
        120320,
        32320,
        0,
        96170,
        12320,
        "Includes Rs.20,000 other fees and Rs.12,320 university fees.",
        "Applies to Type-1 Unaided colleges (including Minority and Un-Aided courses in Aided colleges).",
        SOURCE_PDF,
        SOURCE_PAGE,
    ),
    (
        ACADEMIC_YEAR,
        "Private Unaided Type-2",
        "Unaided Engineering Courses (incl. Minority & Unaided in Aided)",
        130320,
        32320,
        0,
        106170,
        12320,
        "Includes Rs.20,000 other fees and Rs.12,320 university fees.",
        "Applies to Type-2 Unaided colleges (including Minority and Un-Aided courses in Aided colleges).",
        SOURCE_PDF,
        SOURCE_PAGE,
    ),
    (
        ACADEMIC_YEAR,
        "Private / Deemed Universities",
        "Engineering Courses",
        120320,
        None,
        0,
        96170,
        12320,
        "Includes Rs.20,000 other fees and Rs.12,320 university fees.",
        "SNQ fee is marked '-' in the KEA PDF. SC/ST Rs.0 applies up to Rs.10.00 Lakhs annual income; Category-1 Rs.96,170 applies up to Rs.2.5 Lakhs annual income.",
        SOURCE_PDF,
        SOURCE_PAGE,
    ),
]


def _classify_college(code: str, college_type: str) -> tuple[str, str, str, str]:
    """Return (kea_college_type, mapping_status, mapping_reason, source_ref)."""
    if code == "E001":
        return (
            "UVCE",
            "verified",
            "Explicitly listed as UVCE on Page 1 of the KEA 2026-27 fee schedule.",
            "verified_metadata.json + ugcet_2026_feesbreakupkannada.pdf (p.1)",
        )
    if code in VTU_CONSTITUENT_COLLEGES:
        return (
            "VTU Constituent Colleges",
            "verified",
            "Verified VTU Constituent College: 50% seats at Government rates and 50% seats at VTU Constituent Lower Limit Fee.",
            "verified_metadata.json + colleges + ugcet_2026_feesbreakupkannada.pdf (p.1)",
        )
    if code in UOM_ENGINEERING_COLLEGES:
        return (
            "University of Mysore",
            "verified",
            "Explicitly covered under 50% Seats of University of Mysore Government rates and 50% Lower Limit Fee.",
            "verified_metadata.json + colleges + ugcet_2026_feesbreakupkannada.pdf (p.1)",
        )
    if code in BPLAN_ONLY_COLLEGES:
        return (
            "State Public University (B.Plan Only)",
            "unverified",
            "Offers only B.Plan, which is not listed in the Page 1 Engineering / Architecture fee table.",
            "colleges + ugcet_2026_feesbreakupkannada.pdf (p.1)",
        )
    if code in UBDTCE_AMBIGUOUS_COLLEGES:
        return (
            "Government / VTU Constituent (Unverified)",
            "unverified",
            "Metadata lists Government while University B.D.T. College of Engineering is a VTU constituent college; 100% Government quota vs. 50%/50% Lower Limit split is unverified in the PDF.",
            "verified_metadata.json + ugcet_2026_feesbreakupkannada.pdf (p.1)",
        )
    if code in GOVT_COLLEGES and college_type == "Government":
        return (
            "Government",
            "verified",
            "Verified Government Engineering College (100% Government quota seats).",
            "verified_metadata.json + ugcet_2026_feesbreakupkannada.pdf (p.1)",
        )
    if college_type == "Private University":
        return (
            "Private / Deemed Universities",
            "verified",
            "Verified Private University mapped to the Private / Deemed Universities fee row.",
            "verified_metadata.json + ugcet_2026_feesbreakupkannada.pdf (p.1)",
        )
    if college_type == "Private Aided":
        return (
            "Private Aided",
            "verified",
            "Verified Private Aided college: Aided courses follow the KEA Aided course fee rule (Rs.47,100 General / Rs.0 SC-ST / Rs.22,950 Cat-1); Unaided courses in Aided colleges follow Type-1 (Rs.1,20,320) or Type-2 (Rs.1,30,320).",
            "verified_metadata.json + ugcet_2026_feesbreakupkannada.pdf (p.1)",
        )
    if college_type == "Private Unaided":
        return (
            "Private Unaided",
            "unverified",
            "Verified as Private Unaided, but the KEA PDF does not list which individual colleges belong to Type-1 (Rs.1,20,320) versus Type-2 (Rs.1,30,320).",
            "verified_metadata.json + ugcet_2026_feesbreakupkannada.pdf (p.1)",
        )
    return (
        college_type or "Unclassified",
        "unverified",
        "No matching KEA 2026-27 college fee classification could be verified from the PDF and metadata.",
        "verified_metadata.json",
    )


def backup_database(db_path: Path, backup_dir: Path | None = None) -> Path:
    """Create a verified SQLite backup prior to modifying the database."""
    target_dir = Path(backup_dir) if backup_dir else db_path.parent / "backups"
    target_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = target_dir / f"{db_path.stem}_before_kea_fee_structures_{ts}.db"
    suffix = 1
    while backup_path.exists():
        backup_path = target_dir / f"{db_path.stem}_before_kea_fee_structures_{ts}_{suffix}.db"
        suffix += 1

    src = sqlite3.connect(db_path)
    dst = sqlite3.connect(backup_path)
    try:
        src.backup(dst)
        integrity = dst.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        dst.close()
        src.close()
    if integrity != "ok":
        backup_path.unlink(missing_ok=True)
        raise sqlite3.DatabaseError(f"Backup integrity check failed: {integrity}")
    return backup_path


def migrate_kea_fee_structures(
    db_path: Path = DB_PATH,
    meta_path: Path = META_PATH,
    backup_dir: Path | None = None,
) -> dict:
    """Back up DB, apply 005 migration, and seed KEA 2026-27 fee structures and mappings."""
    db_path = Path(db_path)
    if not db_path.is_file():
        raise FileNotFoundError(f"SQLite database not found: {db_path}")

    backup_path = backup_database(db_path, backup_dir=backup_dir)
    meta = json.loads(Path(meta_path).read_text(encoding="utf-8"))
    migration_sql = MIGRATION_PATH.read_text(encoding="utf-8")

    with sqlite3.connect(db_path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(migration_sql)

        conn.executemany(
            """
            INSERT INTO kea_fee_structures (
                academic_year, college_type, course_group,
                general_fee, snq_fee, sc_st_eligible_fee, category_1_eligible_fee,
                university_fee, other_fees_note, eligibility_notes,
                source_pdf, source_page
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(academic_year, college_type, course_group) DO UPDATE SET
                general_fee = excluded.general_fee,
                snq_fee = excluded.snq_fee,
                sc_st_eligible_fee = excluded.sc_st_eligible_fee,
                category_1_eligible_fee = excluded.category_1_eligible_fee,
                university_fee = excluded.university_fee,
                other_fees_note = excluded.other_fees_note,
                eligibility_notes = excluded.eligibility_notes,
                source_pdf = excluded.source_pdf,
                source_page = excluded.source_page
            """,
            KEA_FEE_STRUCTURE_ROWS,
        )

        colleges = conn.execute(
            "SELECT college_code FROM colleges ORDER BY college_code"
        ).fetchall()
        mapping_rows = []
        for (code,) in colleges:
            ctype = (meta.get(code, {}).get("college_type") or "").strip()
            kea_type, status, reason, source_ref = _classify_college(code, ctype)
            mapping_rows.append((code, kea_type, status, reason, source_ref))

        conn.executemany(
            """
            INSERT INTO college_fee_mappings (
                college_code, kea_college_type, mapping_status, mapping_reason, source_ref
            ) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(college_code) DO UPDATE SET
                kea_college_type = excluded.kea_college_type,
                mapping_status = excluded.mapping_status,
                mapping_reason = excluded.mapping_reason,
                source_ref = excluded.source_ref
            """,
            mapping_rows,
        )

        specified_courses = (
            "CIVIL ENGINEERING",
            "CIVIL ENGINEERING (KANNADA MEDIUM)",
            "MECHANICAL ENGINEERING",
            "AUTOMOBILE ENGINEERING",
            "SILK TECHNOLOGY",
            "TEXTILES TECHNOLOGY",
        )
        existing_courses = {
            r[0] for r in conn.execute("SELECT course_name FROM courses").fetchall()
        }
        exception_rows = [
            (
                cname,
                ACADEMIC_YEAR,
                "Government",
                "Mechanical / Textile / Silk Technology / Civil / Automobile Engineering",
                SOURCE_PDF,
                SOURCE_PAGE,
            )
            for cname in specified_courses
            if cname in existing_courses
        ]
        conn.executemany(
            """
            INSERT INTO kea_course_fee_exceptions (
                course_name, academic_year, applies_to_college_type, course_group,
                source_pdf, source_page
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(course_name) DO UPDATE SET
                academic_year = excluded.academic_year,
                applies_to_college_type = excluded.applies_to_college_type,
                course_group = excluded.course_group,
                source_pdf = excluded.source_pdf,
                source_page = excluded.source_page
            """,
            exception_rows,
        )

        fk_errors = conn.execute("PRAGMA foreign_key_check").fetchall()
        if fk_errors:
            raise sqlite3.IntegrityError(f"Foreign key check failed: {fk_errors}")

        verified_count = conn.execute(
            "SELECT COUNT(*) FROM college_fee_mappings WHERE mapping_status = 'verified'"
        ).fetchone()[0]
        unverified_count = conn.execute(
            "SELECT COUNT(*) FROM college_fee_mappings WHERE mapping_status = 'unverified'"
        ).fetchone()[0]
        structures_count = conn.execute(
            "SELECT COUNT(*) FROM kea_fee_structures"
        ).fetchone()[0]
        conn.commit()

    return {
        "backup_path": str(backup_path),
        "structures_count": structures_count,
        "verified_count": verified_count,
        "unverified_count": unverified_count,
    }


if __name__ == "__main__":
    result = migrate_kea_fee_structures()
    print(json.dumps(result, indent=2))
