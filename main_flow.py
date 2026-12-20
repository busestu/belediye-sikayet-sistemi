

import streamlit as st
import pandas as pd
import plotly.express as px
import database as db
from analyzer_llm import ComplaintAnalyzer

# 1. PAGE CONFIG & TITLE
st.set_page_config(page_title="Belediye Şikayet Sistemi", layout="wide")
st.title("🏙️ Municipal Reports and Process Tracking System")

# Uygulama her açıldığında SQLite tablosunun hazır olduğundan emin ol
db.create_table()

# Arayüz için UI state değişkenleri
if "last_created_info" not in st.session_state:
    st.session_state.last_created_info = None

if "searched_id" not in st.session_state:
    st.session_state.searched_id = ""

# LLM'den dönen İngilizce birim adlarını arayüz/SQL Türkçe birim adlarına eşleştirme
DEPT_MAP = {
    "Sanitation Department": "Temizlik İşleri",
    "Public Works Department": "Fen İşleri",
    "Municipal Police": "Zabıta",
}

@st.cache_resource
def get_analyzer():
    return ComplaintAnalyzer(api_key=st.secrets["GEMINI_API_KEY"])


# =====================================================================
# DATABASE BRIDGE FUNCTIONS (SQLite Entegrasyon Katmanı)
# =====================================================================

def get_municipality_name(city):
    return f"{city} Büyükşehir Belediyesi"


def db_insert_report(city, department, location, description, urgency):
    municipality = get_municipality_name(city)
    return db.add_report(city, municipality, department, location, description, urgency)


def db_get_report_by_id(report_id):
    return db.get_report(report_id)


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


def db_get_weekly_reports(city):
    return db.get_weekly_report(city=city)


# =====================================================================

cities = [
    "Adana", "Ankara", "Antalya", "Aydın", "Balıkesir", "Bursa",
    "Denizli", "Diyarbakır", "Erzurum", "Eskişehir", "Gaziantep",
    "Hatay", "İstanbul", "İzmir", "Kahramanmaraş", "Kayseri",
    "Kocaeli", "Konya", "Malatya", "Manisa", "Mardin", "Mersin",
    "Muğla", "Ordu", "Sakarya", "Samsun", "Şanlıurfa", "Tekirdağ",
    "Trabzon", "Van"
]

departments = ["Zabıta", "Fen İşleri", "Temizlik İşleri"]

# 2. SIDEBAR: USER ROLE SELECTION
st.sidebar.header("Kullanıcı Paneli Seçimi")
user_role = st.sidebar.radio(
    "Sisteme hangi rolde giriş yapıyorsunuz?",
    ["Vatandaş (Bildirim & Sorgulama)", "Belediye Personeli (Yönetim Paneli)"]
)

# =====================================================================
# VIEW 1: CITIZEN INTERFACE (VATANDAŞ EKRANI)
# =====================================================================
if user_role == "Vatandaş (Bildirim & Sorgulama)":
    st.header("📢 Vatandaş Şikayet ve Takip Ekranı")

    citizen_tab1, citizen_tab2 = st.tabs(["Yeni Şikayet Oluştur", "Şikayet Durumu Sorgula & Puanla"])

    # --- TAB 1: NEW COMPLAINT FORM (LLM ENTEGRE) ---
    with citizen_tab1:
        with st.form("new_report_form", clear_on_submit=True):
            st.subheader("Yeni Sorun Bildirimi")

            form_city = st.selectbox("İl (Büyükşehir Belediyesi) Seçin:", cities, index=9)
            form_location = st.text_input(
                "Açık Konum / Adres (Zorunlu):",
                placeholder="Örn: Bağlar Mah. Üniversite Cad. "
            )
            form_description = st.text_area(
                "Sorun Açıklaması:",
                placeholder="Örn: Yolda büyük bir çukur var, araçlar zarar görüyor."
            )
            tab_kamera, tab_galeri = st.tabs(["📷 Kamerayla Çek", "🖼️ Galeriden Yükle"])



            with tab_galeri:
                galeri_foto = st.file_uploader("Galeriden fotoğraf seçin", type=["jpg", "jpeg", "png"])

            with tab_kamera:
                kamera_foto = st.camera_input("Sorunun fotoğrafını çekin")

            # Hangisinden fotoğraf geldiyse onu al
            form_photo = kamera_foto if kamera_foto is not None else galeri_foto

            submitted = st.form_submit_button("Şikayeti Gönder")

            if submitted:
                st.session_state.last_created_info = None

                if not form_location.strip():
                    st.error("❌ Lütfen açık konum / adres alanını doldurun!")
                elif not form_description.strip() and form_photo is None:
                    st.error("❌ Lütfen bir sorun açıklaması yazın veya fotoğraf yükleyin!")
                else:
                    try:
                        with st.spinner("🤖 Yapay zeka bildiriminizi analiz ediyor..."):
                            analyzer =get_analyzer()
                            result = analyzer.analyze(
                                city=form_city,
                                location=form_location.strip(),
                                citizen_message=form_description.strip(),
                                image_source=form_photo,
                            )

                        if not result.is_valid_complaint:
                            reason = result.rejection_reason or "Bildiriminiz belediye hizmetleri ile ilişkili bulunamadı."
                            st.error(f"🚫 Şikayetiniz kabul edilmedi: {reason}")
                        else:
                            mapped_department = DEPT_MAP.get(result.department, "Fen İşleri")
                            mapped_urgency = result.urgency if result.urgency in ("red", "yellow", "green") else "green"

                            sql_id = db_insert_report(
                                city=result.city,
                                department=mapped_department,
                                location=result.location,
                                description=result.description,
                                urgency=mapped_urgency,
                            )
                            st.session_state.last_created_info = {
                                "id": sql_id,
                                "department": mapped_department,
                                "urgency": mapped_urgency,
                                "description": result.description,
                            }
                    except Exception as err:
                        st.error(f"❌ Yapay zeka analizi sırasında bir hata oluştu: {err}")

        if st.session_state.last_created_info is not None:
            info = st.session_state.last_created_info
            st.success("✅ Süreciniz başlatıldı! İlgili birim bilgilendirildi.")
            st.info(
                f"🔑 **Şikayet Takip Numaranız:** `{info['id']}`  \n")

    # --- TAB 2: SEARCH BY ID & RATE ---
    with citizen_tab2:
        st.subheader("Takip Numarası ile Durum Sorgulama")

        col_input, col_btn = st.columns([3, 1])
        with col_input:
            query_input = st.text_input(
                "Şikayet Takip Numaranızı Girin:",
                value=st.session_state.searched_id,
                placeholder="Örn: 1"
            ).strip()
        with col_btn:
            st.write("")
            st.write("")
            search_clicked = st.button("🔍 Sorgula", use_container_width=True)

        if search_clicked:
            st.session_state.searched_id = query_input

        if st.session_state.searched_id:
            if not st.session_state.searched_id.isdigit():
                st.error("❌ Takip numarası sadece rakamlardan oluşmalıdır (Örn: 1, 2, 4).")
            else:
                search_id_int = int(st.session_state.searched_id)
                found_record = db_get_report_by_id(search_id_int)

                if found_record is None:
                    st.error("❌ Girdiğiniz takip numarasına ait bir kayıt bulunamadı. Lütfen numarayı kontrol edin.")
                else:
                    with st.container(border=True):
                        st.markdown(f"### 📋 Kayıt #{found_record['id']} Detayları")
                        st.write(f"**Belediye / Birim:** {found_record['municipality']} - {found_record['department']}")
                        st.write(f"**Konum:** {found_record['location']}")
                        st.write(f"**Açıklama:** {found_record['description']}")
                        st.write(f"**Başvuru Tarihi:** {found_record['start_date']} | **Bildirim Sayısı:** {found_record['report_count']}")

                        st.divider()

                        if found_record["status"] == "pending":
                            st.info("🕒 **Güncel Durum:** Bildiriminiz alındı, ilgili birim tarafından sıraya alındı (Beklemede).")
                        elif found_record["status"] == "in_progress":
                            st.warning("⏳ **Güncel Durum:** İlgili ekip tarafından inceleniyor / işlemde.")
                        elif found_record["status"] == "rejected":
                            st.error("🚫 **Güncel Durum:** Bildiriminiz geçersiz / reddedildi olarak işaretlendi.")
                        elif found_record["status"] == "resolved":
                            st.success("🎉 **Güncel Durum:** Şikayetiniz çözüldü!")

                            if found_record["score"] is None:
                                st.write("Hizmet kalitemizi artırmak için lütfen çözümü 1 ile 5 arasında puanlayın:")
                                score = st.slider(
                                    "Memnuniyet Puanınız:", 1, 5, 5,
                                    key=f"slider_{found_record['id']}"
                                )
                                if st.button("⭐ Puanı Gönder", key=f"rate_btn_{found_record['id']}"):
                                    db_save_rating(found_record["id"], score)
                                    st.rerun()
                            else:
                                st.info(
                                    f"⭐ Bu hizmete **{found_record['score']} / 5** puan verdiniz. Teşekkür ederiz!"
                                )

# =====================================================================
# VIEW 2: MUNICIPALITY STAFF INTERFACE (BELEDİYE PERSONEL PANELİ)
# =====================================================================
else:
    st.header("🏛️ Belediye Birim Yönetim Paneli")

    selected_city = st.selectbox("Please select the city:", cities, index=9)
    st.divider()

    all_tabs = departments + ["📊 Haftalık Rapor & Grafikler"]
    tabs = st.tabs(all_tabs)

    # --- İLK 3 SEKME: BİRİM İŞ LİSTELERİ ---
    for i in range(len(departments)):
        current_department = departments[i]

        with tabs[i]:
            st.subheader(f"{get_municipality_name(selected_city)} - {current_department}")

            filtered_reports = db_get_open_reports(selected_city, current_department)

            if len(filtered_reports) == 0:
                st.success("Bu birimde bekleyen bildiri bulunmuyor.")
            else:
                for record in filtered_reports:
                    with st.container(border=True):
                        overdue_tag = "⚠️ SÜRESİ DOLDU! | " if record["is_overdue"] else ""
                        count_tag = f" (👥 {record['report_count']} bildirim)" if record["report_count"] > 1 else ""
                        header_text = f"{overdue_tag}Kayıt #{record['id']} - Konum: {record['location']}{count_tag}"

                        if record["urgency"] == "red":
                            st.error(f"🔴 {header_text} (Aciliyet: YÜKSEK)")
                        elif record["urgency"] == "yellow":
                            st.warning(f"🟡 {header_text} (Aciliyet: ORTA)")
                        else:
                            st.success(f"🟢 {header_text} (Aciliyet: DÜŞÜK)")

                        st.write(f"**Şikayet:** {record['description']}")
                        st.caption(f"Durum: `{record['status']}` | Hedef Bitiş: `{record['target_end_date']}`")

                        btn_col1, btn_col2, btn_col3 = st.columns(3)
                        with btn_col1:
                            if record["status"] == "pending":
                                if st.button("🛠️ İşleme Al", key=f"prog_{record['id']}"):
                                    db_mark_as_in_progress(record["id"])
                                    st.rerun()
                        with btn_col2:
                            if st.button("✅ Çözüldü Olarak İşaretle", key=f"res_{record['id']}"):
                                db_mark_as_resolved(record["id"])
                                st.rerun()
                        with btn_col3:
                            if st.button("🚫 Reddet", key=f"rej_{record['id']}"):
                                db_reject_report(record["id"])
                                st.rerun()

    # --- 4. SEKME: 5 İŞ GÜNLÜK RAPORLAMA VE PLOTLY GRAFİKLERİ ---
    with tabs[3]:
        st.subheader(f"📊 {get_municipality_name(selected_city)} - Haftalık Birim Performans Raporu")
        st.caption("Son 5 iş günü içerisindeki birim bazlı çözüm sayıları ve vatandaş memnuniyet puanları analizidir.")

        weekly_rows = db_get_weekly_reports(selected_city)

        if len(weekly_rows) == 0:
            st.warning(f"{selected_city} için son 5 iş gününe ait kayıt bulunamadı.")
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
                    "Birim": dept,
                    "Toplam Bildirim": total_count,
                    "Çözülen Sorun": resolved_count,
                    "Ortalama Puan (5 Üzerinden)": avg_rating
                })

            summary_df = pd.DataFrame(summary_rows)

            kpi1, kpi2, kpi3 = st.columns(3)
            kpi1.metric("Toplam Bildirim (5 İş Günü)", int(summary_df["Toplam Bildirim"].sum()))
            kpi2.metric("Çözülen Sorun (5 İş Günü)", int(summary_df["Çözülen Sorun"].sum()))

            rated_only = summary_df[summary_df["Ortalama Puan (5 Üzerinden)"] > 0]
            overall_avg = round(rated_only["Ortalama Puan (5 Üzerinden)"].mean(), 2) if len(rated_only) > 0 else 0.0
            kpi3.metric("Belediye Genel Memnuniyeti", f"{overall_avg} / 5.0")

            st.divider()

            chart_col1, chart_col2 = st.columns(2)

            with chart_col1:
                st.markdown("#### 1. Birim Bazlı Çözülen Sorun Sayısı")
                fig1 = px.bar(
                    summary_df,
                    x="Birim",
                    y=["Toplam Bildirim", "Çözülen Sorun"],
                    barmode="group",
                    labels={"value": "Kayıt Sayısı", "variable": "Durum"},
                    color_discrete_sequence=["#94a3b8", "#2563eb"]
                )
                st.plotly_chart(fig1, use_container_width=True)

                best_dept_row = summary_df.loc[summary_df["Çözülen Sorun"].idxmax()]
                st.info(
                    f"📝 **Grafik Özeti:** Son 5 iş gününde {selected_city} genelinde en fazla sorun çözen birim "
                    f"**{best_dept_row['Çözülen Sorun']} adet** ile **{best_dept_row['Birim']}** olmuştur."
                )

            with chart_col2:
                st.markdown("#### 2. Birim Bazlı Vatandaş Memnuniyet Puanı")
                fig2 = px.bar(
                    summary_df,
                    x="Birim",
                    y="Ortalama Puan (5 Üzerinden)",
                    text="Ortalama Puan (5 Üzerinden)",
                    range_y=[0, 5.5],
                    color="Birim",
                    color_discrete_sequence=["#ef4444", "#f59e0b", "#10b981"]
                )
                fig2.update_traces(textposition="outside")
                st.plotly_chart(fig2, use_container_width=True)

                if len(rated_only) > 0:
                    top_rated_row = rated_only.loc[rated_only["Ortalama Puan (5 Üzerinden)"].idxmax()]
                    st.info(
                        f"📝 **Grafik Özeti:** Vatandaş değerlendirmelerine göre son 5 iş gününün en yüksek memnuniyet "
                        f"oranına sahip birimi **{top_rated_row['Ortalama Puan (5 Üzerinden)']} / 5.0** puan ile "
                        f"**{top_rated_row['Birim']}** birimidir."
                    )
                else:
                    st.info(
                        "📝 **Grafik Özeti:** Son 5 iş gününde henüz vatandaşlar tarafından puanlanmış bir kayıt bulunmamaktadır."
                    )

            with st.expander("📋 Birim Bazlı 5 İş Günlük Özet Tabloyu Görüntüle"):
                st.dataframe(summary_df, use_container_width=True, hide_index=True)
