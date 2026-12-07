
CREATE TABLE IF NOT EXISTS colleges (
    college_code VARCHAR(20) PRIMARY KEY,
    raw_college_name VARCHAR(255) NOT NULL,
    college_name VARCHAR(255) NOT NULL,
    location VARCHAR(255) NOT NULL DEFAULT '',
    city VARCHAR(100) NOT NULL DEFAULT '',
    district VARCHAR(100) NOT NULL DEFAULT '',
    address TEXT NOT NULL,
    contact_number VARCHAR(50) NOT NULL DEFAULT '',
    official_website VARCHAR(500) NOT NULL DEFAULT '',
    maps_embed_url TEXT NOT NULL,
    maps_direct_url TEXT NOT NULL,
    verification_source TEXT NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS courses (
    course_name VARCHAR(255) PRIMARY KEY
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS college_courses (
    id INT AUTO_INCREMENT PRIMARY KEY,
    college_code VARCHAR(20) NOT NULL,
    course_name VARCHAR(255) NOT NULL,
    UNIQUE KEY unique_college_course (college_code, course_name),
    FOREIGN KEY (college_code)
        REFERENCES colleges(college_code),
    FOREIGN KEY (course_name)
        REFERENCES courses(course_name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS cutoffs (
    id INT AUTO_INCREMENT PRIMARY KEY,
    college_code VARCHAR(20) NOT NULL,
    course_name VARCHAR(255) NOT NULL,
    category VARCHAR(50) NOT NULL,
    cutoff_rank DOUBLE NOT NULL,
    UNIQUE KEY unique_cutoff (
        college_code,
        course_name,
        category
    ),
    FOREIGN KEY (college_code)
        REFERENCES colleges(college_code),
    FOREIGN KEY (course_name)
        REFERENCES courses(course_name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE INDEX idx_cutoffs_course_cat
ON cutoffs(course_name, category);

CREATE INDEX idx_college_courses_course
ON college_courses(course_name);
