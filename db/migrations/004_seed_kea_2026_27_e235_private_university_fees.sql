WITH fee_categories (category, total_fee, other_fee) AS (
    VALUES
        ('GM / 2A / 2B / 3A / 3B', 120320, 20000),
        ('SC (annual income above INR 10 lakh)', 120320, 20000),
        ('ST (annual income above INR 10 lakh)', 120320, 20000),
        ('Category 1 (annual income above INR 2.5 lakh)', 120320, 20000),
        ('SC/ST (annual income up to INR 10 lakh)', 0, NULL),
        ('Category 1 (annual income up to INR 2.5 lakh)', 96170, 20000)
)
INSERT OR IGNORE INTO college_course_fees (
    college_code,
    course_name,
    category,
    quota,
    tuition_fee,
    other_fee,
    total_fee,
    academic_year,
    source_url,
    verification_status,
    source_status,
    last_verified
)
SELECT
    'E235',
    college_courses.course_name,
    fee_categories.category,
    'Government',
    NULL,
    fee_categories.other_fee,
    fee_categories.total_fee,
    '2026-27',
    'https://cetonline.karnataka.gov.in/keawebentry456/ugcet2026/UGCET_FEES_2026_07072026kannada.pdf',
    'verified',
    'provisional',
    '2026-12-14'
FROM college_courses
CROSS JOIN fee_categories
WHERE college_courses.college_code = 'E235';
