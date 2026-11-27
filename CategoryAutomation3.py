import csv
import os
import tkinter as tk
from tkinter import messagebox, ttk

# ===================================================================
# CONFIGURATION
# ===================================================================
MARKET = "us"  # 'indian' or 'us'
BASE_PROJECT_DIR = r"E:\PycharmProjects\pythonProject"

# Master CSV path based on market selection
if MARKET.lower() == "indian":
    MASTER_CSV = os.path.join(BASE_PROJECT_DIR, "filled_indian_stocks.csv")
else:
    MASTER_CSV = os.path.join(BASE_PROJECT_DIR, "filled_us_stocks.csv")

WEBULL_EXPORT_DIR = os.path.join(BASE_PROJECT_DIR, "webull_watchlists")


class FlexibleWebullExporterApp:

    def __init__(self, root):
        self.root = root
        self.root.title(f"Webull Watchlist Exporter ({MARKET.upper()})")
        self.root.geometry("480x560")
        self.root.resizable(False, False)

        self.categories = [
            "vsu",
            "su",
            "vg",
            "g",
            "i",
            "watchlist",
            "falsepositive",
        ]
        self.checkbox_vars = {}

        # Top controls: Split mode toggle and chunk size entry
        self.split_mode_var = tk.BooleanVar(value=True)
        self.chunk_size_var = tk.StringVar(value="50")

        self._build_ui()

    def _build_ui(self):
        title_lbl = ttk.Label(
            self.root,
            text="Webull Watchlist Exporter",
            font=("Helvetica", 14, "bold"),
        )
        title_lbl.pack(pady=10)

        # 1. TOP CONTROLS: FORMAT OPTION & CHUNK SIZE
        top_frame = ttk.LabelFrame(
            self.root, text=" Export Configuration ", padding=10
        )
        top_frame.pack(fill=tk.X, padx=20, pady=5)

        rb_split = ttk.Radiobutton(
            top_frame,
            text="Split into chunk files:",
            value=True,
            variable=self.split_mode_var,
            command=self.toggle_chunk_input,
        )
        rb_split.grid(row=0, column=0, sticky=tk.W, pady=2)

        self.chunk_entry = ttk.Entry(
            top_frame, textvariable=self.chunk_size_var, width=6
        )
        self.chunk_entry.grid(row=0, column=1, sticky=tk.W, padx=5, pady=2)

        ttk.Label(top_frame, text="tickers/file").grid(
            row=0, column=2, sticky=tk.W, pady=2
        )

        rb_single = ttk.Radiobutton(
            top_frame,
            text="Export ALL tickers into ONE single CSV file",
            value=False,
            variable=self.split_mode_var,
            command=self.toggle_chunk_input,
        )
        rb_single.grid(row=1, column=0, columnspan=3, sticky=tk.W, pady=(5, 2))

        # 2. CATEGORY CHECKBOXES
        cat_frame = ttk.LabelFrame(
            self.root, text=" Categories to Export ", padding=10
        )
        cat_frame.pack(fill=tk.BOTH, expand=True, padx=20, pady=5)

        btn_frame = ttk.Frame(cat_frame)
        btn_frame.pack(fill=tk.X, pady=(0, 5))

        ttk.Button(btn_frame, text="Select All", command=self.select_all).pack(
            side=tk.LEFT, padx=5
        )
        ttk.Button(btn_frame, text="Clear All", command=self.clear_all).pack(
            side=tk.LEFT, padx=5
        )

        for cat in self.categories:
            var = tk.BooleanVar(value=(cat == "i"))  # Default Category 'i' checked
            self.checkbox_vars[cat] = var
            chk = ttk.Checkbutton(
                cat_frame, text=f"Category '{cat.upper()}'", variable=var
            )
            chk.pack(anchor=tk.W, pady=2)

        # 3. GENERATE BUTTON
        gen_btn = ttk.Button(
            self.root,
            text="🚀 Generate Watchlist CSV Files",
            command=self.generate_files,
        )
        gen_btn.pack(side=tk.BOTTOM, fill=tk.X, padx=20, pady=15)

    def toggle_chunk_input(self):
        if self.split_mode_var.get():
            self.chunk_entry.config(state="normal")
        else:
            self.chunk_entry.config(state="disabled")

    def select_all(self):
        for var in self.checkbox_vars.values():
            var.set(True)

    def clear_all(self):
        for var in self.checkbox_vars.values():
            var.set(False)

    def generate_files(self):
        selected_cats = [
            cat for cat, var in self.checkbox_vars.items() if var.get()
        ]

        if not selected_cats:
            messagebox.showwarning(
                "Selection Required",
                "Please select at least one category checkbox.",
            )
            return

        if not os.path.exists(MASTER_CSV):
            messagebox.showerror(
                "File Not Found", f"Master CSV not found at:\n{MASTER_CSV}"
            )
            return

        # Parse chunk size if split mode is active
        chunk_size = 50
        if self.split_mode_var.get():
            try:
                chunk_size = int(self.chunk_size_var.get().strip())
                if chunk_size <= 0:
                    raise ValueError
            except ValueError:
                messagebox.showerror(
                    "Invalid Input",
                    "Please enter a valid positive number for chunk size.",
                )
                return

        # Group tickers by category
        cat_tickers = {cat: [] for cat in selected_cats}

        try:
            with open(MASTER_CSV, mode="r", encoding="utf-8") as f:
                reader = csv.reader(f)
                next(reader, None)  # Skip header
                for row in reader:
                    if len(row) >= 2:
                        t = row[0].strip().upper()
                        c = row[1].strip().lower()
                        if c in cat_tickers:
                            cat_tickers[c].append(t)
        except Exception as e:
            messagebox.showerror("Error", f"Failed to read master CSV:\n{e}")
            return

        os.makedirs(WEBULL_EXPORT_DIR, exist_ok=True)

        # 🧹 CLEAN / DELETE ALL EXISTING EXPORT FILES BEFORE GENERATING NEW ONES
        deleted_count = 0
        if os.path.exists(WEBULL_EXPORT_DIR):
            for filename in os.listdir(WEBULL_EXPORT_DIR):
                if filename.endswith(".csv"):
                    try:
                        os.remove(os.path.join(WEBULL_EXPORT_DIR, filename))
                        deleted_count += 1
                    except Exception:
                        pass

        should_split = self.split_mode_var.get()
        total_files = 0
        summary_lines = []

        for cat, tickers in cat_tickers.items():
            if not tickers:
                continue

            if should_split:
                # MODE 1: Split into chunked files
                created_count = 0
                for i in range(0, len(tickers), chunk_size):
                    chunk = tickers[i : i + chunk_size]
                    created_count += 1
                    total_files += 1
                    filepath = os.path.join(
                        WEBULL_EXPORT_DIR,
                        f"webull_{cat}_part_{created_count}.csv",
                    )

                    with open(
                        filepath, mode="w", newline="", encoding="utf-8"
                    ) as wf:
                        writer = csv.writer(wf)
                        writer.writerow(["Ticker"])
                        for t in chunk:
                            writer.writerow([t])

                summary_lines.append(
                    f"• Category '{cat.upper()}': {len(tickers)} tickers split into {created_count} file(s) ({chunk_size}/file)"
                )

            else:
                # MODE 2: Export ALL tickers to 1 Single CSV per category
                total_files += 1
                filepath = os.path.join(
                    WEBULL_EXPORT_DIR, f"webull_{cat}_ALL.csv"
                )

                with open(
                    filepath, mode="w", newline="", encoding="utf-8"
                ) as wf:
                    writer = csv.writer(wf)
                    writer.writerow(["Ticker"])
                    for t in tickers:
                        writer.writerow([t])

                summary_lines.append(
                    f"• Category '{cat.upper()}': {len(tickers)} tickers saved to 'webull_{cat}_ALL.csv'"
                )

        if not summary_lines:
            messagebox.showinfo(
                "No Matching Stocks",
                "No tickers were found for the selected categories.",
            )
            return

        msg = (
            f"🧹 Cleared {deleted_count} old export file(s).\n"
            f"✅ Successfully exported {total_files} new file(s) to:\n{WEBULL_EXPORT_DIR}\n\n"
            + "\n".join(summary_lines)
        )
        messagebox.showinfo("Export Successful", msg)


if __name__ == "__main__":
    root = tk.Tk()
    app = FlexibleWebullExporterApp(root)
    root.mainloop()