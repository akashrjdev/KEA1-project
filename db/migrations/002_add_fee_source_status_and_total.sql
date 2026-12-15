ALTER TABLE college_course_fees
ADD COLUMN total_fee NUMERIC CHECK (
    total_fee IS NULL OR
    (typeof(total_fee) IN ('integer', 'real') AND total_fee >= 0)
);

ALTER TABLE college_course_fees
ADD COLUMN source_status TEXT NOT NULL DEFAULT 'unknown'
CHECK (source_status IN ('final', 'provisional', 'unknown'));
