# KCET College Prediction Website

A Flask web application that predicts Karnataka CET (KCET) engineering college cutoffs using a pre-trained Random Forest model (`scikit-learn 1.6.1`) and displays verified college details, offered branches, actual historical cutoffs, and Google Maps campus locations.

## Features

- **Student Input Form:** Enter your **KCET Rank**, select your **Category** (`33` KCET categories), and choose your preferred **Course Name** (`150` engineering courses with instant search filtering).
- **Prediction Results:** Clearly distinguishes **Model Predicted Cutoff (Random Forest)** from **Actual Historical Cutoff (KEA Dataset)** with `Safe`, `Likely`, and `Stretch` suitability indicators, plus live filtering and sorting.
- **College Details Page:** Click any college name to view its KCET code, offered engineering branches, location, city, district, complete address, verified contact number, official website link, and an embedded keyless **Google Maps** location marker + direct map link.
- **Course-wise Fee Details:** Looks up fee records by college, offered course, verified admission category/quota, and academic year. It calculates totals only when both components are present, and preserves totals reported directly by official sources.
- **College Directory:** Browse and filter all `242` engineering colleges by name, code, city, or district.

## Project Structure

```text
├── KCET_Trained_Model.zip                  # Original pre-trained model archive
├── kcet_2026_cleaned_cutoff_dataset(1).csv # Original KCET cutoff dataset (20,978 rows)
├── app.py                                  # Flask web server and routes
├── ml_service.py                           # Read-only Random Forest inference service
├── fee_service.py                          # Verified college-course fee retrieval
├── requirements.txt                        # Python dependencies (pinned scikit-learn==1.6.1)
├── db/
│   ├── schema.sql                          # SQLite schema
│   ├── migrate_college_course_fees.py       # Safe, backed-up fee-table migration
│   ├── migrations/                          # Additive SQLite migrations
│   ├── build_db.py                         # Database builder from CSV + verified metadata
│   ├── verified_metadata.json              # Verified college districts, phones, and websites
│   └── kcet_colleges.db                    # SQLite database (242 colleges, 1,665 offered pairs)
├── templates/                              # Responsive Jinja2 HTML templates
├── static/                                 # CSS and JavaScript assets
└── tests/
    └── test_app.py                         # Pytest integration & safety suite
```

## Setup Instructions (Windows PowerShell)

1. **Create a Python 3.12 virtual environment and install dependencies:**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

2. **If model files are missing, extract only files that are not already present:**

(`model_artifacts/` is excluded from Git because `kcet_random_forest.pkl` is `291.52 MB`; all required files are stored inside `KCET_Trained_Model.zip`.)

```powershell
.\.venv\Scripts\python.exe -c "import pathlib, zipfile; root=pathlib.Path('model_artifacts'); root.mkdir(parents=True, exist_ok=True); archive=zipfile.ZipFile('KCET_Trained_Model.zip'); [archive.extract(item, root) for item in archive.infolist() if not (root/item.filename).exists()]"
```

If `db/kcet_colleges.db` is missing, create it from the CSV and verified metadata:

```powershell
.\.venv\Scripts\python.exe db\build_db.py
```

The builder refuses to overwrite an existing SQLite database.

For an existing database, add the fee table without rebuilding or replacing any records:

```powershell
.\.venv\Scripts\python.exe db\migrate_college_course_fees.py
```

The migration creates a SQLite backup under `db/backups/` before changing the schema or adding fee records. The project includes source-backed 2026–27 provisional fee records for E274 and E235 from KEA's official fee schedule. E235 uses the schedule's Private / Deemed Universities group, based on the verified college-type metadata. Published totals are shown as provisional; tuition remains unavailable where the notice does not publish a complete breakdown. No management-quota fees are included.

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

## Running the Website

```powershell
.\.venv\Scripts\python.exe app.py
```

Then open **http://127.0.0.1:5000** in your browser.
