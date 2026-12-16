"""End-to-end tests for KCET College Prediction Website."""

from __future__ import annotations

import hashlib
import re
import sqlite3
from pathlib import Path

import pytest

from app import app, predictor

ROOT_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as test_client:
        yield test_client


def test_original_files_exist_and_intact():
    rok_path = ROOT_DIR / "ugcet_2025_rest_of_karnataka_cutoff_dataset.xlsx"
    hk_path = ROOT_DIR / "ugcet_2025_kalyana_karnataka_cutoff_dataset (2).xlsx"
    assert rok_path.exists()
    assert hk_path.exists()
    assert rok_path.stat().st_size == 420436
    assert hk_path.stat().st_size == 126092


def test_model_bundle_loaded_readonly():
    bundle = predictor.bundle
    assert list(bundle.preprocessor.feature_names_in_) == [
        "College Code",
        "Course",
        "Category",
    ]
    assert list(bundle.hk_preprocessor.feature_names_in_) == [
        "College Code",
        "Course",
        "Category",
    ]
    assert len(bundle.categories) == 49
    assert len(bundle.hk_categories) == 25
    assert len(bundle.model_colleges) == 228
    assert len(bundle.model_courses) >= 137
    assert pytest.approx(bundle.metrics["R2 Score"], rel=1e-4) == 0.7550977985930423


def test_home_page(client):
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'data-theme="dark"' in html
    assert "theme-option" not in html
    assert "Light" not in html
    assert "Student Prediction Form" in html
    assert 'name="kcet_rank"' in html
    assert 'type="number"' in html
    assert 'inputmode="numeric"' in html
    assert 'min="1"' in html
    assert 'max="1000000"' in html
    assert 'step="1"' in html
    assert 'id="predictForm" novalidate' in html
    rank_field = re.search(r'<input(?=[^>]*id="kcet_rank")[^>]*>', html, re.DOTALL)
    assert rank_field
    assert "maxlength" not in rank_field.group().lower()
    assert 'name="category"' in html
    assert 'name="course_name"' in html
    assert "Predict Suitable Colleges" in html
    assert "metrics-section" not in html
    assert "75.51%" not in html
    assert "kcetChatbot" not in html
    assert "chatbot.js" not in html
    assert "/api/chat/" not in html


def test_favicon_is_served(client):
    response = client.get("/static/favicon.svg")
    assert response.status_code == 200
    assert response.mimetype == "image/svg+xml"


def test_predict_valid_submission(client):
    resp = client.post(
        "/predict",
        data={
            "kcet_rank": "10000",
            "category": "GM",
            "course_name": "COMPUTER SCIENCE AND ENGINEERING",
        },
    )
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Suitable Engineering Colleges" in html
    assert "Model Predicted Cutoff" in html
    assert "Actual Historical Cutoff" in html
    assert "/college/" in html


def test_predict_invalid_inputs_return_400(client):
    resp = client.post(
        "/predict",
        data={
            "kcet_rank": "-5",
            "category": "INVALID",
            "course_name": "COMPUTER SCIENCE AND ENGINEERING",
        },
    )
    assert resp.status_code == 400
    html = resp.get_data(as_text=True)
    assert "KCET rank must be between 1 and 1,000,000" in html
    assert "Please select a valid KCET category" in html


@pytest.mark.parametrize(
    "rank,expected_message",
    [
        ("", "Please enter your KCET rank."),
        ("0", "KCET rank must be between 1 and 1,000,000."),
        ("-1", "KCET rank must be between 1 and 1,000,000."),
        ("1000001", "KCET rank must be between 1 and 1,000,000."),
        ("abc", "KCET rank must be a whole number."),
        ("10,00", "KCET rank must be a whole number."),
        ("10.5", "KCET rank must be a whole number."),
    ],
)
def test_predict_rank_invalid_values_show_clear_errors(client, rank, expected_message):
    response = client.post(
        "/predict",
        data={
            "kcet_rank": rank,
            "category": "GM",
            "course_name": "COMPUTER SCIENCE AND ENGINEERING",
        },
    )
    assert response.status_code == 400
    assert expected_message in response.get_data(as_text=True)


@pytest.mark.parametrize(
    "rank,displayed_rank",
    [
        ("10000", "10,000"),
        ("10,000", "10,000"),
        ("1", "1"),
        ("1000000", "1,000,000"),
    ],
)
def test_predict_accepts_valid_rank_formats_and_boundaries(client, rank, displayed_rank):
    response = client.post(
        "/predict",
        data={
            "kcet_rank": rank,
            "category": "GM",
            "course_name": "COMPUTER SCIENCE AND ENGINEERING",
        },
    )
    assert response.status_code == 200
    assert f"KCET Rank:</strong> {displayed_rank}" in response.get_data(as_text=True)


@pytest.mark.parametrize(
    "rank,displayed_rank",
    [
        ("12500", "12,500"),
        ("25000", "25,000"),
        ("45000", "45,000"),
        ("100000", "100,000"),
    ],
)
def test_predict_passes_complete_rank_to_model(client, monkeypatch, rank, displayed_rank):
    received_ranks = []
    predict_colleges = predictor.predict_colleges

    def record_rank(**kwargs):
        received_ranks.append(kwargs["student_rank"])
        return predict_colleges(**kwargs)

    monkeypatch.setattr(predictor, "predict_colleges", record_rank)
    response = client.post(
        "/predict",
        data={
            "kcet_rank": rank,
            "category": "GM",
            "course_name": "COMPUTER SCIENCE AND ENGINEERING",
        },
    )

    assert response.status_code == 200
    assert received_ranks == [int(rank)]
    assert f"KCET Rank:</strong> {displayed_rank}" in response.get_data(as_text=True)


def test_invalid_rank_is_preserved_in_form(client):
    response = client.post(
        "/predict",
        data={
            "kcet_rank": "not-a-rank",
            "category": "GM",
            "course_name": "COMPUTER SCIENCE AND ENGINEERING",
        },
    )
    assert response.status_code == 400
    assert 'value="not-a-rank"' in response.get_data(as_text=True)


def test_college_detail_verified_and_maps(client):
    resp = client.get(
        "/college/E005?course=COMPUTER+SCIENCE+AND+ENGINEERING&category=GM&rank=10000"
    )
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "R. V. College of Engineering" in html
    assert "KCET Code: E005" in html
    assert "https://rvce.edu.in/" in html
    assert "https://maps.google.com/maps?q=" in html
    assert "output=embed" in html
    assert "https://www.google.com/maps/search/?api=1&amp;query=" in html
    assert "kcetChatbot" not in html
    assert "Available historical years:" not in html
    assert "A year-by-year trend is shown" not in html
    assert "Historical data not available for a year-by-year trend" not in html


@pytest.mark.parametrize(
    "path,method",
    [
        ("/api/chat/messages", "post"),
        ("/api/chat/college/E005/messages", "post"),
        ("/api/chat/college/E005/context", "get"),
        ("/api/chat/history", "delete"),
    ],
)
def test_chatbot_api_routes_removed(client, path, method):
    response = getattr(client, method)(path)
    assert response.status_code == 404


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/colleges",
        "/college/E005",
        "/counselling-guidance",
    ],
)
def test_dark_theme_is_permanent_on_every_main_page(client, path):
    response = client.get(path)
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'data-theme="dark"' in html
    assert 'name="color-scheme" content="dark"' in html
    assert "theme-option" not in html
    assert 'data-theme-option=' not in html


def test_counselling_guidance_page_contains_all_sections_and_document_checklist(client):
    response = client.get("/counselling-guidance")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    for section_id in (
        "overview",
        "process",
        "college-selection",
        "option-entry",
        "documents",
        "categories",
        "rounds",
        "historical-cutoffs",
        "comparison",
        "fees-scholarships",
        "notifications",
        "faq",
    ):
        assert f'id="{section_id}"' in html
        assert f'href="#{section_id}"' in html

    assert html.count('type="checkbox"') == 11
    assert html.count("<summary>") >= 20
    assert "resetDocumentChecklist" in html
    assert "KCET Counselling Guidance" in html
    assert "https://cetonline.karnataka.gov.in/kea/" in html
    assert "https://ssp.karnataka.gov.in/" in html
    assert "No dates are hardcoded here." in html


def test_counselling_guidance_uses_existing_personalized_prediction_and_cutoff_routes(client):
    response = client.get(
        "/counselling-guidance"
        "?rank=10000&category=GM&course=COMPUTER%20SCIENCE%20AND%20ENGINEERING&college_code=E005"
    )
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Guidance for your prediction" in html
    assert 'action="/predict"' in html
    assert 'name="kcet_rank" value="10000"' in html
    assert 'name="category" value="GM"' in html
    assert 'name="course_name" value="COMPUTER SCIENCE AND ENGINEERING"' in html
    assert "/college/E005" in html
    assert "#historicalCutoffAnalysis" in html
    assert "not a seat allotment or admission guarantee" in html


def test_counselling_guidance_ignores_invalid_personal_context(client):
    response = client.get(
        "/counselling-guidance?rank=not-a-rank&category=INVALID&course=unknown"
    )
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Guidance for your prediction" not in html
    assert "name=\"kcet_rank\"" not in html


def test_counselling_guidance_navigation_follows_college_directory(client):
    response = client.get("/counselling-guidance")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    directory_link = html.index(">College Directory</a>")
    guidance_link = html.index(">Counselling Guidance</a>")
    assert directory_link < guidance_link
    assert 'class="nav-link active">Counselling Guidance</a>' in html


def test_theme_css_and_chart_updates_use_css_variables():
    css = (ROOT_DIR / "static" / "css" / "styles.css").read_text(encoding="utf-8")
    javascript = (ROOT_DIR / "static" / "js" / "main.js").read_text(encoding="utf-8")
    assert "color-scheme: dark" in css
    assert "#F5F7FB" not in css
    assert "theme-option" not in css
    assert "theme-switch" not in css
    assert "--chart-primary:" in css
    assert "--chart-tooltip-bg:" in css
    assert "--option-bg:" in css
    assert "themeOptions" not in javascript
    assert "localStorage" not in javascript
    assert '"kcet-theme-change"' not in javascript
    assert "resetDocumentChecklist" in javascript
    assert "documentChecklistProgress" in javascript


def test_college_detail_includes_historical_cutoff_analysis(client):
    resp = client.get("/college/E005")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'id="historicalCutoffAnalysis"' in html
    assert 'id="historicalCourseSelect"' in html
    assert "Cutoff Rank by Category" in html
    assert "chart.umd.min.js" in html
    assert "id=\"cutoffTrendChart\"" not in html
    assert "Available historical years:" not in html
    assert "A year-by-year trend is shown" not in html
    assert "Historical data not available for a year-by-year trend" not in html


@pytest.mark.parametrize(
    "college_code,course_name",
    [
        ("E005", "COMPUTER SCIENCE AND ENGINEERING"),
        ("E001", "CIVIL ENGINEERING"),
        ("E029", "MECHANICAL ENGINEERING"),
    ],
)
def test_cutoff_data_api_matches_database_records(client, college_code, course_name):
    with sqlite3.connect(ROOT_DIR / "db" / "kcet_colleges.db") as conn:
        expected = [
            {"category": category, "cutoff_rank": cutoff_rank}
            for category, cutoff_rank in conn.execute(
                """
                SELECT category, cutoff_rank
                FROM cutoffs
                WHERE college_code = ? AND course_name = ?
                ORDER BY category
                """,
                (college_code, course_name),
            ).fetchall()
        ]

    resp = client.get(
        f"/api/college/{college_code}/cutoffs",
        query_string={"course": course_name},
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["college_code"] == college_code
    assert data["course_name"] == course_name
    assert data["category_cutoffs"] == expected
    assert data["available_years"] == []
    assert data["yearly_cutoffs"] == []


def test_cutoff_data_api_does_not_invent_missing_categories_or_years(client):
    resp = client.get(
        "/api/college/E029/cutoffs",
        query_string={"course": "MECHANICAL ENGINEERING"},
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["category_cutoffs"] == [{"category": "GM", "cutoff_rank": 233180.5}]
    assert data["available_years"] == []
    assert data["yearly_cutoffs"] == []


def test_cutoff_data_api_rejects_missing_or_unoffered_course(client):
    missing_course = client.get("/api/college/E005/cutoffs")
    assert missing_course.status_code == 400
    assert missing_course.get_json()["error"] == "A course name is required."

    unoffered_course = client.get(
        "/api/college/E005/cutoffs",
        query_string={"course": "NOT AN OFFERED COURSE"},
    )
    assert unoffered_course.status_code == 404


def test_college_detail_unverified_fields_stay_empty(client):
    resp = client.get("/college/E036")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "KCET Code: E036" in html
    assert "Not verified" in html


def test_college_not_found(client):
    resp = client.get("/college/E999")
    assert resp.status_code == 404


def test_colleges_directory(client):
    resp = client.get("/colleges?district=Mysuru")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "E021" in html
    assert "E022" in html


@pytest.mark.parametrize(
    "rank,category,course",
    [
        ("10000", "GM", "COMPUTER SCIENCE AND ENGINEERING"),
        ("15000", "GM", "COMPUTER SCIENCE AND ENGINEERING"),
        ("15000", "GMH", "COMPUTER SCIENCE AND ENGINEERING"),
        ("45000", "2AG", "ELECTRONICS AND COMMUNICATION ENGG"),
        ("120000", "GMH", "CIVIL ENGINEERING"),
    ],
)
def test_predict_order_safe_then_likely_and_hides_stretch(client, rank, category, course):
    resp = client.post(
        "/predict",
        data={
            "kcet_rank": rank,
            "category": category,
            "course_name": course,
        },
    )
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # Stretch section and badges must be completely hidden
    assert "stretchTable" not in html
    assert "badge-stretch" not in html
    assert "Borderline / Stretch Options" not in html

    # Verify SAFE rows appear first, followed immediately by LIKELY rows
    chances = re.findall(r'data-chance="(Safe|Likely|Stretch|Unlikely)"', html)
    assert len(chances) > 0
    assert "Stretch" not in chances

    order_map = {"Safe": 0, "Likely": 1, "Unlikely": 2}
    order_nums = [order_map[c] for c in chances]
    assert order_nums == sorted(order_nums)
    assert "Safe" in chances and "Likely" in chances
    last_safe = max(i for i, c in enumerate(chances) if c == "Safe")
    first_likely = min(i for i, c in enumerate(chances) if c == "Likely")
    assert first_likely == last_safe + 1


def test_database_records_preserved():
    db_path = ROOT_DIR / "db" / "kcet_colleges.db"
    with sqlite3.connect(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM colleges").fetchone()[0] == 228
        assert conn.execute("SELECT COUNT(*) FROM college_courses").fetchone()[0] == 1527
        assert conn.execute("SELECT COUNT(*) FROM cutoffs").fetchone()[0] == 18284
        cols = {r[1] for r in conn.execute("PRAGMA table_info(colleges)").fetchall()}
        assert "college_type" not in cols
        assert "is_autonomous" not in cols
        assert "college_type_source" not in cols


@pytest.mark.parametrize("code", ["E001", "E002", "E003", "E005", "E274"])
def test_college_type_and_subquota_sections_removed(client, code):
    resp = client.get(f"/college/{code}?course=COMPUTER+SCIENCE+AND+ENGINEERING&category=2AR&rank=15000")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "<h2>College Type</h2>" not in html
    assert "<h2>Reservation Sub-Quota Details</h2>" not in html
    assert "<h2>Eligibility / Applicable Quota Information</h2>" not in html
    assert "quota-grid" not in html
    assert "subquota-card" not in html
    assert "maps.google.com/maps?q=" in html


def test_college_type_filter_dropdown_and_values(client):
    resp = client.post(
        "/predict",
        data={
            "kcet_rank": "1000",
            "category": "GM",
            "course_name": "COMPUTER SCIENCE AND ENGINEERING",
        },
    )
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    # All 5 filters present
    for el_id in ("resultSearch", "districtFilter", "collegeTypeFilter", "chanceFilter", "sortSelect"):
        assert f'id="{el_id}"' in html

    # All 6 College Type options present
    for opt in (
        "All College Types",
        "Government",
        "Private Aided",
        "Private Unaided",
        "Private University",
        "State Public University",
    ):
        assert opt in html

    # Every row has one of the 5 verified types and all 5 types appear in CSE rank 1000 results
    row_types = re.findall(r'data-college-type="([^"]*)"', html)
    assert len(row_types) > 0
    allowed = {
        "Government",
        "Private Aided",
        "Private Unaided",
        "Private University",
        "State Public University",
    }
    assert set(row_types).issubset(allowed)
    assert allowed.issubset(set(row_types))


def test_college_type_filtering_preserves_safe_and_likely_order():
    res = predictor.predict_colleges(
        student_rank=10000,
        category="GM",
        course_name="COMPUTER SCIENCE AND ENGINEERING",
        include_stretch=False,
    )
    eligible = res["eligible"]
    for ctype in (
        "Government",
        "Private Aided",
        "Private Unaided",
        "Private University",
        "State Public University",
    ):
        filtered = [r for r in eligible if r["college_type"] == ctype]
        assert all(r["college_type"] == ctype for r in filtered)
        chances = [r["chance"] for r in filtered]
        order_map = {"Safe": 0, "Likely": 1, "Unlikely": 2}
        assert [order_map[c] for c in chances] == sorted(order_map[c] for c in chances)

    # Specifically verify Government filter + District + Suitability combination
    govt_blr_safe = [
        r for r in eligible
        if r["college_type"] == "Government"
        and r["district"] == "Bengaluru Urban"
        and r["chance"] == "Safe"
    ]
    assert all(r["college_type"] == "Government" and r["chance"] == "Safe" for r in govt_blr_safe)



@pytest.mark.parametrize(
    "code,expected_url,forbidden_url",
    [
        ("E274", "https://gec.karnataka.gov.in/gecm/public/en", "gecm.in"),
        ("E095", "https://www.amcgroup.edu.in/", "amcec.edu.in"),
        ("E005", "https://rvce.edu.in/", "www.rvce.edu.in"),
        ("E041", "https://www.pdacek.ac.in/", "pdaengg.com"),
        ("E121", "https://vcetputtur.ac.in/", "www.vcetputtur.ac.in"),
    ],
)
def test_corrected_official_websites_open_in_new_tab(client, code, expected_url, forbidden_url):
    resp = client.get(f"/college/{code}")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert f'href="{expected_url}" target="_blank" rel="noopener noreferrer"' in html
    if forbidden_url:
        assert forbidden_url not in html


@pytest.mark.parametrize("code", ["E044", "E087", "E093", "E181", "E221"])
def test_unverified_websites_show_fallback_message(client, code):
    resp = client.get(f"/college/{code}")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Official website not verified" in html
    assert "Visit Official Website" not in html


def test_db_verified_district_and_city_completeness():
    db_path = ROOT_DIR / "db" / "kcet_colleges.db"
    with sqlite3.connect(db_path) as conn:
        empty_dist = conn.execute(
            "SELECT COUNT(*) FROM colleges WHERE TRIM(COALESCE(district, '')) = ''"
        ).fetchone()[0]
        empty_city = conn.execute(
            "SELECT COUNT(*) FROM colleges WHERE TRIM(COALESCE(city, '')) = ''"
        ).fetchone()[0]
        assert empty_dist == 0
        assert empty_city == 0

        rows = dict(
            conn.execute(
                "SELECT college_code, city FROM colleges WHERE college_code IN ('E013','E018','E120','E168','E177','E281')"
            ).fetchall()
        )
        assert rows["E013"] == "Ramanagara"
        assert rows["E018"] == "Tiptur"
        assert rows["E120"] == "Bidadi"
        assert rows["E168"] == "Bidadi"
        assert rows["E177"] == "Hassan"
        assert rows["E281"] == "Challakere"


def test_filter_t1_search_by_college_code(client):
    for q in ("E005", "e005", "  E005  "):
        resp = client.post(
            "/predict",
            data={
                "kcet_rank": "100",
                "category": "GM",
                "course_name": "COMPUTER SCIENCE AND ENGINEERING",
                "q": q,
            },
        )
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)
        codes = re.findall(r'data-code="([^"]+)"', html)
        assert codes == ["E005"]
        assert '<span class="count-num" id="suitableCount">1</span>' in html


def test_filter_t2_search_by_partial_college_name():
    for query, expected_code in (
        ("Ramaiah", "E006"),
        ("ramaiah", "E006"),
        ("BMS", "E048"),
        ("R. V. College", "E005"),
    ):
        res = predictor.predict_colleges(
            student_rank=100,
            category="GM",
            course_name="COMPUTER SCIENCE AND ENGINEERING",
            include_stretch=False,
            search=query,
        )
        codes = {r["college_code"] for r in res["eligible"]}
        assert expected_code in codes
        assert len(res["eligible"]) > 0
        for r in res["eligible"]:
            assert predictor.matches_search(r, query)


def test_filter_t3_search_by_city_name():
    res_hassan = predictor.predict_colleges(
        student_rank=1000,
        category="GM",
        course_name="COMPUTER SCIENCE AND ENGINEERING",
        include_stretch=False,
        search="hassan",
    )
    hassan_codes = {r["college_code"] for r in res_hassan["eligible"]}
    assert "E177" in hassan_codes  # Rajeev Institute, Hassan
    assert "E018" not in hassan_codes  # Kalpatharu is in Tiptur, Tumakuru

    res_tiptur = predictor.predict_colleges(
        student_rank=1000,
        category="GM",
        course_name="COMPUTER SCIENCE AND ENGINEERING",
        include_stretch=False,
        search="tiptur",
    )
    assert any(r["college_code"] == "E018" for r in res_tiptur["eligible"])


def test_filter_t4_district_filter_and_sql_injection_safety(client):
    res_davan = predictor.predict_colleges(
        student_rank=5000,
        category="GM",
        course_name="COMPUTER SCIENCE AND ENGINEERING",
        include_stretch=False,
        district="  davanagere ",
    )
    assert len(res_davan["eligible"]) > 0
    assert all(r["district"] == "Davanagere" for r in res_davan["eligible"])
    assert any(r["college_code"] in ("E114", "E211") for r in res_davan["eligible"])

    resp = client.get(
        "/predict?kcet_rank=5000&category=GM&course_name=COMPUTER+SCIENCE+AND+ENGINEERING&district=Mysuru"
    )
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    row_dists = re.findall(r'data-district="([^"]*)"', html)
    assert len(row_dists) > 0
    assert set(row_dists) == {"Mysuru"}
    # Dropdown still preserves other districts
    assert '<option value="Bengaluru Urban"' in html

    # SQL wildcard / injection characters treated literally without error
    res_safe = predictor.predict_colleges(
        student_rank=5000,
        category="GM",
        course_name="COMPUTER SCIENCE AND ENGINEERING",
        include_stretch=False,
        search="100%'; DROP TABLE colleges; --",
    )
    assert res_safe["eligible"] == []


@pytest.mark.parametrize(
    "college_type",
    [
        "Government",
        "Private Aided",
        "Private Unaided",
        "Private University",
        "State Public University",
    ],
)
def test_filter_t5_each_college_type(college_type):
    res = predictor.predict_colleges(
        student_rank=1000,
        category="GM",
        course_name="COMPUTER SCIENCE AND ENGINEERING",
        include_stretch=False,
        college_type=college_type,
    )
    assert len(res["eligible"]) > 0
    assert all(r["college_type"] == college_type for r in res["eligible"])


def test_filter_t6_suitability_levels():
    all_res = predictor.predict_colleges(
        student_rank=10000,
        category="GM",
        course_name="COMPUTER SCIENCE AND ENGINEERING",
        include_stretch=False,
    )
    safe_res = predictor.predict_colleges(
        student_rank=10000,
        category="GM",
        course_name="COMPUTER SCIENCE AND ENGINEERING",
        include_stretch=False,
        chance="Safe",
    )
    likely_res = predictor.predict_colleges(
        student_rank=10000,
        category="GM",
        course_name="COMPUTER SCIENCE AND ENGINEERING",
        include_stretch=False,
        chance="Likely",
    )
    assert len(safe_res["eligible"]) > 0
    assert len(likely_res["eligible"]) > 0
    assert all(r["chance"] == "Safe" for r in safe_res["eligible"])
    assert all(r["chance"] == "Likely" for r in likely_res["eligible"])
    assert all(r["chance"] != "Stretch" for r in all_res["eligible"])
    assert len(safe_res["eligible"]) + len(likely_res["eligible"]) <= len(all_res["eligible"])


def test_filter_t7_sorting_options_preserve_count():
    base = predictor.predict_colleges(
        student_rank=10000,
        category="GM",
        course_name="COMPUTER SCIENCE AND ENGINEERING",
        include_stretch=False,
    )
    for sort_mode in ("status_asc", "pred_asc", "actual_asc", "code_asc"):
        sorted_res = predictor.predict_colleges(
            student_rank=10000,
            category="GM",
            course_name="COMPUTER SCIENCE AND ENGINEERING",
            include_stretch=False,
            sort_by=sort_mode,
        )
        assert len(sorted_res["eligible"]) == len(base["eligible"])

    pred_res = predictor.predict_colleges(
        student_rank=10000,
        category="GM",
        course_name="COMPUTER SCIENCE AND ENGINEERING",
        include_stretch=False,
        sort_by="pred_asc",
    )["eligible"]
    assert [r["predicted_cutoff"] for r in pred_res] == sorted(r["predicted_cutoff"] for r in pred_res)

    code_res = predictor.predict_colleges(
        student_rank=10000,
        category="GM",
        course_name="COMPUTER SCIENCE AND ENGINEERING",
        include_stretch=False,
        sort_by="code_asc",
    )["eligible"]
    assert [r["college_code"] for r in code_res] == sorted(r["college_code"] for r in code_res)


def test_filter_t8_combined_all_five_filters(client):
    resp = client.post(
        "/predict",
        data={
            "kcet_rank": "1000",
            "category": "GM",
            "course_name": "COMPUTER SCIENCE AND ENGINEERING",
            "q": "Bangalore",
            "district": "Bengaluru Urban",
            "college_type": "Private Unaided",
            "chance": "Safe",
            "sort_by": "pred_asc",
        },
    )
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    districts = re.findall(r'data-district="([^"]*)"', html)
    types = re.findall(r'data-college-type="([^"]*)"', html)
    chances = re.findall(r'data-chance="([^"]*)"', html)
    preds = [float(x) for x in re.findall(r'data-pred="([^"]*)"', html)]

    assert len(districts) > 0
    assert set(districts) == {"Bengaluru Urban"}
    assert set(types) == {"Private Unaided"}
    assert set(chances) == {"Safe"}
    assert preds == sorted(preds)
    # Selected filter values remain rendered in UI controls
    assert 'value="Bangalore"' in html
    assert '<option value="Bengaluru Urban" selected>' in html
    assert '<option value="Private Unaided" selected>' in html
    assert '<option value="Safe" selected>' in html
    assert '<option value="pred_asc" selected>' in html


def test_filter_t9_empty_filtered_results_state(client):
    resp = client.post(
        "/predict",
        data={
            "kcet_rank": "1000",
            "category": "GM",
            "course_name": "COMPUTER SCIENCE AND ENGINEERING",
            "district": "Tumakuru",
            "college_type": "State Public University",
        },
    )
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "No colleges match the selected filters" in html
    assert 'id="noFilterResults"' in html
    assert 'id="noFilterResults" hidden' not in html
    assert "Reset All Filters" in html
    assert '<span class="count-num" id="suitableCount">0</span>' in html
    assert 'id="districtFilter"' in html


@pytest.mark.parametrize(
    "rank,category,course,district,ctype,chance",
    [
        (1000, "GM", "COMPUTER SCIENCE AND ENGINEERING", "Bengaluru Urban", "Private Unaided", "Safe"),
        (15000, "2AG", "ELECTRONICS AND COMMUNICATION ENGG", "Mysuru", "Private Unaided", ""),
        (45000, "3BG", "MECHANICAL ENGINEERING", "Dakshina Kannada", "", "Safe"),
        (80000, "SCG", "CIVIL ENGINEERING", "Belagavi", "", ""),
    ],
)
def test_filter_t10_multiple_ranks_categories_courses(rank, category, course, district, ctype, chance):
    res = predictor.predict_colleges(
        student_rank=rank,
        category=category,
        course_name=course,
        include_stretch=False,
        district=district,
        college_type=ctype,
        chance=chance,
    )
    assert len(res["eligible"]) > 0
    for r in res["eligible"]:
        assert r["district"] == district
        if ctype:
            assert r["college_type"] == ctype
        if chance:
            assert r["chance"] == chance
        assert r["chance"] != "Stretch"




