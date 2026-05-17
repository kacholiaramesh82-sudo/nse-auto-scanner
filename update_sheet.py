import gspread
from oauth2client.service_account import ServiceAccountCredentials
import pandas as pd
import requests
import zipfile
import io
from datetime import datetime, timedelta
import os
import json

# =========================
# GOOGLE SHEETS AUTH
# =========================

creds_json = os.environ.get('GCP_CREDENTIALS')

if not creds_json:
    raise Exception("Missing GCP_CREDENTIALS secret")

creds_dict = json.loads(creds_json)

scope = [
    "https://spreadsheets.google.com/feeds",
    "https://www.googleapis.com/auth/drive"
]

creds = ServiceAccountCredentials.from_json_keyfile_dict(
    creds_dict,
    scope
)

client = gspread.authorize(creds)

# =========================
# GOOGLE SHEET CONFIG
# =========================

spreadsheet_id = "1pb0Oqt1DUfVT9Ichy8jQFOeQPq1hxVCHksYJGAVl6Y4"

worksheet = client.open_by_key(
    spreadsheet_id
).worksheet("Top 250 Stocks")

# =========================
# NSE BHAVCOPY FETCHER
# =========================

def fetch_bhavcopy(date_obj):

    date_str = date_obj.strftime("%Y%m%d")

    url = (
        f"https://nsearchives.nseindia.com/content/cm/"
        f"BhavCopy_NSE_CM_0_0_0_{date_str}_F_0000.csv.zip"
    )

    headers = {
        "User-Agent": "Mozilla/5.0"
    }

    try:

        response = requests.get(
            url,
            headers=headers,
            timeout=20
        )

        if response.status_code != 200:
            return None

        with zipfile.ZipFile(io.BytesIO(response.content)) as z:

            csv_filename = z.namelist()[0]

            with z.open(csv_filename) as f:

                df = pd.read_csv(f)

                # Clean column names
                df.columns = [c.strip() for c in df.columns]

                # Detect columns
                sym_col = next(
                    (c for c in ['TckrSymb', 'SYMBOL']
                     if c in df.columns),
                    None
                )

                close_col = next(
                    (c for c in ['ClsPric', 'CLOSE']
                     if c in df.columns),
                    None
                )

                turnover_col = next(
                    (c for c in [
                        'TtlTrfVal',
                        'TtlTrdVal',
                        'TURNOVER'
                    ] if c in df.columns),
                    None
                )

                series_col = next(
                    (c for c in ['SctySrs', 'SERIES']
                     if c in df.columns),
                    None
                )

                if not all([
                    sym_col,
                    close_col,
                    turnover_col
                ]):
                    return None

                # Only EQ stocks
                if series_col:
                    df = df[
                        df[series_col]
                        .astype(str)
                        .str.strip() == 'EQ'
                    ]

                # Remove ETFs etc
                filter_keywords = (
                    'BEES|ETF|GOLD|LIQUID|SILVER'
                )

                df = df[
                    ~df[sym_col]
                    .astype(str)
                    .str.contains(
                        filter_keywords,
                        case=False,
                        na=False
                    )
                ]

                # Convert turnover
                df[turnover_col] = pd.to_numeric(
                    df[turnover_col],
                    errors='coerce'
                )

                # Remove invalid rows
                df = df.dropna(
                    subset=[turnover_col]
                )

                # Optional:
                # Remove low price stocks
                df = df[df[close_col] > 20]

                # Top 250 by turnover
                df_top = df.sort_values(
                    by=turnover_col,
                    ascending=False
                ).head(250)

                return df_top[
                    [sym_col, turnover_col, close_col]
                ].values.tolist()

    except Exception as e:
        print("ERROR:", e)

    return None

# =========================
# EXECUTION LOGIC
# =========================

today = datetime.now()

data = None
fetched_date = ""

# Try last 7 days
for i in range(7):

    test_date = today - timedelta(days=i)

    # Skip weekends
    if test_date.weekday() >= 5:
        continue

    data = fetch_bhavcopy(test_date)

    if data:
        fetched_date = test_date.strftime("%d-%b-%Y")
        break

# =========================
# UPDATE SHEET
# =========================

if data:

    worksheet.batch_clear(['A2:C251'])

    worksheet.update(
        'A2',
        data
    )

    ist_now = (
        datetime.utcnow()
        + timedelta(hours=5, minutes=30)
    ).strftime('%d-%b-%Y %H:%M')

    status = (
        f"Updated: {ist_now} IST | "
        f"Data Date: {fetched_date}"
    )

    worksheet.update(
        'F1',
        [[status]]
    )

    print("SUCCESS")

else:
    print("FAILED: No NSE data found")