#!/usr/bin/env python3
"""
decrypt_to_working.py
─────────────────────
Scans ~/Downloads/Statements_Raw for all PDF files and creates unencrypted
copies in a dedicated working folder (~/Downloads/Statements_Working).

Files that cannot be decrypted with any known password are NOT copied —
they are recorded in a timestamped log file instead.

This script is intentionally non-destructive: it never modifies or deletes
the source files in Statements_Raw.

Usage:
    python decrypt_to_working.py
    python decrypt_to_working.py --source ~/Downloads/Statements_Raw
    python decrypt_to_working.py --dest ~/Desktop/Working_PDFs
"""

import argparse
import hashlib
import logging
import os
import re
import sys
from datetime import datetime
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from tqdm import tqdm

# ==================== CONFIGURATION ====================
# Source folder containing raw (possibly encrypted) PDFs
DEFAULT_SOURCE_DIR = os.path.expanduser("~/Downloads/Statements_Raw")

# Destination folder where unencrypted copies will be saved
DEFAULT_DEST_DIR = os.path.expanduser("~/Downloads/Statements_Working")

# Passwords to try (in order) when decrypting a PDF
POSSIBLE_PASSWORDS = []

# Directory where the failure log file is written (same folder as this script)
LOG_DIR = os.path.dirname(os.path.abspath(__file__))
# =======================================================


def setup_logging(log_dir: str) -> tuple[logging.Logger, str]:
    """
    Set up a named logger that writes to both the console and a timestamped
    log file in log_dir.  Returns (logger, log_file_path).
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_filename = f"decrypt_failures_{timestamp}.log"
    log_path = os.path.join(log_dir, log_filename)

    logger = logging.getLogger("decrypt_to_working")
    logger.setLevel(logging.DEBUG)

    # File handler — captures everything (DEBUG and above)
    fh = logging.FileHandler(log_path, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(
        logging.Formatter("%(asctime)s  %(levelname)-8s  %(message)s",
                          datefmt="%Y-%m-%d %H:%M:%S")
    )

    # Console handler — only warnings and above (keep tqdm output clean)
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.WARNING)
    ch.setFormatter(logging.Formatter("%(levelname)s  %(message)s"))

    logger.addHandler(fh)
    logger.addHandler(ch)

    return logger, log_path


def decrypt_pdf(source_path: str, dest_path: str, passwords: list[str]) -> str:
    """
    Attempt to open *source_path*, decrypt it with each password in *passwords*,
    and write an unencrypted copy to *dest_path*.

    Returns:
        "ok"          — file copied successfully (was already plain or decrypted)
        "skip_exists" — dest_path already exists; nothing written
        "fail"        — no password worked; dest_path NOT created
    """
    if os.path.exists(dest_path):
        return "skip_exists"

    try:
        reader = PdfReader(source_path)
    except Exception as exc:
        raise RuntimeError(f"Cannot open PDF: {exc}") from exc

    if reader.is_encrypted:
        decrypted = False
        for pwd in passwords:
            try:
                result = reader.decrypt(pwd)
                if result > 0:
                    decrypted = True
                    break
            except Exception:
                continue

        if not decrypted:
            return "fail"

    # Write unencrypted copy
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)

    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    with open(dest_path, "wb") as f:
        writer.write(f)

    return "ok"


def collect_pdfs(source_dir: str) -> list[str]:
    """Return a sorted list of all PDF filenames found directly in source_dir."""
    if not os.path.isdir(source_dir):
        return []
    return sorted(
        f for f in os.listdir(source_dir)
        if f.lower().endswith(".pdf") and
           os.path.isfile(os.path.join(source_dir, f))
    )


_COUNTER_RE = re.compile(r'^(.+)_(\d{1,4})(\.pdf)$', re.IGNORECASE)


def _base_filename(filename: str) -> str | None:
    """
    If *filename* looks like a collision-counter duplicate produced by
    _write_pdf_safe (e.g. ``foo_1.pdf``, ``foo_2.pdf``), return the
    presumed base filename (``foo.pdf``).  Otherwise return None.
    """
    m = _COUNTER_RE.match(filename)
    return f"{m.group(1)}{m.group(3)}" if m else None


def _sha256(path: str) -> str:
    """Return the SHA-256 hex digest of a file's raw bytes."""
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def run(source_dir: str, dest_dir: str) -> None:
    logger, log_path = setup_logging(LOG_DIR)

    print(f"\n{'═' * 68}")
    print("  Decrypt-to-Working Utility")
    print(f"  Source : {source_dir}")
    print(f"  Dest   : {dest_dir}")
    print(f"  Log    : {log_path}")
    print(f"{'═' * 68}\n")

    logger.info("Run started")
    logger.info("Source : %s", source_dir)
    logger.info("Dest   : %s", dest_dir)

    if not os.path.isdir(source_dir):
        print(f"[ERROR] Source directory does not exist: {source_dir}")
        logger.error("Source directory does not exist: %s", source_dir)
        sys.exit(1)

    pdfs = collect_pdfs(source_dir)
    if not pdfs:
        print(f"No PDF files found in: {source_dir}")
        logger.warning("No PDF files found in source directory.")
        return

    print(f"Found {len(pdfs)} PDF file(s) to process.\n")
    logger.info("Found %d PDF file(s) to process.", len(pdfs))

    os.makedirs(dest_dir, exist_ok=True)

    ok_count = 0
    skipped_count = 0
    dupes_count = 0
    failed_files: list[tuple[str, str]] = []   # (filename, reason)

    for filename in tqdm(pdfs, desc="Decrypting", unit="file"):
        source_path = os.path.join(source_dir, filename)
        dest_path = os.path.join(dest_dir, filename)

        # ── Duplicate detection ───────────────────────────────────────────
        # Files like foo_1.pdf / foo_2.pdf are counter-suffix copies created
        # when the same attachment was downloaded more than once.  Compare
        # raw bytes with the base file; skip if content is identical.
        base = _base_filename(filename)
        if base:
            base_source = os.path.join(source_dir, base)
            if os.path.exists(base_source):
                try:
                    if _sha256(source_path) == _sha256(base_source):
                        dupes_count += 1
                        logger.info("DUPE  %s  ==  %s  (skipped)", filename, base)
                        continue          # identical content — do not copy
                    else:
                        logger.debug("DIFF  %s  differs from  %s  (keeping)",
                                     filename, base)
                except Exception as exc:
                    logger.warning("Could not compare %s with %s: %s",
                                   filename, base, exc)
                    # fall through and copy normally if comparison fails

        try:
            result = decrypt_pdf(source_path, dest_path, POSSIBLE_PASSWORDS)
        except RuntimeError as exc:
            reason = str(exc)
            tqdm.write(f"  [FAIL]  {filename}  —  {reason}")
            logger.error("FAIL  %s  |  %s", filename, reason)
            failed_files.append((filename, reason))
            continue

        if result == "ok":
            ok_count += 1
            logger.debug("OK    %s", filename)

        elif result == "skip_exists":
            skipped_count += 1
            logger.debug("EXISTS  %s  (skipped)", filename)

        elif result == "fail":
            reason = "No password worked"
            tqdm.write(f"  [FAIL]  {filename}  —  {reason}")
            logger.warning("FAIL  %s  |  %s", filename, reason)
            failed_files.append((filename, reason))

    # ── Summary ──────────────────────────────────────────────────────────
    print(f"\n{'═' * 68}")
    print("  Summary")
    print(f"{'─' * 68}")
    print(f"  Successfully decrypted : {ok_count}")
    print(f"  Already existed (skip) : {skipped_count}")
    print(f"  Duplicates suppressed  : {dupes_count}")
    print(f"  Failed (see log)       : {len(failed_files)}")
    print(f"{'═' * 68}")

    logger.info("Done — OK: %d  |  Skipped: %d  |  Dupes: %d  |  Failed: %d",
                ok_count, skipped_count, dupes_count, len(failed_files))

    if failed_files:
        print(f"\n  ⚠  {len(failed_files)} file(s) could not be decrypted.")
        print(f"     Details written to:\n     {log_path}\n")

        # Also write a dedicated failure section at the bottom of the log
        logger.warning("─── FAILURE LIST ──────────────────────────────────────────────")
        for fname, reason in failed_files:
            logger.warning("  • %-60s  %s", fname, reason)
        logger.warning("───────────────────────────────────────────────────────────────")
    else:
        print(f"\n  ✓  All files processed successfully. Log: {log_path}\n")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Decrypt PDF statements into a working folder; log failures."
    )
    parser.add_argument(
        "--source", default=DEFAULT_SOURCE_DIR,
        help=f"Source directory of raw PDFs (default: {DEFAULT_SOURCE_DIR})"
    )
    parser.add_argument(
        "--dest", default=DEFAULT_DEST_DIR,
        help=f"Destination directory for unencrypted copies (default: {DEFAULT_DEST_DIR})"
    )
    args = parser.parse_args()

    run(
        source_dir=os.path.expanduser(args.source),
        dest_dir=os.path.expanduser(args.dest),
    )


if __name__ == "__main__":
    main()
