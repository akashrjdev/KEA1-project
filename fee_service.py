"""Read college course fees and filter choices from SQLite."""

from __future__ import annotations

import sqlite3
from decimal import Decimal
from pathlib import Path


class InvalidFeeSelection(ValueError):
    """Raised when a requested fee filter is not backed by a verified record."""


class CollegeFeeService:
    """Read-only fee retrieval with verified-record-derived filter options."""

    FEE_CATEGORIES = (
        "GM",
        "1G",
        "2A",
        "2B",
        "3A",
        "3B",
        "SC",
        "ST",
        "SNQ",
    )

    GOVT_SPECIFIED_COURSES = frozenset(
        {
            "CIVIL ENGINEERING",
            "CIVIL ENGINEERING (KANNADA MEDIUM)",
            "MECHANICAL ENGINEERING",
            "AUTOMOBILE ENGINEERING",
            "SILK TECHNOLOGY",
            "TEXTILES TECHNOLOGY",
        }
    )

    _CATEGORY_ALIASES = {
        "GM": "GM",
        "GMK": "GM",
        "GMR": "GM",
        "GMH": "GM",
        "GMKH": "GM",
        "GMRH": "GM",
        "GMPH": "GM",
        "1G": "1G",
        "1K": "1G",
        "1R": "1G",
        "1H": "1G",
        "1KH": "1G",
        "1RH": "1G",
        "CAT-1": "1G",
        "CAT1": "1G",
        "CATEGORY-1": "1G",
        "CATEGORY 1": "1G",
        "1G / CATEGORY-1": "1G",
        "2A": "2A",
        "2AG": "2A",
        "2AK": "2A",
        "2AR": "2A",
        "2AH": "2A",
        "2AKH": "2A",
        "2ARH": "2A",
        "2B": "2B",
        "2BG": "2B",
        "2BK": "2B",
        "2BR": "2B",
        "2BH": "2B",
        "2BKH": "2B",
        "2BRH": "2B",
        "3A": "3A",
        "3AG": "3A",
        "3AK": "3A",
        "3AR": "3A",
        "3AH": "3A",
        "3AKH": "3A",
        "3ARH": "3A",
        "3B": "3B",
        "3BG": "3B",
        "3BK": "3B",
        "3BR": "3B",
        "3BH": "3B",
        "3BKH": "3B",
        "3BRH": "3B",
        "SC": "SC",
        "SCG": "SC",
        "SCK": "SC",
        "SCR": "SC",
        "SCH": "SC",
        "SCKH": "SC",
        "SCRH": "SC",
        "ST": "ST",
        "STG": "ST",
        "STK": "ST",
        "STR": "ST",
        "STH": "ST",
        "STKH": "ST",
        "STRH": "ST",
        "SNQ": "SNQ",
    }

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)

    @classmethod
    def normalize_fee_category(cls, raw_category: str) -> str:
        """Map any KCET/UI category code to one of the 9 KEA fee categories."""
        cleaned = " ".join((raw_category or "").strip().upper().split())
        if not cleaned:
            return "GM"
        if cleaned in cls._CATEGORY_ALIASES:
            return cls._CATEGORY_ALIASES[cleaned]
        if cleaned.startswith("1"):
            return "1G"
        for prefix in ("2A", "2B", "3A", "3B", "SC", "ST", "GM"):
            if cleaned.startswith(prefix):
                return prefix
        raise InvalidFeeSelection(f"Unsupported fee category: {raw_category}")

    @staticmethod
    def _format_inr(amount: int | None) -> str:
        """Format an integer rupee amount in Indian numbering, or 'Not Available' if None."""
        if amount is None:
            return "Not Available"
        if amount == 0:
            return "₹0"
        s = str(int(amount))
        if len(s) <= 3:
            return f"₹{s}"
        last3 = s[-3:]
        rest = s[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        return f"₹{','.join(reversed(groups))},{last3}"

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

    def _load_kea_context(
        self,
        conn: sqlite3.Connection,
        college_code: str,
        academic_year: str,
        offered_courses: list[str] | None,
    ) -> dict | None:
        college = conn.execute(
            "SELECT college_code, college_name FROM colleges WHERE college_code = ?",
            (college_code,),
        ).fetchone()
        if college is None:
            return None

        if offered_courses is None:
            offered_courses = [
                r["course_name"]
                for r in conn.execute(
                    "SELECT course_name FROM college_courses WHERE college_code = ? ORDER BY course_name",
                    (college_code,),
                ).fetchall()
            ]

        table_names = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name IN ('kea_fee_structures', 'college_fee_mappings', 'kea_course_fee_exceptions')"
            ).fetchall()
        }
        if not {"kea_fee_structures", "college_fee_mappings"} <= table_names:
            return {
                "college_name": college["college_name"],
                "offered_courses": offered_courses,
                "tables_ready": False,
                "mapping": None,
                "structures": {},
                "exception_courses": set(self.GOVT_SPECIFIED_COURSES),
            }

        mapping = conn.execute(
            "SELECT * FROM college_fee_mappings WHERE college_code = ?",
            (college_code,),
        ).fetchone()
        structures = {
            (r["college_type"], r["course_group"]): dict(r)
            for r in conn.execute(
                "SELECT * FROM kea_fee_structures WHERE academic_year = ?",
                (academic_year,),
            ).fetchall()
        }
        if "kea_course_fee_exceptions" in table_names:
            exception_courses = {
                r["course_name"]
                for r in conn.execute(
                    "SELECT course_name FROM kea_course_fee_exceptions WHERE academic_year = ?",
                    (academic_year,),
                ).fetchall()
            } or set(self.GOVT_SPECIFIED_COURSES)
        else:
            exception_courses = set(self.GOVT_SPECIFIED_COURSES)

        return {
            "college_name": college["college_name"],
            "offered_courses": offered_courses,
            "tables_ready": True,
            "mapping": dict(mapping) if mapping is not None else None,
            "structures": structures,
            "exception_courses": exception_courses,
        }

    @staticmethod
    def _match_structure_tiers(
        kea_college_type: str,
        course_name: str,
        structures: dict[tuple[str, str], dict],
        exception_courses: set[str],
    ) -> list[tuple[str, dict]]:
        """Return (seat_tier_label, structure_row) tuples applicable to (college_type, course)."""
        govt_group = (
            "Mechanical / Textile / Silk Technology / Civil / Automobile Engineering"
            if course_name in exception_courses
            else "Other Engineering Courses"
        )
        candidates: list[tuple[str, dict | None]] = []
        if kea_college_type == "Government":
            candidates.append(("100% Government Quota", structures.get(("Government", govt_group))))
        elif kea_college_type == "UVCE":
            candidates.append(("Government Quota", structures.get(("UVCE", "Engineering Courses"))))
        elif kea_college_type == "Private Aided":
            candidates.append(
                (
                    "Aided Courses (Govt Quota)",
                    structures.get(("Private Aided (Aided Courses)", "Aided Engineering Courses")),
                )
            )
        elif kea_college_type == "Private Unaided Type-1":
            candidates.append(
                (
                    "Type-1 Unaided (Govt Quota)",
                    structures.get(
                        ("Private Unaided Type-1", "Unaided Engineering Courses (incl. Minority & Unaided in Aided)")
                    ),
                )
            )
        elif kea_college_type == "Private Unaided Type-2":
            candidates.append(
                (
                    "Type-2 Unaided (Govt Quota)",
                    structures.get(
                        ("Private Unaided Type-2", "Unaided Engineering Courses (incl. Minority & Unaided in Aided)")
                    ),
                )
            )
        elif kea_college_type == "Private / Deemed Universities":
            candidates.append(
                (
                    "Government Quota (KEA)",
                    structures.get(("Private / Deemed Universities", "Engineering Courses")),
                )
            )
        elif kea_college_type in ("VTU Constituent Colleges", "University of Mysore"):
            candidates.append(("50% Government Quota Seats", structures.get(("Government", govt_group))))
            candidates.append(
                (
                    "50% Lower Limit Fee Seats",
                    structures.get(
                        (
                            "VTU Constituent / University of Mysore (50% Lower Limit Seats)",
                            "Engineering Courses (50% Lower Limit Seats)",
                        )
                    ),
                )
            )
        return [(tier, st) for tier, st in candidates if st is not None]

    def get_college_fee(
        self,
        college_code: str,
        course_name: str = "",
        category: str = "GM",
        income_eligibility: str = "eligible",
        seat_type: str = "regular",
        academic_year: str = "2026-27",
    ) -> dict | None:
        """Compute exact KEA 2026-27 fee, eligibility condition, and rule explanation."""
        norm_cat = self.normalize_fee_category(category)
        income_clean = (income_eligibility or "eligible").strip().lower()
        seat_clean = (seat_type or "regular").strip().lower()

        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            ctx = self._load_kea_context(conn, college_code, academic_year, None)

        if ctx is None:
            return None

        offered_courses = ctx["offered_courses"]
        resolved_course = course_name.strip()
        if not resolved_course:
            resolved_course = offered_courses[0] if offered_courses else ""
        elif resolved_course not in offered_courses:
            raise InvalidFeeSelection("Select a course offered by this college.")

        mapping = ctx["mapping"]
        if not ctx["tables_ready"] or mapping is None or mapping["mapping_status"] != "verified":
            kea_type = mapping["kea_college_type"] if mapping else "Unverified"
            reason = (
                mapping["mapping_reason"]
                if mapping
                else "KEA 2026-27 fee structure tables are not initialized or college is unmapped."
            )
            return {
                "status": "unavailable",
                "verification_status": "unverified",
                "status_label": "College fee classification not verified",
                "academic_year": academic_year,
                "college_code": college_code,
                "college_name": ctx["college_name"],
                "college_type": kea_type,
                "course_name": resolved_course,
                "selected_category": norm_cat,
                "income_eligibility": income_clean,
                "seat_type": seat_clean,
                "seat_tier": "Unverified",
                "applicable_fee": None,
                "applicable_fee_display": "Not Available",
                "general_fee_display": "Not Available",
                "snq_fee": None,
                "snq_fee_display": "Not Available",
                "university_fee": None,
                "university_fee_display": "Not Available",
                "income_condition": "Fee classification not verified in the KEA 2026–27 schedule.",
                "rule_explanation": reason,
                "other_fees_note": "",
                "source_pdf": "ugcet_2026_feesbreakupkannada.pdf",
                "source_page": 1,
            }

        kea_type = mapping["kea_college_type"]
        tiers = self._match_structure_tiers(
            kea_type, resolved_course, ctx["structures"], ctx["exception_courses"]
        )
        if not tiers:
            return {
                "status": "unavailable",
                "verification_status": "unverified",
                "status_label": "College fee classification not verified",
                "academic_year": academic_year,
                "college_code": college_code,
                "college_name": ctx["college_name"],
                "college_type": kea_type,
                "course_name": resolved_course,
                "selected_category": norm_cat,
                "income_eligibility": income_clean,
                "seat_type": seat_clean,
                "seat_tier": "Unverified",
                "applicable_fee": None,
                "applicable_fee_display": "Not Available",
                "general_fee_display": "Not Available",
                "snq_fee": None,
                "snq_fee_display": "Not Available",
                "university_fee": None,
                "university_fee_display": "Not Available",
                "income_condition": "No matching fee rule found for this course.",
                "rule_explanation": mapping["mapping_reason"],
                "other_fees_note": "",
                "source_pdf": "ugcet_2026_feesbreakupkannada.pdf",
                "source_page": 1,
            }

        # Select seat tier for multi-tier colleges (e.g., VTU Constituent / University of Mysore 50%/50%)
        chosen_tier, st = tiers[0]
        if len(tiers) > 1 and seat_clean in ("lower_limit", "vtu_lower_limit", "50_lower_limit"):
            chosen_tier, st = tiers[1]

        general_fee = st["general_fee"]
        snq_fee = st["snq_fee"]
        sc_st_fee = st["sc_st_eligible_fee"]
        cat1_fee = st["category_1_eligible_fee"]
        uni_fee = st["university_fee"]

        if norm_cat == "SNQ" or seat_clean == "snq":
            if snq_fee is None:
                if seat_clean in ("non_snq", "ineligible"):
                    applicable_fee = general_fee
                    income_condition = (
                        "Regular seat selected (non-SNQ): General category fee applies; "
                        "SNQ fee is marked '-' in the KEA schedule for this college type."
                    )
                else:
                    applicable_fee = None
                    income_condition = (
                        "SNQ fee is marked '-' (not specified) for this college type in the KEA PDF; "
                        f"regular seats pay {self._format_inr(general_fee)}."
                    )
                rule_explanation = (
                    f"{kea_type} ({chosen_tier}): SNQ fee is not listed ('-') on Page 1 of the KEA PDF."
                )
            elif seat_clean in ("non_snq", "ineligible"):
                applicable_fee = general_fee
                income_condition = (
                    f"Not allotted an SNQ seat: regular General fee ({self._format_inr(general_fee)}) applies. "
                    f"SNQ fee ({self._format_inr(snq_fee)}) applies only to eligible Engineering SNQ seats."
                )
                rule_explanation = (
                    f"{kea_type} ({chosen_tier}): Without SNQ allotment, standard fee {self._format_inr(general_fee)} applies."
                )
            else:
                applicable_fee = snq_fee
                income_condition = (
                    "Applies only to eligible Engineering SNQ (Supernumerary Quota) seats; "
                    f"non-SNQ seats pay General fee ({self._format_inr(general_fee)})."
                )
                rule_explanation = (
                    f"{kea_type} ({chosen_tier}) — {st['course_group']}: "
                    f"Eligible Engineering SNQ seat holders pay {self._format_inr(snq_fee)}."
                )
        elif norm_cat in ("GM", "2A", "2B", "3A", "3B"):
            applicable_fee = general_fee
            income_condition = "No income ceiling; standard GM, 2A, 2B, 3A, 3B category fee applies."
            rule_explanation = (
                f"{kea_type} ({chosen_tier}) — {st['course_group']}: "
                f"{norm_cat} students pay {self._format_inr(general_fee)}."
            )
        elif norm_cat in ("SC", "ST"):
            if income_clean in ("above_10_lakhs", "above_limit", "ineligible"):
                applicable_fee = general_fee
                income_condition = (
                    "Annual family income above ₹10.00 Lakhs: General category fee "
                    f"({self._format_inr(general_fee)}) applies per KEA PDF."
                )
                rule_explanation = (
                    f"{kea_type} ({chosen_tier}): SC/ST candidates with annual income above ₹10.00 Lakhs "
                    f"fall under the General fee column ({self._format_inr(general_fee)})."
                )
            else:
                applicable_fee = sc_st_fee
                income_condition = (
                    "Eligible if annual family income is up to ₹10.00 Lakhs "
                    f"(above ₹10.00 Lakhs pays General fee: {self._format_inr(general_fee)})."
                )
                rule_explanation = (
                    f"{kea_type} ({chosen_tier}) — {st['course_group']}: "
                    f"{norm_cat} candidates with annual income up to ₹10.00 Lakhs pay {self._format_inr(sc_st_fee)}."
                )
        else:  # 1G
            if income_clean in ("above_2_5_lakhs", "above_limit", "ineligible"):
                applicable_fee = general_fee
                income_condition = (
                    "Annual family income above ₹2.5 Lakhs: General category fee "
                    f"({self._format_inr(general_fee)}) applies per KEA PDF."
                )
                rule_explanation = (
                    f"{kea_type} ({chosen_tier}): Category-1 (1G) candidates with annual income above ₹2.5 Lakhs "
                    f"fall under the General fee column ({self._format_inr(general_fee)})."
                )
            else:
                applicable_fee = cat1_fee
                income_condition = (
                    "Eligible if annual family income is up to ₹2.5 Lakhs "
                    f"(above ₹2.5 Lakhs pays General fee: {self._format_inr(general_fee)})."
                )
                rule_explanation = (
                    f"{kea_type} ({chosen_tier}) — {st['course_group']}: "
                    f"Category-1 (1G) candidates with annual income up to ₹2.5 Lakhs pay {self._format_inr(cat1_fee)}."
                )

        if kea_type == "Private Aided":
            rule_explanation += (
                " Note: Applies to Aided courses; Unaided courses in Aided colleges follow "
                "Type-1 (₹1,20,320) or Type-2 (₹1,30,320) Unaided rates."
            )
        elif kea_type in ("VTU Constituent Colleges", "University of Mysore") and len(tiers) > 1:
            rule_explanation += (
                f" Note: 50% of seats follow Government quota rates ({self._format_inr(tiers[0][1]['general_fee'])}), "
                f"and 50% follow Lower Limit Fee rates ({self._format_inr(tiers[1][1]['general_fee'])})."
            )

        if applicable_fee == 0:
            uni_display = f"{self._format_inr(uni_fee)} (Waived for eligible SC/ST ≤ ₹10L; payable total: ₹0)"
        elif norm_cat == "SNQ" or seat_clean == "snq":
            uni_display = f"{self._format_inr(uni_fee)} (Engineering schedule; Architecture: ₹13,070)"
        else:
            uni_display = f"{self._format_inr(uni_fee)} (Included in fee above; Architecture: ₹13,070)"

        return {
            "status": "verified",
            "verification_status": "verified",
            "status_label": "Verified KEA classification",
            "academic_year": academic_year,
            "college_code": college_code,
            "college_name": ctx["college_name"],
            "college_type": kea_type,
            "course_name": resolved_course,
            "selected_category": norm_cat,
            "income_eligibility": income_clean,
            "seat_type": seat_clean,
            "seat_tier": chosen_tier,
            "available_seat_tiers": [tier for tier, _ in tiers],
            "course_group": st["course_group"],
            "applicable_fee": applicable_fee,
            "applicable_fee_display": self._format_inr(applicable_fee),
            "general_fee_display": self._format_inr(general_fee),
            "snq_fee": snq_fee,
            "snq_fee_display": self._format_inr(snq_fee),
            "university_fee": uni_fee,
            "university_fee_display": uni_display,
            "income_condition": income_condition,
            "rule_explanation": rule_explanation,
            "other_fees_note": st["other_fees_note"],
            "source_pdf": st["source_pdf"],
            "source_page": st["source_page"],
        }

    def get_college_fee_structure(
        self,
        college_code: str,
        offered_courses: list[str] | None = None,
        selected_course: str = "",
        academic_year: str = "2026-27",
    ) -> dict | None:
        """Return the official KEA 2026-27 fee structure mapping and per-course fees."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            ctx = self._load_kea_context(conn, college_code, academic_year, offered_courses)

        if ctx is None:
            return None

        offered = ctx["offered_courses"]
        if not ctx["tables_ready"]:
            return {
                "academic_year": academic_year,
                "college_code": college_code,
                "kea_college_type": "Unverified",
                "mapping_status": "unverified",
                "mapping_reason": "KEA 2026-27 fee structure tables are not initialized.",
                "source_pdf": "ugcet_2026_feesbreakupkannada.pdf",
                "source_page": 1,
                "university_fee_engineering": "₹12,320",
                "university_fee_architecture": "₹13,070",
                "rows": [],
            }

        mapping = ctx["mapping"]
        if mapping is None:
            kea_college_type = "Unverified"
            mapping_status = "unverified"
            mapping_reason = "No verified KEA fee classification found for this college."
        else:
            kea_college_type = mapping["kea_college_type"]
            mapping_status = mapping["mapping_status"]
            mapping_reason = mapping["mapping_reason"]

        rows: list[dict] = []
        if mapping_status == "verified":
            for course_name in offered:
                matched = self._match_structure_tiers(
                    kea_college_type,
                    course_name,
                    ctx["structures"],
                    ctx["exception_courses"],
                )
                for seat_tier, st in matched:
                    rows.append(
                        {
                            "course_name": course_name,
                            "seat_tier": seat_tier,
                            "course_group": st["course_group"],
                            "general_fee": self._format_inr(st["general_fee"]),
                            "snq_fee": self._format_inr(st["snq_fee"]),
                            "sc_st_eligible_fee": self._format_inr(st["sc_st_eligible_fee"]),
                            "category_1_eligible_fee": self._format_inr(st["category_1_eligible_fee"]),
                            "university_fee": self._format_inr(st["university_fee"]),
                            "other_fees_note": st["other_fees_note"],
                            "eligibility_notes": st["eligibility_notes"],
                            "is_selected": course_name == selected_course,
                            "verified": True,
                        }
                    )
        else:
            for course_name in offered:
                rows.append(
                    {
                        "course_name": course_name,
                        "seat_tier": "Unverified",
                        "course_group": "Unverified Classification",
                        "general_fee": "Not Available",
                        "snq_fee": "Not Available",
                        "sc_st_eligible_fee": "Not Available",
                        "category_1_eligible_fee": "Not Available",
                        "university_fee": "Not Available",
                        "other_fees_note": "",
                        "eligibility_notes": mapping_reason,
                        "is_selected": course_name == selected_course,
                        "verified": False,
                    }
                )

        return {
            "academic_year": academic_year,
            "college_code": college_code,
            "kea_college_type": kea_college_type,
            "mapping_status": mapping_status,
            "mapping_reason": mapping_reason,
            "source_pdf": "ugcet_2026_feesbreakupkannada.pdf",
            "source_page": 1,
            "university_fee_engineering": "₹12,320",
            "university_fee_architecture": "₹13,070",
            "rows": rows,
        }
