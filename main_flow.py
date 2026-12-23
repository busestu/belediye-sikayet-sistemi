import streamlit as st
import folium
from streamlit_folium import st_folium
from geopy.geocoders import Nominatim
import pandas as pd
import plotly.express as px
from datetime import datetime
import database as db
from analyzer_llm import ComplaintAnalyzer

st.set_page_config(page_title="Municipal Complaint System", layout="wide")
st.title("🏙️ Municipal Reports and Process Tracking System")

db.create_table()

if "last_created_info" not in st.session_state:
    st.session_state.last_created_info = None

if "searched_id" not in st.session_state:
    st.session_state.searched_id = ""

if "reassign_open_ids" not in st.session_state:
    st.session_state.reassign_open_ids = set()

if "selected_coords" not in st.session_state:
    st.session_state.selected_coords = None

if "selected_address" not in st.session_state:
    st.session_state.selected_address = ""

if "map_key_counter" not in st.session_state:
    st.session_state.map_key_counter = 0

CITY_COORDS = {
    "Eskişehir": [39.7767, 30.5206],
    "Ankara": [39.9334, 32.8597],
    "İstanbul": [41.0082, 28.9784],
    "İzmir": [38.4237, 27.1428],
}


@st.cache_resource
def get_analyzer():
    return ComplaintAnalyzer(api_key=st.secrets["GEMINI_API_KEY"])


def get_municipality_name(city):
    return f"{city} Metropolitan Municipality"


def db_insert_report(city, department, location, description, urgency):
    municipality = get_municipality_name(city)
    return db.add_report(city, municipality, department, location, description, urgency)


def db_get_report_by_id(report_id):
    return db.get_report(report_id)


def db_get_open_reports(city, department):
    municipality = get_municipality_name(city)
    return db.get_active_reports(municipality=municipality, department=department)


def db_get_unapproved_reports(city):
    municipality = get_municipality_name(city)
    records = db.get_unapproved_reports(municipality=municipality)
    now = datetime.now()
    for record in records:
        target_date = datetime.strptime(record["target_end_date"], "%Y-%m-%d %H:%M")
        record["is_overdue"] = now > target_date
    return records


def db_approve_report(report_id):
    db.approve_report(report_id)


def db_update_department(report_id, new_department):
    db.update_department(report_id, new_department)


def db_mark_as_in_progress(report_id):
    db.mark_report_in_progress(report_id)


def db_mark_as_resolved(report_id):
    db.mark_report_resolved(report_id)


def db_reject_report(report_id):
    db.reject_report(report_id)


def db_save_rating(report_id, score):
    db.save_score(report_id, score)


def db_get_weekly_reports(city):
    return db.get_weekly_report(city=city)


def get_address_from_coords(lat, lng):
    try:
        geolocator = Nominatim(user_agent="municipal_complaint_app", timeout=5)
        location = geolocator.reverse((lat, lng), language="tr")
        if location and location.raw.get("address"):
            addr = location.raw["address"]
            parts = []
            neighbourhood = addr.get("neighbourhood") or addr.get("suburb") or addr.get("quarter")
            road = (
                addr.get("road")
                or addr.get("pedestrian")
                or addr.get("street")
                or addr.get("amenity")
                or addr.get("leisure")
            )
            house_number = addr.get("house_number")
            district = addr.get("town") or addr.get("city_district") or addr.get("county")
            city = addr.get("province") or addr.get("city")

            if neighbourhood:
                parts.append(neighbourhood)
            if road:
                road_str = f"{road} No:{house_number}" if house_number else road
                parts.append(road_str)
            if district:
                parts.append(district)
            if city:
                parts.append(city)

            if parts:
                return ", ".join(parts)
            return location.address
    except Exception:
        pass
    return f"Lat: {lat}, Lng: {lng}"


def reset_map_selection():
    st.session_state.selected_coords = None
    st.session_state.selected_address = ""
    st.session_state.last_created_info = None
    st.session_state.map_key_counter += 1


def reset_citizen_panel():
    st.session_state.searched_id = ""
    reset_map_selection()


cities = [
    "Adana", "Ankara", "Antalya", "Aydın", "Balıkesir", "Bursa",
    "Denizli", "Diyarbakır", "Erzurum", "Eskişehir", "Gaziantep",
    "Hatay", "İstanbul", "İzmir", "Kahramanmaraş", "Kayseri",
    "Kocaeli", "Konya", "Malatya", "Manisa", "Mardin", "Mersin",
    "Muğla", "Ordu", "Sakarya", "Samsun", "Şanlıurfa", "Tekirdağ",
    "Trabzon", "Van"
]

departments = ["Municipal Police", "Public Works Department", "Sanitation Department"]

st.sidebar.header("User Panel Selection")
user_role = st.sidebar.radio(
    "Select your role to enter the system:",
    ["Citizen (Report & Track)", "Municipality Staff (Management Panel)"],
    on_change=reset_citizen_panel
)

if user_role == "Citizen (Report & Track)":
    st.header("📢 Citizen Complaint Portal")

    citizen_tab1, citizen_tab2 = st.tabs(["Submit New Complaint", "Track Status & Rate"])

    with citizen_tab1:
        st.subheader("New Issue Report")

        form_city = st.selectbox(
            "Select City (Metropolitan Municipality):",
            cities,
            index=9,
            on_change=reset_map_selection
        )

        st.write("**Select Location on Map (Click on the map to drop a pin):**")
        default_center = CITY_COORDS.get(form_city, [39.7767, 30.5206])
        m = folium.Map(location=default_center, zoom_start=13)

        if st.session_state.selected_coords:
            folium.Marker(
                st.session_state.selected_coords,
                popup="Selected Location",
                icon=folium.Icon(color="red")
            ).add_to(m)

        map_data = st_folium(
            m,
            height=300,
            use_container_width=True,
            returned_objects=["last_clicked"],
            key=f"citizen_map_{form_city}_{st.session_state.map_key_counter}"
        )

        if map_data and map_data.get("last_clicked"):
            lat = round(map_data["last_clicked"]["lat"], 6)
            lng = round(map_data["last_clicked"]["lng"], 6)
            new_coords = (lat, lng)

            if st.session_state.selected_coords != new_coords:
                st.session_state.selected_coords = new_coords
                st.session_state.last_created_info = None
                with st.spinner("📍 Finding address..."):
                    st.session_state.selected_address = get_address_from_coords(lat, lng)
                st.rerun()

        if st.session_state.selected_coords:
            st.success(
                f"📍 Selected Coordinates: `{st.session_state.selected_coords[0]}, {st.session_state.selected_coords[1]}`"
            )

        with st.form("new_report_form", clear_on_submit=True):
            form_location = st.text_input(
                "Full Location / Address*:",
                value=st.session_state.selected_address,
                placeholder="Click on the map above or write address manually..."
            )
            form_description = st.text_area(
                "Issue Description:",
                placeholder="Örn: Yolda büyük bir çukur var, araçlar zarar görüyor."
            )
            form_photo = st.file_uploader(
                "Upload or Take a Photo:",
                type=["jpg", "jpeg", "png"]
            )

            submitted = st.form_submit_button("Submit Complaint")

        if submitted:
            st.session_state.last_created_info = None

            final_location = form_location.strip()

            if not final_location:
                st.error("❌ Please select a location on the map or write an address!")
            elif not form_description.strip() and form_photo is None:
                st.error("❌ Please write an issue description or upload a photo!")
            else:
                try:
                    with st.spinner("🤖 AI is analyzing your report..."):
                        analyzer = get_analyzer()
                        result = analyzer.analyze(
                            city=form_city,
                            location=final_location,
                            citizen_message=form_description.strip(),
                            image_source=form_photo,
                        )

                    if not result.is_valid_complaint:
                        reason = result.rejection_reason or "Your report was not found to be related to municipal services."
                        st.error(f"🚫 Your complaint was not accepted: {reason}")
                    else:
                        selected_department = (
                            result.department
                            if result.department in departments
                            else "Public Works Department"
                        )
                        selected_urgency = (
                            result.urgency
                            if result.urgency in ("red", "yellow", "green")
                            else "green"
                        )

                        last_part = result.location.split(",")[-1].strip()
                        final_city = last_part if last_part in cities else form_city

                        sql_id = db_insert_report(
                            city=final_city,
                            department=selected_department,
                            location=result.location,
                            description=result.description,
                            urgency=selected_urgency,
                        )
                        st.session_state.last_created_info = {
                            "id": sql_id,
                            "department": selected_department,
                            "urgency": selected_urgency,
                            "description": result.description,
                        }

                        st.session_state.selected_coords = None
                        st.session_state.selected_address = ""
                        st.session_state.map_key_counter += 1
                        st.rerun()
                except Exception as err:
                    st.error(f"❌ An error occurred during AI analysis: {err}")

        if st.session_state.last_created_info is not None:
            info = st.session_state.last_created_info
            st.success("✅ Your process has been initiated! The relevant department has been notified.")
            st.info(f"🔑 **Your Complaint Tracking Number:** `{info['id']}`")

    with citizen_tab2:
        st.subheader("Track Status by Tracking Number")

        col_input, col_btn = st.columns([3, 1])
        with col_input:
            query_input = st.text_input(
                "Enter Your Complaint Tracking Number:",
                key="track_input_box",
                placeholder="e.g., 1"
            ).strip()
        with col_btn:
            st.write("")
            st.write("")
            search_clicked = st.button("🔍 Track", use_container_width=True, key="track_btn")

        if search_clicked:
            st.session_state.searched_id = query_input

        if st.session_state.searched_id:
            if not st.session_state.searched_id.isdigit():
                st.error("❌ The tracking number must contain only digits (e.g., 1, 2, 4).")
            else:
                search_id_int = int(st.session_state.searched_id)
                found_record = db_get_report_by_id(search_id_int)

                if found_record is None:
                    st.error("❌ No record was found for the tracking number you entered. Please check the number.")
                else:
                    with st.container(border=True):
                        st.markdown(f"### 📋 Record #{found_record['id']} Details")
                        st.write(
                            f"**Municipality / Department:** {found_record['municipality']} - {found_record['department']}"
                        )
                        st.write(f"**Location:** {found_record['location']}")
                        st.write(f"**Description:** {found_record['description']}")
                        st.write(
                            f"**Submission Date:** {found_record['start_date']} | "
                            f"**Report Count:** {found_record['report_count']}"
                        )

                        st.divider()

                        if found_record["status"] == "pending":
                            st.info(
                                "🕒 **Current Status:** Your report has been received and queued by the relevant department (Pending)."
                            )
                        elif found_record["status"] == "in_progress":
                            st.warning(
                                "⏳ **Current Status:** Currently being reviewed / processed by the relevant team (In Progress)."
                            )
                        elif found_record["status"] == "rejected":
                            st.error("🚫 **Current Status:** Your report has been marked as invalid / rejected.")
                        elif found_record["status"] == "resolved":
                            st.success("🎉 **Current Status:** Your complaint has been resolved!")

                            if found_record["score"] is None:
                                st.write(
                                    "Please rate the resolution from 1 to 5 to help us improve our service quality:"
                                )
                                score = st.slider(
                                    "Your Satisfaction Rating:", 1, 5, 5,
                                    key=f"slider_{found_record['id']}"
                                )
                                if st.button("⭐ Submit Rating", key=f"rate_btn_{found_record['id']}"):
                                    db_save_rating(found_record["id"], score)
                                    st.rerun()
                            else:
                                st.info(
                                    f"⭐ You rated this service **{found_record['score']} / 5**. Thank you!"
                                )

else:
    st.header("🏛️ Municipality Department Management Panel")

    selected_city = st.selectbox("Please select the city:", cities, index=9)

    all_tabs = ["📥 Incoming Feed", "🏢 Departments", "📊 Weekly Report & Charts"]
    tabs = st.tabs(all_tabs)

    with tabs[0]:
        st.subheader(f"{get_municipality_name(selected_city)} - Incoming Report Feed")
        st.caption("Review AI-classified complaints before assigning them to their departments.")

        feed_reports = db_get_unapproved_reports(selected_city)

        if len(feed_reports) == 0:
            st.success("There are no new reports waiting for review in the feed.")
        else:
            for record in feed_reports:
                with st.container(border=True):
                    overdue_tag = "⚠️ OVERDUE! | " if record["is_overdue"] else ""
                    count_tag = f" (👥 {record['report_count']} reports)" if record["report_count"] > 1 else ""
                    header_text = f"{overdue_tag}Record #{record['id']} - Location: {record['location']}{count_tag}"

                    if record["urgency"] == "red":
                        st.error(f"🔴 {header_text} (Urgency: HIGH)")
                    elif record["urgency"] == "yellow":
                        st.warning(f"🟡 {header_text} (Urgency: MEDIUM)")
                    else:
                        st.success(f"🟢 {header_text} (Urgency: LOW)")

                    st.write(f"**Complaint:** {record['description']}")
                    st.write(f"**AI Assigned Department:** `{record['department']}`")
                    st.caption(f"Status: `{record['status']}` | Target Completion: `{record['target_end_date']}`")

                    btn_col1, btn_col2, btn_col3 = st.columns(3)
                    with btn_col1:
                        if st.button("✅ Approve", key=f"approve_{record['id']}"):
                            db_approve_report(record["id"])
                            st.session_state.reassign_open_ids.discard(record["id"])
                            st.rerun()
                    with btn_col2:
                        if st.button("🔄 Reassign", key=f"reassign_toggle_{record['id']}"):
                            if record["id"] in st.session_state.reassign_open_ids:
                                st.session_state.reassign_open_ids.discard(record["id"])
                            else:
                                st.session_state.reassign_open_ids.add(record["id"])
                            st.rerun()
                    with btn_col3:
                        if st.button("🚫 Reject", key=f"feed_rej_{record['id']}"):
                            db_reject_report(record["id"])
                            st.session_state.reassign_open_ids.discard(record["id"])
                            st.rerun()

                    if record["id"] in st.session_state.reassign_open_ids:
                        st.divider()
                        default_idx = (
                            departments.index(record["department"])
                            if record["department"] in departments
                            else 0
                        )
                        new_dept = st.radio(
                            "Select the department to reassign this report:",
                            departments,
                            index=default_idx,
                            horizontal=True,
                            key=f"radio_dept_{record['id']}"
                        )
                        if st.button("📌 Confirm Reassignment", key=f"confirm_reassign_{record['id']}"):
                            db_update_department(record["id"], new_dept)
                            db_approve_report(record["id"])
                            st.session_state.reassign_open_ids.discard(record["id"])
                            st.rerun()

    with tabs[1]:
        current_department = st.selectbox(
            "Select Department:",
            departments,
            key="staff_dept_selectbox"
        )
        st.subheader(f"{get_municipality_name(selected_city)} - {current_department}")

        filtered_reports = db_get_open_reports(selected_city, current_department)

        if len(filtered_reports) == 0:
            st.success("There are no pending reports in this department.")
        else:
            for record in filtered_reports:
                with st.container(border=True):
                    overdue_tag = "⚠️ OVERDUE! | " if record["is_overdue"] else ""
                    count_tag = f" (👥 {record['report_count']} reports)" if record["report_count"] > 1 else ""
                    header_text = f"{overdue_tag}Record #{record['id']} - Location: {record['location']}{count_tag}"

                    if record["urgency"] == "red":
                        st.error(f"🔴 {header_text} (Urgency: HIGH)")
                    elif record["urgency"] == "yellow":
                        st.warning(f"🟡 {header_text} (Urgency: MEDIUM)")
                    else:
                        st.success(f"🟢 {header_text} (Urgency: LOW)")

                    st.write(f"**Complaint:** {record['description']}")
                    st.caption(f"Status: `{record['status']}` | Target Completion: `{record['target_end_date']}`")

                    btn_col1, btn_col2 = st.columns(2)
                    with btn_col1:
                        if record["status"] == "pending":
                            if st.button("🛠️ Start Processing", key=f"prog_{record['id']}"):
                                db_mark_as_in_progress(record["id"])
                                st.rerun()
                    with btn_col2:
                        if st.button("✅ Mark as Resolved", key=f"res_{record['id']}"):
                            db_mark_as_resolved(record["id"])
                            st.rerun()

    with tabs[2]:
        st.subheader(f"📊 {get_municipality_name(selected_city)} - Weekly Department Performance Report")
        st.caption(
            "Analysis of department-based resolution counts and citizen satisfaction scores over the last 5 business days."
        )

        weekly_rows = db_get_weekly_reports(selected_city)

        if len(weekly_rows) == 0:
            st.warning(f"No records found for {selected_city} in the last 5 business days.")
        else:
            raw_df = pd.DataFrame(weekly_rows)

            summary_rows = []
            for dept in departments:
                match = raw_df[raw_df["department"] == dept]
                if len(match) > 0:
                    row = match.iloc[0]
                    total_count = int(row["total_reports"])
                    resolved_count = int(row["resolved"])
                    avg_rating = float(row["average_score"]) if pd.notna(row["average_score"]) else 0.0
                else:
                    total_count = 0
                    resolved_count = 0
                    avg_rating = 0.0

                summary_rows.append({
                    "Department": dept,
                    "Total Reports": total_count,
                    "Resolved Issues": resolved_count,
                    "Average Rating (Out of 5)": avg_rating
                })

            summary_df = pd.DataFrame(summary_rows)

            kpi1, kpi2, kpi3 = st.columns(3)
            kpi1.metric("Total Reports (5 Business Days)", int(summary_df["Total Reports"].sum()))
            kpi2.metric("Resolved Issues (5 Business Days)", int(summary_df["Resolved Issues"].sum()))

            rated_only = summary_df[summary_df["Average Rating (Out of 5)"] > 0]
            overall_avg = round(rated_only["Average Rating (Out of 5)"].mean(), 2) if len(rated_only) > 0 else 0.0
            kpi3.metric("Overall Municipality Satisfaction", f"{overall_avg} / 5.0")

            st.divider()

            chart_col1, chart_col2 = st.columns(2)

            with chart_col1:
                st.markdown("#### 1. Resolved Issues by Department")
                fig1 = px.bar(
                    summary_df,
                    x="Department",
                    y=["Total Reports", "Resolved Issues"],
                    barmode="group",
                    labels={"value": "Record Count", "variable": "Status"},
                    color_discrete_sequence=["#94a3b8", "#2563eb"]      )
                st.plotly_chart(fig1, use_container_width=True)

                if summary_df["Resolved Issues"].sum() > 0:
                    best_dept_row = summary_df.loc[summary_df["Resolved Issues"].idxmax()]
                    st.info(
                        f"📝 **Chart Summary:** Over the last 5 business days in {selected_city}, "
                        f"the department with the most resolved issues was **{best_dept_row['Department']}** "
                        f"with **{best_dept_row['Resolved Issues']} resolved**."
                    )
                else:
                    st.info(
                        f"📝 **Chart Summary:** No issues have been marked as resolved in {selected_city} "
                        f"over the last 5 business days yet."
                    )

            with chart_col2:
                st.markdown("#### 2. Citizen Satisfaction Score by Department")
                fig2 = px.bar(
                    summary_df,
                    x="Department",
                    y="Average Rating (Out of 5)",
                    text="Average Rating (Out of 5)",
                    range_y=[0, 5.5],
                    color="Department",
                    color_discrete_sequence=["#ef4444", "#f59e0b", "#10b981"] )
                fig2.update_traces(textposition="outside")
                st.plotly_chart(fig2, use_container_width=True)

                if len(rated_only) > 0:
                    top_rated_row = rated_only.loc[rated_only["Average Rating (Out of 5)"].idxmax()]
                    st.info(
                        f"📝 **Chart Summary:** Based on citizen evaluations over the last 5 business days, "
                        f"the department with the highest satisfaction rating is **{top_rated_row['Department']}** "
                        f"with **{top_rated_row['Average Rating (Out of 5)']} / 5.0**."
                    )
                else:
                    st.info(
                        "📝 **Chart Summary:** There are no citizen-rated records in the last 5 business days yet."
                    )

            with st.expander("📋 View 5-Business-Day Department Summary Table"):
                st.dataframe(summary_df, use_container_width=True, hide_index=True)
