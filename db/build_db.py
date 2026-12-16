"""Build the SQLite database from the read-only KCET CSV and verified metadata."""

import json
import re
import sqlite3
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from urllib.parse import quote_plus

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
CSV_PATH = BASE_DIR / "kcet_2026_cleaned_cutoff_dataset(1).csv"
ROK_XLSX_PATH = BASE_DIR / "ugcet_2025_rest_of_karnataka_cutoff_dataset.xlsx"
HK_XLSX_PATH = BASE_DIR / "ugcet_2025_kalyana_karnataka_cutoff_dataset (2).xlsx"
META_PATH = BASE_DIR / "db" / "verified_metadata.json"
SCHEMA_PATH = BASE_DIR / "db" / "schema.sql"
FEE_DATA_PATH = BASE_DIR / "db" / "migrations" / "003_seed_kea_2026_27_provisional_fees.sql"
PRIVATE_UNIVERSITY_FEE_DATA_PATH = (
    BASE_DIR
    / "db"
    / "migrations"
    / "004_seed_kea_2026_27_e235_private_university_fees.sql"
)
DB_PATH = BASE_DIR / "db" / "kcet_colleges.db"

# Ordered rules to split embedded address strings out of CSV 'College Name' values
ADDR_SPLIT_PATTERN = re.compile(
    r"\s+(?=(?:"
    r"POST BOX|P\.?B\.?\s*NO|SY\.?\s*NO|SURVEY NO|PLOT NO|POLT NO|#\s*\d|NO\.?\s*\d|"
    r"NH-|NH\s+206|NH\s+207|NATIONAL HIGHWAY|100 FEET|16TH KM|OUTER RING|HOSUR ROAD|"
    r"MYSORE ROAD|KANAKAPURA|BANNERGHATTA|HENNUR|UDYAMBAG|VIDYA SOUDHA|B\.H\.ROAD|"
    r"PB ROAD|AMBEDKAR VEEDHI|MARALUR|ASHRAM ROAD|NIDAOSHI|MAILOOR|BHALKI|CONTONMENT|"
    r"YERAMARUS|KURUNJIBHAG|NADUPADAV|BAPUJI INSTITUTE|ADICHUNCHANAGIRI EXT|"
    r"GOMMATANAGARA|SHAH BHAVARLAL|JSSATE|JSS TECHNICAL|26 KM|SAI LEO|CHOKKANAHALLI|"
    r"GUDIMAVU|THIRUMENAHALLI|DODDAKALLASANDRA|AMBABHAVANI|NEHARU NAGARA|"
    r"BENJANAPADAVU|CHOLANGAR|NAVARATHNA|MAREL|424,\s*NAURASPUR|SAVANUR|UDYOG VIDYA|"
    r"MOODLAKATTE|AIRPORT ROAD|EKTA NAGAR|GOVERNMENT POLYTECHNIC|DAIRY CIRCLE|"
    r"DODDAMANNUGUDDE|PADU POST|MEDIKERI|RAICHUR-HYDERABAD|DEVAGIRI|HUVINAHADAGALI|"
    r"VIDYANAGAR N\.H|BANANTIKODI|BIDADI|DWARAKANAGARA|BYARANAYAKANAHALLI|SHIVABASAVA|"
    r"LANDS END|SRINIVASAPURA|207,KAMBIPURA|LINGAPURA|MAJALI|T\.S\. NAGAR|POST:H|"
    r"SONNENAHALLI|BASAV-VIDYA|BHARATHINAGARA|323,\s*BADA|5TH KM|THANDAVAPURA|"
    r"KRISHNADEVARAYANAGAR|404/4|SHREYAS|TALAKAL|VIPRASAI|MOSALEHOSAHALLI|"
    r"BALLARI ROAD|PRASANNAHALLI|MOUNT VIEW|KARUR VILLAGE|CHANDRAGIRI|"
    r"DODDAKAMMANAHALLY|HENNUR BAGALUR|VARADANAYAKANA|KBL LAYOUT|BULL TEMPLE|"
    r"39/1,|K\s+R\s+CIRCLE|R\.V\.\s+VIDYANIKETAN|SHAVIGE MALLESHWARA|K\.R\.ROAD,\s+V\.V\.PURA|"
    r"NEAR ITPB|BANGALORE\s+-\s+MYSORE|00RGAUM|B\.H\.ROAD,|MANDYA:\s*571|"
    r"MUNDARAGI ROAD|RS\.\s*NO|NIJALINGAPPA|HULKOTI\s*-|P\s+B\s+ROAD\s*\(|DHAVALAGIRI|"
    r"ANJUMANABAD|\"JNANA GANGA\"|AIWAN-E-SHAHI|KBN UNIVERSITY|MANASAGANGOTHRI|"
    r"K\.R\.S\. ROAD|SHARNBASVESHWARA|UJIRE-|KRISHNARAJPET|SHOBH|SRINIVAS CAMPUS|"
    r"CHIKAHALLI|KOTTARA CHOWKI|11TH MILE|OFF HENNUR|2ND FLOOR|MUDDENAHALLI\s+CAMPUS|"
    r"BELAGAVI\s+JNANA|B\.N\.BAHADUR|125,\s*BETTENAHALLI|16TH\s+KM|GOKAK\b|"
    r"CHIKABALLAPURA DIST|ARASIKERE,|ITGALPURA|RUKMINI KNOWLEDGE|UNIVERSITY HOUSE|"
    r"DEVARAKAGGALAHALLI|BVBHOOMARADDI|CENTRAL CAMPUS|BGS HEALTH|CHANNAPATANA|"
    r"5TH\s+PHASE|KOTHANUR|HOSUR RD|B\.G\.NAGARA|MUDUGURKI|IDEAL HOMES|"
    r"12TH MAIN|CHANNASANDRA|KCT CAMPUS|KUMBALAGODU|KUNDALAHALLI|"
    r"R\.V\.VIDYANIKETAN|P\.B\.NO\.206|P\.B\.\s*NO\.11|MANANDAVADI|UTTARAHALLI|"
    r"\"JNANA GANGOTRI\"|T\.B\.DAM|67\s+BGS|VIDYANAGAR,\s*HUBLI|POST HALASANGI|"
    r"HOSALLI|KADAKOLA|BOMMASANDRA|ELECTRONIC CITY|CHIKKABELLANDUR|BELAGAVI$|"
    r"HOSUR ROAD,\s*DRC|29\s+HARALURU|18,\s*LINGADHIRANAHALLI|29-P1"
    r"))",
    flags=re.IGNORECASE,
)

KNOWN_CITIES = [
    ("bengaluru", "Bengaluru"),
    ("bangalore", "Bengaluru"),
    ("mysuru", "Mysuru"),
    ("mysore", "Mysuru"),
    ("belagavi", "Belagavi"),
    ("belgaum", "Belagavi"),
    ("mangaluru", "Mangaluru"),
    ("mangalore", "Mangaluru"),
    ("hubballi", "Hubballi"),
    ("hubli", "Hubballi"),
    ("dharwad", "Dharwad"),
    ("tumakuru", "Tumakuru"),
    ("tumkur", "Tumakuru"),
    ("kalaburagi", "Kalaburagi"),
    ("kalburgi", "Kalaburagi"),
    ("gulbarga", "Kalaburagi"),
    ("vijayapura", "Vijayapura"),
    ("bijapur", "Vijayapura"),
    ("ballari", "Ballari"),
    ("bellary", "Ballari"),
    ("shivamogga", "Shivamogga"),
    ("shimoga", "Shivamogga"),
    ("davanagere", "Davanagere"),
    ("davangere", "Davanagere"),
    ("davengere", "Davanagere"),
    ("chikkaballapur", "Chikkaballapur"),
    ("chickkaballapur", "Chikkaballapur"),
    ("chickballapur", "Chikkaballapur"),
    ("chikaballapura", "Chikkaballapur"),
    ("ramanagara", "Ramanagara"),
    ("ramanagaram", "Ramanagara"),
    ("hassan", "Hassan"),
    ("hasssan", "Hassan"),
    ("mandya", "Mandya"),
    ("bidar", "Bidar"),
    ("raichur", "Raichur"),
    ("gadag", "Gadag"),
    ("haveri", "Haveri"),
    ("ranebennur", "Ranebennur"),
    ("bagalkot", "Bagalkot"),
    ("bagalkote", "Bagalkot"),
    ("mudhol", "Mudhol"),
    ("udupi", "Udupi"),
    ("kundapura", "Kundapura"),
    ("manipal", "Manipal"),
    ("bhatkal", "Bhatkal"),
    ("karwar", "Karwar"),
    ("haliyal", "Haliyal"),
    ("chitradurga", "Chitradurga"),
    ("challakere", "Challakere"),
    ("hospet", "Hosapete"),
    ("hosapete", "Hosapete"),
    ("kolar", "Kolar"),
    ("kgf", "Kolar Gold Fields"),
    ("tiptur", "Tiptur"),
    ("gubbi", "Gubbi"),
    ("channapatana", "Channapatna"),
    ("bidadi", "Bidadi"),
    ("doddaballapura", "Doddaballapura"),
    ("doddaballapur", "Doddaballapura"),
    ("devanahalli", "Devanahalli"),
    ("nelamangala", "Nelamangala"),
    ("anekal", "Anekal"),
    ("puttur", "Puttur"),
    ("sullia", "Sullia"),
    ("bantwal", "Bantwal"),
    ("bantwala", "Bantwal"),
    ("moodabidri", "Moodabidri"),
    ("moodabidre", "Moodabidri"),
    ("moodbidri", "Moodabidri"),
    ("ujire", "Ujire"),
    ("ponnampet", "Ponnampet"),
    ("kushalnagar", "Kushalnagar"),
    ("chamarajanagar", "Chamarajanagar"),
    ("chintamani", "Chintamani"),
    ("gokak", "Gokak"),
    ("nippani", "Nippani"),
    ("nipani", "Nippani"),
    ("chikkodi", "Chikkodi"),
    ("chikodi", "Chikkodi"),
    ("bhalki", "Bhalki"),
    ("basavakalyana", "Basavakalyan"),
    ("basavakalyan", "Basavakalyan"),
    ("shorapur", "Shorapur"),
    ("gangavathi", "Gangavathi"),
    ("koppal", "Koppal"),
    ("arasikere", "Arsikere"),
    ("nanjangud", "Nanjangud"),
    ("nanjanagudu", "Nanjangud"),
    ("maddur", "Maddur"),
    ("kr pet", "K.R. Pet"),
    ("krishnarajpet", "K.R. Pet"),
    ("nidasoshi", "Nidasoshi"),
    ("hulkoti", "Hulkoti"),
    ("varur", "Varur"),
    ("naragund", "Nargund"),
    ("chikkamagaluru", "Chikkamagaluru"),
    ("chickamagalur", "Chikkamagaluru"),
    ("chikmagalur", "Chikkamagaluru"),
    ("shravanabelagola", "Shravanabelagola"),
    ("chadachana", "Chadachana"),
]


def parse_college_fields(raw_name: str, district: str):
    """Split CSV 'College Name' into display name, address, location, and city without inventing data."""
    cleaned = " ".join(raw_name.split())
    m_auto = re.search(r"\(autonomous\)", cleaned, flags=re.IGNORECASE)
    if m_auto:
        name_part = cleaned[: m_auto.end()].strip(" ,")
        addr_part = cleaned[m_auto.end() :].strip(" ,")
    else:
        parts = ADDR_SPLIT_PATTERN.split(cleaned, maxsplit=1)
        name_part = parts[0].strip(" ,")
        addr_part = parts[1].strip(" ,") if len(parts) > 1 else ""

    # Detect city from raw text (preferring verified district when campus is under VTU Belagavi)
    low = cleaned.lower()
    city = ""
    if district and "muddenahalli" in low:
        city = "Chikkaballapur"
    else:
        for pat, label in KNOWN_CITIES:
            if re.search(rf"\b{re.escape(pat)}\b", low):
                city = label
                break
    if not city and district:
        city = district.replace(" Urban", "").replace(" Rural", "")

    # Extract concise locality/area if comma-separated in name_part or start of addr_part
    clean_name_no_auto = re.sub(r"\s*\(autonomous\)", "", name_part, flags=re.IGNORECASE).strip(" ,")
    location = ""
    if "," in clean_name_no_auto:
        segs = [s.strip() for s in clean_name_no_auto.split(",") if s.strip()]
        if len(segs) >= 2:
            location = ", ".join(segs[1:])
    if addr_part:
        addr_segs = [s.strip() for s in addr_part.split(",") if s.strip()]
        if not location or location.lower() in ("bangalore", "bengaluru", "mysore", "mysuru"):
            location = ", ".join(addr_segs[:2]) if addr_segs else location
    if not location and city:
        location = city

    return name_part, addr_part, location, city


def build_maps_urls(college_name: str, address: str, city: str) -> tuple[str, str]:
    """Build keyless Google Maps embed & direct search URLs from verified fields."""
    clean_name = re.sub(r"\(autonomous\)", "", college_name, flags=re.IGNORECASE).strip(" ,")
    parts = [clean_name]
    if address:
        parts.append(address)
    elif city:
        parts.append(city)
    parts.append("Karnataka, India")
    query = quote_plus(", ".join(p for p in parts if p))
    embed_url = f"https://maps.google.com/maps?q={query}&t=&z=15&ie=UTF8&iwloc=&output=embed"
    direct_url = f"https://www.google.com/maps/search/?api=1&query={query}"
    return embed_url, direct_url


def read_xlsx_table(path: Path) -> pd.DataFrame:
    """Read sheet1 of an .xlsx workbook without requiring external Excel dependencies."""
    ns_uri = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    ns = {"s": ns_uri}
    with zipfile.ZipFile(path) as zf:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            sst_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in sst_root.findall("s:si", ns):
                shared_strings.append(
                    "".join(t.text or "" for t in si.iter(f"{{{ns_uri}}}t"))
                )

        sheet_root = ET.fromstring(zf.read("xl/worksheets/sheet1.xml"))
        rows: list[list[str]] = []
        for row in sheet_root.findall(".//s:sheetData/s:row", ns):
            cells: dict[int, str] = {}
            for cell in row.findall("s:c", ns):
                col_letters = re.match(r"[A-Z]+", cell.attrib.get("r", ""))
                if not col_letters:
                    continue
                col_idx = 0
                for ch in col_letters.group(0):
                    col_idx = col_idx * 26 + (ord(ch) - ord("A") + 1)
                cell_type = cell.attrib.get("t")
                v_el = cell.find("s:v", ns)
                is_el = cell.find("s:is", ns)
                val = ""
                if v_el is not None and v_el.text is not None:
                    val = shared_strings[int(v_el.text)] if cell_type == "s" else v_el.text
                elif is_el is not None:
                    val = "".join(t.text or "" for t in is_el.iter(f"{{{ns_uri}}}t"))
                cells[col_idx - 1] = val
            if cells:
                width = max(cells) + 1
                rows.append([cells.get(i, "") for i in range(width)])

    if not rows:
        return pd.DataFrame(columns=["College Code", "College Name", "Course Name", "Category", "Cutoff Rank"])

    headers = [h.strip() for h in rows[0]]
    df = pd.DataFrame(rows[1:], columns=headers)
    if "Course" in df.columns and "Course Name" not in df.columns:
        df = df.rename(columns={"Course": "Course Name"})
    return df


IGNORED_OCR_COURSES = {
    "BENGALURU SOUTH -",
    "CA SITE NO. 6 &",
    "MOODBIDRI,MANGALORE TQ-",
    "QAMAR UL ISLAM COLONY,ROZA B,GULBARGA",
    "RON ROAD,SOMAPURA,NARAGUND",
    "SULLIA TALUK,DAKSHINA KANNADA -",
    "B TECH IN",
    "ENGINEERING",
    "INTELLIGENCE AND MACHINE LEARNING",
}

COURSE_NAME_ALIASES = {
    "AERONAUTICAL": "AERONAUTICAL ENGINEERING",
    "ARTIFICIAL": "ARTIFICIAL INTELLIGENCE AND MACHINE LEARNING",
    "B TECH (HONS) COMPUTER SCIENCE AND ENGINEERING(DA TA SCIENCE)": "B TECH (HONS) COMPUTER SCIENCE AND ENGINEERING(DATA SCIENCE)",
    "B TECH IN BIO- TECHNOLOGY": "B TECH IN BIO-TECHNOLOGY",
    "B TECH IN COMPUTER SCIENCE & ENGG (ARTIFICIAL INTELLIGENCE AND FUTURE TECHNOLOGIES )": "B TECH IN COMPUTER SCIENCE & ENGG (ARTIFICIAL INTELLIGENCE AND FUTURE TECHNOLOGIES)",
    "B TECH IN COMPUTER SCIENCE AND ENGINEERING(AR TIFICIAL INTELLIGENCE AND DATA SCIENCE)": "B TECH IN COMPUTER SCIENCE AND ENGINEERING(ARTIFICIAL INTELLIGENCE AND DATA SCIENCE)",
    "B TECH IN COMPUTER SCIENCE AND ENGINEERING(BL OCK CHAIN)": "B TECH IN COMPUTER SCIENCE AND ENGINEERING(BLOCK CHAIN)",
    "B TECH IN COMPUTER SCIENCE AND ENGINEERING(CY BER SECURITY)": "B TECH IN COMPUTER SCIENCE AND ENGINEERING(CYBER SECURITY)",
    "B TECH IN COMPUTER SCIENCE AND ENGINEERING(DA TA SCIENCE)": "B TECH IN COMPUTER SCIENCE AND ENGINEERING(DATA SCIENCE)",
    "B TECH IN COMPUTER SCIENCE AND ENGINEERING(IOT )": "B TECH IN COMPUTER SCIENCE AND ENGINEERING(IOT)",
    "B TECH IN COMPUTER SCIENCE AND TECHNOLOGY(BIG DATA)": "B TECH IN COMPUTER SCIENCE AND TECHNOLOGY (BIG DATA)",
    "B TECH IN COMPUTER SCIENCE AND TECHNOLOGY(DE V OPS)": "B TECH IN COMPUTER SCIENCE AND TECHNOLOGY (DEV OPS)",
    "B Tech in Computer Science(Al &ML)": "B Tech in Computer Science(AI &ML)",
    "B.TECH IN COMPUTER ENGINEERING(SO FTWARE PRODUCT DEVELOPMENT)": "B.TECH IN COMPUTER ENGINEERING(SOFTWARE PRODUCT DEVELOPMENT)",
    "BTECH IN ELECTRONICS ENGINEERING(VLS I DESIGN & TECHNOLOGY)": "BTECH IN ELECTRONICS ENGINEERING(VLSI DESIGN & TECHNOLOGY)",
    "COMPUTER SCIENCE AND ENGINEERING(AR TIFICAL INTELLIGENCE & DATA SCIENCE)": "COMPUTER SCIENCE AND ENGINEERING(ARTIFICAL INTELLIGENCE & DATA SCIENCE)",
    "COMPUTER SCIENCE AND ENGINEERING(DA TA SCIENCE)": "COMPUTER SCIENCE AND ENGINEERING(DATA SCIENCE)",
    "ELECTRONICS & INSTRUMENTATIO N ENGINEERING": "ELECTRONICS & INSTRUMENTATION ENGINEERING",
    "ELECTRONICS AND INSTRUMENTATIO N ENGINEERING": "ELECTRONICS AND INSTRUMENTATION ENGINEERING",
    "ELECTRONICS AND TELECOMMUNICA TION ENGINEERING": "ELECTRONICS AND TELECOMMUNICATION ENGINEERING",
    "ELECTRONICS ENGINEERING(VLS I DESIGN & TECHNOLOGY)": "ELECTRONICS ENGINEERING(VLSI DESIGN & TECHNOLOGY)",
}


def load_source_dataframe(csv_path: Path, rok_xlsx_path: Path, hk_xlsx_path: Path) -> pd.DataFrame:
    """Load cutoff rows from CSV when provided, or combined ROK + HK Excel workbooks."""
    if csv_path.exists():
        return pd.read_csv(csv_path)
    frames = [read_xlsx_table(p) for p in (rok_xlsx_path, hk_xlsx_path) if p.exists()]
    if not frames:
        raise FileNotFoundError(
            f"No dataset found at {csv_path}, {rok_xlsx_path}, or {hk_xlsx_path}"
        )
    df = pd.concat(frames, ignore_index=True)
    df["Course Name"] = df["Course Name"].astype(str).str.strip()
    df = df[~df["Course Name"].isin(IGNORED_OCR_COURSES)].copy()
    df["Course Name"] = df["Course Name"].replace(COURSE_NAME_ALIASES)
    return df


def main():
    if DB_PATH.exists():
        raise FileExistsError(
            f"Refusing to overwrite the existing SQLite database: {DB_PATH}"
        )

    df = load_source_dataframe(CSV_PATH, ROK_XLSX_PATH, HK_XLSX_PATH)
    with open(META_PATH, "r", encoding="utf-8") as f:
        meta = json.load(f)

    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))

        # Insert colleges
        colleges_df = df[["College Code", "College Name"]].drop_duplicates().sort_values("College Code")
        college_rows = []
        for _, row in colleges_df.iterrows():
            code = str(row["College Code"]).strip()
            raw_name = str(row["College Name"]).strip()
            m = meta.get(code, {})
            district = m.get("district", "")
            contact = m.get("contact_number", "")
            website = m.get("official_website", "")
            source = m.get("verification_source", "")

            college_name, address, location, city = parse_college_fields(raw_name, district)
            embed_url, direct_url = build_maps_urls(college_name, address, city)
            college_rows.append(
                (
                    code,
                    raw_name,
                    college_name,
                    location,
                    city,
                    district,
                    address,
                    contact,
                    website,
                    embed_url,
                    direct_url,
                    source,
                )
            )

        conn.executemany(
            """
            INSERT INTO colleges (
                college_code, raw_college_name, college_name, location, city, district,
                address, contact_number, official_website, maps_embed_url, maps_direct_url,
                verification_source
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            college_rows,
        )

        # Insert courses
        courses = sorted(df["Course Name"].astype(str).str.strip().unique())
        conn.executemany("INSERT INTO courses (course_name) VALUES (?)", [(c,) for c in courses])

        # Insert college_courses (offered pairs)
        pairs = (
            df[["College Code", "Course Name"]]
            .drop_duplicates()
            .itertuples(index=False, name=None)
        )
        conn.executemany(
            "INSERT INTO college_courses (college_code, course_name) VALUES (?, ?)",
            [(str(c).strip(), str(b).strip()) for c, b in pairs],
        )

        conn.executescript(FEE_DATA_PATH.read_text(encoding="utf-8"))
        conn.executescript(
            PRIVATE_UNIVERSITY_FEE_DATA_PATH.read_text(encoding="utf-8")
        )

        # Insert cutoffs
        cutoff_rows = [
            (
                str(r["College Code"]).strip(),
                str(r["Course Name"]).strip(),
                str(r["Category"]).strip(),
                float(r["Cutoff Rank"]),
            )
            for _, r in df.iterrows()
        ]
        conn.executemany(
            """
            INSERT INTO cutoffs (college_code, course_name, category, cutoff_rank)
            VALUES (?, ?, ?, ?)
            """,
            cutoff_rows,
        )

        conn.commit()
        print(
            f"Built {DB_PATH}: {len(college_rows)} colleges, {len(courses)} courses, "
            f"{conn.execute('SELECT COUNT(*) FROM college_courses').fetchone()[0]} offered pairs, "
            f"{len(cutoff_rows)} cutoff rows."
        )
    finally:
        conn.close()


if __name__ == "__main__":
    main()
