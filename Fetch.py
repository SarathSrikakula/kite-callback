import os
import time
from typing import Optional

import duckdb
import pandas as pd
import requests

# ===================================================================
# CONFIGURATION
# ===================================================================
API_KEY = "J35wnk4eNZEioisPriHivFBlefFd9dfb"
DB_FILE = "us_stocks_5yr.duckdb"
OUTPUT_CSV = "polygon_all_us_stocks_6mo.csv"

# 🎯 DB ONLY FLAG: Set to True to ONLY load data from DuckDB (No Polygon API calls)
DB_ONLY = True


# ===================================================================
# HELPER FUNCTIONS
# ===================================================================
def fetch_duckdb_6mo_data(
    start_date_str: str, db_file: str
) -> tuple[pd.DataFrame, Optional[str]]:
    """Fetches records from DuckDB starting from start_date_str up to MAX(date)."""
    if not os.path.exists(db_file):
        print(f"  ⚠️ Database '{db_file}' not found.")
        return pd.DataFrame(), None

    try:
        con = duckdb.connect(db_file, read_only=True)

        # Get latest recorded date in DuckDB
        max_date_res = con.execute(
            "SELECT MAX(date) FROM daily_stocks"
        ).fetchone()[0]

        if max_date_res is None:
            con.close()
            return pd.DataFrame(), None

        max_date_str = str(max_date_res)

        query = """
            SELECT 
                CAST(date AS VARCHAR) as Date,
                ticker as Ticker,
                open as Open,
                high as High,
                low as Low,
                close as Close,
                volume as Volume
            FROM daily_stocks
            WHERE date >= ? AND date <= ?
            ORDER BY date ASC, ticker ASC
        """

        df = con.execute(query, [start_date_str, max_date_str]).df()
        con.close()

        return df, max_date_str

    except Exception as e:
        print(f"  ⚠️ DuckDB read error: {e}")
        return pd.DataFrame(), None


def fetch_api_grouped_day(date_str: str, api_key: str) -> pd.DataFrame:
    """Fetches market-wide daily aggregate bars for a single date from Polygon API."""
    url = f"https://api.polygon.io/v2/aggs/grouped/locale/us/market/stocks/{date_str}?adjusted=true&apiKey={api_key}"

    try:
        res = requests.get(url)

        if res.status_code == 429:
            print(
                f"  ⚠️ Rate limit hit on {date_str}. Waiting 15 seconds...",
                flush=True,
            )
            time.sleep(15)
            return fetch_api_grouped_day(date_str, api_key)

        data = res.json()

        if data.get("status") == "OK" and "results" in data:
            df_day = pd.DataFrame(data["results"])

            df_day = df_day.rename(
                columns={
                    "T": "Ticker",
                    "o": "Open",
                    "h": "High",
                    "l": "Low",
                    "c": "Close",
                    "v": "Volume",
                }
            )
            df_day["Date"] = date_str

            cols = ["Date", "Ticker", "Open", "High", "Low", "Close", "Volume"]
            return df_day[[c for c in cols if c in df_day.columns]]

        elif "NOT_AUTHORIZED" in str(data) or "MAX_REQUESTS" in str(data):
            print(
                f"  Rate limit error on {date_str}. Waiting 15 seconds...",
                flush=True,
            )
            time.sleep(15)
            return pd.DataFrame()
        else:
            return pd.DataFrame()

    except Exception as e:
        print(f"  Error on {date_str}: {e}", flush=True)
        return pd.DataFrame()


# ===================================================================
# MAIN EXECUTION
# ===================================================================
if __name__ == "__main__":
    start_time = time.time()

    # Define 6-month target range
    end_date = pd.Timestamp.now().floor("D") - pd.Timedelta(days=1)
    start_date = end_date - pd.DateOffset(months=6)

    start_date_str = start_date.strftime("%Y-%m-%d")
    yesterday_str = end_date.strftime("%Y-%m-%d")

    print("================ 6-MONTH STOCK DATA EXTRACTOR ================")
    print(
        f"⚙️ Data Mode: {'DuckDB ONLY (No API Calls)' if DB_ONLY else 'DuckDB + API Fetch'}"
    )
    print(f"📅 Target Range: {start_date_str} to {yesterday_str}\n")

    # 1. Load available historical data from DuckDB
    df_db, max_db_date = fetch_duckdb_6mo_data(start_date_str, DB_FILE)

    all_data = []

    if not df_db.empty:
        all_data.append(df_db)
        print(
            f"✅ Loaded {len(df_db):,} records from DuckDB (Up to {max_db_date})."
        )
    else:
        print("📌 No matching date records found in DuckDB.")

    # 2. Handle API Fetching if DB_ONLY is False
    if not DB_ONLY:
        if max_db_date is not None:
            api_start_date = pd.to_datetime(max_db_date) + pd.Timedelta(days=1)
        else:
            api_start_date = start_date

        if api_start_date <= end_date:
            api_trading_days = pd.date_range(
                start=api_start_date, end=end_date, freq="B"
            )
            print(
                f"\n🚀 Fetching remaining {len(api_trading_days)} day(s) from API "
                f"({api_start_date.strftime('%Y-%m-%d')} to {yesterday_str})..."
            )

            for i, date in enumerate(api_trading_days, start=1):
                date_str = date.strftime("%Y-%m-%d")
                df_day = fetch_api_grouped_day(date_str, API_KEY)

                if not df_day.empty:
                    all_data.append(df_day)
                    print(
                        f"[{i}/{len(api_trading_days)}] {date_str}: Retrieved {len(df_day):,} stocks.",
                        flush=True,
                    )
                else:
                    print(
                        f"[{i}/{len(api_trading_days)}] {date_str}: Market Closed / Holiday / No Data.",
                        flush=True,
                    )

                # Rate limit delay for Polygon free tier (5 calls/min)
                time.sleep(12.5)
        else:
            print("✅ Database is already fully up-to-date with yesterday's close!")
    else:
        if max_db_date:
            print(
                f"🔒 DB_ONLY Mode active. Skipped API calls beyond {max_db_date}."
            )

    # 3. Combine and Export CSV
    if all_data:
        print("\nCombining dataset...", flush=True)
        final_df = pd.concat(all_data, ignore_index=True)
        final_df.to_csv(OUTPUT_CSV, index=False)

        elapsed = (time.time() - start_time) / 60
        print(
            f"\nSUCCESS! Exported {len(final_df):,} total records across "
            f"{final_df['Ticker'].nunique():,} unique stocks in {elapsed:.2f} minutes."
        )
        print(f"📍 Saved file: '{OUTPUT_CSV}'")
    else:
        print("❌ No data retrieved.")