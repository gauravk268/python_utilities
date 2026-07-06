import os
import json
import re
from datetime import datetime
from pypdf import PdfReader, PdfWriter
from tqdm import tqdm

# Import canonical prefix logic from analyze_statements to ensure single source of truth
from analyze_statements import _canonical_prefix, resolve_route

# ==================== CONFIGURATION ====================
# Directory where downloaded raw PDFs land (output of download_statements.py)
RAW_DIR = os.path.expanduser("~/Downloads/Statements_Working")

# Target base directory (standardized financial records structure)
TARGET_BASE_DIR = os.path.expanduser("~/Downloads/Financial_Records")

# List of possible passwords the banks use (tried one-by-one until one works)
POSSIBLE_PASSWORDS = []

# Set to True to delete original raw files from source folder after successful
# decryption or if they already exist in the target folder. Set to False to keep them.
DELETE_SOURCE_ON_SUCCESS = True
# =======================================================


def load_rules() -> dict:
    """Load interactive mapping rules from analyze_statements.py output."""
    rules_file = os.path.join(os.path.dirname(__file__), "routing_rules.json")
    if os.path.isfile(rules_file):
        with open(rules_file, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def extract_yyyy_mm(filename: str, file_path: str) -> str:
    """
    Extract YYYY-MM directly from the trailing email timestamp suffix (_YYYYMMDD_HHMMSS)
    to accurately sort and organize files by their email receipt date.
    Falls back to the file's modification time if no suffix is found.
    """
    ts_match = re.search(r"_(\d{4})(\d{2})\d{2}_\d{6}(?:_\d+)?\.pdf$", filename, re.IGNORECASE)
    if ts_match:
        return f"{ts_match.group(1)}-{ts_match.group(2)}"

    # Fallback to file mtime
    stat = os.stat(file_path)
    return datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m")


def remove_pdf_password(source_path: str, dest_path: str, passwords: list[str]) -> None:
    """
    Attempts to decrypt the PDF using a list of passwords and saves it unencrypted.
    If the file isn't encrypted, it just saves a copy.
    """
    reader = PdfReader(source_path)
    writer = PdfWriter()

    if reader.is_encrypted:
        decrypted = False
        for password in passwords:
            try:
                if reader.decrypt(password) > 0:
                    decrypted = True
                    break
            except Exception:
                continue

        if not decrypted:
            raise PermissionError(f"Failed to decrypt {os.path.basename(source_path)}. Check passwords.")

    # Copy pages to the writer object (stripping encryption metadata)
    for page in reader.pages:
        writer.add_page(page)

    with open(dest_path, "wb") as f:
        writer.write(f)


def process_files() -> None:
    """Scan RAW_DIR, match against routing rules, decrypt and organize files."""
    rules = load_rules()
    if not rules:
        print("No routing rules found in routing_rules.json. Please run analyze_statements.py first.")
        return

    if not os.path.exists(RAW_DIR):
        print(f"Raw directory {RAW_DIR} does not exist.")
        return

    files = [f for f in os.listdir(RAW_DIR) if f.lower().endswith('.pdf')]
    if not files:
        print(f"No PDF files found in raw directory: {RAW_DIR}")
        return

    print(f"Found {len(files)} files to organize.")

    success_count = 0
    already_count = 0
    skipped_count = 0
    failed_count = 0

    for filename in tqdm(sorted(files), desc="Organizing"):
        file_path = os.path.join(RAW_DIR, filename)
        if not os.path.isfile(file_path):
            continue

        stem, _ = os.path.splitext(filename)
        prefix = _canonical_prefix(stem)

        subfolder = resolve_route(filename, prefix, rules)
        if not subfolder:
            skipped_count += 1
            continue

        if subfolder == "_SKIP_":
            # Move to a skipped folder to keep RAW_DIR clean
            target_subfolder = "Skipped"
            inst_name = "Skipped"
        else:
            target_subfolder = subfolder
            parts = subfolder.split('/')
            inst_name = parts[1] if len(parts) >= 2 else subfolder

        # Determine year-month
        yyyy_mm = extract_yyyy_mm(filename, file_path)
        year = yyyy_mm.split("-")[0]

        # Extract email timestamp suffix
        ts_match = re.search(r"_(\d{8}_\d{6}(?:_\d+)?)$", stem)
        ts_suffix = ts_match.group(1) if ts_match else ""

        # Construct target directory path
        target_dir = os.path.join(TARGET_BASE_DIR, target_subfolder, year)
        os.makedirs(target_dir, exist_ok=True)

        if ts_suffix:
            new_filename = f"{yyyy_mm}_{ts_suffix}.pdf"
        else:
            new_filename = f"{yyyy_mm}.pdf"

        target_path = os.path.join(target_dir, new_filename)
        if os.path.exists(target_path):
            tqdm.write(f"[INFO] {new_filename} already in folder.")
            already_count += 1
            if DELETE_SOURCE_ON_SUCCESS:
                try:
                    os.remove(file_path)
                except Exception as e:
                    tqdm.write(f"[ERROR] Failed to delete source file {filename}: {e}")
            continue

        # Decrypt and save to the new location
        try:
            remove_pdf_password(file_path, target_path, POSSIBLE_PASSWORDS)
            success_count += 1
            if DELETE_SOURCE_ON_SUCCESS:
                try:
                    os.remove(file_path)
                except Exception as e:
                    tqdm.write(f"[ERROR] Failed to delete source file {filename}: {e}")
        except Exception as e:
            tqdm.write(f"[ERROR] Failed to process {filename}: {e}")
            failed_count += 1

    print("\nOrganization Summary:")
    print(f"  Successfully organized: {success_count}")
    print(f"  Already organized:      {already_count}")
    print(f"  Skipped (unrouted):     {skipped_count}")
    print(f"  Failed (decryption/IO): {failed_count}")


if __name__ == "__main__":
    print("Starting statement organization and decryption utility...")
    process_files()
    print("\nProcessing complete.")
