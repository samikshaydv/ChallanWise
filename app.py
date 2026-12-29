import os
import re
import sqlite3
from pathlib import Path
from datetime import datetime, date
from io import BytesIO

import pandas as pd
import streamlit as st

try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None
try:
    from google import genai
except ImportError:
    genai = None

try:
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options as ChromeOptions
except ImportError:
    webdriver = None
    ChromeOptions = None
BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "challans.db"
PAYMENT_URL = "https://echallan.parivahan.gov.in/"
MODEL = "gemini-2.5-flash"

st.set_page_config(page_title="ChallanWise | AI Challan Assistant", page_icon="🚘", layout="wide")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700;800&display=swap');
html, body, [class*="css"] {font-family: 'DM Sans', sans-serif;}
.stApp {background: #0b1220;}
.block-container {padding-top: 2rem; max-width: 1180px;}
.hero {padding: 26px 28px; border: 1px solid #26344d; border-radius: 20px;
background: linear-gradient(120deg,#14233b,#172b43 55%,#1b2940); margin-bottom: 20px;}
.hero h1 {font-size: 2.25rem; color: #f8fafc; margin: 0;}
.hero p {color: #b8c7dc; margin: 8px 0 0 0;}
.metric {background:#121e30; border:1px solid #26344d; padding:18px; border-radius:16px;}
.metric-label {color:#91a4bf; font-size:.82rem;}
.metric-value {color:#f8fafc; font-size:1.8rem; font-weight:800; margin-top:4px;}
.challan {background:#121e30; border:1px solid #26344d; border-radius:16px; padding:18px; margin:10px 0;}
.small-muted {color:#9aabc2; font-size:.85rem;}
div[data-testid="stTextInput"] input {background:#111d2f; color:#f8fafc;}
.stButton button {border-radius:10px; font-weight:700;}
</style>
""", unsafe_allow_html=True)

def get_conn():
    return sqlite3.connect(DB_PATH, check_same_thread=False)

def init_db():
    with get_conn() as conn:
        conn.execute("""
        CREATE TABLE IF NOT EXISTS challans (
            challan_id TEXT PRIMARY KEY,
            vehicle_number TEXT NOT NULL,
            offence TEXT NOT NULL,
            section TEXT,
            challan_date TEXT,
            location TEXT,
            recorded_details TEXT,
            amount INTEGER,
            status TEXT,
            rule_summary TEXT,
            payment_url TEXT
        )
        """)
        count = conn.execute("SELECT COUNT(*) FROM challans").fetchone()[0]
        if count == 0:
            rows = [
                ("CH-HR-10021","HR26AB1234","Overspeeding","Section 183, Motor Vehicles Act","2026-11-12","NH-48, Gurugram","Recorded speed: 85 km/h; posted limit: 60 km/h",1000,"Pending","Driving above the speed limit prescribed for the road or vehicle category may attract a penalty under Section 183. Verify the applicable limit and evidence on the official challan.","https://echallan.parivahan.gov.in/"),
                ("CH-HR-10022","HR26AB1234","Not wearing seat belt","Section 194B, Motor Vehicles Act","2026-11-28","Golf Course Road, Gurugram","Seat belt violation recorded",1000,"Pending","Section 194B concerns failure to wear a seat belt or carrying persons without seat belts, as applicable. Verify the precise allegation and current penalty on the official portal.","https://echallan.parivahan.gov.in/"),
                ("CH-HR-10023","HR26AB1234","Signal violation","Applicable traffic signal rules","2026-12-02","IFFCO Chowk, Gurugram","Red-light violation recorded",500,"Paid","Disobeying a traffic signal can create a collision risk. The exact provision and penalty depend on the recorded offence and applicable local rules.","https://echallan.parivahan.gov.in/"),
                ("CH-RJ-20011","RJ14CD5678","Helmet violation","Section 194D, Motor Vehicles Act","2026-10-19","Tonk Road, Jaipur","Rider helmet violation recorded",1000,"Pending","Section 194D concerns driving or allowing a person to drive a motorcycle without protective headgear as required by law. Verify the exact facts and penalty.","https://echallan.parivahan.gov.in/"),
                ("CH-DL-30001","DL8CAF1234","No parking","Local parking rules","2026-12-05","Connaught Place, New Delhi","Vehicle recorded in a restricted parking area",500,"Pending","Parking restrictions are set by applicable traffic and local rules. Check the location, signage, evidence and issuing authority before paying or disputing.","https://echallan.parivahan.gov.in/")
            ]
            conn.executemany("INSERT INTO challans VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
            conn.commit()

def validate_vehicle(value):
    cleaned = re.sub(r"[\s-]", "", value.upper())
    # Broad Indian private/commercial registration pattern; vanity/special series may differ.
    return cleaned if re.fullmatch(r"[A-Z]{2}\d{1,2}[A-Z]{1,3}\d{1,4}", cleaned) else None

def get_gemini_client():
    """Read Gemini credentials from Streamlit TOML secrets only."""
    if genai is None:
        return None
    try:
        api_key = str(st.secrets.get("GEMINI_API_KEY", "")).strip()
    except Exception:
        api_key = ""
    return genai.Client(api_key=api_key) if api_key else None


def ask_gemini(prompt):
    """Return Gemini text, or None when the service is unavailable."""
    client = get_gemini_client()
    if client is None:
        return None
    response = client.models.generate_content(
        model=MODEL,
        contents=prompt,
    )
    return (response.text or "").strip() or None


def get_explanation(row):
    facts = f"""
Source: Local fictional demo database. These are NOT live government records.
Offence: {row['offence']}
Legal section/reference supplied by database: {row['section']}
Recorded details: {row['recorded_details']}
Rule summary supplied by database: {row['rule_summary']}
Fine shown in demo database: INR {row['amount']}
Status: {row['status']}
"""
    prompt = (
        "You are ChallanWise Gemini AI Guide, an informational Indian traffic-challan assistant. "
        "Explain the supplied record using headings: What it means, Why it matters, What to verify, "
        "Next step. Use only supplied facts. Never invent legal provisions, penalties, evidence, "
        "dates, or outcomes. Explicitly identify this as fictional demo data and say this is not "
        "a legal determination.\n\n" + facts
    )
    try:
        answer = ask_gemini(prompt)
        if answer:
            return answer, "AI explanation · Gemini 2.5 Flash"
    except Exception as exc:
        return fallback_explanation(row) + f"\n\n_Gemini unavailable ({type(exc).__name__}); showing the built-in explanation._", "Built-in explanation · fallback"
    return fallback_explanation(row), "Built-in explanation · configure GEMINI_API_KEY in secrets.toml"



def fallback_explanation(row):
    return (
        f"**What it means**\n\n{row['rule_summary']}\n\n"
        f"**Recorded details**\n\n{row['recorded_details']}\n\n"
        "**What to verify**\n\nCheck the vehicle number, date, location, issuing authority and any photo/video evidence on the official portal. "
        "The amount and status shown here are sample database values, not live government data.\n\n"
        "**Next step**\n\nIf this is a real challan, verify it on the official eChallan portal before paying or disputing it. "
        "This explanation is informational, not a legal determination."
    )


def get_official_explanation(record):
    """Explain only user-entered and user-confirmed details; no independent verification claim."""
    facts = (
        f"Source: Details entered and confirmed by the user after checking the official portal. "
        f"This app has not independently verified the record.\\n"
        f"Vehicle number: {record['vehicle_number']}\\n"
        f"Challan/reference ID: {record['challan_id'] or 'Not supplied'}\\n"
        f"Offence: {record['offence']}\\n"
        f"Legal section/reference: {record['section'] or 'Not supplied'}\\n"
        f"Date: {record['challan_date'] or 'Not supplied'}\\n"
        f"Location: {record['location'] or 'Not supplied'}\\n"
        f"Amount shown: INR {record['amount']}\\n"
        f"Status shown: {record['status']}\\n"
        f"Additional details: {record['recorded_details'] or 'Not supplied'}"
    )
    prompt = (
        "You are ChallanWise Gemini AI Guide, an informational Indian traffic-challan assistant. "
        "Explain the user-provided details using headings: What it means, Why it matters, What to verify, "
        "Next step. Use only the supplied facts. Do not invent legal provisions, penalties, evidence, "
        "dates, or outcomes. If information is missing, say it is not supplied. Do not claim that you "
        "independently verified the record. State that this is informational, not a legal determination.\\n\\n"
        + facts
    )
    try:
        answer = ask_gemini(prompt)
        if answer:
            return answer, "AI explanation · Gemini 2.5 Flash"
    except Exception as exc:
        return (
            "Gemini is currently unavailable. Please verify the details directly on the official portal. "
            "This app has not independently verified the record.\\n\\n"
            f"Service detail: {type(exc).__name__}"
        ), "Built-in explanation · fallback"
    return (
        f"**What it means**\\n\\n{record['offence']}\\n\\n"
        f"**Details supplied**\\n\\nVehicle: {record['vehicle_number']}\\n\\n"
        f"Amount shown: ₹{record['amount']:,}\\n\\nStatus shown: {record['status']}\\n\\n"
        f"Additional details: {record['recorded_details'] or 'None supplied.'}\\n\\n"
        "**What to verify**\\n\\nCheck the vehicle number, challan/reference ID, offence, date, "
        "amount, status and issuing authority directly on the official portal. This app has not "
        "independently verified the record.\\n\\n"
        "**Next step**\\n\\nUse the official portal to verify the record before paying or disputing it. "
        "This explanation is informational, not a legal determination."
    ), "Built-in explanation · configure GEMINI_API_KEY in secrets.toml"


init_db()

with st.sidebar:
    st.markdown("## 🚘 ChallanWise")
    st.caption("AI-powered traffic challan assistant")
    st.divider()
    st.markdown("### Demo vehicles")
    st.code("HR26AB1234\nRJ14CD5678\nDL8CAF1234")
    st.caption("These records are fictional examples for demonstration.")
    st.divider()
    st.markdown("**Data source**")
    st.caption("Local SQLite sample database")
    st.markdown("**AI model**")
    st.caption("Google Gemini · 2.5 Flash")
    st.markdown("[Get a Gemini API key](https://aistudio.google.com/app/apikey)")

st.markdown("""
<div class="hero">
  <h1>🚘 ChallanWise</h1>
  <p>Understand your traffic challans. Know what the violation means. Verify and pay through the official government portal.</p>
</div>
""", unsafe_allow_html=True)

st.warning("DEMO MODE: This app currently searches fictional sample records stored locally. It does not connect to the government challan database. Never treat demo records or amounts as real.")

left, right = st.columns([4,1])
with left:
    vehicle_input = st.text_input("Vehicle registration number", placeholder="e.g. HR26AB1234", max_chars=15)
with right:
    st.write("")
    st.write("")
    search_clicked = st.button("🔍 Check challans", type="primary", use_container_width=True)

if search_clicked:
    normalized = validate_vehicle(vehicle_input)
    if not vehicle_input.strip():
        st.error("Please enter a vehicle registration number.")
    elif not normalized:
        st.error("That format doesn't look right. Example: HR26AB1234")
    else:
        with get_conn() as conn:
            df = pd.read_sql_query(
                "SELECT * FROM challans WHERE vehicle_number = ? ORDER BY challan_date DESC",
                conn, params=(normalized,)
            )
        st.session_state["searched_vehicle"] = normalized
        st.session_state["results"] = df

if "results" in st.session_state:
    df = st.session_state["results"]
    vehicle = st.session_state["searched_vehicle"]
    st.markdown(f"### Results for `{vehicle}`")
    if df.empty:
        st.info("No matching records found in the local demo database. This does not mean the vehicle has no real challans.")
    else:
        pending = df[df["status"].str.lower() == "pending"]
        paid = df[df["status"].str.lower() == "paid"]
        total_pending = int(pending["amount"].sum())
        m1,m2,m3 = st.columns(3)
        for col, label, value in [
            (m1,"TOTAL RECORDS",str(len(df))),
            (m2,"PENDING CHALLANS",str(len(pending))),
            (m3,"PENDING AMOUNT",f"₹{total_pending:,}")
        ]:
            with col:
                st.markdown(f'<div class="metric"><div class="metric-label">{label}</div><div class="metric-value">{value}</div></div>', unsafe_allow_html=True)
        st.write("")
        tab1, tab2 = st.tabs([f"Pending ({len(pending)})", f"Paid ({len(paid)})"])
        with tab1:
            if pending.empty:
                st.success("No pending demo challans for this vehicle.")
            for _, row in pending.iterrows():
                with st.container(border=True):
                    a,b = st.columns([3,1])
                    with a:
                        st.subheader(row["offence"])
                        st.caption(f"{row['challan_id']} · {row['challan_date']} · {row['location']}")
                    with b:
                        st.metric("Fine shown", f"₹{int(row['amount']):,}")
                        st.caption("Sample amount")
                    st.write(f"**Legal reference:** {row['section']}")
                    st.write(f"**Recorded details:** {row['recorded_details']}")
                    with st.expander("✨ Explain this violation with AI", expanded=False):
                        if st.button("Generate explanation", key=f"explain_{row['challan_id']}"):
                            with st.spinner("Preparing explanation..."):
                                explanation, label = get_explanation(row)
                            st.session_state[f"exp_{row['challan_id']}"] = (explanation, label)
                        saved = st.session_state.get(f"exp_{row['challan_id']}")
                        if saved:
                            st.caption(saved[1])
                            st.markdown(saved[0])
                    st.link_button("Verify / pay on official eChallan portal ↗", PAYMENT_URL, use_container_width=True)
        with tab2:
            if paid.empty:
                st.caption("No paid demo challans.")
            else:
                st.dataframe(paid[["challan_id","offence","challan_date","amount","status"]], use_container_width=True, hide_index=True)
        st.caption("All records, dates and amounts in this prototype are fabricated test data. Confirm every real challan directly on the official portal.")


st.divider()
st.markdown("## 🌐 Human-in-the-loop official portal lookup")
st.write(
    "Open the official portal in a visible Chrome window. Complete CAPTCHA and OTP yourself, "
    "then review the records shown by the portal. ChallanWise does not solve CAPTCHA, bypass OTP, "
    "or scrape protected records."
)
portal_col1, portal_col2 = st.columns(2)
with portal_col1:
    if st.button("Open e-Challan portal in Chrome", use_container_width=True, type="primary"):
        if webdriver is None:
            st.error("Selenium is not installed. Run: pip install selenium")
        else:
            try:
                driver = st.session_state.get("challanwise_driver")
                if driver is None:
                    options = ChromeOptions()
                    options.add_argument("--start-maximized")
                    driver = webdriver.Chrome(options=options)
                    st.session_state["challanwise_driver"] = driver
                driver.get(PAYMENT_URL)
                st.session_state["portal_opened"] = "e-Challan"
                st.success("Chrome opened. Complete CAPTCHA/OTP manually in that browser.")
            except Exception as exc:
                st.error(f"Could not open Chrome: {type(exc).__name__}. Check that Google Chrome is installed.")
with portal_col2:
    if st.button("Open VAHAN portal in Chrome", use_container_width=True):
        if webdriver is None:
            st.error("Selenium is not installed. Run: pip install selenium")
        else:
            try:
                driver = st.session_state.get("challanwise_driver")
                if driver is None:
                    options = ChromeOptions()
                    options.add_argument("--start-maximized")
                    driver = webdriver.Chrome(options=options)
                    st.session_state["challanwise_driver"] = driver
                driver.get("https://vahan.parivahan.gov.in/")
                st.session_state["portal_opened"] = "VAHAN"
                st.success("Chrome opened. Complete any required verification manually.")
            except Exception as exc:
                st.error(f"Could not open Chrome: {type(exc).__name__}. Check that Google Chrome is installed.")

if st.session_state.get("portal_opened"):
    st.info(
        f"{st.session_state['portal_opened']} opened in Chrome. After you finish the official "
        "verification, manually enter only the details you are authorized to use in the form below."
    )
if st.button("Close ChallanWise Chrome session"):
    driver = st.session_state.pop("challanwise_driver", None)
    if driver is not None:
        try:
            driver.quit()
        except Exception:
            pass
    st.session_state.pop("portal_opened", None)
    st.success("ChallanWise browser session closed.")

st.divider()
st.markdown("## 🧾 Official challan")
st.write(
    "Use this section for details you have personally checked on the official eChallan portal. "
    "This is user-provided information, not an automatic government lookup."
)
st.info(
    "First verify the challan at the official portal. You can optionally upload its PDF to view "
    "the extracted text, then enter and confirm the details below."
)

uploaded_pdf = st.file_uploader(
    "Optional: upload an official challan PDF",
    type=["pdf"],
    help="The PDF is processed in this app session for text preview. Do not upload documents containing information you do not want to share.",
)

if uploaded_pdf is not None:
    if PdfReader is None:
        st.warning("PDF reading needs the pypdf package. Install it with: pip install pypdf")
    else:
        try:
            reader = PdfReader(BytesIO(uploaded_pdf.getvalue()))
            extracted_pages = [page.extract_text() or "" for page in reader.pages]
            extracted_text = "\n\n".join(extracted_pages).strip()
            if extracted_text:
                with st.expander("Review text extracted from your PDF", expanded=False):
                    st.text_area(
                        "Extracted PDF text (review it and enter the correct values in the form)",
                        value=extracted_text,
                        height=220,
                        disabled=True,
                    )
                    st.caption("PDF text extraction can be incomplete. Check every value against the original document.")
            else:
                st.warning("No selectable text was found. This may be a scanned PDF; enter the details manually.")
        except Exception as exc:
            st.error(f"Could not read this PDF: {type(exc).__name__}. You can still enter the details manually.")

with st.form("official_challan_form"):
    official_vehicle = st.text_input(
        "Vehicle registration number",
        placeholder="e.g. HR26AB1234",
        max_chars=15,
    )
    official_id = st.text_input("Challan / reference ID (optional)")
    official_offence = st.text_input("Offence as shown on the official record")
    official_section = st.text_input("Legal section / rule (optional)")
    official_date = st.date_input("Challan date", value=date.today())
    official_location = st.text_input("Location (optional)")
    official_amount = st.number_input("Amount shown (₹)", min_value=0, step=100)
    official_status = st.selectbox("Status shown on the record", ["Pending", "Paid", "Disputed", "Other"])
    official_details = st.text_area(
        "Additional details from the record (optional)",
        placeholder="For example: recorded details, issuing authority, or evidence description",
    )
    official_confirm = st.checkbox(
        "I have checked these details against the official challan record."
    )
    save_official = st.form_submit_button("Save details for this session", type="primary")

if save_official:
    normalized_official_vehicle = validate_vehicle(official_vehicle)
    if not normalized_official_vehicle:
        st.error("Enter a valid-looking vehicle registration number, for example HR26AB1234.")
    elif not official_offence.strip():
        st.error("Enter the offence exactly as shown on the record.")
    elif official_amount <= 0:
        st.error("Enter the amount shown on the record.")
    elif not official_confirm:
        st.error("Please confirm that you checked these details against the official record.")
    else:
        st.session_state["official_challan_record"] = {
            "vehicle_number": normalized_official_vehicle,
            "challan_id": official_id.strip(),
            "offence": official_offence.strip(),
            "section": official_section.strip(),
            "challan_date": official_date.isoformat(),
            "location": official_location.strip(),
            "amount": int(official_amount),
            "status": official_status,
            "recorded_details": official_details.strip(),
        }
        st.success("Details saved for this app session. They are not added to the demo database.")

if "official_challan_record" in st.session_state:
    record = st.session_state["official_challan_record"]
    st.markdown("### Review your supplied challan")
    st.write(f"**Vehicle:** {record['vehicle_number']}")
    st.write(f"**Challan ID:** {record['challan_id'] or 'Not supplied'}")
    st.write(f"**Offence:** {record['offence']}")
    st.write(f"**Date:** {record['challan_date']}  ·  **Location:** {record['location'] or 'Not supplied'}")
    st.write(f"**Amount:** ₹{record['amount']:,}  ·  **Status:** {record['status']}")
    if record["section"]:
        st.write(f"**Legal section/reference:** {record['section']}")
    if record["recorded_details"]:
        st.write(f"**Additional details:** {record['recorded_details']}")

    if st.button("✨ Explain my challan with AI", key="explain_official_challan"):
        with st.spinner("Preparing explanation..."):
            explanation, explanation_label = get_official_explanation(record)
        st.session_state["official_challan_explanation"] = (explanation, explanation_label)

    saved_official_explanation = st.session_state.get("official_challan_explanation")
    if saved_official_explanation:
        st.caption(saved_official_explanation[1])
        st.markdown(saved_official_explanation[0])

    st.link_button(
        "Verify / pay on official eChallan portal ↗",
        PAYMENT_URL,
        use_container_width=True,
    )
    if st.button("Clear supplied challan from this session", key="clear_official_challan"):
        st.session_state.pop("official_challan_record", None)
        st.session_state.pop("official_challan_explanation", None)
        st.rerun()


st.divider()
with st.expander("How this prototype works"):
    st.markdown("""
    1. The registration number is normalized and format-checked.
    2. The app searches a local SQLite database.
    3. The user can request an AI-generated plain-language explanation.
    4. Selenium opens official portals in visible Chrome; the user completes CAPTCHA/OTP manually. ChallanWise does not solve CAPTCHA or scrape protected records.\n    5. The Official Challan section accepts details the user has verified and supplied; it does not fetch government records.
    5. Optional PDF text preview helps the user read a document; the user must confirm and enter the values.
    6. Payment/verification opens the official eChallan portal; this app never collects payment details.

    **Production requirement:** Replace the demo database with an authorized government or approved data-provider integration. Do not scrape the portal, bypass CAPTCHA, or expose vehicle/challan data without authorization and appropriate consent.
    """)
st.caption("ChallanWise · Human-in-the-loop prototype · Not affiliated with any government department.")
