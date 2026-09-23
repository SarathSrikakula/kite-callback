import os
import time
import duckdb
import pandas as pd
import requests

API_KEY = "J35wnk4eNZEioisPriHivFBlefFd9dfb"
DB_FILE = "us_stocks_5yr.duckdb"

con = duckdb.connect(DB_FILE)

# Initialize Table
con.execute("""
    CREATE TABLE IF NOT EXISTS daily_stocks (
        ticker VARCHAR,
        date DATE,
        open DOUBLE,
        high DOUBLE,
        low DOUBLE,
        close DOUBLE,
        volume DOUBLE,
        vwap DOUBLE,
        transactions INT,
        PRIMARY KEY (ticker, date)
    )
""")

REQUIRED_COLUMNS = [
    "ticker", "date", "open", "high", "low", "close", "volume", "vwap", "transactions"
]

def fetch_grouped_day(date_str: str) -> pd.DataFrame:
    """Fetches all US stock data for a single date with retries on rate limits."""
    url = (
        f"https://api.massive.com/v2/aggs/grouped/locale/us/market/stocks/{date_str}"
        f"?adjusted=true&apiKey={API_KEY}"
    )

    max_retries = 5
    retry_delay = 12

    for attempt in range(max_retries):
        try:
            resp = requests.get(url)
            if resp.status_code == 429:
                print(f"  ⚠️ Rate limit hit for {date_str}. Waiting {retry_delay}s...")
                time.sleep(retry_delay)
                continue

            data = resp.json()
            if "results" in data and len(data["results"]) > 0:
                df = pd.DataFrame(data["results"])
                df = df.rename(
                    columns={
                        "T": "ticker",
                        "o": "open",
                        "h": "high",
                        "l": "low",
                        "c": "close",
                        "v": "volume",
                        "vw": "vwap",
                        "n": "transactions",
                    }
                )
                df["date"] = pd.to_datetime(date_str).date()

                for col in REQUIRED_COLUMNS:
                    if col not in df.columns:
                        df[col] = None

                return df[REQUIRED_COLUMNS]
            else:
                # Returns empty DataFrame if date is a market holiday
                return pd.DataFrame()

        except Exception as e:
            print(f"  ❌ Error fetching {date_str}: {e}")
            return pd.DataFrame()

    return pd.DataFrame()


def build_5yr_database():
    # 1. Fetch the maximum date currently stored in DuckDB
    max_date_res = con.execute("SELECT MAX(date) FROM daily_stocks").fetchone()[0]

    # Target end date is YESTERDAY to prevent fetching mid-day open market data
    yesterday = pd.Timestamp.now().floor("D") - pd.Timedelta(days=1)

    if max_date_res is not None:
        # Resume fetch starting from the day AFTER the latest recorded date
        start_date = pd.to_datetime(max_date_res) + pd.Timedelta(days=1)
        print(f"📌 Latest date in database: {max_date_res}")
    else:
        # If DB is empty, start 5 years back
        start_date = yesterday - pd.DateOffset(years=5)
        print("📌 Database is empty. Setting start date to 5 years ago.")

    if start_date > yesterday:
        print("✅ Database is already up-to-date with yesterday's market close!")
        con.close()
        return

    # Generate business days range starting AFTER latest recorded date
    date_range = (
        pd.date_range(start=start_date, end=yesterday, freq="B")
        .strftime("%Y-%m-%d")
        .tolist()
    )

    print(f"🚀 Fetching missing data from {start_date.strftime('%Y-%m-%d')} to {yesterday.strftime('%Y-%m-%d')} (~{len(date_range)} days)...")

    try:
        for idx, current_date in enumerate(date_range, 1):
            print(f"[{idx}/{len(date_range)}] Fetching market data for {current_date}...")
            df = fetch_grouped_day(current_date)

            if not df.empty:
                con.execute("""
                    INSERT OR IGNORE INTO daily_stocks 
                    (ticker, date, open, high, low, close, volume, vwap, transactions)
                    SELECT ticker, date, open, high, low, close, volume, vwap, transactions FROM df
                """)
                print(f"  -> Saved {len(df)} records.")
            else:
                print(f"  -> Skipped (Market Holiday / No Data).")

            time.sleep(0.2)

        print("\n✅ Data sync complete!")
    finally:
        con.close()


if __name__ == "__main__":
    build_5yr_database()