CREATE TABLE IF NOT EXISTS kea_fee_structures (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    academic_year TEXT NOT NULL CHECK (length(trim(academic_year)) > 0),
    college_type TEXT NOT NULL CHECK (length(trim(college_type)) > 0),
    course_group TEXT NOT NULL CHECK (length(trim(course_group)) > 0),
    general_fee INTEGER NOT NULL CHECK (general_fee >= 0),
    snq_fee INTEGER CHECK (snq_fee IS NULL OR snq_fee >= 0),
    sc_st_eligible_fee INTEGER NOT NULL CHECK (sc_st_eligible_fee >= 0),
    category_1_eligible_fee INTEGER NOT NULL CHECK (category_1_eligible_fee >= 0),
    university_fee INTEGER NOT NULL CHECK (university_fee >= 0),
    other_fees_note TEXT NOT NULL DEFAULT '',
    eligibility_notes TEXT NOT NULL DEFAULT '',
    source_pdf TEXT NOT NULL,
    source_page INTEGER NOT NULL DEFAULT 1,
    UNIQUE (academic_year, college_type, course_group)
);

CREATE TABLE IF NOT EXISTS college_fee_mappings (
    college_code TEXT PRIMARY KEY,
    kea_college_type TEXT NOT NULL CHECK (length(trim(kea_college_type)) > 0),
    mapping_status TEXT NOT NULL CHECK (mapping_status IN ('verified', 'unverified')),
    mapping_reason TEXT NOT NULL DEFAULT '',
    source_ref TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (college_code) REFERENCES colleges(college_code)
);

CREATE TABLE IF NOT EXISTS kea_course_fee_exceptions (
    course_name TEXT PRIMARY KEY,
    academic_year TEXT NOT NULL CHECK (length(trim(academic_year)) > 0),
    applies_to_college_type TEXT NOT NULL,
    course_group TEXT NOT NULL,
    source_pdf TEXT NOT NULL,
    source_page INTEGER NOT NULL DEFAULT 1,
    FOREIGN KEY (course_name) REFERENCES courses(course_name)
);

CREATE INDEX IF NOT EXISTS idx_kea_fee_structures_year_type
ON kea_fee_structures(academic_year, college_type);

CREATE INDEX IF NOT EXISTS idx_college_fee_mappings_status
ON college_fee_mappings(mapping_status);
