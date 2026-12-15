"""Read college course fees and filter choices from SQLite."""

from __future__ import annotations

import sqlite3
from decimal import Decimal
from pathlib import Path


class InvalidFeeSelection(ValueError):
    """Raised when a requested fee filter is not backed by a verified record."""


class CollegeFeeService:
    """Read-only fee retrieval with verified-record-derived filter options."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)

    @staticmethod
    def _format_amount(value: object) -> str | None:
        if value is None:
            return None
        return format(Decimal(str(value)), "f")

    @classmethod
    def _serialize_record(cls, row: sqlite3.Row) -> dict:
        record = dict(row)
        tuition_fee = record["tuition_fee"]
        other_fee = record["other_fee"]
        total_fee = None
        if record["verification_status"] == "verified":
            total_fee = record["total_fee"]
            if total_fee is None and tuition_fee is not None and other_fee is not None:
                total_fee = Decimal(str(tuition_fee)) + Decimal(str(other_fee))
        record["tuition_fee"] = cls._format_amount(tuition_fee)
        record["other_fee"] = cls._format_amount(other_fee)
        record["total_fee"] = cls._format_amount(total_fee)
        return record

    def get_fees(
        self,
        college_code: str,
        course_name: str,
        category: str = "",
        quota: str = "",
        academic_year: str = "",
    ) -> dict | None:
        """Return verified facets and only records matching the supplied filters."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            college = conn.execute(
                "SELECT college_name FROM colleges WHERE college_code = ?",
                (college_code,),
            ).fetchone()
            if college is None:
                return None

            offered_course = conn.execute(
                """
                SELECT 1
                FROM college_courses
                WHERE college_code = ? AND course_name = ?
                """,
                (college_code, course_name),
            ).fetchone()
            if offered_course is None:
                raise InvalidFeeSelection(
                    "Select a course offered by this college."
                )

            verified_rows = conn.execute(
                """
                SELECT category, quota, academic_year
                FROM college_course_fees
                WHERE college_code = ?
                  AND course_name = ?
                  AND verification_status = 'verified'
                ORDER BY academic_year DESC, category, quota
                """,
                (college_code, course_name),
            ).fetchall()
            categories = sorted({row["category"] for row in verified_rows})
            if category and category not in categories:
                raise InvalidFeeSelection(
                    "No verified fee record supports that admission category."
                )

            category_rows = [
                row for row in verified_rows
                if not category or row["category"] == category
            ]
            quotas = sorted({row["quota"] for row in category_rows})
            if quota and quota not in quotas:
                raise InvalidFeeSelection(
                    "No verified fee record supports that admission quota."
                )

            quota_rows = [
                row for row in category_rows
                if not quota or row["quota"] == quota
            ]
            academic_years = sorted(
                {row["academic_year"] for row in quota_rows},
                reverse=True,
            )
            if academic_year and academic_year not in academic_years:
                raise InvalidFeeSelection(
                    "No verified fee record is available for that academic year."
                )

            verified_query = """
                SELECT category, quota, tuition_fee, other_fee, total_fee,
                       academic_year, source_url, verification_status,
                       source_status, last_verified
                FROM college_course_fees
                WHERE college_code = ?
                  AND course_name = ?
                  AND verification_status = 'verified'
            """
            verified_params: list[str] = [college_code, course_name]
            for column, value in (
                ("category", category),
                ("quota", quota),
                ("academic_year", academic_year),
            ):
                if value:
                    verified_query += f" AND {column} = ?"
                    verified_params.append(value)
            verified_query += " ORDER BY academic_year DESC"
            verified_records = [
                self._serialize_record(row)
                for row in conn.execute(verified_query, verified_params).fetchall()
            ]

            unverified_query = """
                SELECT category, quota, tuition_fee, other_fee, total_fee,
                       academic_year, source_url, verification_status,
                       source_status, last_verified
                FROM college_course_fees
                WHERE college_code = ?
                  AND course_name = ?
                  AND verification_status = 'unverified'
            """
            unverified_params: list[str] = [college_code, course_name]
            for column, value in (
                ("category", category),
                ("quota", quota),
                ("academic_year", academic_year),
            ):
                if value:
                    unverified_query += f" AND {column} = ?"
                    unverified_params.append(value)
            unverified_query += " ORDER BY academic_year DESC"
            unverified_records = [
                self._serialize_record(row)
                for row in conn.execute(unverified_query, unverified_params).fetchall()
            ]

        return {
            "college_code": college_code,
            "college_name": college["college_name"],
            "course_name": course_name,
            "categories": categories,
            "quotas": quotas,
            "academic_years": academic_years,
            "records": verified_records,
            "unverified_records": unverified_records,
        }
