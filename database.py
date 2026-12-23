import sqlite3
from datetime import datetime, timedelta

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
            status TEXT DEFAULT 'pending',
            start_date TEXT,
            target_end_date TEXT,
            resolution_date TEXT,
            score INTEGER,
            report_count INTEGER DEFAULT 1,
            is_approved INTEGER DEFAULT 0
        )
    """)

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


def add_report(city, municipality, department, location, description, urgency):
    start_date = datetime.now()
    start_date_str = start_date.strftime("%Y-%m-%d %H:%M")
    location = " ".join(location.split()).lower()
    connection = sqlite3.connect("reports.db")
    cursor = connection.cursor()

    cursor.execute("""
        SELECT id, urgency, report_count FROM reports
        WHERE city = ? AND department = ? AND location = ?
          AND status NOT IN ('resolved', 'rejected')
    """, (city, department, location))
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
            urgency, status, start_date, target_end_date
        ) VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?)
    """, (city, municipality, department, location, description,
          urgency, start_date_str, target_end_str))
    new_id = cursor.lastrowid
    connection.commit()
    connection.close()
    return new_id


def escalate_urgency(current_urgency):
    if current_urgency == "green":
        return "yellow"
    elif current_urgency == "yellow":
        return "red"
    return "red"


def get_active_reports(municipality, department):
    connection = sqlite3.connect("reports.db")
    connection.row_factory = sqlite3.Row
    cursor = connection.cursor()

    cursor.execute("""
        SELECT * FROM reports
        WHERE status NOT IN ('resolved', 'rejected')
          AND municipality = ?
          AND department = ?
          AND is_approved = 1
        ORDER BY
            CASE urgency
                WHEN 'red' THEN 1
                WHEN 'yellow' THEN 2
                WHEN 'green' THEN 3
            END,
            target_end_date ASC
    """, (municipality, department))

    rows = cursor.fetchall()
    connection.close()

    now = datetime.now()
    records = []
    for row in rows:
        record = dict(row)
        target_date = datetime.strptime(record["target_end_date"], "%Y-%m-%d %H:%M")
        record["is_overdue"] = now > target_date
        records.append(record)

    return records


def get_unapproved_reports(municipality):
    connection = sqlite3.connect("reports.db")
    connection.row_factory = sqlite3.Row
    cursor = connection.cursor()

    cursor.execute("""
        SELECT * FROM reports
        WHERE status NOT IN ('resolved', 'rejected')
          AND municipality = ?
          AND is_approved = 0
        ORDER BY start_date DESC
    """, (municipality,))

    rows = cursor.fetchall()
    connection.close()

    records = []
    for row in rows:
        records.append(dict(row))

    return records


def approve_report(report_id):
    connection = sqlite3.connect("reports.db")
    cursor = connection.cursor()

    cursor.execute("""
        UPDATE reports
        SET is_approved = 1
        WHERE id = ?
    """, (report_id,))

    connection.commit()
    connection.close()


def update_department(report_id, new_department):
    connection = sqlite3.connect("reports.db")
    cursor = connection.cursor()

    cursor.execute("""
        UPDATE reports
        SET department = ?
        WHERE id = ?
    """, (new_department, report_id))

    connection.commit()
    connection.close()


def mark_report_resolved(report_id):
    resolution_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    connection = sqlite3.connect("reports.db")
    cursor = connection.cursor()

    cursor.execute("""
        UPDATE reports
        SET status = 'resolved', resolution_date = ?
        WHERE id = ?
    """, (resolution_str, report_id))

    connection.commit()
    connection.close()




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


def get_last_n_business_days_start(n=5):
    current_date = datetime.now()
    business_days_counted = 0
    while business_days_counted < n:
        current_date -= timedelta(days=1)
        if current_date.weekday() < 5:
            business_days_counted += 1
    return current_date.replace(hour=0, minute=0, second=0, microsecond=0)



def get_weekly_report(city):
    start_date = get_last_n_business_days_start(5)
    start_str = start_date.strftime("%Y-%m-%d %H:%M")

    connection = sqlite3.connect("reports.db")
    connection.row_factory = sqlite3.Row
    cursor = connection.cursor()

    cursor.execute("""
        SELECT
            department,
            COUNT(*) AS total_reports,
            SUM(CASE WHEN status = 'resolved' THEN 1 ELSE 0 END) AS resolved,
            ROUND(AVG(score), 2) AS average_score
        FROM reports
        WHERE start_date >= ?
          AND city = ?
        GROUP BY department
    """, (start_str, city))

    rows = cursor.fetchall()
    connection.close()

    records = []
    for row in rows:
        records.append(dict(row))

    return records
