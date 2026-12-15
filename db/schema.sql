PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS colleges (
    college_code TEXT PRIMARY KEY,
    raw_college_name TEXT NOT NULL,
    college_name TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT '',
    city TEXT NOT NULL DEFAULT '',
    district TEXT NOT NULL DEFAULT '',
    address TEXT NOT NULL DEFAULT '',
    contact_number TEXT NOT NULL DEFAULT '',
    official_website TEXT NOT NULL DEFAULT '',
    maps_embed_url TEXT NOT NULL DEFAULT '',
    maps_direct_url TEXT NOT NULL DEFAULT '',
    verification_source TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS courses (
    course_name TEXT PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS college_courses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    college_code TEXT NOT NULL,
    course_name TEXT NOT NULL,
    UNIQUE (college_code, course_name),
    FOREIGN KEY (college_code) REFERENCES colleges(college_code),
    FOREIGN KEY (course_name) REFERENCES courses(course_name)
);

CREATE TABLE IF NOT EXISTS college_course_fees (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    college_code TEXT NOT NULL,
    course_name TEXT NOT NULL,
    category TEXT NOT NULL CHECK (length(trim(category)) > 0),
    quota TEXT NOT NULL CHECK (length(trim(quota)) > 0),
    tuition_fee NUMERIC CHECK (
        tuition_fee IS NULL OR
        (typeof(tuition_fee) IN ('integer', 'real') AND tuition_fee >= 0)
    ),
    other_fee NUMERIC CHECK (
        other_fee IS NULL OR
        (typeof(other_fee) IN ('integer', 'real') AND other_fee >= 0)
    ),
    total_fee NUMERIC CHECK (
        total_fee IS NULL OR
        (typeof(total_fee) IN ('integer', 'real') AND total_fee >= 0)
    ),
    academic_year TEXT NOT NULL CHECK (length(trim(academic_year)) > 0),
    source_url TEXT,
    verification_status TEXT NOT NULL DEFAULT 'unverified'
        CHECK (verification_status IN ('verified', 'unverified')),
    source_status TEXT NOT NULL DEFAULT 'unknown'
        CHECK (source_status IN ('final', 'provisional', 'unknown')),
    last_verified TEXT,
    UNIQUE (college_code, course_name, category, quota, academic_year),
    FOREIGN KEY (college_code, course_name)
        REFERENCES college_courses(college_code, course_name),
    CHECK (
        verification_status != 'verified' OR (
            source_url IS NOT NULL AND source_url != '' AND (
                lower(source_url) LIKE 'http://%' OR
                lower(source_url) LIKE 'https://%'
            )
        )
    ),
    CHECK (
        verification_status != 'verified' OR
        (last_verified IS NOT NULL AND date(last_verified) = last_verified)
    )
);

CREATE INDEX IF NOT EXISTS idx_college_course_fees_college
ON college_course_fees(college_code);

CREATE INDEX IF NOT EXISTS idx_college_course_fees_course
ON college_course_fees(course_name);

CREATE INDEX IF NOT EXISTS idx_college_course_fees_category
ON college_course_fees(category);

CREATE INDEX IF NOT EXISTS idx_college_course_fees_quota
ON college_course_fees(quota);

CREATE TABLE IF NOT EXISTS cutoffs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    college_code TEXT NOT NULL,
    course_name TEXT NOT NULL,
    category TEXT NOT NULL,
    cutoff_rank REAL NOT NULL,
    UNIQUE (college_code, course_name, category),
    FOREIGN KEY (college_code) REFERENCES colleges(college_code),
    FOREIGN KEY (course_name) REFERENCES courses(course_name)
);

CREATE INDEX IF NOT EXISTS idx_cutoffs_course_cat
ON cutoffs(course_name, category);

CREATE INDEX IF NOT EXISTS idx_college_courses_course
ON college_courses(course_name);
