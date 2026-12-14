"""SQLite-backed retrieval for grounded KCET chatbot answers."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any


_CUTOFF_TERMS = ("cutoff", "closing rank", "last rank", "cut off")
_CATEGORY_STEMS = ("1A", "1B", "2A", "2B", "3A", "3B", "SC", "ST", "GM")
_COURSE_ALIASES = {
    "CSE": ("COMPUTER SCIENCE AND ENGINEERING", "COMPUTER SCIENCE AND ENGG"),
    "CS": ("COMPUTER SCIENCE AND ENGINEERING", "COMPUTER SCIENCE AND ENGG"),
    "ISE": ("INFORMATION SCIENCE AND ENGINEERING", "INFORMATION SCIENCE"),
    "ECE": ("ELECTRONICS AND COMMUNICATION ENGG", "ELECTRONICS AND COMMUNICATION ENGINEERING"),
    "EC": ("ELECTRONICS AND COMMUNICATION ENGG", "ELECTRONICS AND COMMUNICATION ENGINEERING"),
    "EEE": ("ELECTRICAL AND ELECTRONICS",),
    "MECH": ("MECHANICAL ENGINEERING",),
    "CIVIL": ("CIVIL ENGINEERING",),
}


class RAGService:
    """Retrieves only stored college, course, category, and cutoff facts."""

    def __init__(self, db_path: Path, college_types: dict[str, str] | None = None) -> None:
        self.db_path = db_path
        self.college_types = college_types or {}

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def college_snapshot(self, college_code: str) -> dict[str, Any] | None:
        code = college_code.strip().upper()
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT college_code, college_name, location, city, district,
                       address, contact_number, official_website, verification_source
                FROM colleges
                WHERE college_code = ?
                """,
                (code,),
            ).fetchone()
            if row is None:
                return None

            courses = [
                item["course_name"]
                for item in conn.execute(
                    """
                    SELECT course_name
                    FROM college_courses
                    WHERE college_code = ?
                    ORDER BY course_name
                    """,
                    (code,),
                ).fetchall()
            ]

        college = dict(row)
        college["college_type"] = self.college_types.get(code, "")
        return {"college": college, "courses": courses}

    def retrieve(
        self,
        question: str,
        history: list[dict[str, str]],
        college_code: str | None = None,
        selected_course: str = "",
        selected_category: str = "",
    ) -> dict[str, Any]:
        """Return a bounded text context and sources for one user turn."""
        blocks: list[str] = []
        sources: list[dict[str, str]] = []
        recent_user_text = [
            item["content"]
            for item in reversed(history[-8:])
            if item.get("role") == "user"
        ]
        reference_text = " ".join([question, *recent_user_text])
        active_college_code = self._college_mentioned(question)
        if not active_college_code:
            active_college_code = next(
                (
                    code
                    for text in recent_user_text
                    if (code := self._college_mentioned(text))
                ),
                college_code,
            )
        if active_college_code:
            snapshot = self.college_snapshot(active_college_code)
            if snapshot is None:
                if college_code:
                    raise LookupError("College not found.")
                active_college_code = None
            else:
                college = snapshot["college"]
                courses = snapshot["courses"]
                self._append_college_context(blocks, sources, college, courses)

        if not active_college_code:
            with self._connect() as conn:
                counts = conn.execute(
                    """
                    SELECT
                        (SELECT COUNT(*) FROM colleges) AS colleges,
                        (SELECT COUNT(*) FROM courses) AS courses,
                        (SELECT COUNT(*) FROM cutoffs) AS cutoffs
                    """
                ).fetchone()
                courses = [
                    row["course_name"]
                    for row in conn.execute(
                        "SELECT course_name FROM courses ORDER BY course_name"
                    ).fetchall()
                ]
                categories = [
                    row["category"]
                    for row in conn.execute(
                        "SELECT DISTINCT category FROM cutoffs ORDER BY category"
                    ).fetchall()
                ]
            blocks.append(
                f"GENERAL KCET DATABASE: {counts['colleges']} colleges, "
                f"{counts['courses']} course names, and {counts['cutoffs']} cutoff records."
            )
            blocks.append("COURSE NAMES IN THE DATABASE:\n" + _format_list(courses))
            blocks.append("CATEGORY CODES PRESENT IN CUTOFF RECORDS:\n" + _format_list(categories))
            sources.append({"label": "Project SQLite KCET database", "url": ""})

        selected_course_name = _resolve_course(
            question, recent_user_text, courses, selected_course
        )
        selected_categories = _resolve_categories(
            question, recent_user_text, selected_category, self.db_path
        )
        has_cutoff_question = any(
            term in reference_text.casefold() for term in _CUTOFF_TERMS
        )

        if has_cutoff_question:
            if not selected_course_name:
                blocks.append(
                    "No course could be identified for the cutoff question. Ask which "
                    "course/branch the student means; do not infer one."
                )
            elif active_college_code:
                with self._connect() as conn:
                    query = """
                        SELECT category, cutoff_rank
                        FROM cutoffs
                        WHERE college_code = ? AND course_name = ?
                    """
                    params: list[Any] = [active_college_code, selected_course_name]
                    if selected_categories:
                        placeholders = ",".join("?" for _ in selected_categories)
                        query += f" AND category IN ({placeholders})"
                        params.extend(selected_categories)
                    query += " ORDER BY category"
                    cutoff_rows = [
                        dict(row) for row in conn.execute(query, params).fetchall()
                    ]

                if cutoff_rows:
                    cutoff_lines = [
                        f"{row['category']}: {row['cutoff_rank']:,.0f}"
                        for row in cutoff_rows
                    ]
                    blocks.append(
                        f"RECORDED CUTOFFS FOR {selected_course_name} "
                        f"({active_college_code}):\n"
                        + "\n".join(cutoff_lines)
                        + "\nThe database does not record the year for these cutoff rows. "
                        "Do not describe them as current-year or year-specific cutoffs."
                    )
                    sources.append(
                        {
                            "label": "SQLite KCET cutoff records (year not recorded)",
                            "url": "",
                        }
                    )
                else:
                    blocks.append(
                        f"No cutoff record is stored for {selected_course_name} "
                        f"at {active_college_code} for the requested category selection."
                    )
            else:
                self._append_general_cutoffs(
                    blocks, sources, selected_course_name, selected_categories
                )

        return {
            "context": "\n\n".join(blocks),
            "sources": _unique_sources(sources),
        }

    def _append_college_context(
        self,
        blocks: list[str],
        sources: list[dict[str, str]],
        college: dict[str, Any],
        courses: list[str],
    ) -> None:
        blocks.append(
            "\n".join(
                (
                    f"SELECTED COLLEGE (code {college['college_code']}):",
                    f"Name: {college['college_name']}",
                    f"Type: {college['college_type'] or 'not verified in available metadata'}",
                    f"Location: {college['location'] or 'not recorded'}",
                    f"City: {college['city'] or 'not recorded'}",
                    f"District: {college['district'] or 'not recorded'}",
                    f"Address: {college['address'] or 'not recorded'}",
                    f"Contact: {college['contact_number'] or 'not verified'}",
                    f"Official website: {college['official_website'] or 'not verified'}",
                    f"Directory verification source: {college['verification_source'] or 'not recorded'}",
                    "Facilities, infrastructure, accreditation, and affiliation: not stored in the available records.",
                    "Course descriptions: not stored; only course names are verified here.",
                )
            )
        )
        sources.append(
            {"label": f"SQLite college directory — {college['college_code']}", "url": ""}
        )
        if _is_http_url(college["official_website"]):
            sources.append(
                {"label": "Official college website", "url": college["official_website"]}
            )
        blocks.append("COURSES VERIFIED AS OFFERED BY THIS COLLEGE:\n" + _format_list(courses))
        sources.append({"label": "SQLite college-course records", "url": ""})

    def _append_general_cutoffs(
        self,
        blocks: list[str],
        sources: list[dict[str, str]],
        course_name: str,
        categories: list[str],
    ) -> None:
        query = """
            SELECT category, COUNT(*) AS record_count,
                   MIN(cutoff_rank) AS min_rank, MAX(cutoff_rank) AS max_rank
            FROM cutoffs
            WHERE course_name = ?
        """
        params: list[Any] = [course_name]
        if categories:
            placeholders = ",".join("?" for _ in categories)
            query += f" AND category IN ({placeholders})"
            params.extend(categories)
        query += " GROUP BY category ORDER BY category"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()

        if rows:
            lines = [
                f"{row['category']}: {row['record_count']} college records; "
                f"stored ranks range from {row['min_rank']:,.0f} to {row['max_rank']:,.0f}"
                for row in rows
            ]
            blocks.append(
                f"GENERAL CUTOFF DATA FOR {course_name}, aggregated across colleges "
                "(not a college-specific cutoff):\n"
                + "\n".join(lines)
                + "\nThe database does not record the year; these are not current-year cutoffs."
            )
            sources.append(
                {"label": "SQLite KCET cutoff records (year not recorded)", "url": ""}
            )
        else:
            blocks.append(f"No cutoff records are stored for {course_name}.")

    def _college_mentioned(self, text: str) -> str | None:
        with self._connect() as conn:
            colleges = conn.execute(
                "SELECT college_code, college_name FROM colleges"
            ).fetchall()
        upper_text = text.upper()
        code_matches = re.findall(r"(?<![A-Z0-9])([A-Z]\d{3})(?![A-Z0-9])", upper_text)
        known_codes = {row["college_code"] for row in colleges}
        for code in code_matches:
            if code in known_codes:
                return code

        normalized_text = _normalize(text)
        candidates = [
            (row["college_code"], len(_normalize(row["college_name"])))
            for row in colleges
            if _normalize(row["college_name"]) in normalized_text
        ]
        return max(candidates, key=lambda candidate: candidate[1])[0] if candidates else None


def _resolve_course(
    question: str,
    previous_user_messages: list[str],
    available_courses: list[str],
    selected_course: str,
) -> str:
    all_text = [question, *previous_user_messages]
    normalized_courses = [(course, _normalize(course)) for course in available_courses]
    for text in all_text:
        normalized_text = _normalize(text)
        matches = [
            course
            for course, normalized in normalized_courses
            if normalized and normalized in normalized_text
        ]
        if matches:
            text_words = set(normalized_text.split())
            return max(
                matches,
                key=lambda course: (
                    sum(word in text_words for word in _normalize(course).split()),
                    -len(_normalize(course)),
                ),
            )
        for alias, terms in _COURSE_ALIASES.items():
            if re.search(rf"(?<![A-Z0-9]){alias}(?![A-Z0-9])", text.upper()):
                for term in terms:
                    normalized_term = _normalize(term)
                    exact_matches = [
                        course
                        for course, normalized in normalized_courses
                        if normalized == normalized_term
                    ]
                    if exact_matches:
                        return exact_matches[0]
                    prefix_matches = [
                        (course, normalized)
                        for course, normalized in normalized_courses
                        if normalized.startswith(normalized_term + " ")
                    ]
                    if prefix_matches:
                        return min(prefix_matches, key=lambda match: len(match[1]))[0]

    selected = _normalize(selected_course)
    return next(
        (course for course, normalized in normalized_courses if normalized == selected),
        "",
    )


def _resolve_categories(
    question: str,
    previous_user_messages: list[str],
    selected_category: str,
    db_path: Path,
) -> list[str]:
    with sqlite3.connect(db_path) as conn:
        available = [
            row[0]
            for row in conn.execute("SELECT DISTINCT category FROM cutoffs")
        ]

    for text in [question, *previous_user_messages]:
        normalized_text = text.upper()
        exact_codes = [
            category
            for category in available
            if re.search(
                rf"(?<![A-Z0-9]){re.escape(category)}(?![A-Z0-9])",
                normalized_text,
            )
        ]
        if exact_codes:
            return exact_codes
        for stem in _CATEGORY_STEMS:
            if re.search(rf"(?<![A-Z0-9]){stem}(?![A-Z0-9])", normalized_text):
                return [category for category in available if category.startswith(stem)]

    selected = (selected_category or "").strip().upper()
    return [selected] if selected in available else []


def _normalize(value: str) -> str:
    return " ".join(re.sub(r"[^A-Z0-9]+", " ", value.upper()).split())


def _format_list(values: list[str]) -> str:
    return "\n".join(f"- {value}" for value in values) if values else "- No records"


def _is_http_url(value: str) -> bool:
    return value.startswith("https://") or value.startswith("http://")


def _unique_sources(sources: list[dict[str, str]]) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for source in sources:
        key = (source["label"], source["url"])
        if key not in seen:
            seen.add(key)
            result.append(source)
    return result
