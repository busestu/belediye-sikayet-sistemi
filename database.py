import sqlite3
from datetime import datetime, timedelta


def _parse_datetime(dt_str):
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(dt_str, fmt)
        except (ValueError, TypeError):
            continue
    return datetime.now()


def create_table():
    connection = sqlite3.connect("reports.db")
    cursor = connection.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            city TEXT,
            municipality TEXT,
            department TEXT,
            location TEXT,
            description TEXT,
            urgency TEXT,
            status TEXT DEFAULT 'incoming',
            start_date TEXT,
            target_end_date TEXT,
            resolution_date TEXT,
            resolution_minutes REAL,
            latitude REAL,
            longitude REAL,
            score INTEGER,
            report_count INTEGER DEFAULT 1
        )
    """)

    # Auto-migrate existing DB if new columns are missing
    cursor.execute("PRAGMA table_info(reports)")
    existing_columns = {row[1] for row in cursor.fetchall()}

    if "latitude" not in existing_columns:
        cursor.execute("ALTER TABLE reports ADD COLUMN latitude REAL")
    if "longitude" not in existing_columns:
        cursor.execute("ALTER TABLE reports ADD COLUMN longitude REAL")
    if "resolution_minutes" not in existing_columns:
        cursor.execute("ALTER TABLE reports ADD COLUMN resolution_minutes REAL")

    connection.commit()
    connection.close()


def calculate_target_date(start_date, urgency):
    if urgency == "red":
        return start_date + timedelta(hours=24)
    elif urgency == "yellow":
        return start_date + timedelta(days=3)
    elif urgency == "green":
        current = start_date
        added_business_days = 0
        while added_business_days < 10:
            current += timedelta(days=1)
            if current.weekday() < 5:
                added_business_days += 1
        return current
    return start_date


def escalate_urgency(current_urgency):
    if current_urgency == "green":
        return "yellow"
    elif current_urgency == "yellow":
        return "red"
    return "red"


def add_report(
    city,
    municipality,
    department,
    location,
    description,
    urgency,
    latitude=None,
    longitude=None,
):
    start_date = datetime.now()
    start_date_str = start_date.strftime("%Y-%m-%d %H:%M:%S")
    normalized_location = " ".join(location.split()).lower()

    connection = sqlite3.connect("reports.db")
    cursor = connection.cursor()

    # Check duplicate active report by normalized address OR ~50m map proximity
    if latitude is not None and longitude is not None:
        cursor.execute("""
            SELECT id, urgency, report_count FROM reports
            WHERE city = ? AND department = ?
              AND status NOT IN ('resolved', 'rejected')
              AND (
                  lower(location) = ?
                  OR (
                      latitude IS NOT NULL AND longitude IS NOT NULL
                      AND ABS(latitude - ?) < 0.0005
                      AND ABS(longitude - ?) < 0.0005
                  )
              )
        """, (city, department, normalized_location, latitude, longitude))
    else:
        cursor.execute("""
            SELECT id, urgency, report_count FROM reports
            WHERE city = ? AND department = ? AND lower(location) = ?
              AND status NOT IN ('resolved', 'rejected')
        """, (city, department, normalized_location))

    existing_record = cursor.fetchone()

    if existing_record:
        record_id, old_urgency, old_count = existing_record
        new_count = old_count + 1

        if new_count % 3 == 0:
            new_urgency = escalate_urgency(old_urgency)
            new_target = calculate_target_date(start_date, new_urgency).strftime("%Y-%m-%d %H:%M")
            cursor.execute("""
                UPDATE reports
                SET report_count = ?, urgency = ?, target_end_date = ?
                WHERE id = ?
            """, (new_count, new_urgency, new_target, record_id))
        else:
            cursor.execute("""
                UPDATE reports
                SET report_count = ?
                WHERE id = ?
            """, (new_count, record_id))

        connection.commit()
        connection.close()
        return record_id

    target_end = calculate_target_date(start_date, urgency)
    target_end_str = target_end.strftime("%Y-%m-%d %H:%M")

    cursor.execute("""
        INSERT INTO reports (
            city, municipality, department, location, description,
            urgency, status, start_date, target_end_date, latitude, longitude
        ) VALUES (?, ?, ?, ?, ?, ?, 'incoming', ?, ?, ?, ?)
    """, (
        city, municipality, department, location.strip(), description,
        urgency, start_date_str, target_end_str, latitude, longitude
    ))
    new_id = cursor.lastrowid
    connection.commit()
    connection.close()
    return new_id


def get_incoming_reports(municipality=None):
    connection = sqlite3.connect("reports.db")
    connection.row_factory = sqlite3.Row
    cursor = connection.cursor()

    query = "SELECT * FROM reports WHERE status = 'incoming'"
    parameters = []

    if municipality:
        query += " AND municipality = ?"
        parameters.append(municipality)

    query += """
        ORDER BY
            CASE urgency
                WHEN 'red' THEN 1
                WHEN 'yellow' THEN 2
                WHEN 'green' THEN 3
            END,
            start_date ASC
    """

    cursor.execute(query, parameters)
    records = [dict(row) for row in cursor.fetchall()]
    connection.close()

    now = datetime.now()
    for record in records:
        target_date = _parse_datetime(record["target_end_date"])
        record["is_overdue"] = now > target_date

    return records


def assign_report(report_id, department):
    connection = sqlite3.connect("reports.db")
    cursor = connection.cursor()

    cursor.execute("""
        UPDATE reports
        SET department = ?, status = 'assigned'
        WHERE id = ?
    """, (department, report_id))

    connection.commit()
    connection.close()


def get_active_reports(municipality=None, department=None):
    connection = sqlite3.connect("reports.db")
    connection.row_factory = sqlite3.Row
    cursor = connection.cursor()

    query = "SELECT * FROM reports WHERE status IN ('assigned', 'in_progress')"
    parameters = []

    if municipality:
        query += " AND municipality = ?"
        parameters.append(municipality)
    if department:
        query += " AND department = ?"
        parameters.append(department)

    query += """
        ORDER BY
            CASE urgency
                WHEN 'red' THEN 1
                WHEN 'yellow' THEN 2
                WHEN 'green' THEN 3
            END,
            target_end_date ASC
    """

    cursor.execute(query, parameters)
    records = [dict(row) for row in cursor.fetchall()]
    connection.close()

    now = datetime.now()
    for record in records:
        target_date = _parse_datetime(record["target_end_date"])
        record["is_overdue"] = now > target_date

    return records


def mark_report_in_progress(report_id):
    connection = sqlite3.connect("reports.db")
    cursor = connection.cursor()

    cursor.execute("""
        UPDATE reports
        SET status = 'in_progress'
        WHERE id = ?
    """, (report_id,))

    connection.commit()
    connection.close()


def mark_report_resolved(report_id):
    now = datetime.now()
    resolution_str = now.strftime("%Y-%m-%d %H:%M:%S")

    connection = sqlite3.connect("reports.db")
    cursor = connection.cursor()

    cursor.execute("SELECT start_date FROM reports WHERE id = ?", (report_id,))
    row = cursor.fetchone()

    resolution_minutes = None
    if row and row[0]:
        start_dt = _parse_datetime(row[0])
        diff_minutes = (now - start_dt).total_seconds() / 60.0
        resolution_minutes = round(max(diff_minutes, 0.1), 2)

    cursor.execute("""
        UPDATE reports
        SET status = 'resolved', resolution_date = ?, resolution_minutes = ?
        WHERE id = ?
    """, (resolution_str, resolution_minutes, report_id))

    connection.commit()
    connection.close()


def reject_report(report_id):
    connection = sqlite3.connect("reports.db")
    cursor = connection.cursor()

    cursor.execute("""
        UPDATE reports
        SET status = 'rejected'
        WHERE id = ?
    """, (report_id,))

    connection.commit()
    connection.close()


def get_report(report_id):
    connection = sqlite3.connect("reports.db")
    connection.row_factory = sqlite3.Row
    cursor = connection.cursor()

    cursor.execute("SELECT * FROM reports WHERE id = ?", (report_id,))
    row = cursor.fetchone()
    connection.close()

    if row:
        return dict(row)
    return None


def save_score(report_id, score):
    connection = sqlite3.connect("reports.db")
    cursor = connection.cursor()

    cursor.execute("""
        UPDATE reports
        SET score = ?
        WHERE id = ? AND status = 'resolved'
    """, (score, report_id))

    connection.commit()
    connection.close()


def get_map_reports(city=None, status_filter="active", department=None):
    connection = sqlite3.connect("reports.db")
    connection.row_factory = sqlite3.Row
    cursor = connection.cursor()

    query = "SELECT * FROM reports WHERE latitude IS NOT NULL AND longitude IS NOT NULL"
    parameters = []

    if city:
        query += " AND city = ?"
        parameters.append(city)

    if status_filter == "active":
        query += " AND status IN ('incoming', 'assigned', 'in_progress')"
    elif status_filter == "resolved":
        query += " AND status = 'resolved'"
    else:
        query += " AND status != 'rejected'"

    if department and department != "All Departments":
        query += " AND department = ?"
        parameters.append(department)

    query += " ORDER BY id DESC"

    cursor.execute(query, parameters)
    records = [dict(row) for row in cursor.fetchall()]
    connection.close()
    return records


def get_last_n_business_days_start(n=5):
    current_date = datetime.now()
    business_days_counted = 0
    while business_days_counted < n:
        current_date -= timedelta(days=1)
        if current_date.weekday() < 5:
            business_days_counted += 1
    return current_date.replace(hour=0, minute=0, second=0, microsecond=0)


def get_weekly_report(city=None):
    five_business_days_ago = get_last_n_business_days_start(5).strftime("%Y-%m-%d %H:%M:%S")
    connection = sqlite3.connect("reports.db")
    connection.row_factory = sqlite3.Row
    cursor = connection.cursor()

    query = """
        SELECT
            municipality,
            department,
            COUNT(*) AS total_reports,
            SUM(CASE WHEN status = 'resolved' THEN 1 ELSE 0 END) AS resolved,
            SUM(CASE WHEN status IN ('incoming', 'assigned', 'in_progress') THEN 1 ELSE 0 END) AS active,
            SUM(CASE WHEN status = 'rejected' THEN 1 ELSE 0 END) AS rejected,
            ROUND(AVG(score), 2) AS average_score,
            ROUND(AVG(resolution_minutes), 2) AS avg_resolution_minutes
        FROM reports
        WHERE start_date >= ?
    """
    parameters = [five_business_days_ago]

    if city:
        query += " AND city = ?"
        parameters.append(city)

    query += " GROUP BY municipality, department"

    cursor.execute(query, parameters)
    report = [dict(row) for row in cursor.fetchall()]
    connection.close()
    return report


def get_resolved_reports_weekly(city=None):
    five_business_days_ago = get_last_n_business_days_start(5).strftime("%Y-%m-%d %H:%M:%S")
    connection = sqlite3.connect("reports.db")
    connection.row_factory = sqlite3.Row
    cursor = connection.cursor()

    query = """
        SELECT
            id, department, location, description, urgency,
            start_date, resolution_date, resolution_minutes, score
        FROM reports
        WHERE status = 'resolved'
          AND start_date >= ?
          AND resolution_minutes IS NOT NULL
    """
    parameters = [five_business_days_ago]

    if city:
        query += " AND city = ?"
        parameters.append(city)

    query += " ORDER BY resolution_date DESC"

    cursor.execute(query, parameters)
    records = [dict(row) for row in cursor.fetchall()]
    connection.close()
    return records
