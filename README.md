# ChallanWise — AI Traffic Challan Assistant

A Streamlit prototype that searches a local SQLite sample challan database, displays pending/paid records, explains violations with Groq GPT-OSS 20B, and links users to the official Indian eChallan portal.

## Important
- This is a **demo prototype**. The included vehicle records, dates, offences and amounts are fictional.
- It does **not** retrieve live government challan data.
- Real-data integration requires authorized access to a government/approved provider. Do not scrape the portal or bypass CAPTCHA.
- The app does not collect payment details. It redirects to https://echallan.parivahan.gov.in/.

## Run locally (Windows PowerShell)

```powershell
# 1. Open this project folder in VS Code terminal
python -m venv .venv
.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Optional: configure Groq AI
Copy-Item .env.example .env
# Open .env and paste your key after GROQ_API_KEY=
# Get a key: https://console.groq.com/keys

# 4. Start the app
streamlit run app.py
```

The app still works without a Groq key using built-in explanation templates. With a key, it uses `openai/gpt-oss-20b` through Groq.

## Demo vehicle numbers
- `HR26AB1234`
- `RJ14CD5678`
- `DL8CAF1234`

## Tech stack
Python · Streamlit · SQLite · Pandas · Groq API (GPT-OSS 20B)

## Next steps for a production version
1. Obtain an authorized challan-data API/provider.
2. Add authentication/consent and minimize personal data collection.
3. Verify legal sections and penalty tables against current official sources.
4. Add audit logging, rate limiting, secure secrets management and privacy controls.
5. Keep payment on the official government portal.
