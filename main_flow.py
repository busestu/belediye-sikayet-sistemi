import html
import requests
import folium
import pandas as pd
import plotly.express as px
import streamlit as st
from streamlit_folium import st_folium

try:
    from streamlit_js_eval import get_geolocation
except ImportError:
    get_geolocation = None

import database as db
from analyzer_llm import ComplaintAnalyzer

# 1. PAGE CONFIG & TITLE
st.set_page_config(page_title="Municipal Complaint System", layout="wide")
st.title("🏙️ Municipal Reports and Process Tracking System")

# Ensure SQLite table and all columns exist
db.create_table()

# UI state initialization
defaults = {
    "last_created_info": None,
    "searched_id": "",
    "picked_coords": None,
    "picked_address": "",
    "gps_coords": None,
    "gps_city": None,
    "gps_initialized": False,
    "trigger_use_gps": False,
    "citizen_city_select": "Eskişehir",
    "prev_citizen_city": "Eskişehir",
    "prev_user_role": "Citizen (Report & Track)",
    "map_reset_id": 0,
    "form_reset_id": 0,
    "addr_version": 0,
}
for k, v in defaults.items():
    if k not in st.session_state:
        st.session_state[k] = v


@st.cache_resource
def get_analyzer():
    return ComplaintAnalyzer(api_key=st.secrets["GEMINI_API_KEY"])


CITY_COORDS = {
    "Adana": (37.0000, 35.3213),
    "Ankara": (39.9334, 32.8597),
    "Antalya": (36.8969, 30.7133),
    "Aydın": (37.8560, 27.8416),
    "Balıkesir": (39.6484, 27.8826),
    "Bursa": (40.1885, 29.0610),
    "Denizli": (37.7765, 29.0864),
    "Diyarbakır": (37.9144, 40.2306),
    "Erzurum": (39.9043, 41.2679),
    "Eskişehir": (39.7767, 30.5206),
    "Gaziantep": (37.0662, 37.3833),
    "Hatay": (36.2023, 36.1613),
    "İstanbul": (41.0082, 28.9784),
    "İzmir": (38.4237, 27.1428),
    "Kahramanmaraş": (37.5858, 36.9371),
    "Kayseri": (38.7312, 35.4787),
    "Kocaeli": (40.8533, 29.8815),
    "Konya": (37.8746, 32.4932),
    "Malatya": (38.3552, 38.3095),
    "Manisa": (38.6191, 27.4289),
    "Mardin": (37.3212, 40.7245),
    "Mersin": (36.8121, 34.6415),
    "Muğla": (37.2153, 28.3636),
    "Ordu": (40.9839, 37.8764),
    "Sakarya": (40.7569, 30.3781),
    "Samsun": (41.2867, 36.3300),
    "Şanlıurfa": (37.1674, 38.7955),
    "Tekirdağ": (40.9781, 27.5117),
    "Trabzon": (41.0015, 39.7178),
    "Van": (38.4891, 43.4089),
}

cities = list(CITY_COORDS.keys())
departments = ["Municipal Police", "Public Works Department", "Sanitation Department"]


def _match_supported_city(raw_province: str):
    if not raw_province:
        return None

    def norm(text: str) -> str:
        return (
            text.strip()
            .replace("İ", "i")
            .replace("I", "ı")
            .lower()
            .replace("ı", "i")
            .replace("ğ", "g")
            .replace("ü", "u")
            .replace("ş", "s")
            .replace("ö", "o")
            .replace("ç", "c")
        )

    target = norm(raw_province)
    for city_name in cities:
        c_norm = norm(city_name)
        if c_norm == target or c_norm in target:
            return city_name
    return None


@st.cache_data(show_spinner=False, ttl=3600)
def reverse_geocode_with_city(lat: float, lon: float):
    try:
        url = "https://nominatim.openstreetmap.org/reverse"
        params = {
            "lat": round(lat, 6),
            "lon": round(lon, 6),
            "format": "jsonv2",
            "accept-language": "tr",
            "addressdetails": 1,
        }
        headers = {"User-Agent": "MunicipalComplaintTracker/1.0"}
        resp = requests.get(url, params=params, headers=headers, timeout=5)
        if resp.status_code == 200:
            data = resp.json()
            addr = data.get("address", {})
            neighbourhood = (
                addr.get("neighbourhood")
                or addr.get("suburb")
                or addr.get("quarter")
                or ""
            )
            road = (
                addr.get("road")
                or addr.get("pedestrian")
                or addr.get("footway")
                or addr.get("square")
                or ""
            )
            district = (
                addr.get("town")
                or addr.get("county")
                or addr.get("city_district")
                or addr.get("municipality")
                or ""
            )
            province = (
                addr.get("province")
                or addr.get("city")
                or addr.get("state")
                or ""
            )
            detected_city = _match_supported_city(province)
            parts = [p for p in [neighbourhood, road, district, province] if p]
            if parts:
                unique_parts = list(dict.fromkeys(parts))
                return ", ".join(unique_parts), detected_city
            return data.get("display_name", ""), detected_city
    except Exception:
        pass
    return f"Pinned Location ({lat:.5f}, {lon:.5f})", None


def format_duration(minutes) -> str:
    if minutes is None or pd.isna(minutes):
        return "-"
    mins = float(minutes)
    if mins < 60:
        return f"{round(mins, 1)} min"
    hours = mins / 60.0
    if hours < 24:
        h = int(hours)
        m = int(round((hours - h) * 60))
        return f"{h}h {m}m" if m > 0 else f"{h}h"
    days = int(hours // 24)
    rem_h = int(round(hours % 24))
    return f"{days}d {rem_h}h" if rem_h > 0 else f"{days}d"


# =====================================================================
# DATABASE BRIDGE FUNCTIONS
# =====================================================================

def get_municipality_name(city):
    return f"{city} Metropolitan Municipality"


def db_insert_report(city, department, location, description, urgency, latitude=None, longitude=None):
    municipality = get_municipality_name(city)
    return db.add_report(
        city, municipality, department, location, description, urgency,
        latitude=latitude, longitude=longitude
    )


def db_get_report_by_id(report_id):
    return db.get_report(report_id)


def db_get_all_active_reports(city):
    municipality = get_municipality_name(city)
    return db.get_all_active_reports(municipality=municipality)


def db_get_open_reports(city, department):
    municipality = get_municipality_name(city)
    return db.get_active_reports(municipality=municipality, department=department)


def db_mark_as_in_progress(report_id):
    db.mark_report_in_progress(report_id)


def db_mark_as_resolved(report_id):
    db.mark_report_resolved(report_id)


def db_reject_report(report_id):
    db.reject_report(report_id)


def db_save_rating(report_id, score):
    db.save_score(report_id, score)


def db_get_map_reports(city, status_filter="active", department=None):
    return db.get_map_reports(city=city, status_filter=status_filter, department=department)


def db_get_weekly_reports(city):
    return db.get_weekly_report(city=city)


def db_get_resolved_reports_weekly(city):
    return db.get_resolved_reports_weekly(city=city)


# =====================================================================
# 2. SIDEBAR: USER ROLE SELECTION
# =====================================================================
st.sidebar.header("User Panel Selection")
user_role = st.sidebar.radio(
    "Select your role to enter the system:",
    ["Citizen (Report & Track)", "Municipality Staff (Management Panel)"]
)

# Clear previous submit notification when switching panels
if user_role != st.session_state.prev_user_role:
    st.session_state.last_created_info = None
    st.session_state.prev_user_role = user_role

# =====================================================================
# VIEW 1: CITIZEN INTERFACE
# =====================================================================
if user_role == "Citizen (Report & Track)":
    st.header("📢 Citizen Reporting & Tracking Portal")

    citizen_tab1, citizen_tab2 = st.tabs(["Submit New Complaint", "Track Status & Rate"])

    # --- TAB 1: NEW COMPLAINT FORM (GPS + MAP + LLM INTEGRATED) ---
    with citizen_tab1:
        # Ask browser for current GPS location on initial load
        if get_geolocation is not None:
            gps_data = get_geolocation(component_key="browser_gps")
            if isinstance(gps_data, dict) and isinstance(gps_data.get("coords"), dict):
                coords = gps_data["coords"]
                if coords.get("latitude") is not None and coords.get("longitude") is not None:
                    live_gps = (
                        round(float(coords["latitude"]), 6),
                        round(float(coords["longitude"]), 6),
                    )
                    st.session_state.gps_coords = live_gps

                    # Apply GPS automatically ONCE on first open (never overwrites manual map clicks later)
                    if not st.session_state.gps_initialized:
                        st.session_state.gps_initialized = True
                        st.session_state.picked_coords = live_gps
                        addr_text, detected_city = reverse_geocode_with_city(live_gps[0], live_gps[1])
                        st.session_state.picked_address = addr_text
                        st.session_state.gps_city = detected_city
                        if detected_city in cities:
                            st.session_state.citizen_city_select = detected_city
                            st.session_state.prev_citizen_city = detected_city
                        st.session_state.map_reset_id += 1
                        st.session_state.addr_version += 1
                        st.rerun()

        # Handle "Use My Current Location" button trigger safely BEFORE selectbox renders
        if st.session_state.trigger_use_gps:
            st.session_state.trigger_use_gps = False
            if st.session_state.gps_coords is not None:
                glat, glon = st.session_state.gps_coords
                st.session_state.picked_coords = (glat, glon)
                st.session_state.last_created_info = None
                addr_text, detected_city = reverse_geocode_with_city(glat, glon)
                st.session_state.picked_address = addr_text
                st.session_state.gps_city = detected_city
                if detected_city in cities:
                    st.session_state.citizen_city_select = detected_city
                    st.session_state.prev_citizen_city = detected_city
                st.session_state.map_reset_id += 1
                st.session_state.addr_version += 1
                st.rerun()

        st.subheader("1. Select City & Pin Exact Location on Map")

        city_col, gps_btn_col = st.columns([3, 1.5])
        with city_col:
            form_city = st.selectbox(
                "Select City (Metropolitan Municipality):",
                cities,
                key="citizen_city_select",
            )
        with gps_btn_col:
            st.write("")
            st.write("")
            if st.button("📍 Use My Current Location", use_container_width=True):
                if st.session_state.gps_coords is not None:
                    st.session_state.trigger_use_gps = True
                    st.rerun()
                else:
                    st.warning(
                        "Location permission not granted yet. Allow browser location access or click directly on the map."
                    )

        # If user manually switches city, clear pinned location & old success message
        if form_city != st.session_state.prev_citizen_city:
            st.session_state.prev_citizen_city = form_city
            st.session_state.picked_coords = None
            st.session_state.picked_address = ""
            st.session_state.last_created_info = None
            st.session_state.map_reset_id += 1
            st.session_state.addr_version += 1
            st.rerun()

        default_lat, default_lon = CITY_COORDS[form_city]
        if st.session_state.picked_coords is not None:
            map_center = list(st.session_state.picked_coords)
            map_zoom = 16
        elif st.session_state.gps_coords is not None and st.session_state.gps_city == form_city:
            map_center = list(st.session_state.gps_coords)
            map_zoom = 14
        else:
            map_center = [default_lat, default_lon]
            map_zoom = 12

        pick_map = folium.Map(location=map_center, zoom_start=map_zoom, tiles="OpenStreetMap")
        if st.session_state.picked_coords is not None:
            folium.Marker(
                location=list(st.session_state.picked_coords),
                tooltip="Selected Issue Location",
                icon=folium.Icon(color="red", icon="map-pin", prefix="fa"),
            ).add_to(pick_map)

        st.caption(
            "📍 Allow browser location to start at your current position, or pan/click anywhere on the map to move the pin."
        )
        map_data = st_folium(
            pick_map,
            height=340,
            use_container_width=True,
            returned_objects=["last_clicked"],
            key=f"citizen_map_{form_city}_{st.session_state.map_reset_id}",
        )

        # Capture manual click on the map -> reverse geocode & clear previous success message
        if map_data and map_data.get("last_clicked"):
            clicked_coords = (
                round(map_data["last_clicked"]["lat"], 6),
                round(map_data["last_clicked"]["lng"], 6),
            )
            if clicked_coords != st.session_state.picked_coords:
                st.session_state.picked_coords = clicked_coords
                st.session_state.last_created_info = None
                with st.spinner("📍 Detecting address from map pin..."):
                    addr_text, _ = reverse_geocode_with_city(
                        clicked_coords[0], clicked_coords[1]
                    )
                    st.session_state.picked_address = addr_text
                st.session_state.addr_version += 1
                st.rerun()

        if st.session_state.picked_coords is not None:
            lat, lon = st.session_state.picked_coords
            st.success(
                f"📍 **Pinned Coordinates:** `{lat:.5f}, {lon:.5f}` — "
                f"{st.session_state.picked_address}"
            )
        else:
            st.warning("⚠️ No location pinned yet. Click anywhere on the map or use your current location.")

        # --- COMPLAINT DETAILS FORM ---
        with st.form(f"new_report_form_{st.session_state.form_reset_id}", clear_on_submit=True):
            st.subheader("2. Issue Details")

            form_location = st.text_input(
                "Detected Address (You may edit or add details):",
                value=st.session_state.picked_address,
                placeholder="Click on the map above to auto-fill the address...",
                key=f"addr_input_{st.session_state.addr_version}",
            )
            form_description = st.text_area(
                "Issue Description (Turkish):",
                placeholder="Örn: Yolda büyük bir çukur var, araçlar zarar görüyor."
            )
            form_photo = st.file_uploader(
                "Upload or Take a Photo:",
                type=["jpg", "jpeg", "png"]
            )

            submitted = st.form_submit_button("Submit Complaint", type="primary")

            if submitted:
                st.session_state.last_created_info = None

                if st.session_state.picked_coords is None:
                    st.error("❌ Please pin a location on the map (or allow your current location) before submitting!")
                elif not form_location.strip():
                    st.error("❌ Please make sure the address field is filled!")
                elif not form_description.strip() and form_photo is None:
                    st.error("❌ Please write an issue description or upload a photo!")
                else:
                    try:
                        with st.spinner("🤖 AI is analyzing your report..."):
                            analyzer = get_analyzer()
                            result = analyzer.analyze(
                                city=form_city,
                                location=form_location.strip(),
                                citizen_message=form_description.strip(),
                                image_source=form_photo,
                                has_coordinates=True,
                            )

                        if not result.is_valid_complaint:
                            reason = (
                                result.rejection_reason
                                or "Your report was not found to be related to municipal services."
                            )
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
                            lat, lon = st.session_state.picked_coords

                            sql_id = db_insert_report(
                                city=result.city,
                                department=selected_department,
                                location=result.location,
                                description=result.description,
                                urgency=selected_urgency,
                                latitude=lat,
                                longitude=lon,
                            )

                            # Save confirmation message, clear form & pin, and refresh page
                            st.session_state.last_created_info = {
                                "id": sql_id,
                                "department": selected_department,
                                "urgency": selected_urgency,
                                "description": result.description,
                            }
                            st.session_state.picked_coords = None
                            st.session_state.picked_address = ""
                            st.session_state.map_reset_id += 1
                            st.session_state.form_reset_id += 1
                            st.session_state.addr_version += 1
                            st.rerun()
                    except Exception as err:
                        st.error(f"❌ An error occurred during AI analysis: {err}")

        # Show confirmation right below Submit button (just like before);
        # automatically disappears when starting a new complaint (new map pin / GPS / city change / close)
        if st.session_state.last_created_info is not None:
            info = st.session_state.last_created_info
            msg_col, clear_col = st.columns([6, 1])
            with msg_col:
                st.success("✅ Your process has been initiated! The relevant department has been notified.")
                st.info(
                    f"🔑 **Your Complaint Tracking Number:** `{info['id']}`  |  "
                    f"🏢 **Assigned Department:** `{info['department']}`"
                )
            with clear_col:
                st.write("")
                if st.button("✖ Close", use_container_width=True):
                    st.session_state.last_created_info = None
                    st.rerun()

    # --- TAB 2: SEARCH BY ID & RATE ---
    with citizen_tab2:
        st.subheader("Track Status by Tracking Number")

        col_input, col_btn = st.columns([3, 1])
        with col_input:
            query_input = st.text_input(
                "Enter Your Complaint Tracking Number:",
                value=st.session_state.searched_id,
                placeholder="e.g., 1"
            ).strip()
        with col_btn:
            st.write("")
            st.write("")
            search_clicked = st.button("🔍 Track", use_container_width=True)

        if search_clicked:
            st.session_state.searched_id = query_input
            st.session_state.last_created_info = None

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
                            f"**Municipality / Department:** {found_record['municipality']} - "
                            f"{found_record['department']}"
                        )
                        st.write(f"**Location:** {found_record['location']}")
                        st.write(f"**Description:** {found_record['description']}")
                        st.write(
                            f"**Submission Date:** {found_record['start_date']} | "
                            f"**Report Count:** {found_record['report_count']}"
                        )

                        st.divider()

                        status = found_record["status"]
                        if status in ("pending", "incoming", "assigned"):
                            st.info(
                                f"🕒 **Current Status:** Assigned to **{found_record['department']}** "
                                "and queued for action (Pending)."
                            )
                        elif status == "in_progress":
                            st.warning(
                                f"⏳ **Current Status:** Currently being processed by **{found_record['department']}** (In Progress)."
                            )
                        elif status == "rejected":
                            st.error(
                                "🚫 **Current Status:** Your report was rejected / removed during municipal review."
                            )
                        elif status == "resolved":
                            dur_str = format_duration(found_record.get("resolution_minutes"))
                            st.success(
                                f"🎉 **Current Status:** Your complaint has been resolved! "
                                f"(Resolved in **{dur_str}**)"
                            )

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

# =====================================================================
# VIEW 2: MUNICIPALITY STAFF INTERFACE
# =====================================================================
else:
    st.header("🏛️ Municipality Management & Dispatch Panel")

    selected_city = st.selectbox("Please select the city:", cities, index=9)
    st.divider()

    all_active_reports = db_get_all_active_reports(selected_city)

    staff_tab1, staff_tab2, staff_tab3, staff_tab4 = st.tabs([
        f"📥 All Active Reports ({len(all_active_reports)})",
        "🏢 Assigned Department Queues",
        "🗺️ Live Issue Map",
        "📊 Weekly Report & Resolution Analytics",
    ])

    # -----------------------------------------------------------------
    # TAB 1: ALL ACTIVE REPORTS (AUTO-ASSIGNED BY AI — OVERVIEW & DELETE)
    # -----------------------------------------------------------------
    with staff_tab1:
        st.subheader(f"{get_municipality_name(selected_city)} — All Active Reports")
        st.caption(
            "All incoming reports are automatically routed to their departments by AI. "
            "Deleting/rejecting a report here removes it from both this list and its assigned department queue."
        )

        if len(all_active_reports) == 0:
            st.success("🎉 There are currently no active reports in this municipality.")
        else:
            for record in all_active_reports:
                with st.container(border=True):
                    overdue_tag = "⚠️ OVERDUE! | " if record["is_overdue"] else ""
                    count_tag = (
                        f" (👥 {record['report_count']} reports)"
                        if record["report_count"] > 1
                        else ""
                    )
                    header_text = (
                        f"{overdue_tag}Record #{record['id']} — {record['location']}{count_tag}"
                    )

                    if record["urgency"] == "red":
                        st.error(f"🔴 {header_text} (Urgency: HIGH)")
                    elif record["urgency"] == "yellow":
                        st.warning(f"🟡 {header_text} (Urgency: MEDIUM)")
                    else:
                        st.success(f"🟢 {header_text} (Urgency: LOW)")

                    info_col, del_col = st.columns([4.5, 1.3])
                    with info_col:
                        st.write(f"**Complaint:** {record['description']}")
                        status_label = (
                            "In Progress"
                            if record["status"] == "in_progress"
                            else "Pending"
                        )
                        st.caption(
                            f"🏢 Assigned Department: **{record['department']}** | "
                            f"Status: `{status_label}` | "
                            f"Submitted: `{record['start_date']}` | "
                            f"Target Completion: `{record['target_end_date']}`"
                        )
                    with del_col:
                        st.write("")
                        if st.button(
                            "🗑️ Delete / Reject",
                            key=f"del_{record['id']}",
                            use_container_width=True,
                        ):
                            db_reject_report(record["id"])
                            st.rerun()

    # -----------------------------------------------------------------
    # TAB 2: ASSIGNED DEPARTMENT QUEUES (NO REJECT BUTTON)
    # -----------------------------------------------------------------
    with staff_tab2:
        st.subheader(f"{get_municipality_name(selected_city)} — Department Field Queues")
        st.caption(
            "Reports automatically assigned by AI appear here by department. "
            "Field teams can start processing or mark issues as resolved."
        )

        dept_counts = {
            d: len(db_get_open_reports(selected_city, d)) for d in departments
        }
        dept_labels = [f"{d} ({dept_counts[d]})" for d in departments]
        selected_label = st.radio(
            "Select Department Queue:",
            dept_labels,
            horizontal=True,
        )
        current_department = departments[dept_labels.index(selected_label)]

        st.divider()
        st.markdown(f"### 🏢 {current_department}")

        filtered_reports = db_get_open_reports(selected_city, current_department)

        if len(filtered_reports) == 0:
            st.success(f"There are no active assigned reports in {current_department}.")
        else:
            for record in filtered_reports:
                with st.container(border=True):
                    overdue_tag = "⚠️ OVERDUE! | " if record["is_overdue"] else ""
                    count_tag = (
                        f" (👥 {record['report_count']} reports)"
                        if record["report_count"] > 1
                        else ""
                    )
                    header_text = (
                        f"{overdue_tag}Record #{record['id']} — {record['location']}{count_tag}"
                    )

                    if record["urgency"] == "red":
                        st.error(f"🔴 {header_text} (Urgency: HIGH)")
                    elif record["urgency"] == "yellow":
                        st.warning(f"🟡 {header_text} (Urgency: MEDIUM)")
                    else:
                        st.success(f"🟢 {header_text} (Urgency: LOW)")

                    st.write(f"**Complaint:** {record['description']}")
                    status_badge = (
                        "In Progress"
                        if record["status"] == "in_progress"
                        else "Pending (Waiting)"
                    )
                    st.caption(
                        f"Status: `{status_badge}` | "
                        f"Submitted: `{record['start_date']}` | "
                        f"Target Completion: `{record['target_end_date']}`"
                    )

                    # ONLY Start Processing & Mark as Resolved (NO Reject button)
                    btn_col1, btn_col2 = st.columns(2)
                    with btn_col1:
                        if record["status"] != "in_progress":
                            if st.button(
                                "🛠️ Start Processing",
                                key=f"prog_{record['id']}",
                                use_container_width=True,
                            ):
                                db_mark_as_in_progress(record["id"])
                                st.rerun()
                        else:
                            st.info("🛠️ Currently in progress")
                    with btn_col2:
                        if st.button(
                            "✅ Mark as Resolved",
                            key=f"res_{record['id']}",
                            type="primary",
                            use_container_width=True,
                        ):
                            db_mark_as_resolved(record["id"])
                            st.rerun()

    # -----------------------------------------------------------------
    # TAB 3: LIVE ISSUE MAP
    # -----------------------------------------------------------------
    with staff_tab3:
        st.subheader(f"🗺️ {get_municipality_name(selected_city)} — Live Issue Map")

        f_col1, f_col2 = st.columns(2)
        with f_col1:
            status_option = st.selectbox(
                "Filter by Status:",
                ["Active Issues (Pending / In Progress)", "Resolved Issues", "All Issues"],
            )
        with f_col2:
            dept_filter = st.selectbox(
                "Filter by Department:",
                ["All Departments"] + departments,
            )

        status_key = (
            "active"
            if status_option.startswith("Active")
            else ("resolved" if status_option.startswith("Resolved") else "all")
        )

        map_records = db_get_map_reports(
            city=selected_city,
            status_filter=status_key,
            department=dept_filter,
        )

        st.caption(
            "Pin Colors: 🔴 High Urgency | 🟠 Medium Urgency | 🟢 Low Urgency | 🔵 Resolved"
        )

        center_lat, center_lon = CITY_COORDS[selected_city]
        if len(map_records) > 0:
            avg_lat = sum(r["latitude"] for r in map_records) / len(map_records)
            avg_lon = sum(r["longitude"] for r in map_records) / len(map_records)
            issue_map = folium.Map(location=[avg_lat, avg_lon], zoom_start=13, tiles="OpenStreetMap")
        else:
            issue_map = folium.Map(location=[center_lat, center_lon], zoom_start=12, tiles="OpenStreetMap")

        for r in map_records:
            if r["status"] == "resolved":
                pin_color = "blue"
                icon_name = "check"
            elif r["urgency"] == "red":
                pin_color = "red"
                icon_name = "exclamation-triangle"
            elif r["urgency"] == "yellow":
                pin_color = "orange"
                icon_name = "exclamation-circle"
            else:
                pin_color = "green"
                icon_name = "info-sign"

            safe_dept = html.escape(str(r["department"]))
            safe_loc = html.escape(str(r["location"]))
            safe_desc = html.escape(str(r["description"]))
            safe_status = html.escape(str(r["status"]).replace("_", " ").title())
            res_line = (
                f"<br><b>Resolved In:</b> {format_duration(r.get('resolution_minutes'))}"
                if r["status"] == "resolved"
                else ""
            )

            popup_html = (
                f"<div style='width:240px;font-family:sans-serif;font-size:13px;'>"
                f"<b>Record #{r['id']}</b> ({safe_status})<br>"
                f"<b>Department:</b> {safe_dept}<br>"
                f"<b>Urgency:</b> {str(r['urgency']).upper()}<br>"
                f"<b>Location:</b> {safe_loc}<br>"
                f"<b>Issue:</b> {safe_desc}<br>"
                f"<b>Reports:</b> {r['report_count']}"
                f"{res_line}"
                f"</div>"
            )

            folium.Marker(
                location=[r["latitude"], r["longitude"]],
                popup=folium.Popup(popup_html, max_width=270),
                tooltip=f"#{r['id']} - {r['department']} ({r['urgency'].upper()})",
                icon=folium.Icon(color=pin_color, icon=icon_name),
            ).add_to(issue_map)

        st_folium(
            issue_map,
            height=480,
            use_container_width=True,
            returned_objects=[],
            key=f"staff_map_{selected_city}_{status_key}_{dept_filter}_{len(map_records)}",
        )

        if len(map_records) == 0:
            st.info(f"No geotagged reports match the selected filters in {selected_city}.")
        else:
            st.success(f"Showing **{len(map_records)}** pinned report(s) on the map.")

    # -----------------------------------------------------------------
    # TAB 4: 5-BUSINESS-DAY REPORT, CHARTS & RESOLUTION TIME ANALYTICS
    # -----------------------------------------------------------------
    with staff_tab4:
        st.subheader(f"📊 {get_municipality_name(selected_city)} — Weekly Performance & Resolution Analytics")
        st.caption(
            "Department-based resolution counts, citizen satisfaction scores, and problem resolution "
            "durations over the last 5 business days."
        )

        weekly_rows = db_get_weekly_reports(selected_city)
        resolved_details = db_get_resolved_reports_weekly(selected_city)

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
                    avg_res_min = (
                        float(row["avg_resolution_minutes"])
                        if pd.notna(row["avg_resolution_minutes"])
                        else 0.0
                    )
                else:
                    total_count = 0
                    resolved_count = 0
                    avg_rating = 0.0
                    avg_res_min = 0.0

                summary_rows.append({
                    "Department": dept,
                    "Total Reports": total_count,
                    "Resolved Issues": resolved_count,
                    "Average Rating (Out of 5)": avg_rating,
                    "Avg Resolution (Min)": avg_res_min,
                    "Avg Resolution Label": format_duration(avg_res_min) if avg_res_min > 0 else "-",
                })

            summary_df = pd.DataFrame(summary_rows)

            kpi1, kpi2, kpi3, kpi4 = st.columns(4)
            kpi1.metric("Total Reports (5 Bus. Days)", int(summary_df["Total Reports"].sum()))
            kpi2.metric("Resolved Issues", int(summary_df["Resolved Issues"].sum()))

            if len(resolved_details) > 0:
                overall_res_min = pd.DataFrame(resolved_details)["resolution_minutes"].mean()
                kpi3.metric("Avg Resolution Time", format_duration(overall_res_min))
            else:
                kpi3.metric("Avg Resolution Time", "-")

            rated_only = summary_df[summary_df["Average Rating (Out of 5)"] > 0]
            overall_avg = (
                round(rated_only["Average Rating (Out of 5)"].mean(), 2)
                if len(rated_only) > 0
                else 0.0
            )
            kpi4.metric("Overall Satisfaction", f"{overall_avg} / 5.0")

            st.divider()

            # --- ROW 1: EXISTING PERFORMANCE CHARTS ---
            chart_col1, chart_col2 = st.columns(2)

            with chart_col1:
                st.markdown("#### 1. Resolved Issues by Department")
                fig1 = px.bar(
                    summary_df,
                    x="Department",
                    y=["Total Reports", "Resolved Issues"],
                    barmode="group",
                    labels={"value": "Record Count", "variable": "Status"},
                    color_discrete_sequence=["#94a3b8", "#2563eb"]
                )
                st.plotly_chart(fig1, use_container_width=True)

                if summary_df["Resolved Issues"].sum() > 0:
                    best_dept_row = summary_df.loc[summary_df["Resolved Issues"].idxmax()]
                    st.info(
                        f"📝 **Summary:** Most resolved issues in {selected_city}: "
                        f"**{best_dept_row['Department']}** (**{best_dept_row['Resolved Issues']} resolved**)."
                    )
                else:
                    st.info(f"📝 **Summary:** No resolved issues in {selected_city} over the last 5 business days yet.")

            with chart_col2:
                st.markdown("#### 2. Citizen Satisfaction Score by Department")
                fig2 = px.bar(
                    summary_df,
                    x="Department",
                    y="Average Rating (Out of 5)",
                    text="Average Rating (Out of 5)",
                    range_y=[0, 5.5],
                    color="Department",
                    color_discrete_sequence=["#ef4444", "#f59e0b", "#10b981"]
                )
                fig2.update_traces(textposition="outside")
                st.plotly_chart(fig2, use_container_width=True)

                if len(rated_only) > 0:
                    top_rated_row = rated_only.loc[rated_only["Average Rating (Out of 5)"].idxmax()]
                    st.info(
                        f"📝 **Summary:** Highest satisfaction rating: "
                        f"**{top_rated_row['Department']}** (**{top_rated_row['Average Rating (Out of 5)']} / 5.0**)."
                    )
                else:
                    st.info("📝 **Summary:** No citizen-rated records in the last 5 business days yet.")

            st.divider()

            # --- ROW 2: RESOLUTION TIME ANALYTICS ---
            st.markdown("### ⏱️ Problem Resolution Time Analysis")

            if len(resolved_details) == 0:
                st.info(
                    "No issues have been marked as resolved yet. Once a department resolves a report, "
                    "exact per-problem and per-department resolution durations will appear here."
                )
            else:
                res_df = pd.DataFrame(resolved_details)

                max_min = res_df["resolution_minutes"].max()
                if max_min >= 120:
                    unit_label = "Resolution Time (Hours)"
                    res_df["duration_value"] = (res_df["resolution_minutes"] / 60.0).round(2)
                    summary_df["avg_duration_value"] = (summary_df["Avg Resolution (Min)"] / 60.0).round(2)
                else:
                    unit_label = "Resolution Time (Minutes)"
                    res_df["duration_value"] = res_df["resolution_minutes"].round(1)
                    summary_df["avg_duration_value"] = summary_df["Avg Resolution (Min)"].round(1)

                res_df["duration_text"] = res_df["resolution_minutes"].apply(format_duration)
                res_df["problem_label"] = res_df.apply(
                    lambda r: f"#{r['id']} - {str(r['description'])[:34]}{'...' if len(str(r['description'])) > 34 else ''}",
                    axis=1,
                )

                res_col1, res_col2 = st.columns(2)

                with res_col1:
                    st.markdown("#### 3. Resolution Duration per Resolved Problem")
                    fig3 = px.bar(
                        res_df,
                        x="duration_value",
                        y="problem_label",
                        orientation="h",
                        color="department",
                        text="duration_text",
                        labels={
                            "duration_value": unit_label,
                            "problem_label": "Resolved Problem",
                            "department": "Department",
                        },
                        color_discrete_sequence=["#ef4444", "#f59e0b", "#10b981"],
                    )
                    fig3.update_traces(textposition="outside")
                    fig3.update_layout(yaxis={"categoryorder": "total ascending"})
                    st.plotly_chart(fig3, use_container_width=True)

                with res_col2:
                    st.markdown("#### 4. Average Resolution Time by Department")
                    dept_res_df = summary_df[summary_df["Avg Resolution (Min)"] > 0]
                    fig4 = px.bar(
                        dept_res_df,
                        x="Department",
                        y="avg_duration_value",
                        text="Avg Resolution Label",
                        color="Department",
                        labels={"avg_duration_value": unit_label},
                        color_discrete_sequence=["#ef4444", "#f59e0b", "#10b981"],
                    )
                    fig4.update_traces(textposition="outside")
                    st.plotly_chart(fig4, use_container_width=True)

                    fastest_row = dept_res_df.loc[dept_res_df["Avg Resolution (Min)"].idxmin()]
                    st.info(
                        f"⚡ **Fastest Department:** **{fastest_row['Department']}** resolved issues "
                        f"in an average of **{fastest_row['Avg Resolution Label']}**."
                    )

                with st.expander("📋 View Individual Resolved Problems & Exact Resolution Times"):
                    display_res_df = res_df[[
                        "id", "department", "location", "description",
                        "start_date", "resolution_date", "duration_text", "score"
                    ]].rename(columns={
                        "id": "Record #",
                        "department": "Department",
                        "location": "Location",
                        "description": "Problem",
                        "start_date": "Reported At",
                        "resolution_date": "Resolved At",
                        "duration_text": "Resolved In",
                        "score": "Citizen Rating",
                    })
                    st.dataframe(display_res_df, use_container_width=True, hide_index=True)

            with st.expander("📋 View 5-Business-Day Department Summary Table"):
                st.dataframe(
                    summary_df[[
                        "Department", "Total Reports", "Resolved Issues",
                        "Avg Resolution Label", "Average Rating (Out of 5)"
                    ]].rename(columns={"Avg Resolution Label": "Avg Resolution Time"}),
                    use_container_width=True,
                    hide_index=True,
                )
