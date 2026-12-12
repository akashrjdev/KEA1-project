"""Read-only Random Forest inference service for KCET college prediction."""

from __future__ import annotations

import csv
import json
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import joblib
import pandas as pd


@dataclass(frozen=True)
class ModelBundle:
    preprocessor: object
    model: object
    metrics: dict[str, float]
    categories: list[str]
    model_courses: list[str]
    model_colleges: list[str]


class KCETPredictorService:
    """Loads pre-trained Random Forest artifacts in read-only mode and runs inference."""

    def __init__(self, artifacts_dir: Path, db_path: Path) -> None:
        self.artifacts_dir = artifacts_dir
        self.db_path = db_path
        self.bundle = self._load_artifacts()
        self.college_types = self._load_college_types()

    def _load_college_types(self) -> dict[str, str]:
        meta_path = self.db_path.parent / "verified_metadata.json"
        if not meta_path.exists():
            return {}
        data = json.loads(meta_path.read_text(encoding="utf-8"))
        return {code: (entry.get("college_type") or "") for code, entry in data.items()}

    def _load_artifacts(self) -> ModelBundle:
        preprocessor_path = self.artifacts_dir / "kcet_preprocessor.pkl"
        model_path = self.artifacts_dir / "kcet_random_forest.pkl"
        metrics_path = self.artifacts_dir / "kcet_model_performance.csv"

        preprocessor = joblib.load(preprocessor_path)
        model = joblib.load(model_path)

        metrics: dict[str, float] = {}
        with open(metrics_path, "r", encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                metrics[row["Metric"].strip()] = float(row["Value"])

        ohe = preprocessor.named_transformers_["categorical"]
        model_colleges = [str(x) for x in ohe.categories_[0]]
        model_courses = [str(x) for x in ohe.categories_[1]]
        categories = [str(x) for x in ohe.categories_[2]]

        return ModelBundle(
            preprocessor=preprocessor,
            model=model,
            metrics=metrics,
            categories=categories,
            model_courses=model_courses,
            model_colleges=model_colleges,
        )

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    @staticmethod
    def _escape_like(value: str) -> str:
        """Escape SQL LIKE wildcards so user input is treated literally."""
        return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

    @staticmethod
    def _normalize_search_text(text: str) -> str:
        """Normalize text for case/whitespace/punctuation-insensitive search matching."""
        raw = " ".join((text or "").lower().split())
        if not raw:
            return ""
        clean = re.sub(r"[.,()/\\-]+", " ", raw)
        clean = " ".join(clean.split())
        compact_initials = re.sub(
            r"(?:(?<=^)|(?<=\s))([a-z](?:\s+[a-z])+)(?=\s|$)",
            lambda m: m.group(1).replace(" ", ""),
            clean,
        )
        parts = [raw]
        if clean != raw:
            parts.append(clean)
        if compact_initials not in parts:
            parts.append(compact_initials)
        return " | ".join(parts)

    @classmethod
    def build_search_blob(cls, item: dict) -> str:
        """Build searchable lowercase text covering code, name, location, city, district, and type."""
        combined = " ".join(
            str(item.get(field) or "").strip()
            for field in ("college_code", "college_name", "city", "district", "location", "college_type")
        )
        return cls._normalize_search_text(combined)

    @classmethod
    def matches_search(cls, item: dict, query: str) -> bool:
        """Check whether an item matches a user search query."""
        q = " ".join((query or "").lower().split())
        if not q:
            return True
        blob = item.get("search_blob") or cls.build_search_blob(item)
        if q in blob:
            return True
        q_clean = " ".join(re.sub(r"[.,()/\\-]+", " ", q).split())
        if q_clean and q_clean in blob:
            return True
        tokens = q_clean.split() if q_clean else q.split()
        return bool(tokens) and all(tok in blob for tok in tokens)

    def get_form_options(self) -> dict:
        """Return verified categories, offered courses, and model performance metrics."""
        with self._connect() as conn:
            courses = [
                row["course_name"]
                for row in conn.execute(
                    "SELECT course_name FROM courses ORDER BY course_name"
                ).fetchall()
            ]
            db_categories = [
                row["category"]
                for row in conn.execute(
                    "SELECT DISTINCT category FROM cutoffs ORDER BY category"
                ).fetchall()
            ]
            stats = conn.execute(
                "SELECT COUNT(*) AS colleges_count FROM colleges"
            ).fetchone()
            cutoff_stats = conn.execute(
                "SELECT COUNT(*) AS cutoffs_count FROM cutoffs"
            ).fetchone()

        categories = self.bundle.categories or db_categories
        return {
            "categories": categories,
            "courses": courses,
            "metrics": self.bundle.metrics,
            "colleges_count": stats["colleges_count"],
            "cutoffs_count": cutoff_stats["cutoffs_count"],
        }

    def predict_colleges(
        self,
        student_rank: int,
        category: str,
        course_name: str,
        include_stretch: bool = True,
        search: str = "",
        district: str = "",
        college_type: str = "",
        chance: str = "",
        sort_by: str = "status_asc",
    ) -> dict:
        """Predict cutoff ranks using the trained RF model for colleges offering course_name."""
        search_clean = " ".join((search or "").split())
        district_clean = " ".join((district or "").split())
        type_clean = " ".join((college_type or "").split())
        chance_clean = " ".join((chance or "").split())
        sort_clean = (sort_by or "status_asc").strip() or "status_asc"

        sql_where = ["cc.course_name = ?"]
        sql_params: list[str] = [category, course_name]

        if district_clean:
            sql_where.append("LOWER(TRIM(COALESCE(c.district, ''))) = LOWER(TRIM(?))")
            sql_params.append(district_clean)

        if search_clean:
            concat_expr = (
                "LOWER("
                "TRIM(COALESCE(c.college_code, '')) || ' ' || "
                "TRIM(COALESCE(c.college_name, '')) || ' ' || "
                "TRIM(COALESCE(c.city, '')) || ' ' || "
                "TRIM(COALESCE(c.district, '')) || ' ' || "
                "TRIM(COALESCE(c.location, ''))"
                ")"
            )
            tokens = [t for t in re.sub(r"[.,()/\\-]+", " ", search_clean.lower()).split() if t]
            compact_expr = f"REPLACE(REPLACE({concat_expr}, '.', ''), ' ', '')"
            compact_q = re.sub(r"[\s.,()/\\-]+", "", search_clean.lower())
            per_token_clauses = []
            for tok in tokens:
                like_tok = f"%{self._escape_like(tok)}%"
                per_token_clauses.append(
                    f"(REPLACE({concat_expr}, '.', ' ') LIKE ? ESCAPE '\\' OR {concat_expr} LIKE ? ESCAPE '\\')"
                )
                sql_params.extend([like_tok, like_tok])
            if per_token_clauses and compact_q:
                sql_where.append(
                    f"(({' AND '.join(per_token_clauses)}) OR ({compact_expr} LIKE ? ESCAPE '\\'))"
                )
                sql_params.append(f"%{self._escape_like(compact_q)}%")

        query_sql = f"""
            SELECT
                c.college_code,
                c.college_name,
                COALESCE(c.location, '') AS location,
                COALESCE(c.city, '') AS city,
                COALESCE(c.district, '') AS district,
                COALESCE(c.address, '') AS address,
                COALESCE(c.contact_number, '') AS contact_number,
                COALESCE(c.official_website, '') AS official_website,
                cut.cutoff_rank AS actual_cutoff
            FROM college_courses cc
            JOIN colleges c ON c.college_code = cc.college_code
            LEFT JOIN cutoffs cut
                ON cut.college_code = cc.college_code
                AND cut.course_name = cc.course_name
                AND cut.category = ?
            WHERE {' AND '.join(sql_where)}
            ORDER BY c.college_code
        """

        with self._connect() as conn:
            all_offered_count = conn.execute(
                "SELECT COUNT(*) FROM college_courses WHERE course_name = ?",
                (course_name,),
            ).fetchone()[0]
            rows = conn.execute(query_sql, sql_params).fetchall()

        if not rows:
            return {
                "eligible": [],
                "stretch": [],
                "all_offered_count": all_offered_count,
                "course_in_model": course_name in self.bundle.model_courses,
            }

        # Build DataFrame with exact column names expected by kcet_preprocessor.pkl
        input_df = pd.DataFrame(
            [
                {
                    "college_code": r["college_code"],
                    "course_name": course_name,
                    "category": category,
                }
                for r in rows
            ],
            columns=list(self.bundle.preprocessor.feature_names_in_),
        )

        X_encoded = self.bundle.preprocessor.transform(input_df)
        predicted_ranks = self.bundle.model.predict(X_encoded)

        eligible: list[dict] = []
        stretch: list[dict] = []

        for r, pred in zip(rows, predicted_ranks):
            pred_rank = round(float(pred), 1)
            actual_rank = float(r["actual_cutoff"]) if r["actual_cutoff"] is not None else None

            # Classify suitability against the student's KCET rank
            if pred_rank >= student_rank * 1.15:
                item_chance = "Safe"
            elif pred_rank >= student_rank:
                item_chance = "Likely"
            elif pred_rank >= student_rank * 0.85:
                item_chance = "Stretch"
            else:
                item_chance = "Unlikely"

            item = {
                "college_code": (r["college_code"] or "").strip(),
                "college_name": (r["college_name"] or "").strip(),
                "location": (r["location"] or "").strip(),
                "city": (r["city"] or "").strip(),
                "district": (r["district"] or "").strip(),
                "address": (r["address"] or "").strip(),
                "contact_number": (r["contact_number"] or "").strip(),
                "official_website": (r["official_website"] or "").strip(),
                "college_type": self.college_types.get(r["college_code"], "").strip(),
                "course_name": course_name,
                "category": category,
                "predicted_cutoff": pred_rank,
                "actual_cutoff": actual_rank,
                "chance": item_chance,
                "rank_margin": round(pred_rank - student_rank, 1),
            }
            item["search_blob"] = self.build_search_blob(item)

            if pred_rank >= student_rank or (actual_rank is not None and actual_rank >= student_rank):
                if item_chance == "Stretch":
                    item["chance"] = "Likely"
                eligible.append(item)
            elif include_stretch and item_chance == "Stretch":
                stretch.append(item)

        if search_clean:
            eligible = [item for item in eligible if self.matches_search(item, search_clean)]
        if type_clean:
            type_lower = type_clean.lower()
            eligible = [item for item in eligible if item["college_type"].lower() == type_lower]
        if chance_clean:
            chance_lower = chance_clean.lower()
            eligible = [item for item in eligible if item["chance"].lower() == chance_lower]

        chance_order = {"Safe": 0, "Likely": 1}
        if sort_clean == "pred_asc":
            eligible.sort(key=lambda x: (x["predicted_cutoff"], x["college_code"]))
        elif sort_clean == "actual_asc":
            eligible.sort(
                key=lambda x: (
                    x["actual_cutoff"] if x["actual_cutoff"] is not None else 9999999,
                    x["predicted_cutoff"],
                    x["college_code"],
                )
            )
        elif sort_clean == "code_asc":
            eligible.sort(key=lambda x: x["college_code"])
        else:
            eligible.sort(
                key=lambda x: (chance_order.get(x["chance"], 2), x["predicted_cutoff"])
            )
        stretch.sort(key=lambda x: abs(x["rank_margin"]))

        return {
            "eligible": eligible,
            "stretch": stretch,
            "all_offered_count": all_offered_count,
            "course_in_model": course_name in self.bundle.model_courses,
        }

    def get_college_details(
        self,
        college_code: str,
        selected_course: str = "",
        selected_category: str = "",
        student_rank: int | None = None,
    ) -> dict | None:
        """Fetch verified college details, offered courses, historical cutoffs, and optional RF prediction."""
        with self._connect() as conn:
            college = conn.execute(
                "SELECT * FROM colleges WHERE college_code = ?",
                (college_code,),
            ).fetchone()
            if college is None:
                return None

            offered_courses = [
                row["course_name"]
                for row in conn.execute(
                    """
                    SELECT course_name
                    FROM college_courses
                    WHERE college_code = ?
                    ORDER BY course_name
                    """,
                    (college_code,),
                ).fetchall()
            ]

            category_cutoffs = []
            if selected_category:
                rows = conn.execute(
                    """
                    SELECT course_name, cutoff_rank
                    FROM cutoffs
                    WHERE college_code = ? AND category = ?
                    ORDER BY cutoff_rank ASC
                    """,
                    (college_code, selected_category),
                ).fetchall()
                category_cutoffs = [dict(r) for r in rows]

        # Run RF predictions for all offered courses in the selected category (or GM if none chosen)
        eval_category = selected_category if selected_category in self.bundle.categories else "GM"
        course_predictions: dict[str, float] = {}
        if offered_courses:
            df = pd.DataFrame(
                [
                    {
                        "college_code": college_code,
                        "course_name": cname,
                        "category": eval_category,
                    }
                    for cname in offered_courses
                ],
                columns=list(self.bundle.preprocessor.feature_names_in_),
            )
            preds = self.bundle.model.predict(self.bundle.preprocessor.transform(df))
            for cname, p in zip(offered_courses, preds):
                course_predictions[cname] = round(float(p), 1)

        actual_map = {item["course_name"]: item["cutoff_rank"] for item in category_cutoffs}
        if not actual_map:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT course_name, cutoff_rank
                    FROM cutoffs
                    WHERE college_code = ? AND category = ?
                    """,
                    (college_code, eval_category),
                ).fetchall()
                actual_map = {r["course_name"]: float(r["cutoff_rank"]) for r in rows}

        branch_rows = []
        for cname in offered_courses:
            pred_val = course_predictions.get(cname)
            actual_val = actual_map.get(cname)
            branch_rows.append(
                {
                    "course_name": cname,
                    "predicted_cutoff": pred_val,
                    "actual_cutoff": actual_val,
                    "is_selected": cname == selected_course,
                }
            )

        selected_prediction = None
        if selected_course and selected_course in course_predictions:
            selected_prediction = {
                "course_name": selected_course,
                "category": eval_category,
                "predicted_cutoff": course_predictions[selected_course],
                "actual_cutoff": actual_map.get(selected_course),
                "student_rank": student_rank,
            }

        return {
            "college": dict(college),
            "offered_courses": offered_courses,
            "branch_rows": branch_rows,
            "eval_category": eval_category,
            "selected_prediction": selected_prediction,
        }

    def get_historical_cutoffs(self, college_code: str, course_name: str) -> dict | None:
        """Return recorded cutoff rows for an offered course without inferring years."""
        with self._connect() as conn:
            college = conn.execute(
                "SELECT college_code FROM colleges WHERE college_code = ?",
                (college_code,),
            ).fetchone()
            if college is None:
                return None

            offered_course = conn.execute(
                """
                SELECT course_name
                FROM college_courses
                WHERE college_code = ? AND course_name = ?
                """,
                (college_code, course_name),
            ).fetchone()
            if offered_course is None:
                return None

            rows = conn.execute(
                """
                SELECT category, cutoff_rank
                FROM cutoffs
                WHERE college_code = ? AND course_name = ?
                ORDER BY category
                """,
                (college_code, course_name),
            ).fetchall()

        return {
            "college_code": college_code,
            "course_name": course_name,
            "available_years": [],
            "yearly_cutoffs": [],
            "category_cutoffs": [
                {"category": row["category"], "cutoff_rank": row["cutoff_rank"]}
                for row in rows
            ],
        }

    def list_all_colleges(
        self, search: str = "", district: str = "", college_type: str = ""
    ) -> dict:
        """List verified colleges with optional search, district, and type filters."""
        search_clean = " ".join((search or "").split())
        district_clean = " ".join((district or "").split())
        type_clean = " ".join((college_type or "").split())
        with self._connect() as conn:
            districts = [
                r["district"]
                for r in conn.execute(
                    "SELECT DISTINCT TRIM(district) AS district FROM colleges WHERE TRIM(COALESCE(district, '')) != '' ORDER BY district"
                ).fetchall()
            ]
            query = """
                SELECT c.*, COUNT(cc.course_name) AS branch_count
                FROM colleges c
                LEFT JOIN college_courses cc ON cc.college_code = c.college_code
                WHERE 1=1
            """
            params: list[str] = []
            if search_clean:
                like = f"%{self._escape_like(search_clean.lower())}%"
                query += (
                    " AND ("
                    "LOWER(COALESCE(c.college_name, '')) LIKE ? ESCAPE '\\' OR "
                    "LOWER(COALESCE(c.college_code, '')) LIKE ? ESCAPE '\\' OR "
                    "LOWER(COALESCE(c.city, '')) LIKE ? ESCAPE '\\' OR "
                    "LOWER(COALESCE(c.district, '')) LIKE ? ESCAPE '\\'"
                    ")"
                )
                params.extend([like, like, like, like])
            if district_clean:
                query += " AND LOWER(TRIM(COALESCE(c.district, ''))) = LOWER(TRIM(?))"
                params.append(district_clean)
            query += " GROUP BY c.college_code ORDER BY c.college_code"
            colleges = []
            for row in conn.execute(query, params).fetchall():
                college = dict(row)
                college["college_type"] = self.college_types.get(
                    college["college_code"], ""
                ).strip()
                if (
                    type_clean
                    and college["college_type"].casefold() != type_clean.casefold()
                ):
                    continue
                colleges.append(college)

        college_types = sorted(
            {college_type for college_type in self.college_types.values() if college_type}
        )
        return {
            "colleges": colleges,
            "districts": districts,
            "college_types": college_types,
        }
