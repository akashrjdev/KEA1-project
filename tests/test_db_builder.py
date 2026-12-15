"""Tests for safe SQLite schema and database creation."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest


ROOT_DIR = Path(__file__).resolve().parent.parent
BUILD_DB_PATH = ROOT_DIR / "db" / "build_db.py"
SCHEMA_PATH = ROOT_DIR / "db" / "schema.sql"


def _load_builder():
    spec = importlib.util.spec_from_file_location("kcet_db_builder", BUILD_DB_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("Unable to load the SQLite database builder.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_sqlite_schema_executes_with_foreign_keys():
    with sqlite3.connect(":memory:") as conn:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        assert {
            "colleges",
            "courses",
            "college_courses",
            "college_course_fees",
            "cutoffs",
        } <= tables
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_builder_creates_database_without_touching_project_database(tmp_path, monkeypatch):
    builder = _load_builder()
    csv_path = tmp_path / "source.csv"
    csv_path.write_text(
        "College Code,College Name,Course Name,Category,Cutoff Rank\n"
        "E999,Example Engineering College,COMPUTER SCIENCE AND ENGINEERING,GM,100\n"
        "E999,Example Engineering College,COMPUTER SCIENCE AND ENGINEERING,2AG,120\n",
        encoding="utf-8",
    )
    metadata_path = tmp_path / "metadata.json"
    metadata_path.write_text(
        json.dumps({"E999": {"district": "Mysuru"}}),
        encoding="utf-8",
    )
    output_path = tmp_path / "temporary_colleges.db"
    monkeypatch.setattr(builder, "CSV_PATH", csv_path)
    monkeypatch.setattr(builder, "META_PATH", metadata_path)
    monkeypatch.setattr(builder, "DB_PATH", output_path)

    builder.main()

    with sqlite3.connect(output_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM colleges").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM courses").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM college_courses").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM cutoffs").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM college_course_fees").fetchone()[0] == 0
        fee_columns = {
            row[1] for row in conn.execute("PRAGMA table_info(college_course_fees)")
        }
        assert {"total_fee", "source_status"} <= fee_columns
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_kea_fee_seed_only_inserts_records_for_offered_e274_courses(tmp_path):
    builder = _load_builder()
    database_path = tmp_path / "kea_fees.db"
    with sqlite3.connect(database_path) as conn:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        conn.execute(
            "INSERT INTO colleges (college_code, raw_college_name, college_name) "
            "VALUES ('E274', 'Government Engineering College', 'Government Engineering College')"
        )
        conn.execute(
            "INSERT INTO courses (course_name) VALUES (?)",
            ("COMPUTER SCIENCE AND ENGINEERING",),
        )
        conn.execute(
            "INSERT INTO college_courses (college_code, course_name) VALUES (?, ?)",
            ("E274", "COMPUTER SCIENCE AND ENGINEERING"),
        )
        conn.executescript(builder.FEE_DATA_PATH.read_text(encoding="utf-8"))

        assert conn.execute(
            """
            SELECT COUNT(*)
            FROM college_course_fees
            WHERE college_code = 'E274'
            """
        ).fetchone()[0] == 7
        assert conn.execute(
            """
            SELECT total_fee, tuition_fee, other_fee, source_status
            FROM college_course_fees
            WHERE college_code = 'E274'
              AND course_name = 'COMPUTER SCIENCE AND ENGINEERING'
              AND category = 'GM / 2A / 2B / 3A / 3B'
              AND quota = 'Government'
            """
        ).fetchone() == (47100, None, 10590, "provisional")
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_kea_private_university_fee_seed_only_inserts_offered_e235_courses(
    tmp_path,
):
    builder = _load_builder()
    database_path = tmp_path / "e235_fees.db"
    offered_courses = (
        "B TECH IN CIVIL ENGINEERING",
        "B TECH IN COMPUTER SCIENCE AND ENGINEERING",
    )
    with sqlite3.connect(database_path) as conn:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        conn.execute(
            "INSERT INTO colleges (college_code, raw_college_name, college_name) "
            "VALUES ('E235', 'M. S. Ramaiah University', 'M. S. Ramaiah University')"
        )
        for course_name in (*offered_courses, "NOT AN OFFERED COURSE"):
            conn.execute(
                "INSERT INTO courses (course_name) VALUES (?)",
                (course_name,),
            )
        conn.executemany(
            "INSERT INTO college_courses (college_code, course_name) VALUES (?, ?)",
            [("E235", course_name) for course_name in offered_courses],
        )
        conn.executescript(
            builder.PRIVATE_UNIVERSITY_FEE_DATA_PATH.read_text(encoding="utf-8")
        )

        assert conn.execute(
            "SELECT COUNT(*) FROM college_course_fees WHERE college_code = 'E235'"
        ).fetchone()[0] == 12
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
        assert conn.execute(
            """
            SELECT total_fee, tuition_fee, other_fee
            FROM college_course_fees
            WHERE college_code = 'E235'
              AND course_name = 'B TECH IN CIVIL ENGINEERING'
              AND category = 'SC/ST (annual income up to INR 10 lakh)'
              AND quota = 'Government'
            """
        ).fetchone() == (0, None, None)
        assert conn.execute(
            """
            SELECT COUNT(*)
            FROM college_course_fees
            WHERE course_name = 'NOT AN OFFERED COURSE'
            """
        ).fetchone()[0] == 0
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_builder_refuses_to_overwrite_existing_database(tmp_path, monkeypatch):
    builder = _load_builder()
    output_path = tmp_path / "existing.db"
    with sqlite3.connect(output_path) as conn:
        conn.execute("CREATE TABLE preserve_me (value TEXT NOT NULL)")
        conn.execute("INSERT INTO preserve_me VALUES ('existing record')")
    monkeypatch.setattr(builder, "DB_PATH", output_path)

    with pytest.raises(FileExistsError, match="Refusing to overwrite"):
        builder.main()

    with sqlite3.connect(output_path) as conn:
        assert conn.execute("SELECT value FROM preserve_me").fetchone()[0] == "existing record"
