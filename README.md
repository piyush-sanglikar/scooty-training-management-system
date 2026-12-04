# Scooty Training Manager

A local Flask + SQLite web app to manage students, fees, payment history and 15-day attendance.

## Run on Windows
1. Install Python 3.10 or newer.
2. Extract this ZIP folder.
3. Open Command Prompt in the extracted `scooty_training_manager` folder.
4. Run:
   ```bash
   py -m venv .venv
   .venv\\Scripts\\activate
   pip install -r requirements.txt
   set ADMIN_PASSWORD=Choose-A-Strong-Password
   set SECRET_KEY=put-a-long-random-secret-here
   py app.py
   ```
5. Open `http://127.0.0.1:5000` in your browser.

If you do not set `ADMIN_PASSWORD`, the initial password is `admin123`. Change it before entering real customer information.

## Data storage and backup
All records are stored in `scooty_training.db` in this folder. Stop the app and copy this file somewhere safe regularly. Use **Export CSV** for a spreadsheet copy of customer/payment totals.

## Important privacy note
This starter app is intended for use on your own trusted computer. It does not publish your data online. Do not store Aadhaar/PAN numbers or scans here; keep only minimal notes such as “verified”. To access it over the internet or share it with staff, add production-grade authentication, HTTPS, backups and access controls first.
