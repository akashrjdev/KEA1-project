# KCET College Prediction Website

A Flask web application that predicts Karnataka CET (KCET) engineering college cutoffs using a pre-trained Random Forest model (`scikit-learn 1.6.1`) and displays verified college details, offered branches, actual historical cutoffs, and Google Maps campus locations.

## Features

- **Student Input Form:** Enter your **KCET Rank**, select your **Category** (`33` KCET categories), and choose your preferred **Course Name** (`150` engineering courses with instant search filtering).
- **Prediction Results:** Clearly distinguishes **Model Predicted Cutoff (Random Forest)** from **Actual Historical Cutoff (KEA Dataset)** with `Safe`, `Likely`, and `Stretch` suitability indicators, plus live filtering and sorting.
- **College Details Page:** Click any college name to view its KCET code, offered engineering branches, location, city, district, complete address, verified contact number, official website link, and an embedded keyless **Google Maps** location marker + direct map link.
- **College Directory:** Browse and filter all `242` engineering colleges by name, code, city, or district.
- **AI KCET Assistant:** Ask general admission and engineering questions on the home page, or ask questions grounded in the selected college's directory, offered-course, and cutoff records on its detail page. Responses are generated through OpenAI and include retrieved source labels/links.
- **Grounding limits:** Cutoff rows in the current SQLite database do not contain a year; the assistant says so and does not present them as current-year cutoffs. No KEA admission documents are bundled, so current eligibility/counselling rules and unsaved college facts are reported as unavailable rather than guessed.

## Project Structure

```text
├── KCET_Trained_Model.zip                  # Original pre-trained model archive
├── kcet_2026_cleaned_cutoff_dataset(1).csv # Original KCET cutoff dataset (20,978 rows)
├── app.py                                  # Flask web server and routes
├── ml_service.py                           # Read-only Random Forest inference service
├── chatbot_service.py                      # OpenAI chat completion integration
├── rag_service.py                          # Structured SQLite retrieval for chatbot context
├── requirements.txt                        # Python dependencies (pinned scikit-learn==1.6.1)
├── db/
│   ├── schema.sql                          # SQLite schema
│   ├── build_db.py                         # Database builder from CSV + verified metadata
│   ├── verified_metadata.json              # Verified college districts, phones, and websites
│   └── kcet_colleges.db                    # SQLite database (242 colleges, 1,665 offered pairs)
├── templates/                              # Responsive Jinja2 HTML templates
├── static/                                 # CSS and JavaScript assets, including chatbot UI
└── tests/
    └── test_app.py                         # Pytest integration & safety suite
```

## Setup Instructions (Windows PowerShell)

1. **Create a Python 3.12 virtual environment and install dependencies:**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

2. **Configure the OpenAI API key in the server's environment** (never in HTML or JavaScript):

```powershell
$env:OPENAI_API_KEY = "your-key"
$env:OPENAI_MODEL = "gpt-4o-mini" # Optional; defaults to gpt-4o-mini
```

Set these variables in the same PowerShell session that starts Flask. In deployment, use the hosting provider's secret/environment-variable manager. Do not commit the key. If `OPENAI_API_KEY` is absent, chat requests return a configuration error; there is no canned-answer fallback.

3. **Extract the pre-trained model files into `model_artifacts/`:**

(`model_artifacts/` is excluded from Git because `kcet_random_forest.pkl` is `291.52 MB`; all required files are stored inside `KCET_Trained_Model.zip`.)

```powershell
.\.venv\Scripts\python.exe -c "import zipfile, os; os.makedirs('model_artifacts', exist_ok=True); zipfile.ZipFile('KCET_Trained_Model.zip').extractall('model_artifacts')"
```

*(Optional)* If you ever need to rebuild `db/kcet_colleges.db` from the CSV and verified metadata:

```powershell
.\.venv\Scripts\python.exe db\build_db.py
```

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_app.py -v
```

## Running the Website

```powershell
.\.venv\Scripts\python.exe app.py
```

Then open **http://127.0.0.1:5000** in your browser.

## Chatbot retrieval and testing

The chatbot uses parameterized SQL against the existing `colleges`, `college_courses`, `courses`, and `cutoffs` tables. A college-detail request is scoped by the college code in its URL; course and category references in recent turns resolve follow-up cutoff questions against that same college. The homepage retrieves the general course/category inventory and only uses a college when the student explicitly identifies one. Retrieved records and official college website URLs are supplied to OpenAI as context, and source references are displayed beneath responses. This repository contains no official KEA procedure documents or unstructured college documents, so document/vector search is not enabled and the assistant does not invent admission rules. No prediction code, database records, or model artifacts are changed by chat.

Run the integration tests, including mocked provider success/error cases:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_app.py tests\test_chatbot.py -v
```

For a live chat test, configure `OPENAI_API_KEY`, run the app, open the homepage or a `/college/<college_code>` page, and ask about courses or cutoff records. The API key is used only by the Flask server.
