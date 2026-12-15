WITH course_fees (
    course_name,
    government_fee,
    snq_fee,
    category_1_low_income_fee
) AS (
    VALUES
        ('ARTIFICIAL INTELLIGENCE AND DATA SCIENCE', 47100, 22910, 24150),
        ('CIVIL ENGINEERING', 29985, 17910, 12075),
        ('COMPUTER SCIENCE AND ENGINEERING', 47100, 22910, 24150),
        ('ELECTRICAL & ELECTRONICS ENGINEERING', 47100, 22910, 24150),
        ('ELECTRONICS AND COMMUNICATION ENGG', 47100, 22910, 24150),
        ('MECHANICAL ENGINEERING', 29985, 17910, 12075)
),
fee_categories (category, fee_group) AS (
    VALUES
        ('GM / 2A / 2B / 3A / 3B', 'government'),
        ('SC (annual income above INR 10 lakh)', 'government'),
        ('ST (annual income above INR 10 lakh)', 'government'),
        ('Category 1 (annual income above INR 2.5 lakh)', 'government'),
        ('SC/ST (annual income up to INR 10 lakh)', 'sc_st_low_income'),
        ('Category 1 (annual income up to INR 2.5 lakh)', 'category_1_low_income'),
        ('ALL', 'snq')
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
    'E274',
    course_fees.course_name,
    fee_categories.category,
    CASE fee_categories.fee_group
        WHEN 'snq' THEN 'SNQ'
        ELSE 'Government'
    END,
    NULL,
    CASE fee_categories.fee_group
        WHEN 'sc_st_low_income' THEN NULL
        ELSE 10590
    END,
    CASE fee_categories.fee_group
        WHEN 'government' THEN course_fees.government_fee
        WHEN 'sc_st_low_income' THEN 0
        WHEN 'category_1_low_income' THEN course_fees.category_1_low_income_fee
        WHEN 'snq' THEN course_fees.snq_fee
    END,
    '2026-27',
    'https://cetonline.karnataka.gov.in/keawebentry456/ugcet2026/UGCET_FEES_2026_07072026kannada.pdf',
    'verified',
    'provisional',
    '2026-12-14'
FROM course_fees
CROSS JOIN fee_categories
WHERE EXISTS (
    SELECT 1
    FROM college_courses
    WHERE college_code = 'E274'
      AND course_name = course_fees.course_name
);
