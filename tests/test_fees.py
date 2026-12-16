"""Tests for college course fee schema migration and read-only fee retrieval."""

from __future__ import annotations

import importlib.util
import sqlite3
from pathlib import Path

import pytest

from app import app, fee_service, predictor

ROOT_DIR = Path(__file__).resolve().parent.parent
MIGRATION_MODULE_PATH = ROOT_DIR / "db" / "migrate_college_course_fees.py"


@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as test_client:
        yield test_client


def _load_migration_module():
    spec = importlib.util.spec_from_file_location(
        "college_course_fee_migration",
        MIGRATION_MODULE_PATH,
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("Unable to load the college course fee migration.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def fee_test_database(tmp_path, monkeypatch):
    database_path = tmp_path / "fee_test.db"
    source = sqlite3.connect(predictor.db_path)
    destination = sqlite3.connect(database_path)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()

    with sqlite3.connect(database_path) as conn:
        common_course = conn.execute(
            """
            SELECT first.course_name
            FROM college_courses AS first
            JOIN college_courses AS second
              ON second.course_name = first.course_name
            WHERE first.college_code = 'E005'
              AND second.college_code = 'E001'
            ORDER BY first.course_name
            LIMIT 1
            """
        ).fetchone()
        assert common_course is not None
        course_name = common_course[0]
        conn.executemany(
            """
            INSERT INTO college_course_fees (
                college_code, course_name, category, quota,
                tuition_fee, other_fee, academic_year, source_url,
                verification_status, last_verified
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    "E005",
                    course_name,
                    "GM",
                    "Government",
                    100000.25,
                    5000.50,
                    "2025-26",
                    "https://example.invalid/verified-test-record",
                    "verified",
                    "2025-05-01",
                ),
                (
                    "E005",
                    course_name,
                    "GM",
                    "Government",
                    90000,
                    None,
                    "2024-25",
                    "https://example.invalid/verified-null-other-test",
                    "verified",
                    "2024-05-01",
                ),
                (
                    "E005",
                    course_name,
                    "2A",
                    "Government",
                    None,
                    4000,
                    "2025-26",
                    "https://example.invalid/verified-null-tuition-test",
                    "verified",
                    "2025-05-01",
                ),
                (
                    "E005",
                    course_name,
                    "SC",
                    "Management",
                    300000,
                    20000,
                    "2025-26",
                    "https://example.invalid/unverified-test-record",
                    "unverified",
                    None,
                ),
            ],
        )
        conn.commit()

    monkeypatch.setattr(fee_service, "db_path", database_path)
    return database_path, course_name


def test_fee_migration_backs_up_preserves_existing_data_and_is_idempotent(tmp_path):
    migration = _load_migration_module()
    database_path = tmp_path / "legacy.db"
    backup_dir = tmp_path / "backups"
    with sqlite3.connect(database_path) as conn:
        conn.executescript(
            """
            PRAGMA foreign_keys = ON;
            CREATE TABLE colleges (college_code TEXT PRIMARY KEY);
            CREATE TABLE courses (course_name TEXT PRIMARY KEY);
            CREATE TABLE college_courses (
                college_code TEXT NOT NULL,
                course_name TEXT NOT NULL,
                UNIQUE (college_code, course_name),
                FOREIGN KEY (college_code) REFERENCES colleges(college_code),
                FOREIGN KEY (course_name) REFERENCES courses(course_name)
            );
            INSERT INTO colleges VALUES ('E999');
            INSERT INTO courses VALUES ('TEST COURSE');
            INSERT INTO college_courses VALUES ('E999', 'TEST COURSE');
            """
        )

    backup_path = migration.migrate_database(database_path, backup_dir)
    assert backup_path is not None
    assert backup_path.exists()
    with sqlite3.connect(backup_path) as backup:
        backup_tables = {
            row[0]
            for row in backup.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        assert "college_course_fees" not in backup_tables
        assert backup.execute(
            "SELECT COUNT(*) FROM college_courses"
        ).fetchone()[0] == 1

    with sqlite3.connect(database_path) as conn:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        assert "college_course_fees" in tables
        fee_columns = {
            row[1] for row in conn.execute("PRAGMA table_info(college_course_fees)")
        }
        assert {"total_fee", "source_status"} <= fee_columns
        assert conn.execute(
            "SELECT COUNT(*) FROM college_courses"
        ).fetchone()[0] == 1
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        index_names = {
            row[1] for row in conn.execute("PRAGMA index_list(college_course_fees)")
        }
        assert {
            "idx_college_course_fees_college",
            "idx_college_course_fees_course",
            "idx_college_course_fees_category",
            "idx_college_course_fees_quota",
        } <= index_names

    assert migration.migrate_database(database_path, backup_dir) is None
    assert len(list(backup_dir.glob("*.db"))) == 1


def test_fee_migration_enforces_course_relationship_and_duplicate_key(tmp_path):
    migration = _load_migration_module()
    database_path = tmp_path / "constraints.db"
    with sqlite3.connect(database_path) as conn:
        conn.executescript(
            """
            PRAGMA foreign_keys = ON;
            CREATE TABLE colleges (college_code TEXT PRIMARY KEY);
            CREATE TABLE courses (course_name TEXT PRIMARY KEY);
            CREATE TABLE college_courses (
                college_code TEXT NOT NULL,
                course_name TEXT NOT NULL,
                UNIQUE (college_code, course_name),
                FOREIGN KEY (college_code) REFERENCES colleges(college_code),
                FOREIGN KEY (course_name) REFERENCES courses(course_name)
            );
            INSERT INTO colleges VALUES ('E999');
            INSERT INTO courses VALUES ('TEST COURSE');
            INSERT INTO college_courses VALUES ('E999', 'TEST COURSE');
            """
        )
    migration.migrate_database(database_path, tmp_path / "constraint-backup")

    with sqlite3.connect(database_path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        fee_row = (
            "E999",
            "TEST COURSE",
            "GM",
            "Government",
            100,
            10,
            "2025-26",
            "https://example.invalid/test",
            "verified",
            "2025-05-01",
        )
        insert_sql = """
            INSERT INTO college_course_fees (
                college_code, course_name, category, quota,
                tuition_fee, other_fee, academic_year, source_url,
                verification_status, last_verified
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        conn.execute(insert_sql, fee_row)
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(insert_sql, fee_row)
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                insert_sql,
                (
                    "E999",
                    "NOT OFFERED",
                    "GM",
                    "Government",
                    100,
                    10,
                    "2025-27",
                    "https://example.invalid/not-offered",
                    "verified",
                    "2025-05-01",
                ),
            )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                insert_sql,
                (
                    "E999",
                    "TEST COURSE",
                    "2A",
                    "Government",
                    100,
                    10,
                    "2025-26",
                    None,
                    "verified",
                    "2025-05-01",
                ),
            )
        conn.execute(
            """
            INSERT INTO college_course_fees (
                college_code, course_name, category, quota,
                academic_year, tuition_fee, other_fee
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            ("E999", "TEST COURSE", "SC", "Government", "2024-25", None, 10),
        )
        assert conn.execute(
            """
            SELECT verification_status
            FROM college_course_fees
            WHERE college_code = 'E999' AND category = 'SC'
            """
        ).fetchone()[0] == "unverified"


def test_migration_seeds_only_offered_kea_fee_records_with_a_backup(tmp_path):
    migration = _load_migration_module()
    database_path = tmp_path / "e274.db"
    with sqlite3.connect(database_path) as conn:
        conn.executescript(
            """
            PRAGMA foreign_keys = ON;
            CREATE TABLE colleges (college_code TEXT PRIMARY KEY);
            CREATE TABLE courses (course_name TEXT PRIMARY KEY);
            CREATE TABLE college_courses (
                college_code TEXT NOT NULL,
                course_name TEXT NOT NULL,
                UNIQUE (college_code, course_name),
                FOREIGN KEY (college_code) REFERENCES colleges(college_code),
                FOREIGN KEY (course_name) REFERENCES courses(course_name)
            );
            INSERT INTO colleges VALUES ('E274');
            INSERT INTO courses VALUES ('COMPUTER SCIENCE AND ENGINEERING');
            INSERT INTO college_courses
                VALUES ('E274', 'COMPUTER SCIENCE AND ENGINEERING');
            """
        )

    backup_path = migration.migrate_database(database_path, tmp_path / "backups")
    assert backup_path is not None and backup_path.exists()
    with sqlite3.connect(database_path) as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM college_course_fees"
        ).fetchone()[0] == 7
        row = conn.execute(
            """
            SELECT total_fee, tuition_fee, other_fee, source_status
            FROM college_course_fees
            WHERE college_code = 'E274'
              AND course_name = 'COMPUTER SCIENCE AND ENGINEERING'
              AND category = 'GM / 2A / 2B / 3A / 3B'
              AND quota = 'Government'
            """
        ).fetchone()
        assert row == (47100, None, 10590, "provisional")
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert migration.migrate_database(database_path, tmp_path / "backups") is None


def test_migration_seeds_e235_private_university_fee_records_with_a_backup(tmp_path):
    migration = _load_migration_module()
    database_path = tmp_path / "e235.db"
    with sqlite3.connect(database_path) as conn:
        conn.executescript(
            """
            PRAGMA foreign_keys = ON;
            CREATE TABLE colleges (college_code TEXT PRIMARY KEY);
            CREATE TABLE courses (course_name TEXT PRIMARY KEY);
            CREATE TABLE college_courses (
                college_code TEXT NOT NULL,
                course_name TEXT NOT NULL,
                UNIQUE (college_code, course_name),
                FOREIGN KEY (college_code) REFERENCES colleges(college_code),
                FOREIGN KEY (course_name) REFERENCES courses(course_name)
            );
            INSERT INTO colleges VALUES ('E235');
            INSERT INTO courses VALUES ('B TECH IN CIVIL ENGINEERING');
            INSERT INTO college_courses
                VALUES ('E235', 'B TECH IN CIVIL ENGINEERING');
            """
        )

    backup_path = migration.migrate_database(database_path, tmp_path / "backups")
    assert backup_path is not None and backup_path.exists()
    with sqlite3.connect(database_path) as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM college_course_fees WHERE college_code = 'E235'"
        ).fetchone()[0] == 6
        assert conn.execute(
            """
            SELECT total_fee, tuition_fee, other_fee, source_status
            FROM college_course_fees
            WHERE college_code = 'E235'
              AND course_name = 'B TECH IN CIVIL ENGINEERING'
              AND category = 'GM / 2A / 2B / 3A / 3B'
              AND quota = 'Government'
            """
        ).fetchone() == (120320, None, 20000, "provisional")
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert migration.migrate_database(database_path, tmp_path / "backups") is None


def test_college_detail_includes_dynamic_fee_controls_and_scoped_course_options(client):
    for college_code in ("E001", "E005", "E235"):
        response = client.get(f"/college/{college_code}")
        assert response.status_code == 200
        html = response.get_data(as_text=True)
        assert "Course-wise Fee Details" in html
        assert f'data-fees-url="/api/college/{college_code}/fees"' in html
        assert 'id="feeCourseSelect"' in html
        assert 'id="feeCategorySelect"' in html
        assert 'id="feeQuotaSelect"' in html
        assert 'id="feeAcademicYearSelect"' in html
        assert "feeLoadingMessage" in html
        assert "No verified category records" not in html
        assert "No verified quota records" not in html
        assert "No verified year records" not in html


def test_fee_api_returns_only_verified_filter_options_and_matching_records(
    client, fee_test_database
):
    _, course_name = fee_test_database
    response = client.get(
        "/api/college/E005/fees",
        query_string={"course": course_name},
    )
    assert response.status_code == 200
    data = response.get_json()
    assert data["college_code"] == "E005"
    assert data["categories"] == ["2A", "GM"]
    assert data["quotas"] == ["Government"]
    assert data["academic_years"] == ["2025-26", "2024-25"]
    assert len(data["records"]) == 3
    assert [row["category"] for row in data["unverified_records"]] == ["SC"]
    assert data["unverified_records"][0]["verification_status"] == "unverified"
    assert data["unverified_records"][0]["total_fee"] is None


def test_fee_api_calculates_total_only_for_complete_verified_records(
    client, fee_test_database
):
    _, course_name = fee_test_database
    response = client.get(
        "/api/college/E005/fees",
        query_string={
            "course": course_name,
            "category": "GM",
            "quota": "Government",
            "academic_year": "2025-26",
        },
    )
    assert response.status_code == 200
    data = response.get_json()
    record = data["records"][0]
    assert record["tuition_fee"] == "100000.25"
    assert record["other_fee"] == "5000.5"
    assert record["total_fee"] == "105000.75"
    assert record["source_url"] == "https://example.invalid/verified-test-record"
    assert record["last_verified"] == "2025-05-01"


@pytest.mark.parametrize(
    ("category", "year", "expected_tuition", "expected_other"),
    [
        ("GM", "2024-25", "90000", None),
        ("2A", "2025-26", None, "4000"),
    ],
)
def test_missing_fee_components_remain_null_and_never_count_as_zero(
    client,
    fee_test_database,
    category,
    year,
    expected_tuition,
    expected_other,
):
    _, course_name = fee_test_database
    response = client.get(
        "/api/college/E005/fees",
        query_string={
            "course": course_name,
            "category": category,
            "quota": "Government",
            "academic_year": year,
        },
    )
    assert response.status_code == 200
    record = response.get_json()["records"][0]
    assert record["tuition_fee"] == expected_tuition
    assert record["other_fee"] == expected_other
    assert record["total_fee"] is None


def test_fee_api_rejects_unsupported_filters_and_unoffered_courses(
    client, fee_test_database
):
    _, course_name = fee_test_database
    unsupported_category = client.get(
        "/api/college/E005/fees",
        query_string={"course": course_name, "category": "SC"},
    )
    assert unsupported_category.status_code == 400
    assert "verified fee record" in unsupported_category.get_json()["error"]

    unsupported_quota = client.get(
        "/api/college/E005/fees",
        query_string={
            "course": course_name,
            "category": "GM",
            "quota": "Management",
        },
    )
    assert unsupported_quota.status_code == 400

    unsupported_year = client.get(
        "/api/college/E005/fees",
        query_string={
            "course": course_name,
            "category": "GM",
            "quota": "Government",
            "academic_year": "2030-31",
        },
    )
    assert unsupported_year.status_code == 400

    unoffered_course = client.get(
        "/api/college/E005/fees",
        query_string={"course": "NOT AN OFFERED COURSE"},
    )
    assert unoffered_course.status_code == 400

    missing_course = client.get("/api/college/E005/fees")
    assert missing_course.status_code == 400

    missing_college = client.get(
        "/api/college/E999/fees",
        query_string={"course": course_name},
    )
    assert missing_college.status_code == 404


def test_fee_records_are_scoped_to_the_selected_college(client, fee_test_database):
    _, course_name = fee_test_database
    response = client.get(
        "/api/college/E001/fees",
        query_string={"course": course_name},
    )
    assert response.status_code == 200
    data = response.get_json()
    assert data["college_code"] == "E001"
    assert data["categories"] == []
    assert data["records"] == []
    assert data["unverified_records"] == []


def test_kea_provisional_fee_record_keeps_source_total_and_missing_components(
    client,
):
    course_name = "COMPUTER SCIENCE AND ENGINEERING"
    response = client.get(
        "/api/college/E274/fees",
        query_string={
            "course": course_name,
            "category": "GM / 2A / 2B / 3A / 3B",
            "quota": "Government",
            "academic_year": "2026-27",
        },
    )
    assert response.status_code == 200
    data = response.get_json()
    assert data["categories"] == [
        "ALL",
        "Category 1 (annual income above INR 2.5 lakh)",
        "Category 1 (annual income up to INR 2.5 lakh)",
        "GM / 2A / 2B / 3A / 3B",
        "SC (annual income above INR 10 lakh)",
        "SC/ST (annual income up to INR 10 lakh)",
        "ST (annual income above INR 10 lakh)",
    ]
    assert data["quotas"] == ["Government"]
    assert data["academic_years"] == ["2026-27"]
    record = data["records"][0]
    assert record["verification_status"] == "verified"
    assert record["source_status"] == "provisional"
    assert record["tuition_fee"] is None
    assert record["other_fee"] == "10590"
    assert record["total_fee"] == "47100"
    assert record["source_url"] == (
        "https://cetonline.karnataka.gov.in/keawebentry456/ugcet2026/"
        "UGCET_FEES_2026_07072026kannada.pdf"
    )


def test_kea_snq_and_special_branch_totals_are_source_reported(client):
    snq_response = client.get(
        "/api/college/E274/fees",
        query_string={
            "course": "COMPUTER SCIENCE AND ENGINEERING",
            "category": "ALL",
            "quota": "SNQ",
            "academic_year": "2026-27",
        },
    )
    assert snq_response.status_code == 200
    snq_record = snq_response.get_json()["records"][0]
    assert snq_record["total_fee"] == "22910"
    assert snq_record["tuition_fee"] is None
    assert snq_record["source_status"] == "provisional"

    civil_response = client.get(
        "/api/college/E274/fees",
        query_string={
            "course": "CIVIL ENGINEERING",
            "category": "GM / 2A / 2B / 3A / 3B",
            "quota": "Government",
            "academic_year": "2026-27",
        },
    )
    assert civil_response.status_code == 200
    assert civil_response.get_json()["records"][0]["total_fee"] == "29985"


def test_production_database_only_contains_source_backed_fee_records():
    with sqlite3.connect(predictor.db_path) as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM college_course_fees"
        ).fetchone()[0] == 101
        assert conn.execute(
            """
            SELECT college_code, COUNT(*)
            FROM college_course_fees
            GROUP BY college_code
            ORDER BY college_code
            """
        ).fetchall() == [("E235", 66), ("E274", 35)]
        assert conn.execute(
            """
            SELECT COUNT(*)
            FROM college_course_fees
            WHERE college_code NOT IN ('E235', 'E274')
               OR source_status != 'provisional'
               OR verification_status != 'verified'
            """
        ).fetchone()[0] == 0


def test_e235_civil_fee_api_returns_kea_private_university_records(client):
    response = client.get(
        "/api/college/E235/fees",
        query_string={"course": "B TECH IN CIVIL ENGINEERING"},
    )
    assert response.status_code == 200
    data = response.get_json()
    assert data["college_code"] == "E235"
    assert data["categories"] == [
        "Category 1 (annual income above INR 2.5 lakh)",
        "Category 1 (annual income up to INR 2.5 lakh)",
        "GM / 2A / 2B / 3A / 3B",
        "SC (annual income above INR 10 lakh)",
        "SC/ST (annual income up to INR 10 lakh)",
        "ST (annual income above INR 10 lakh)",
    ]
    assert data["quotas"] == ["Government"]
    record_response = client.get(
        "/api/college/E235/fees",
        query_string={
            "course": "B TECH IN CIVIL ENGINEERING",
            "category": "GM / 2A / 2B / 3A / 3B",
            "quota": "Government",
            "academic_year": "2026-27",
        },
    )
    assert record_response.status_code == 200
    result = record_response.get_json()
    assert result["quotas"] == ["Government"]
    assert result["academic_years"] == ["2026-27"]
    record = result["records"][0]
    assert record["total_fee"] == "120320"
    assert record["tuition_fee"] is None
    assert record["other_fee"] == "20000"
    assert record["source_status"] == "provisional"
    assert record["source_url"] == (
        "https://cetonline.karnataka.gov.in/keawebentry456/ugcet2026/"
        "UGCET_FEES_2026_07072026kannada.pdf"
    )
