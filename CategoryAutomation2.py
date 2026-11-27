import csv
import datetime
import os
import shutil
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageDraw, ImageFont, ImageTk

# ===================================================================
# CONFIGURATION
# ===================================================================
# 🎯 CHANGE THIS VARIABLE: 'us' or 'indian'
MARKET = "us"

# Options: 'vsu', 'su', 'vg', 'g', 'i', 'watchlist', 'falsepositive'
SOURCE_CATEGORY = "g"

BASE_PROJECT_DIR = r"E:\PycharmProjects\pythonProject"

# Directories by market selection
if MARKET.lower() == "indian":
    CATEGORY_BASE_DIR = os.path.join(
        BASE_PROJECT_DIR, "weekly_5yr_charts_by_category"
    )
    OUTPUT_FILE = os.path.join(BASE_PROJECT_DIR, "filled_indian_stocks.csv")
else:
    CATEGORY_BASE_DIR = os.path.join(
        BASE_PROJECT_DIR, "weekly_5yr_charts_by_category_usa"
    )
    OUTPUT_FILE = os.path.join(BASE_PROJECT_DIR, "filled_us_stocks.csv")

# Source folder where target charts currently reside
CHARTS_FOLDER = os.path.join(CATEGORY_BASE_DIR, SOURCE_CATEGORY.lower())

# Keyboard mappings
CATEGORIES = {
    "1": "vsu",
    "2": "su",
    "3": "vg",
    "4": "g",
    "8": "i",
    "7": "watchlist",
    "9": "falsepositive",
}

# Categories that maintain historical snapshots
TRACKED_CATEGORIES = {"watchlist": "watchlist1", "falsepositive": "falsepositive1"}


# ===================================================================
# HELPER FUNCTIONS
# ===================================================================
def load_all_existing_data(csv_path: str) -> dict:
    """Reads the CSV file into a dictionary {TICKER: CATEGORY}."""
    data = {}
    if os.path.exists(csv_path):
        try:
            with open(csv_path, mode="r", newline="", encoding="utf-8") as f:
                reader = csv.reader(f)
                next(reader, None)  # Skip header
                for row in reader:
                    if len(row) >= 2:
                        data[row[0].strip().upper()] = row[1].strip().lower()
        except Exception as e:
            print(f"⚠️ Warning reading existing CSV: {e}")
    return data


def add_date_banner_to_image(image_path: Path) -> Image.Image:
    """Opens image, draws today's date banner at top with accurate days elapsed, and returns image object."""
    img = Image.open(image_path).convert("RGB")

    # Get accurate original creation date on Windows, fallback to mtime
    try:
        creation_timestamp = os.path.getctime(image_path)
    except Exception:
        creation_timestamp = os.path.getmtime(image_path)

    moved_date = datetime.datetime.fromtimestamp(creation_timestamp).date()
    today = datetime.date.today()

    # Calculate exact days elapsed
    days_ago = max(0, (today - moved_date).days)

    date_str = today.strftime("%Y-%m-%d")
    label_text = f"HISTORICAL SNAPSHOT  |  MOVED: {date_str}  ({days_ago} DAYS AGO)"

    # Banner height
    banner_height = 60
    new_img = Image.new("RGB", (img.width, img.height + banner_height), (30, 30, 30))
    new_img.paste(img, (0, banner_height))

    draw = ImageDraw.Draw(new_img)

    # Load prominent font
    try:
        font = ImageFont.truetype("arialbd.ttf", 28)
    except IOError:
        try:
            font = ImageFont.truetype("arial.ttf", 28)
        except IOError:
            font = ImageFont.load_default()

    # Center text inside banner
    bbox = draw.textbbox((0, 0), label_text, font=font)
    text_width = bbox[2] - bbox[0]
    text_height = bbox[3] - bbox[1]

    text_x = max(20, (img.width - text_width) // 2)
    text_y = (banner_height - text_height) // 2 - 2

    # Draw bright yellow/gold text
    draw.text((text_x, text_y), label_text, fill=(255, 215, 0), font=font)
    return new_img


def combine_stacked_images(top_img_path: Path, bottom_img_path: Path) -> Image.Image:
    """Stacks historical top image and current bottom image vertically."""
    top_img = add_date_banner_to_image(top_img_path)
    bottom_img = Image.open(bottom_img_path).convert("RGB")

    # Match widths
    target_width = max(top_img.width, bottom_img.width)
    if top_img.width != target_width:
        h = int(top_img.height * (target_width / top_img.width))
        top_img = top_img.resize((target_width, h), Image.Resampling.LANCZOS)
    if bottom_img.width != target_width:
        h = int(bottom_img.height * (target_width / bottom_img.width))
        bottom_img = bottom_img.resize((target_width, h), Image.Resampling.LANCZOS)

    stacked = Image.new(
        "RGB", (target_width, top_img.height + bottom_img.height + 12), (180, 180, 180)
    )
    stacked.paste(top_img, (0, 0))
    stacked.paste(bottom_img, (0, top_img.height + 12))
    return stacked


# ===================================================================
# GUI APPLICATION (CSV UPDATE, MOVER & DELETER)
# ===================================================================
class UpdateAndMoveCategorizer:

    def __init__(self, root):
        self.root = root
        self.root.title(
            f"Update & Move Categorizer | Market: {MARKET.upper()} | Reviewing:"
            f" [{SOURCE_CATEGORY.upper()}]"
        )
        self.root.geometry("1300x850")

        self.base_dir = Path(CHARTS_FOLDER)
        self.image_paths = (
            sorted(list(self.base_dir.rglob("*.png")))
            if self.base_dir.exists()
            else []
        )

        self.all_csv_data = load_all_existing_data(OUTPUT_FILE)

        print(f"📊 Charts Found in '{SOURCE_CATEGORY}': {len(self.image_paths)}")
        print(f"📁 Source Directory: {CHARTS_FOLDER}")

        self.current_index = 0
        self.history = []

        if not self.image_paths:
            print(f"\n🎉 No charts found in category folder '{SOURCE_CATEGORY}'!")
            root.destroy()
            return

        self._build_ui()
        self._bind_keys()
        self._load_current_image()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self):
        self.info_label = ttk.Label(
            self.root, font=("Helvetica", 14, "bold"), anchor="center"
        )
        self.info_label.pack(side=tk.TOP, fill=tk.X, pady=8)

        self.image_label = ttk.Label(self.root)
        self.image_label.pack(expand=True, fill=tk.BOTH, padx=10, pady=5)

        button_frame = ttk.Frame(self.root)
        button_frame.pack(side=tk.BOTTOM, fill=tk.X, pady=10)

        for key, cat_name in CATEGORIES.items():
            btn = ttk.Button(
                button_frame,
                text=f"[{key}] {cat_name.upper()}",
                command=lambda c=cat_name: self.categorize(c),
            )
            btn.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=2)

        ttk.Button(button_frame, text="Skip [5]", command=self.skip).pack(
            side=tk.LEFT, expand=True, fill=tk.X, padx=2
        )
        ttk.Button(button_frame, text="🗑️ Delete (D)", command=self.delete_item).pack(
            side=tk.LEFT, expand=True, fill=tk.X, padx=2
        )
        ttk.Button(button_frame, text="Undo (Z)", command=self.undo).pack(
            side=tk.LEFT, expand=True, fill=tk.X, padx=2
        )
        ttk.Button(
            button_frame, text="💾 Save & Exit", command=self._on_close
        ).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=2)

    def _bind_keys(self):
        for key, cat_name in CATEGORIES.items():
            self.root.bind(key.lower(), lambda event, c=cat_name: self.categorize(c))
            self.root.bind(key.upper(), lambda event, c=cat_name: self.categorize(c))
            if key.isdigit():
                self.root.bind(f"<KP_{key}>", lambda event, c=cat_name: self.categorize(c))

        self.root.bind("5", lambda event: self.skip())
        self.root.bind("<KP_5>", lambda event: self.skip())

        self.root.bind("<Delete>", lambda event: self.delete_item())
        self.root.bind("d", lambda event: self.delete_item())
        self.root.bind("D", lambda event: self.delete_item())

        self.root.bind("z", lambda event: self.undo())
        self.root.bind("Z", lambda event: self.undo())

        self.root.bind("<Escape>", lambda event: self._on_close())

    def _get_current_ticker(self) -> str:
        filename = self.image_paths[self.current_index].name
        return filename.split("_")[0].upper()

    def _load_current_image(self):
        if self.current_index >= len(self.image_paths):
            self.info_label.config(text="🎉 All charts reviewed! Click 'Save & Exit'.")
            self.image_label.config(image="")
            return

        ticker = self._get_current_ticker()
        total = len(self.image_paths)
        current_path = self.image_paths[self.current_index]

        self.info_label.config(
            text=f"[{MARKET.upper()}] Updating [{SOURCE_CATEGORY.upper()}] | Queue: [{self.current_index + 1}/{total}]"
                 f"  |  Ticker: {ticker}"
        )

        backup_folder_name = TRACKED_CATEGORIES.get(SOURCE_CATEGORY.lower())
        historical_path = None
        if backup_folder_name:
            historical_path = Path(CATEGORY_BASE_DIR) / backup_folder_name / current_path.name

        if historical_path and historical_path.exists():
            image = combine_stacked_images(historical_path, current_path)
        else:
            image = Image.open(current_path)

        image.thumbnail((1250, 720), Image.Resampling.LANCZOS)
        self.tk_image = ImageTk.PhotoImage(image)
        self.image_label.config(image=self.tk_image)

    def categorize(self, target_category: str):
        if self.current_index >= len(self.image_paths):
            return

        src_path = self.image_paths[self.current_index]
        ticker = self._get_current_ticker()
        old_category = self.all_csv_data.get(ticker, SOURCE_CATEGORY)

        target_dir = os.path.join(CATEGORY_BASE_DIR, target_category.lower())
        os.makedirs(target_dir, exist_ok=True)
        dest_path = os.path.join(target_dir, src_path.name)

        history_backup_deleted = None

        if SOURCE_CATEGORY.lower() in TRACKED_CATEGORIES and target_category.lower() not in TRACKED_CATEGORIES:
            backup_folder = TRACKED_CATEGORIES[SOURCE_CATEGORY.lower()]
            hist_file = Path(CATEGORY_BASE_DIR) / backup_folder / src_path.name
            if hist_file.exists():
                with open(hist_file, "rb") as f:
                    history_backup_deleted = (hist_file, f.read())
                os.remove(hist_file)

        history_backup_created = None
        if target_category.lower() in TRACKED_CATEGORIES:
            backup_folder = TRACKED_CATEGORIES[target_category.lower()]
            backup_dir = os.path.join(CATEGORY_BASE_DIR, backup_folder)
            os.makedirs(backup_dir, exist_ok=True)
            backup_path = os.path.join(backup_dir, src_path.name)
            shutil.copy2(str(src_path), backup_path)
            history_backup_created = backup_path

        self.all_csv_data[ticker] = target_category
        if str(src_path) != str(dest_path):
            shutil.move(str(src_path), str(dest_path))

        self.history.append((
            "categorize",
            ticker,
            src_path,
            dest_path,
            old_category,
            target_category,
            history_backup_created,
            history_backup_deleted,
        ))

        self.current_index += 1
        self._load_current_image()

    def delete_item(self):
        if self.current_index >= len(self.image_paths):
            return

        src_path = self.image_paths[self.current_index]
        ticker = self._get_current_ticker()
        old_category = self.all_csv_data.get(ticker, SOURCE_CATEGORY)

        with open(src_path, "rb") as f:
            file_bytes = f.read()

        if os.path.exists(src_path):
            os.remove(src_path)

        history_backup_deleted = None
        if SOURCE_CATEGORY.lower() in TRACKED_CATEGORIES:
            backup_folder = TRACKED_CATEGORIES[SOURCE_CATEGORY.lower()]
            hist_file = Path(CATEGORY_BASE_DIR) / backup_folder / src_path.name
            if hist_file.exists():
                with open(hist_file, "rb") as f:
                    history_backup_deleted = (hist_file, f.read())
                os.remove(hist_file)

        if ticker in self.all_csv_data:
            del self.all_csv_data[ticker]

        self.history.append((
            "delete",
            ticker,
            src_path,
            old_category,
            file_bytes,
            history_backup_deleted,
        ))

        self.current_index += 1
        self._load_current_image()

    def skip(self):
        if self.current_index < len(self.image_paths):
            ticker = self._get_current_ticker()
            self.history.append(("skip", ticker))

            self.current_index += 1
            self._load_current_image()

    def undo(self):
        if not self.history:
            return

        last_action = self.history.pop()
        action_type = last_action[0]

        if action_type == "categorize":
            _, ticker, src_path, dest_path, old_category, _, created_backup, deleted_backup = last_action

            if os.path.exists(dest_path):
                shutil.move(str(dest_path), str(src_path))

            if created_backup and os.path.exists(created_backup):
                os.remove(created_backup)

            if deleted_backup:
                path, data = deleted_backup
                with open(path, "wb") as f:
                    f.write(data)

            self.all_csv_data[ticker] = old_category

        elif action_type == "delete":
            _, ticker, src_path, old_category, file_bytes, deleted_backup = last_action

            with open(src_path, "wb") as f:
                f.write(file_bytes)

            if deleted_backup:
                path, data = deleted_backup
                with open(path, "wb") as f:
                    f.write(data)

            self.all_csv_data[ticker] = old_category

        self.current_index = max(0, self.current_index - 1)
        self._load_current_image()

    def _on_close(self):
        if self.all_csv_data:
            with open(OUTPUT_FILE, mode="w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["Ticker", "Category"])
                for ticker, category in self.all_csv_data.items():
                    writer.writerow([ticker, category])

            moved_count = sum(1 for action in self.history if action[0] == "categorize")
            deleted_count = sum(1 for action in self.history if action[0] == "delete")

            print(f"\n✅ Updated CSV written to: '{OUTPUT_FILE}'")
            print(f"📦 Total Files Moved: {moved_count}")
            print(f"🗑️ Total Files Deleted: {deleted_count}")

        self.root.destroy()


# ===================================================================
# EXECUTION
# ===================================================================
if __name__ == "__main__":
    root = tk.Tk()
    app = UpdateAndMoveCategorizer(root)
    root.mainloop()