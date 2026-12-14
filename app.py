"""Flask web application for the KCET College Prediction Website."""

from __future__ import annotations

import logging
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request
from werkzeug.exceptions import BadRequest
from dotenv import load_dotenv

from chatbot_service import (
    ChatbotConfigurationError,
    ChatbotProviderError,
    ChatbotService,
)
from ml_service import KCETPredictorService
from rag_service import RAGService

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env", override=True)
ARTIFACTS_DIR = BASE_DIR / "model_artifacts"
DB_PATH = BASE_DIR / "db" / "kcet_colleges.db"

app = Flask(__name__)
predictor = KCETPredictorService(artifacts_dir=ARTIFACTS_DIR, db_path=DB_PATH)
chatbot = ChatbotService(
    rag_service=RAGService(DB_PATH, college_types=predictor.college_types)
)
logger = logging.getLogger(__name__)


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
    else:
        try:
            student_rank = int(rank_raw)
            if student_rank < 1 or student_rank > 1000000:
                errors.append("KCET rank must be between 1 and 1,000,000.")
        except ValueError:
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
    return render_template(
        "college_detail.html",
        details=details,
        categories=options["categories"],
        student_rank=student_rank,
        selected_course=selected_course,
        selected_category=selected_category,
    )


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


def _chat_payload():
    if request.content_length is not None and request.content_length > 64 * 1024:
        return None, (jsonify({"error": "Chat request body exceeds 64 KB."}), 413)
    if not request.is_json:
        return None, (jsonify({"error": "Send a JSON request body."}), 400)
    try:
        payload = request.get_json()
    except BadRequest:
        return None, (jsonify({"error": "The request body must contain valid JSON."}), 400)
    if not isinstance(payload, dict):
        return None, (jsonify({"error": "The request body must be a JSON object."}), 400)

    message = payload.get("message")
    if not isinstance(message, str) or not message.strip() or len(message) > 2000:
        return None, (jsonify({"error": "Message must contain 1 to 2,000 characters."}), 400)

    history = payload.get("history", [])
    if not isinstance(history, list) or len(history) > 8:
        return None, (jsonify({"error": "Chat history must contain at most 8 messages."}), 400)
    clean_history = []
    for item in history:
        if (
            not isinstance(item, dict)
            or item.get("role") not in ("user", "assistant")
            or not isinstance(item.get("content"), str)
            or not item["content"].strip()
            or len(item["content"]) > 4000
        ):
            return None, (
                jsonify({"error": "Each history item needs a user/assistant role and valid content."}),
                400,
            )
        clean_history.append({"role": item["role"], "content": item["content"].strip()})

    extra = {}
    for field in ("selected_course", "selected_category"):
        value = payload.get(field, "")
        if not isinstance(value, str) or len(value) > 255:
            return None, (jsonify({"error": f"{field} must be a string of at most 255 characters."}), 400)
        extra[field] = value.strip()
    return {
        "message": message.strip(),
        "history": clean_history,
        **extra,
    }, None


def _send_chat_message(college_code: str | None = None):
    payload, error = _chat_payload()
    if error:
        return error

    code = college_code.strip().upper() if college_code else None
    try:
        response = chatbot.respond(
            message=payload["message"],
            history=payload["history"],
            college_code=code,
            selected_course=payload["selected_course"],
            selected_category=payload["selected_category"],
        )
    except LookupError:
        return jsonify({"error": "The selected college was not found."}), 404
    except ChatbotConfigurationError:
        logger.error("Chatbot request rejected because OPENAI_API_KEY is not configured.")
        return jsonify({"error": "The AI assistant is not configured. Set OPENAI_API_KEY on the server."}), 503
    except ChatbotProviderError as exc:
        if exc.status_code >= 500:
            logger.warning("Chatbot provider request failed: %s", exc)
        return jsonify({"error": str(exc)}), exc.status_code
    return jsonify(response)


@app.route("/api/chat/messages", methods=["POST"])
def general_chat_message():
    """Answer general KCET questions without selecting an implicit college."""
    return _send_chat_message()


@app.route("/api/chat/college/<college_code>/messages", methods=["POST"])
def college_chat_message(college_code: str):
    """Answer using only the college identified by the URL's college code."""
    return _send_chat_message(college_code)


@app.route("/api/chat/college/<college_code>/context", methods=["GET"])
def college_chat_context(college_code: str):
    """Return the verified identity and offered courses for a chat's selected college."""
    snapshot = chatbot.college_snapshot(college_code)
    if snapshot is None:
        return jsonify({"error": "College not found."}), 404
    college = snapshot["college"]
    sources = [{"label": f"SQLite college directory — {college['college_code']}", "url": ""}]
    if college["official_website"].startswith(("https://", "http://")):
        sources.append({"label": "Official college website", "url": college["official_website"]})
    return jsonify(
        {
            "college": {
                "college_code": college["college_code"],
                "college_name": college["college_name"],
                "courses": snapshot["courses"],
            },
            "sources": sources,
        }
    )


@app.route("/api/chat/history", methods=["DELETE"])
def clear_chat_history():
    """Confirm chat reset; the stateless API never stores conversation history."""
    return jsonify({"cleared": True, "storage": "browser session only"})


@app.route("/colleges", methods=["GET"])
def colleges_directory():
    """Browse all 242 verified KCET engineering colleges."""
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


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
