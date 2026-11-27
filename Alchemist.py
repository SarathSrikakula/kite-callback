import glob
import os
import shutil
import duckdb
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import pandas as pd

# ===================================================================
# CONFIGURATION & TOGGLES
# ===================================================================
DB_FILE = "us_stocks_5yr.duckdb"

# 🎯 ADJUSTABLE SCREENER TIMEFRAME LOOKBACK
# ~252 trading days = 1 year, ~126 trading days = 6 months, ~504 trading days = 2 years
LOOKBACK_TRADING_DAYS = 252
LOOKBACK_LABEL = "1-Year"     # Label used in CSV output name and terminal logs

# 🎯 CHART TIMEFRAME CONSTANTS (ALWAYS 5 YEARS)
CHART_LOOKBACK_DAYS = 1260    # ~1260 trading days = 5 years

# Folder & CSV Export Config
OUTPUT_FOLDER = f"screened_30pct_growth_charts_{LOOKBACK_LABEL.lower()}"
CSV_OUTPUT = f"screened_stocks_{LOOKBACK_LABEL.lower()}.csv"

# 🎯 Fresh Run Controls
OVERWRITE_FOLDER = True  # Wipe output folder and recreate freshly
OVERWRITE_CSV = True     # Overwrite existing CSV output on each run

# Screener Criteria Constants
MIN_PRICE = 0.0
MAX_PRICE = 30.0
MIN_GAIN_PCT = 30.0  # 30% increase


# ===================================================================
# HELPER: Directory & File Management
# ===================================================================
def setup_directories_and_files(
    folder_path: str,
    file_path: str,
    overwrite_folder: bool,
    overwrite_file: bool,
):
    """Handles folder cleanup and CSV output overwrite setup."""
    if overwrite_folder and os.path.exists(folder_path):
        print(f"🧹 Clearing existing chart directory: '{folder_path}'...")
        shutil.rmtree(folder_path)

    os.makedirs(folder_path, exist_ok=True)

    if overwrite_file and os.path.exists(file_path):
        try:
            os.remove(file_path)
            print(f"🗑️ Removed previous output file: '{file_path}'")
        except Exception as e:
            print(f"⚠️ Warning removing existing output file: {e}")


# ===================================================================
# HELPER: Screen Stocks via DuckDB SQL
# ===================================================================
def screen_stocks_from_duckdb(db_file: str, lookback_days: int) -> pd.DataFrame:
    """Queries DuckDB to identify tickers meeting price ($10-$30) and growth criteria over lookback_days."""
    if not os.path.exists(db_file):
        print(f"❌ Error: Database file '{db_file}' not found.")
        return pd.DataFrame()

    con = duckdb.connect(db_file, read_only=True)

    print(f"🔍 Screening stocks in DuckDB (Price: ${MIN_PRICE}-${MAX_PRICE}, {LOOKBACK_LABEL} Growth: ≥ {MIN_GAIN_PCT}%)...")

    # SQL Window functions rank trading days per ticker using lookback_days parameter
    screener_query = f"""
        WITH ranked_stocks AS (
            SELECT 
                ticker,
                date,
                close,
                ROW_NUMBER() OVER (PARTITION BY ticker ORDER BY date DESC) as row_num
            FROM daily_stocks
        ),
        latest_prices AS (
            SELECT ticker, close as latest_price, date as latest_date
            FROM ranked_stocks
            WHERE row_num = 1
        ),
        lookback_prices AS (
            SELECT ticker, close as past_price
            FROM ranked_stocks
            WHERE row_num = {lookback_days}
        )
        SELECT 
            l.ticker AS Ticker,
            l.latest_price AS Current_Price,
            p.past_price AS Past_Price,
            ROUND(((l.latest_price - p.past_price) / p.past_price) * 100, 2) AS Return_Pct
        FROM latest_prices l
        JOIN lookback_prices p ON l.ticker = p.ticker
        WHERE l.latest_price BETWEEN {MIN_PRICE} AND {MAX_PRICE}
          AND ((l.latest_price - p.past_price) / p.past_price) * 100 >= {MIN_GAIN_PCT}
        ORDER BY Return_Pct DESC;
    """

    try:
        df_screened = con.execute(screener_query).df()
        con.close()
        return df_screened
    except Exception as e:
        print(f"❌ DuckDB Query Error: {e}")
        con.close()
        return pd.DataFrame()


# ===================================================================
# HELPER: Fetch 5-Year Historical Data & Generate Chart
# ===================================================================
def plot_and_save_chart(ticker: str, db_file: str, save_dir: str):
    """Queries 5 years (~1260 trading days) of historical prices from DuckDB and exports high-res chart."""
    con = duckdb.connect(db_file, read_only=True)

    query = f"""
        SELECT 
            CAST(date AS VARCHAR) as date_str,
            open AS Open,
            high AS High,
            low AS Low,
            close AS Close,
            volume AS Volume
        FROM daily_stocks
        WHERE ticker = ?
        ORDER BY date DESC
        LIMIT {CHART_LOOKBACK_DAYS}
    """
    df = con.execute(query, [ticker]).df()
    con.close()

    if df.empty:
        return

    df["Date"] = pd.to_datetime(df["date_str"])
    df = df.sort_values("Date").reset_index(drop=True)

    # Plot figure with Price and Volume
    fig, (ax_price, ax_vol) = plt.subplots(
        2,
        1,
        figsize=(12, 6.5),
        gridspec_kw={"height_ratios": [3, 1]},
        sharex=True,
    )

    # Price Line
    ax_price.plot(
        df["Date"],
        df["Close"],
        color="#1f77b4",
        linewidth=1.8,
        label="Daily Close",
    )
    ax_price.set_title(
        f"{ticker} — 5-Year Performance Trend (Price: ${df['Close'].iloc[-1]:.2f})",
        fontsize=14,
        fontweight="bold",
        pad=12,
    )
    ax_price.set_ylabel("Price ($)", fontsize=11)
    ax_price.grid(True, linestyle="--", alpha=0.5)
    ax_price.yaxis.set_major_formatter(mticker.FormatStrFormatter("$%.2f"))

    # Highlight High/Low across the 5-year span
    min_row = df.loc[df["Close"].idxmin()]
    max_row = df.loc[df["Close"].idxmax()]

    ax_price.scatter(
        min_row["Date"], min_row["Close"], color="red", s=40, zorder=5
    )
    ax_price.annotate(
        f"5Yr Low: ${min_row['Close']:.2f}",
        (min_row["Date"], min_row["Close"]),
        textcoords="offset points",
        xytext=(0, -15),
        ha="center",
        fontsize=8,
        bbox=dict(boxstyle="round,pad=0.2", fc="yellow", alpha=0.5),
    )

    ax_price.scatter(
        max_row["Date"], max_row["Close"], color="green", s=40, zorder=5
    )
    ax_price.annotate(
        f"5Yr High: ${max_row['Close']:.2f}",
        (max_row["Date"], max_row["Close"]),
        textcoords="offset points",
        xytext=(0, 10),
        ha="center",
        fontsize=8,
        bbox=dict(boxstyle="round,pad=0.2", fc="lightgreen", alpha=0.5),
    )

    # Volume Subplot
    ax_vol.bar(df["Date"], df["Volume"], color="#7f7f7f", alpha=0.6, width=1)
    ax_vol.set_ylabel("Volume", fontsize=10)
    ax_vol.set_xlabel("Date", fontsize=11)
    ax_vol.grid(True, linestyle="--", alpha=0.3)
    ax_vol.yaxis.set_major_formatter(mticker.EngFormatter())

    plt.tight_layout()

    file_path = os.path.join(save_dir, f"{ticker}_5yr.png")
    plt.savefig(file_path, dpi=150, bbox_inches="tight")
    plt.close(fig)


# ===================================================================
# MAIN WORKFLOW
# ===================================================================
if __name__ == "__main__":
    print(
        "================ SCREENING & CHART GENERATOR PIPELINE ================\n"
    )

    # 1. Setup workspace & clean directory/file
    setup_directories_and_files(
        OUTPUT_FOLDER, CSV_OUTPUT, OVERWRITE_FOLDER, OVERWRITE_CSV
    )

    # 2. Query DuckDB for qualifying stocks based on LOOKBACK_TRADING_DAYS
    df_screened = screen_stocks_from_duckdb(DB_FILE, LOOKBACK_TRADING_DAYS)

    if df_screened.empty:
        print("⚠️ No stocks met the screening criteria. Exiting.")
        exit()

    print(f"✅ Found {len(df_screened)} qualifying stocks!\n")

    # 3. Create CSV Export with Ticker, Is_New
    df_export = pd.DataFrame(
        {"Ticker": df_screened["Ticker"], "Is_New": "Yes"}
    )
    df_export.to_csv(CSV_OUTPUT, index=False)
    print(
        f"📄 Saved fresh CSV file with {len(df_export)} tickers to:"
        f" '{CSV_OUTPUT}'"
    )

    # 4. Generate & Save 5-Year Stock Charts
    print(f"📊 Generating 5-Year charts inside folder: '{OUTPUT_FOLDER}'...\n")

    for idx, ticker in enumerate(df_screened["Ticker"], start=1):
        pct_gain = df_screened.loc[
            df_screened["Ticker"] == ticker, "Return_Pct"
        ].values[0]
        curr_price = df_screened.loc[
            df_screened["Ticker"] == ticker, "Current_Price"
        ].values[0]

        print(
            f"[{idx}/{len(df_screened)}] Plotting 5-Year Chart for '{ticker}' (Price: ${curr_price:.2f} | {LOOKBACK_LABEL} Gain: +{pct_gain:.1f}%)..."
        )
        plot_and_save_chart(ticker, DB_FILE, OUTPUT_FOLDER)

    print("\n===================================================================")
    print(f"🎉 Pipeline Complete!")
    print(f"📍 CSV File Created:   '{CSV_OUTPUT}'")
    print(f"📍 Charts Directory:  '{OUTPUT_FOLDER}'")
    print("===================================================================")