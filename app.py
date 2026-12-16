"""Flask web application for the KCET College Prediction Website."""

from __future__ import annotations

import re
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request, send_file

from fee_service import CollegeFeeService, InvalidFeeSelection
from ml_service import KCETPredictorService

BASE_DIR = Path(__file__).resolve().parent
ARTIFACTS_DIR = BASE_DIR / "model_artifacts"
DB_PATH = BASE_DIR / "db" / "kcet_colleges.db"

app = Flask(__name__)
predictor = KCETPredictorService(artifacts_dir=ARTIFACTS_DIR, db_path=DB_PATH)
fee_service = CollegeFeeService(db_path=DB_PATH)


@app.route("/", methods=["GET"])
def index():
    """Home page with the Student Input Form (KCET Rank, Category, Course Name)."""
    options = predictor.get_form_options()
    return render_template("index.html", options=options)


@app.route("/predict", methods=["GET", "POST"])
def predict():
    """Run Random Forest cutoff prediction and display matching engineering colleges."""
    options = predictor.get_form_options()

    src = request.form if request.method == "POST" else request.args
    rank_raw = (src.get("kcet_rank") or "").strip()
    category = (src.get("category") or "").strip()
    course_name = (src.get("course_name") or "").strip()
    search_query = (src.get("q") or "").strip()
    selected_district = (src.get("district") or "").strip()
    selected_college_type = (src.get("college_type") or "").strip()
    selected_chance = (src.get("chance") or "").strip()
    sort_by = (src.get("sort_by") or "status_asc").strip() or "status_asc"

    errors: list[str] = []
    student_rank: int | None = None

    if not rank_raw:
        errors.append("Please enter your KCET rank.")
    elif re.fullmatch(r"[+-]?[0-9]+", rank_raw) or re.fullmatch(
        r"[+-]?[0-9]{1,3}(?:,[0-9]{3})+", rank_raw
    ):
        normalized_rank = rank_raw.replace(",", "")
        significant_digits = normalized_rank.lstrip("+-").lstrip("0") or "0"
        if len(significant_digits) > 7:
            errors.append("KCET rank must be between 1 and 1,000,000.")
        else:
            parsed_rank = int(significant_digits)
            if normalized_rank.startswith("-"):
                parsed_rank = -parsed_rank
            if parsed_rank < 1 or parsed_rank > 1000000:
                errors.append("KCET rank must be between 1 and 1,000,000.")
            else:
                student_rank = parsed_rank
    else:
        errors.append("KCET rank must be a whole number.")

    if category not in options["categories"]:
        errors.append("Please select a valid KCET category.")

    if course_name not in options["courses"]:
        errors.append("Please select a valid engineering course / branch.")

    if errors or student_rank is None:
        return (
            render_template(
                "index.html",
                options=options,
                errors=errors,
                form_values={
                    "kcet_rank": rank_raw,
                    "category": category,
                    "course_name": course_name,
                },
            ),
            400,
        )

    prediction_data = predictor.predict_colleges(
        student_rank=student_rank,
        category=category,
        course_name=course_name,
        include_stretch=False,
        search=search_query,
        district=selected_district,
        college_type=selected_college_type,
        chance=selected_chance,
        sort_by=sort_by,
    )

    has_active_filters = any(
        (search_query, selected_district, selected_college_type, selected_chance)
    )
    if has_active_filters:
        unfiltered_data = predictor.predict_colleges(
            student_rank=student_rank,
            category=category,
            course_name=course_name,
            include_stretch=False,
        )
        districts = sorted(
            {
                item["district"]
                for item in unfiltered_data["eligible"]
                if item["district"]
            }
        )
        total_eligible_count = len(unfiltered_data["eligible"])
    else:
        districts = sorted(
            {
                item["district"]
                for item in prediction_data["eligible"]
                if item["district"]
            }
        )
        total_eligible_count = len(prediction_data["eligible"])

    return render_template(
        "results.html",
        student_rank=student_rank,
        category=category,
        course_name=course_name,
        results=prediction_data,
        districts=districts,
        total_eligible_count=total_eligible_count,
        filters={
            "q": search_query,
            "district": selected_district,
            "college_type": selected_college_type,
            "chance": selected_chance,
            "sort_by": sort_by,
        },
        metrics=options["metrics"],
    )


@app.route("/college/<college_code>", methods=["GET"])
def college_detail(college_code: str):
    """Display complete verified college details, offered courses, and Google Maps embed."""
    code = college_code.strip().upper()
    selected_course = (request.args.get("course") or "").strip()
    selected_category = (request.args.get("category") or "").strip()
    rank_raw = (request.args.get("rank") or "").strip()

    student_rank: int | None = None
    if rank_raw:
        try:
            student_rank = int(rank_raw)
        except ValueError:
            student_rank = None

    details = predictor.get_college_details(
        college_code=code,
        selected_course=selected_course,
        selected_category=selected_category,
        student_rank=student_rank,
    )
    if details is None:
        abort(404)

    options = predictor.get_form_options()
    fee_structure = fee_service.get_college_fee_structure(
        college_code=code,
        offered_courses=details["offered_courses"],
        selected_course=selected_course,
    )
    initial_fee_course = (
        selected_course
        if selected_course in details["offered_courses"]
        else (details["offered_courses"][0] if details["offered_courses"] else "")
    )
    try:
        initial_kea_fee = fee_service.get_college_fee(
            college_code=code,
            course_name=initial_fee_course,
            category=selected_category or "GM",
        )
    except InvalidFeeSelection:
        initial_kea_fee = fee_service.get_college_fee(
            college_code=code,
            course_name=initial_fee_course,
            category="GM",
        )
    return render_template(
        "college_detail.html",
        details=details,
        fee_structure=fee_structure,
        initial_kea_fee=initial_kea_fee,
        fee_categories=fee_service.FEE_CATEGORIES,
        categories=options["categories"],
        rok_categories=options["rok_categories"],
        hk_categories=options["hk_categories"],
        student_rank=student_rank,
        selected_course=selected_course,
        selected_category=selected_category,
    )


@app.route("/api/college/<college_code>/kea-fee", methods=["GET"])
def college_kea_fee_data(college_code: str):
    """Return calculated KEA 2026-27 fee for a college, course, category, and eligibility."""
    code = college_code.strip().upper()
    course_name = (request.args.get("course") or "").strip()
    category = (request.args.get("category") or "GM").strip()
    income_eligibility = (request.args.get("income_eligibility") or "eligible").strip()
    seat_type = (request.args.get("seat_type") or "regular").strip()
    if any(len(v) > 200 for v in (course_name, category, income_eligibility, seat_type)):
        return jsonify({"error": "Invalid fee query parameters."}), 400
    try:
        data = fee_service.get_college_fee(
            college_code=code,
            course_name=course_name,
            category=category,
            income_eligibility=income_eligibility,
            seat_type=seat_type,
        )
    except InvalidFeeSelection as error:
        return jsonify({"error": str(error)}), 400
    if data is None:
        return jsonify({"error": "College not found."}), 404
    return jsonify(data)


KEA_FEE_PDF_PATH = (BASE_DIR / "data" / "ugcet_2026_feesbreakupkannada.pdf").resolve()


@app.route("/official-kea-fee-structure.pdf", methods=["GET"])
def official_fee_pdf():
    """Serve the official KEA 2026-27 fee schedule PDF from data/ugcet_2026_feesbreakupkannada.pdf."""
    data_dir = (BASE_DIR / "data").resolve()
    if KEA_FEE_PDF_PATH.parent != data_dir or not KEA_FEE_PDF_PATH.is_file():
        abort(404)
    return send_file(KEA_FEE_PDF_PATH, mimetype="application/pdf")


@app.route("/api/college/<college_code>/cutoffs", methods=["GET"])
def college_cutoff_data(college_code: str):
    """Return exact stored cutoff records for a college and one of its courses."""
    course_name = (request.args.get("course") or "").strip()
    if not course_name:
        return jsonify({"error": "A course name is required."}), 400

    data = predictor.get_historical_cutoffs(college_code.strip().upper(), course_name)
    if data is None:
        return jsonify({"error": "College or offered course not found."}), 404
    return jsonify(data)


@app.route("/api/college/<college_code>/fees", methods=["GET"])
def college_fee_data(college_code: str):
    """Return verified fee options and matching fee records for an offered course."""
    course_name = (request.args.get("course") or "").strip()
    category = (request.args.get("category") or "").strip()
    quota = (request.args.get("quota") or "").strip()
    academic_year = (request.args.get("academic_year") or "").strip()
    values = (course_name, category, quota, academic_year)
    if not course_name or any(len(value) > 200 for value in values):
        return jsonify({"error": "Select a valid offered course and fee filters."}), 400

    try:
        data = fee_service.get_fees(
            college_code=college_code.strip().upper(),
            course_name=course_name,
            category=category,
            quota=quota,
            academic_year=academic_year,
        )
    except InvalidFeeSelection as error:
        return jsonify({"error": str(error)}), 400

    if data is None:
        return jsonify({"error": "College not found."}), 404
    return jsonify(data)


@app.route("/colleges", methods=["GET"])
def colleges_directory():
    """Browse all verified KCET engineering colleges."""
    search = (request.args.get("q") or "").strip()
    district = (request.args.get("district") or "").strip()
    data = predictor.list_all_colleges(search=search, district=district)
    return render_template(
        "colleges.html",
        colleges=data["colleges"],
        districts=data["districts"],
        search=search,
        selected_district=district,
    )


@app.route("/counselling-guidance", methods=["GET"])
def counselling_guidance():
    """Provide KCET counselling guidance grounded in current official resources."""
    options = predictor.get_form_options()
    rank_raw = (request.args.get("rank") or "").strip().replace(",", "")
    category = (request.args.get("category") or "").strip()
    course_name = (request.args.get("course") or "").strip()
    college_code = (request.args.get("college_code") or "").strip().upper()

    personal_context = None
    try:
        student_rank = int(rank_raw)
    except ValueError:
        student_rank = 0

    if (
        1 <= student_rank <= 1000000
        and category in options["categories"]
        and course_name in options["courses"]
    ):
        personal_context = {
            "rank": student_rank,
            "category": category,
            "course_name": course_name,
        }

    college = None
    if college_code:
        details = predictor.get_college_details(college_code)
        if details is None:
            abort(404)
        college = details["college"]

    return render_template(
        "counselling_guidance.html",
        personal_context=personal_context,
        college=college,
    )


if __name__ == "__main__":
    try:
        from waitress import serve

        print("Serving KCET Predictor at http://127.0.0.1:5000 (Waitress WSGI)")
        serve(app, host="127.0.0.1", port=5000)
    except ImportError:
        app.run(host="127.0.0.1", port=5000, debug=False)
