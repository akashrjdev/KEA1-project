"""Tests for KEA 2026-27 college fee structure integration, mappings, and lookup."""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

import pytest

from app import app, fee_service, predictor
from db.migrate_kea_fee_structure import migrate_kea_fee_structures
from fee_service import CollegeFeeService

ROOT_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as test_client:
        yield test_client


def test_kea_fee_tables_and_mappings_counts():
    with sqlite3.connect(ROOT_DIR / "db" / "kcet_colleges.db") as conn:
        assert conn.execute("SELECT COUNT(*) FROM kea_fee_structures").fetchone()[0] == 8
        assert conn.execute("SELECT COUNT(*) FROM college_fee_mappings").fetchone()[0] == 228
        assert conn.execute("SELECT COUNT(*) FROM kea_course_fee_exceptions").fetchone()[0] == 6
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM college_fee_mappings WHERE mapping_status = 'verified'"
            ).fetchone()[0]
            == 61
        )
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM college_fee_mappings WHERE mapping_status = 'unverified'"
            ).fetchone()[0]
            == 167
        )
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_kea_fee_migration_creates_backup_and_is_idempotent(tmp_path):
    temp_db = tmp_path / "copy.db"
    shutil.copy2(ROOT_DIR / "db" / "kcet_colleges.db", temp_db)
    backup_dir = tmp_path / "backups"

    res1 = migrate_kea_fee_structures(db_path=temp_db, backup_dir=backup_dir)
    res2 = migrate_kea_fee_structures(db_path=temp_db, backup_dir=backup_dir)

    assert Path(res1["backup_path"]).is_file()
    assert Path(res2["backup_path"]).is_file()
    assert res1["structures_count"] == res2["structures_count"] == 8
    assert res1["verified_count"] == res2["verified_count"] == 61
    assert res1["unverified_count"] == res2["unverified_count"] == 167


def test_government_college_gm_scst_cat1_snq_and_specified_courses(client):
    # 1. Government college with GM (Other Engineering Courses -> ₹47,100)
    gm_res = fee_service.get_college_fee("E002", "COMPUTER SCIENCE AND ENGINEERING", "GM")
    assert gm_res["status"] == "verified"
    assert gm_res["applicable_fee"] == 47100
    assert gm_res["applicable_fee_display"] == "₹47,100"

    # 2. Government college with SC/ST eligible income (<= ₹10L -> ₹0) & above-limit (> ₹10L -> ₹47,100)
    sc_ok = fee_service.get_college_fee("E002", "COMPUTER SCIENCE AND ENGINEERING", "SC", "eligible")
    assert sc_ok["applicable_fee"] == 0
    assert sc_ok["applicable_fee_display"] == "₹0"
    assert "10.00 Lakhs" in sc_ok["income_condition"]

    st_high = fee_service.get_college_fee("E002", "COMPUTER SCIENCE AND ENGINEERING", "ST", "above_10_lakhs")
    assert st_high["applicable_fee"] == 47100
    assert st_high["applicable_fee_display"] == "₹47,100"

    # 3. Government college with Category-1 eligible income (<= ₹2.5L -> ₹22,950) & above-limit (> ₹2.5L -> ₹47,100)
    cat1_ok = fee_service.get_college_fee("E002", "COMPUTER SCIENCE AND ENGINEERING", "1G", "eligible")
    assert cat1_ok["selected_category"] == "1G"
    assert cat1_ok["applicable_fee"] == 22950
    assert cat1_ok["applicable_fee_display"] == "₹22,950"
    assert "2.5 Lakhs" in cat1_ok["income_condition"]

    cat1_high = fee_service.get_college_fee("E002", "COMPUTER SCIENCE AND ENGINEERING", "Category-1", "above_2_5_lakhs")
    assert cat1_high["applicable_fee"] == 47100

    # 4. Government college with SNQ (₹22,910 for other courses; also works via seat_type='snq' with GM; non-SNQ falls back to ₹47,100)
    snq_ok = fee_service.get_college_fee("E002", "COMPUTER SCIENCE AND ENGINEERING", "SNQ", seat_type="snq")
    assert snq_ok["applicable_fee"] == 22910
    assert snq_ok["applicable_fee_display"] == "₹22,910"
    gm_snq = fee_service.get_college_fee("E002", "COMPUTER SCIENCE AND ENGINEERING", "GM", seat_type="snq")
    assert gm_snq["applicable_fee"] == 22910
    non_snq = fee_service.get_college_fee("E002", "COMPUTER SCIENCE AND ENGINEERING", "SNQ", seat_type="non_snq")
    assert non_snq["applicable_fee"] == 47100

    # 5. Specified lower-fee courses (Civil / Mechanical / Textile / Silk / Automobile -> ₹29,985 / ₹17,910 / ₹0 / ₹17,910)
    for course in ("CIVIL ENGINEERING", "SILK TECHNOLOGY", "TEXTILES TECHNOLOGY"):
        assert fee_service.get_college_fee("E002", course, "GM")["applicable_fee"] == 29985
        assert fee_service.get_college_fee("E002", course, "SNQ", seat_type="snq")["applicable_fee"] == 17910
        assert fee_service.get_college_fee("E002", course, "SC", "eligible")["applicable_fee"] == 0
        assert fee_service.get_college_fee("E002", course, "1G", "eligible")["applicable_fee"] == 17910

    # API & SSR page test inside Course-wise Fee Details
    resp = client.get("/college/E002?course=CIVIL+ENGINEERING&category=2AG")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Course-wise Fee Details" in html
    assert "KEA Official Fee Structure" in html
    assert "keaAcademicYearMeta" not in html
    assert "Verified fee information is currently unavailable for this selection." not in html
    assert "₹29,985" in html
    assert "View Official KEA Fee Structure PDF" in html
    assert "https://cetonline.karnataka.gov.in/kea/" in html

    api = client.get("/api/college/E002/kea-fee", query_string={"course": "CIVIL ENGINEERING", "category": "1G"})
    assert api.status_code == 200
    assert api.get_json()["applicable_fee"] == 17910


def test_uvce_fee_rules(client):
    gm = fee_service.get_college_fee("E001", "COMPUTER SCIENCE AND ENGINEERING", "GM")
    assert gm["college_type"] == "UVCE"
    assert gm["applicable_fee"] == 56500
    assert gm["snq_fee"] is None
    assert gm["snq_fee_display"] == "Not Available"

    cat1 = fee_service.get_college_fee("E001", "CIVIL ENGINEERING", "1G", "eligible")
    assert cat1["applicable_fee"] == 22900
    sc = fee_service.get_college_fee("E001", "CIVIL ENGINEERING", "SC", "eligible")
    assert sc["applicable_fee"] == 0
    snq = fee_service.get_college_fee("E001", "CIVIL ENGINEERING", "SNQ", seat_type="snq")
    assert snq["applicable_fee_display"] == "Not Available"

    resp = client.get("/college/E001")
    assert resp.status_code == 200
    assert "₹56,500" in resp.get_data(as_text=True)


def test_private_aided_college_fee_rules(client):
    gm = fee_service.get_college_fee("E003", "CIVIL ENGINEERING", "GM")
    assert gm["status"] == "verified"
    assert gm["college_type"] == "Private Aided"
    assert gm["applicable_fee"] == 47100
    assert gm["snq_fee_display"] == "Not Available"

    cat1 = fee_service.get_college_fee("E003", "ELECTRONICS AND COMMUNICATION ENGG", "1G", "eligible")
    assert cat1["applicable_fee"] == 22950
    sc = fee_service.get_college_fee("E003", "CIVIL ENGINEERING", "SC", "eligible")
    assert sc["applicable_fee"] == 0

    resp = client.get("/college/E003")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Private Aided" in html
    assert "₹47,100" in html


def test_private_unaided_type_1_and_type_2_rules_in_isolated_db(tmp_path):
    temp_db = tmp_path / "typed.db"
    shutil.copy2(ROOT_DIR / "db" / "kcet_colleges.db", temp_db)
    with sqlite3.connect(temp_db) as conn:
        conn.execute(
            "UPDATE college_fee_mappings SET kea_college_type = 'Private Unaided Type-1', mapping_status = 'verified' WHERE college_code = 'E005'"
        )
        conn.execute(
            "UPDATE college_fee_mappings SET kea_college_type = 'Private Unaided Type-2', mapping_status = 'verified' WHERE college_code = 'E006'"
        )
        conn.commit()

    svc = CollegeFeeService(temp_db)
    t1_gm = svc.get_college_fee("E005", "COMPUTER SCIENCE AND ENGINEERING", "GM")
    assert t1_gm["applicable_fee"] == 120320
    assert svc.get_college_fee("E005", "COMPUTER SCIENCE AND ENGINEERING", "SNQ", seat_type="snq")["applicable_fee"] == 32320
    assert svc.get_college_fee("E005", "COMPUTER SCIENCE AND ENGINEERING", "SC", "eligible")["applicable_fee"] == 0
    assert svc.get_college_fee("E005", "COMPUTER SCIENCE AND ENGINEERING", "1G", "eligible")["applicable_fee"] == 96170

    t2_gm = svc.get_college_fee("E006", "COMPUTER SCIENCE AND ENGINEERING", "GM")
    assert t2_gm["applicable_fee"] == 130320
    assert svc.get_college_fee("E006", "COMPUTER SCIENCE AND ENGINEERING", "SNQ", seat_type="snq")["applicable_fee"] == 32320
    assert svc.get_college_fee("E006", "COMPUTER SCIENCE AND ENGINEERING", "SC", "eligible")["applicable_fee"] == 0
    assert svc.get_college_fee("E006", "COMPUTER SCIENCE AND ENGINEERING", "1G", "eligible")["applicable_fee"] == 106170


def test_private_university_and_vtu_constituent_rules(client):
    pu_gm = fee_service.get_college_fee("E235", "B TECH IN CIVIL ENGINEERING", "GM")
    assert pu_gm["college_type"] == "Private / Deemed Universities"
    assert pu_gm["applicable_fee"] == 120320
    assert pu_gm["snq_fee_display"] == "Not Available"
    assert fee_service.get_college_fee("E235", "B TECH IN CIVIL ENGINEERING", "1G", "eligible")["applicable_fee"] == 96170

    vtu_govt = fee_service.get_college_fee("E290", "MECHANICAL ENGINEERING", "GM", seat_type="regular")
    assert vtu_govt["applicable_fee"] == 29985
    vtu_lower = fee_service.get_college_fee("E290", "MECHANICAL ENGINEERING", "GM", seat_type="lower_limit")
    assert vtu_lower["applicable_fee"] == 110910
    assert fee_service.get_college_fee("E290", "MECHANICAL ENGINEERING", "1G", "eligible", seat_type="lower_limit")["applicable_fee"] == 86760

    resp = client.get("/college/E235")
    assert resp.status_code == 200
    assert "₹1,20,320" in resp.get_data(as_text=True)


def test_unverified_private_unaided_college_shows_unverified_status(client):
    res = fee_service.get_college_fee("E005", "COMPUTER SCIENCE AND ENGINEERING", "GM")
    assert res["status"] == "unavailable"
    assert res["verification_status"] == "unverified"
    assert res["status_label"] == "College fee classification not verified"
    assert res["applicable_fee"] is None
    assert res["applicable_fee_display"] == "Not Available"

    resp = client.get("/college/E005")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "College fee classification not verified" in html
    assert "Not Available" in html
    assert "₹56,500" not in html


def test_pdf_route_and_predictions_unchanged(client):
    expected_pdf = ROOT_DIR / "data" / "ugcet_2026_feesbreakupkannada.pdf"
    assert expected_pdf.is_file()
    assert not (ROOT_DIR / "static" / "docs" / "ugcet_2026_feesbreakupkannada.pdf").exists()
    assert not (ROOT_DIR / "ugcet_2026_feesbreakupkannada.pdf").exists()

    pdf_resp = client.get("/official-kea-fee-structure.pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.mimetype == "application/pdf"
    assert pdf_resp.data[:5] == b"%PDF-"
    assert len(pdf_resp.data) == expected_pdf.stat().st_size

    detail_html = client.get("/college/E002").get_data(as_text=True)
    assert 'href="/official-kea-fee-structure.pdf" target="_blank"' in detail_html
    assert "View Official KEA Fee Structure PDF" in detail_html

    pred = predictor.predict_colleges(15000, "GM", "COMPUTER SCIENCE AND ENGINEERING", include_stretch=False)
    assert len(pred["eligible"]) > 0
