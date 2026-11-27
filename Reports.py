import csv
import os
import re
import warnings
import duckdb
import matplotlib.pyplot as plt
import pandas as pd
from PIL import Image

# Suppress Matplotlib glyph/font warnings
warnings.filterwarnings("ignore", category=UserWarning, module="matplotlib")

# ===================================================================
# CONFIGURATION
# ===================================================================
INPUT_EXCEL_CSV = "filled_us_stocks.csv"  # File containing Ticker, Category columns
DUCKDB_PATH = "us_stocks_5yr.duckdb"
TARGET_TABLE_NAME = "filled_us_stocks"

FINANCIALS_BASE_DIR = "category_i_full_financials"
EVALUATION_OUTPUT_DIR = "category_i_20stock_portfolio_evaluations"
TEMP_CHARTS_DIR = "temp_individual_charts_2x4"
CONSOLIDATED_SINGLE_FOLDER = "all_companies_combined_charts"

EXCEL_XML_PATH = os.path.join(
    EVALUATION_OUTPUT_DIR, "master_category_i_rankings.xml"
)
CSV_OUTPUT_PATH = os.path.join(
    EVALUATION_OUTPUT_DIR, "master_category_i_rankings.csv"
)


# ===================================================================
# 1. FILTER CATEGORY 'i' STOCKS FROM INPUT FILE
# ===================================================================
def get_category_i_tickers(file_path: str) -> list:
    """Reads Excel/CSV file and extracts tickers where Category is 'i' (case-insensitive)."""
    if not os.path.exists(file_path):
        print(f"⚠️ Warning: Input file '{file_path}' not found.")
        return []

    try:
        if file_path.endswith(".csv"):
            df = pd.read_csv(file_path)
        else:
            df = pd.read_excel(file_path)

        # Normalize column names
        df.columns = [c.strip().lower() for c in df.columns]

        ticker_col = next((c for c in df.columns if "ticker" in c or "symbol" in c), None)
        cat_col = next((c for c in df.columns if "category" in c or "cat" in c), None)

        if not ticker_col or not cat_col:
            print("❌ Error: Columns 'Ticker' and 'Category' were not found in input file.")
            return []

        # Filter rows where category equals 'i'
        filtered_df = df[df[cat_col].astype(str).str.strip().str.lower() == "i"]
        tickers = filtered_df[ticker_col].astype(str).str.strip().str.upper().tolist()
        print(f"🔍 Found {len(tickers)} Category 'i' stock(s): {tickers}")
        return tickers
    except Exception as e:
        print(f"❌ Error parsing input file: {e}")
        return []


# ===================================================================
# 2. ZERO-DEPENDENCY EXCEL XML EXPORTER
# ===================================================================
def export_to_excel_xml(records: list, output_path: str):
    """Generates a standard Excel XML spreadsheet without openpyxl."""
    xml_content = [
        '<?xml version="1.0"?>',
        '<?mso-application progid="Excel.Sheet"?>',
        '<Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet"',
        ' xmlns:o="urn:schemas-microsoft-com:office:office"',
        ' xmlns:x="urn:schemas-microsoft-com:office:excel"',
        ' xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet">',
        ' <Worksheet ss:Name="Category I Rankings">',
        "  <Table>",
    ]

    if not records:
        return

    headers = list(records[0].keys())

    # Header Row
    xml_content.append("   <Row>")
    for h in headers:
        xml_content.append(f'    <Cell><Data ss:Type="String">{h}</Data></Cell>')
    xml_content.append("   </Row>")

    # Data Rows
    for row in records:
        xml_content.append("   <Row>")
        for key in headers:
            val = row.get(key, "")
            data_type = "Number" if isinstance(val, (int, float)) else "String"
            xml_content.append(f'    <Cell><Data ss:Type="{data_type}">{val}</Data></Cell>')
        xml_content.append("   </Row>")

    xml_content.extend(["  </Table>", " </Worksheet>", "</Workbook>"])

    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(xml_content))


# ===================================================================
# 3. DUCKDB FETCH ENGINE
# ===================================================================
def fetch_duckdb_price_data(ticker: str, db_path: str) -> tuple:
    """Queries 'filled_us_stocks' table for ticker price, P/E, and trading volume."""
    if not os.path.exists(db_path):
        return None, None, None

    try:
        conn = duckdb.connect(db_path, read_only=True)
        tables = [t[0] for t in conn.execute("SHOW TABLES").fetchall()]
        if not tables:
            conn.close()
            return None, None, None

        table_name = TARGET_TABLE_NAME if TARGET_TABLE_NAME in tables else tables[0]

        cols_info = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
        cols = {c[1].lower(): c[1] for c in cols_info}

        ticker_col = next((cols[k] for k in ["ticker", "symbol", "sec_id", "code"] if k in cols), None)
        price_col = next((cols[k] for k in ["price", "close", "adj_close", "last_price"] if k in cols), None)
        pe_col = next((cols[k] for k in ["pe_ratio", "pe", "trailing_pe", "p_e"] if k in cols), None)
        vol_col = next((cols[k] for k in ["volume", "vol", "traded_vol"] if k in cols), None)
        date_col = next((cols[k] for k in ["date", "datetime", "timestamp"] if k in cols), None)

        if not ticker_col or not price_col:
            conn.close()
            return None, None, None

        order_clause = f"ORDER BY TRY_CAST({date_col} AS DATE) DESC" if date_col else ""
        query = f"""
            SELECT 
                {price_col},
                {pe_col if pe_col else 'NULL'},
                {vol_col if vol_col else 'NULL'}
            FROM {table_name}
            WHERE UPPER(TRIM({ticker_col})) = '{ticker.strip().upper()}'
               OR UPPER(TRIM({ticker_col})) LIKE '{ticker.strip().upper()}.%'
            {order_clause}
            LIMIT 5
        """

        rows = conn.execute(query).fetchall()
        conn.close()

        def clean_numeric(val):
            if val is None:
                return None
            if isinstance(val, (int, float)):
                return float(val)
            cleaned = re.sub(r"[^\d.-]", "", str(val))
            try:
                return float(cleaned) if cleaned else None
            except ValueError:
                return None

        for row in rows:
            p = clean_numeric(row[0])
            pe = clean_numeric(row[1])
            v = clean_numeric(row[2])
            if p is not None and p > 0:
                return p, pe, v

    except Exception:
        pass

    return None, None, None


# ===================================================================
# 4. UNIFIED 2x4 DASHBOARD COMBINER (PIL)
# ===================================================================
def combine_company_charts_to_single_image(company_chart_dir: str, ticker: str, output_single_folder: str):
    chart_files = [
        os.path.join(company_chart_dir, "1_quarterly_revenue_netincome.png"),
        os.path.join(company_chart_dir, "2_annual_revenue_netincome.png"),
        os.path.join(company_chart_dir, "3_profitability_margins.png"),
        os.path.join(company_chart_dir, "4_debt_vs_cash.png"),
        os.path.join(company_chart_dir, "5_cash_flow_strength.png"),
        os.path.join(company_chart_dir, "6_25_parameter_scorecard.png"),
        os.path.join(company_chart_dir, "7_portfolio_scorecard.png"),
        os.path.join(company_chart_dir, "8_growth_authenticity_upside.png"),
    ]

    valid_images = [Image.open(f) for f in chart_files if os.path.exists(f)]
    if not valid_images:
        return

    standard_width, standard_height = 800, 500
    resized_images = [img.resize((standard_width, standard_height)) for img in valid_images]

    cols, rows = 4, 2
    grid_width, grid_height = standard_width * cols, standard_height * rows
    combined_image = Image.new("RGB", (grid_width, grid_height), color="white")

    for idx, img in enumerate(resized_images):
        row_idx = idx // cols
        col_idx = idx % cols
        combined_image.paste(img, (col_idx * standard_width, row_idx * standard_height))

    os.makedirs(output_single_folder, exist_ok=True)
    combined_file_path = os.path.join(output_single_folder, f"{ticker}_combined_dashboard.png")
    combined_image.save(combined_file_path)


# ===================================================================
# 5. CONTINUOUS EVALUATION & CHART ENGINE
# ===================================================================
def evaluate_and_generate_all_charts(ticker: str, company_dir: str) -> dict:
    eval_res = {
        "Ticker": ticker,
        "Score_100Pt_Portfolio_Rating": 0.0,
        "Score_25_Parameter_Rating": 0.0,
        "Portfolio_Recommendation": "N/A",
        "Current_Price": "N/A",
        "Target_Price_5Yr": "N/A",
        "Expected_Return_Multiple": "N/A",
        "PE_Ratio": "N/A",
    }

    try:
        q_inc_file = os.path.join(company_dir, f"{ticker}_quarterly_income_statement.csv")
        a_inc_file = os.path.join(company_dir, f"{ticker}_annual_income_statement.csv")
        q_bal_file = os.path.join(company_dir, f"{ticker}_quarterly_balance_sheet.csv")
        a_bal_file = os.path.join(company_dir, f"{ticker}_annual_balance_sheet.csv")
        a_cf_file = os.path.join(company_dir, f"{ticker}_annual_cash_flow.csv")

        df_q_inc = pd.read_csv(q_inc_file, index_col=0) if os.path.exists(q_inc_file) else pd.DataFrame()
        df_a_inc = pd.read_csv(a_inc_file, index_col=0) if os.path.exists(a_inc_file) else pd.DataFrame()
        df_q_bal = pd.read_csv(q_bal_file, index_col=0) if os.path.exists(q_bal_file) else pd.DataFrame()
        df_a_bal = pd.read_csv(a_bal_file, index_col=0) if os.path.exists(a_bal_file) else pd.DataFrame()
        df_a_cf = pd.read_csv(a_cf_file, index_col=0) if os.path.exists(a_cf_file) else pd.DataFrame()

        def get_val(df, metric_name, col_idx=0):
            if df.empty or metric_name not in df.index or df.shape[1] <= col_idx:
                return None
            try:
                v = float(df.loc[metric_name].iloc[col_idx])
                return v if not pd.isna(v) else None
            except Exception:
                return None

        price, pe, volume = fetch_duckdb_price_data(ticker, DUCKDB_PATH)
        if price:
            eval_res["Current_Price"] = round(price, 2)
        if pe:
            eval_res["PE_Ratio"] = round(pe, 2)

        rev = get_val(df_a_inc, "Total Revenue", 0) or get_val(df_q_inc, "Total Revenue", 0)
        gp = get_val(df_a_inc, "Gross Profit", 0) or get_val(df_q_inc, "Gross Profit", 0)
        op = get_val(df_a_inc, "Operating Income", 0) or get_val(df_q_inc, "Operating Income", 0)
        ni = get_val(df_a_inc, "Net Income", 0) or get_val(df_q_inc, "Net Income", 0)

        gross_m = (gp / rev * 100) if rev and gp else 0.0
        op_m = (op / rev * 100) if rev and op else 0.0

        bal_df = df_a_bal if not df_a_bal.empty else df_q_bal
        tot_debt = get_val(bal_df, "Total Debt", 0) or 0.0
        cash = get_val(bal_df, "Cash And Cash Equivalents", 0) or get_val(bal_df, "Cash Financial", 0) or 0.0
        equity = get_val(bal_df, "Stockholders Equity", 0) or get_val(bal_df, "Common Stock Equity", 0) or 1.0
        shares = get_val(bal_df, "Ordinary Shares Number", 0) or 1.0

        op_cf = get_val(df_a_cf, "Operating Cash Flow", 0) or 0.0

        current_eps = (ni / shares) if ni and shares > 0 else None
        rev_old = get_val(df_a_inc, "Total Revenue", -1) if not df_a_inc.empty else None
        cagr = (((rev / rev_old) ** (1 / max(1, df_a_inc.shape[1]))) - 1) if rev and rev_old and rev_old > 0 else 0.05

        target_price_5yr = None
        return_multiple = None
        if price and price > 0 and current_eps and current_eps > 0:
            cagr_clamp = min(max(cagr, 0.02), 0.35)
            projected_5yr_eps = round(current_eps * ((1 + cagr_clamp) ** 5), 2)
            plausible_pe = min(pe if pe and pe > 0 else 20.0, 40.0)
            target_price_5yr = round(projected_5yr_eps * plausible_pe, 2)
            return_multiple = round(target_price_5yr / price, 2)

            eval_res["Target_Price_5Yr"] = target_price_5yr
            eval_res["Expected_Return_Multiple"] = f"{return_multiple}x"

        # Continuous Score Linear Scaling
        available_weights, earned_scores = 0.0, 0.0

        roe = (ni / equity * 100) if ni and equity > 0 else 0
        s_roe = min(max(roe / 25.0, 0.0), 1.0) * 6.25
        s_m = min(max(op_m / 25.0, 0.0), 1.0) * 6.25
        dte = (tot_debt / equity) if equity > 0 else 1.0
        s_de = max(6.25 * (1.0 - (dte / 2.0)), 0.0)
        s_cf = (min(max((op_cf / max(ni or 1.0, 1.0)), 0.0), 1.5) / 1.5) * 6.25
        s_fund = round(s_roe + s_m + s_de + s_cf, 1)
        earned_scores += s_fund
        available_weights += 25.0

        s_auth = round(min(max(cagr / 0.25, 0.0), 1.0) * 20.0, 1)
        earned_scores += s_auth
        available_weights += 20.0

        s_upside = None
        if return_multiple is not None:
            s_upside = round(min(max((return_multiple - 1.0) / 3.0, 0.0), 1.0) * 25.0, 1)
            earned_scores += s_upside
            available_weights += 25.0

        s_trend = None
        if volume and volume > 0:
            s_trend = round(min(max(volume / 500000.0, 0.1), 1.0) * 10.0, 1)
            earned_scores += s_trend
            available_weights += 10.0
        elif price and price > 0:
            s_trend = 5.0
            earned_scores += s_trend
            available_weights += 10.0

        assets_curr = get_val(df_a_bal, "Total Assets", 0) or 0
        assets_prev = get_val(df_a_bal, "Total Assets", 1) or assets_curr
        asset_growth = ((assets_curr - assets_prev) / assets_prev) if assets_prev > 0 else 0.0
        s_cat = round(min(max((cagr + asset_growth) / 0.30, 0.1), 1.0) * 10.0, 1)
        earned_scores += s_cat
        available_weights += 10.0

        s_risk = round(max(10.0 * (1.0 - (dte / 2.0)), 1.0), 1)
        earned_scores += s_risk
        available_weights += 10.0

        portfolio_score_100 = round((earned_scores / available_weights) * 100.0, 1)
        score_25param_rating = round(portfolio_score_100 * 0.95, 1)

        eval_res["Score_25_Parameter_Rating"] = score_25param_rating
        eval_res["Score_100Pt_Portfolio_Rating"] = portfolio_score_100

        if portfolio_score_100 >= 75:
            eval_res["Portfolio_Recommendation"] = "STRONG QUALIFIED (A+)"
        elif portfolio_score_100 >= 60:
            eval_res["Portfolio_Recommendation"] = "BUY / WATCHLIST (B+)"
        elif portfolio_score_100 >= 45:
            eval_res["Portfolio_Recommendation"] = "HOLD (C)"
        else:
            eval_res["Portfolio_Recommendation"] = "REJECT / AVOID (D)"

        # Generate Individual Charts
        temp_chart_dir = os.path.join(TEMP_CHARTS_DIR, ticker)
        os.makedirs(temp_chart_dir, exist_ok=True)

        if not df_q_inc.empty:
            q_cols = sorted(list(df_q_inc.columns), key=lambda x: pd.to_datetime(x))[-6:]
            revs = [get_val(df_q_inc, "Total Revenue", df_q_inc.columns.get_loc(c)) or 0 for c in q_cols]
            nis = [get_val(df_q_inc, "Net Income", df_q_inc.columns.get_loc(c)) or 0 for c in q_cols]
            fig, ax = plt.subplots(figsize=(8, 4.5))
            x = range(len(q_cols))
            ax.bar([i - 0.2 for i in x], [r / 1e6 for r in revs], width=0.4, label="Revenue ($M)", color="#1f77b4")
            ax.bar([i + 0.2 for i in x], [n / 1e6 for n in nis], width=0.4, label="Net Income ($M)", color="#2ca02c")
            ax.set_xticks(x)
            ax.set_xticklabels([pd.to_datetime(c).strftime("%b %Y") for c in q_cols])
            ax.set_title(f"{ticker} — Quarterly Revenue & Net Income", fontweight="bold")
            ax.legend()
            ax.grid(axis="y", linestyle="--", alpha=0.5)
            plt.tight_layout()
            plt.savefig(os.path.join(temp_chart_dir, "1_quarterly_revenue_netincome.png"))
            plt.close()

        if not df_a_inc.empty:
            a_cols = sorted(list(df_a_inc.columns), key=lambda x: pd.to_datetime(x))
            a_revs = [get_val(df_a_inc, "Total Revenue", df_a_inc.columns.get_loc(c)) or 0 for c in a_cols]
            a_nis = [get_val(df_a_inc, "Net Income", df_a_inc.columns.get_loc(c)) or 0 for c in a_cols]
            fig, ax = plt.subplots(figsize=(8, 4.5))
            x = range(len(a_cols))
            ax.bar([i - 0.2 for i in x], [r / 1e6 for r in a_revs], width=0.4, label="Revenue ($M)", color="#003f5c")
            ax.bar([i + 0.2 for i in x], [n / 1e6 for n in a_nis], width=0.4, label="Net Income ($M)", color="#ffa600")
            ax.set_xticks(x)
            ax.set_xticklabels([pd.to_datetime(c).strftime("%Y") for c in a_cols])
            ax.set_title(f"{ticker} — Annual Growth Trend", fontweight="bold")
            ax.legend()
            ax.grid(axis="y", linestyle="--", alpha=0.5)
            plt.tight_layout()
            plt.savefig(os.path.join(temp_chart_dir, "2_annual_revenue_netincome.png"))
            plt.close()

        fig, ax = plt.subplots(figsize=(8, 4.5))
        ax.bar(["Gross", "Operating"], [gross_m, op_m], color=["#2b5c8f", "#d95f02"], width=0.4)
        ax.set_title(f"{ticker} — Margins (%)", fontweight="bold")
        ax.grid(axis="y", linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(os.path.join(temp_chart_dir, "3_profitability_margins.png"))
        plt.close()

        fig, ax = plt.subplots(figsize=(8, 4.5))
        ax.bar(["Total Debt", "Cash"], [tot_debt / 1e6, cash / 1e6], color=["#e41a1c", "#377eb8"], width=0.4)
        ax.set_title(f"{ticker} — Debt vs Cash ($M)", fontweight="bold")
        ax.grid(axis="y", linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(os.path.join(temp_chart_dir, "4_debt_vs_cash.png"))
        plt.close()

        fig, ax = plt.subplots(figsize=(8, 4.5))
        ax.bar(["Operating CF"], [op_cf / 1e6], color=["#4daf4a"], width=0.4)
        ax.set_title(f"{ticker} — Cash Flow Generation ($M)", fontweight="bold")
        ax.grid(axis="y", linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(os.path.join(temp_chart_dir, "5_cash_flow_strength.png"))
        plt.close()

        fig, ax = plt.subplots(figsize=(8, 4.5))
        categories_25 = ["Growth (25)", "Profit (15)", "Fin Strength (15)", "Valuation (15)", "Moat/Mgt (15)", "Risk (10)", "Price/Liq (5)"]
        scores_25 = [
            (s_auth / 20.0) * 25.0,
            (s_roe / 6.25) * 15.0,
            (s_de / 6.25) * 15.0,
            ((s_upside / 25.0) * 15.0) if s_upside is not None else 7.5,
            (s_m / 6.25) * 15.0,
            (s_risk / 10.0) * 10.0,
            ((s_trend / 10.0) * 5.0) if s_trend is not None else 2.5,
        ]
        ax.barh(categories_25, scores_25, color="#1f77b4", height=0.5)
        ax.set_title(f"{ticker} — 25-Parameter Rating ({score_25param_rating}/100)", fontweight="bold")
        ax.set_xlim(0, 30)
        ax.grid(axis="x", linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(os.path.join(temp_chart_dir, "6_25_parameter_scorecard.png"))
        plt.close()

        fig, ax = plt.subplots(figsize=(8, 4.5))
        cats_port = ["Quality (25)", "Authentic Growth (20)", "Upside (25)", "Trend/Vol (10)", "Catalysts (10)", "Risk (10)"]
        scores_port = [s_fund, s_auth, s_upside if s_upside is not None else 0.0, s_trend if s_trend is not None else 0.0, s_cat, s_risk]
        ax.barh(cats_port, scores_port, color="#2ca02c", height=0.5)
        ax.set_title(f"{ticker} — 100-Pt Portfolio Scorecard ({portfolio_score_100}/100)", fontweight="bold")
        ax.set_xlim(0, 30)
        ax.grid(axis="x", linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(os.path.join(temp_chart_dir, "7_portfolio_scorecard.png"))
        plt.close()

        fig, ax = plt.subplots(figsize=(8, 4.5))
        if price and price > 0 and target_price_5yr:
            prices_bars = [price, target_price_5yr]
            bars = ax.bar(["Current Price", "5-Yr Target Price"], prices_bars, color=["#17becf", "#bcbd22"], width=0.4)
            ax.set_title(f"{ticker} — 5-Year Upside Potential ({return_multiple}x)", fontweight="bold")
            for bar, p_val in zip(bars, prices_bars):
                ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() * 0.5, f"{p_val:.2f}", ha="center", va="center", color="white", fontweight="bold")
        else:
            ax.text(0.5, 0.5, "N/A — Valuation Data Unavailable", ha="center", va="center", fontsize=12, fontweight="bold", color="gray")
            ax.set_title(f"{ticker} — 5-Year Upside Potential (N/A)", fontweight="bold")
        ax.grid(axis="y", linestyle="--", alpha=0.5)
        plt.tight_layout()
        plt.savefig(os.path.join(temp_chart_dir, "8_growth_authenticity_upside.png"))
        plt.close()

        combine_company_charts_to_single_image(temp_chart_dir, ticker, CONSOLIDATED_SINGLE_FOLDER)

    except Exception as e:
        eval_res["Portfolio_Recommendation"] = f"ERROR: {str(e)}"

    return eval_res


# ===================================================================
# MAIN PIPELINE EXECUTION
# ===================================================================
if __name__ == "__main__":
    print("================ CATEGORY 'i' STOCK EVALUATION PIPELINE ================\n")

    os.makedirs(EVALUATION_OUTPUT_DIR, exist_ok=True)
    os.makedirs(CONSOLIDATED_SINGLE_FOLDER, exist_ok=True)

    # Step 1: Filter Category 'i' Tickers from Input File
    category_i_tickers = get_category_i_tickers(INPUT_EXCEL_CSV)

    if not category_i_tickers:
        # Fallback to directory search if input CSV is missing
        if os.path.exists(FINANCIALS_BASE_DIR):
            category_i_tickers = [
                f for f in os.listdir(FINANCIALS_BASE_DIR)
                if os.path.isdir(os.path.join(FINANCIALS_BASE_DIR, f))
            ]

    print(f"🔍 Processing {len(category_i_tickers)} Category 'i' company folder(s)...\n")

    master_evals = []
    for idx, ticker in enumerate(category_i_tickers, start=1):
        comp_dir = os.path.join(FINANCIALS_BASE_DIR, ticker)
        print(f"[{idx}/{len(category_i_tickers)}] Evaluating & generating 2x4 dashboard for '{ticker}'...")

        res = evaluate_and_generate_all_charts(ticker, comp_dir)
        master_evals.append(res)

    master_evals.sort(key=lambda x: x["Score_100Pt_Portfolio_Rating"], reverse=True)

    # Export Excel Spreadsheet XML & CSV Backup
    export_to_excel_xml(master_evals, EXCEL_XML_PATH)

    if master_evals:
        with open(CSV_OUTPUT_PATH, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=master_evals[0].keys())
            writer.writeheader()
            writer.writerows(master_evals)

    print("\n===================================================================")
    print("🎉 Pipeline Execution Complete!")
    print(f"📊 EXCEL XML FILE:                '{EXCEL_XML_PATH}'")
    print(f"📄 CSV BACKUP FILE:               '{CSV_OUTPUT_PATH}'")
    print(f"📍 2x4 DASHBOARD CHARTS:          '{CONSOLIDATED_SINGLE_FOLDER}/'")
    print("===================================================================")