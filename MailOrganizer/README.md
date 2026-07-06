# MailOrganizer — Financial Statement Automation Pipeline

A self-contained Python utility that **downloads**, **decrypts**, and **organises** bank and investment PDF statements from Gmail — automatically and with zero manual file-handling.

---

## Overview

Indian banks and brokers send password-protected PDF statements to your inbox. This pipeline handles the full lifecycle:

```
Gmail Inbox
    │
    ▼  download_statements.py
~/Downloads/Statements_Raw/        (tagged + archived in Gmail)
    │
    ▼  decrypt_to_working.py
~/Downloads/Statements_Working/    (plain PDFs, duplicates suppressed)
    │
    ▼  analyze_statements.py       (interactive routing, one-time per new bank)
    │   └─ routing_rules.json
    │
    ▼  organize_statements.py
~/Downloads/Financial_Records/
    ├── Bank_Accounts/HDFC_Savings/2024/
    ├── Credit_Cards/HDFC_Millennia/2025/
    ├── Mutual_Funds/Zerodha/2024/
    └── …
```

Run `run_pipeline.py` to execute stages 1 and 3 end-to-end.

---

## Scripts

| Script | Purpose |
|---|---|
| `download_statements.py` | Phase 1-3: Searches Gmail, downloads PDF attachments in parallel, archives processed emails under a Gmail label, then verifies label removal. |
| `decrypt_to_working.py` | Copies all raw PDFs to a working folder, stripping PDF encryption. Duplicate-aware (SHA-256 comparison). Non-destructive — never touches the source. |
| `analyze_statements.py` | Scans the working folder, groups files by canonical prefix, and interactively lets you map each group to a destination folder. Saves results to `routing_rules.json`. |
| `organize_statements.py` | Reads `routing_rules.json`, decrypts each PDF, and moves it into the correct `Financial_Records/…/YEAR/` sub-folder. |
| `run_pipeline.py` | Orchestrator: runs `download_statements.py` then `organize_statements.py` sequentially. |

---

## Prerequisites

```bash
pip install pypdf tqdm
```

Python ≥ 3.11 recommended (uses `list[...]` type hints without `from __future__`).

---

## Configuration

### 1. Gmail credentials — environment variables

The downloader reads credentials **only from environment variables** — no secrets are hardcoded.

```bash
export GMAIL_ID="you@gmail.com"
export GMAIL_APP_PWD="xxxx xxxx xxxx xxxx"   # 16-char Gmail App Password
```

> **Gmail App Password**: Go to [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords), create a password for "Mail", and use it here. Your real Gmail password will not work — IMAP requires an App Password.

Add the exports to `~/.bashrc` or `~/.zshrc` to make them permanent.

### 2. PDF decryption passwords — `POSSIBLE_PASSWORDS`

Banks typically use personal info as PDF passwords (date-of-birth, PAN number, mobile number, etc.).

`POSSIBLE_PASSWORDS` ships as an **empty list** in both `decrypt_to_working.py` and `organize_statements.py`. **Populate it locally** with the passwords your banks use — and never commit those values to version control.

```python
# ==================== CONFIGURATION ====================
# decrypt_to_working.py  &  organize_statements.py
POSSIBLE_PASSWORDS = [
    "DDMMYYYY",      # date of birth (common bank default)
    "PANNUMBER",     # PAN in uppercase
    "9876543210",    # 10-digit mobile number
    # add more as needed — tried in order until one works
]
```

Passwords are tried **in order**; the first one that successfully decrypts the file is used. Add less-common passwords at the end to keep the common ones fast.

> **Never commit real passwords.** The list is intentionally empty in the repo. Keep your local copy out of git — see the Security Checklist below.

### 3. Sender list — `BANK_SENDERS` in `download_statements.py`

A comprehensive list of known Indian bank / broker email domains is pre-configured. Add or remove entries to match your own inbox:

```python
BANK_SENDERS = [
    "estatement@yourbank.com",
    "@yourbroker.in",
    # ...
]
```

### 4. Gmail target label — `GMAIL_TARGET_LABEL`

```python
GMAIL_TARGET_LABEL = "Processed_Statements"  # created automatically if absent
```

Change to any label name you prefer. The label is created in Gmail on first run.

### 5. Directories

All paths default to `~/Downloads/…` and can be changed near the top of each script:

| Variable | Default | Script |
|---|---|---|
| `DOWNLOAD_DIR` | `~/Downloads/Statements_Raw` | `download_statements.py` |
| `DEFAULT_SOURCE_DIR` | `~/Downloads/Statements_Raw` | `decrypt_to_working.py` |
| `DEFAULT_DEST_DIR` | `~/Downloads/Statements_Working` | `decrypt_to_working.py` |
| `RAW_DIR` | `~/Downloads/Statements_Working` | `analyze_statements.py`, `organize_statements.py` |
| `TARGET_BASE_DIR` | `~/Downloads/Financial_Records` | `organize_statements.py` |

---

## Routing Rules — `routing_rules.json`

> **This is the main file you customise for your own accounts.**

`routing_rules.json` is a plain JSON file that maps a filename key (prefix or substring) to a destination sub-folder under `Financial_Records/`:

```json
{
  "HDFCBANK_4341XXXXXXXXXX20_": "Credit_Cards/HDFC_Millennia",
  "ICICIBANK_Statement_":       "Bank_Accounts/ICICI_Savings",
  "GROWW_":                     "Demat/Groww",
  "PHONEPE_":                   "Apps/PhonePe"
}
```

### How matching works (first match wins, longest key first)

1. **Exact canonical prefix** — the filename stem, stripped of timestamps, is matched against the key.
2. **Case-sensitive substring** — the key is searched as a literal substring anywhere in the filename.
3. **Case-insensitive substring** — same, ignoring case.
4. **Regex** — the key is treated as a `re.search` pattern, so you can write patterns like `ADHOC0+` or `STMT_2[0-9]{3}`.

### Adding a new bank / account

1. Run `analyze_statements.py` after downloading new files — it shows you which filename groups are unrouted.
2. It interactively prompts you to pick a destination from a numbered menu.
3. Your choices are saved to `routing_rules.json` automatically.

Or edit `routing_rules.json` directly:

```json
{
  "NEWBANK_": "Bank_Accounts/NewBank_Savings"
}
```

### Destination folder structure

The `DESTINATIONS` list in `analyze_statements.py` defines all valid folder paths. Edit it to add new categories:

```python
DESTINATIONS = [
    ("Bank_Accounts/MyNewBank_Savings", "MyNewBank — Savings Account"),
    # …
]
```

The format is `StatementType/InstitutionName`. The year sub-folder (e.g. `2025/`) is appended automatically by `organize_statements.py`.

---

## Running the Pipeline

```bash
# Full pipeline (download → organize)
python run_pipeline.py

# Individual stages
python download_statements.py          # download from Gmail only
python decrypt_to_working.py           # decrypt raw → working folder
python analyze_statements.py           # interactive routing setup
python analyze_statements.py --report  # report only, no prompts
python organize_statements.py          # organize working folder → records
```

---

## File Naming Convention

Downloaded files are named:

```
{DOMAIN_TAG}_{original_attachment_name}_{YYYYMMDD_HHMMSS}.pdf
```

Example: `HDFCBANK_Statement_Apr2025_20250501_083012.pdf`

After organisation, files are renamed to:

```
{YYYY-MM}_{YYYYMMDD_HHMMSS}.pdf
```

Example: `2025-04_20250501_083012.pdf`

---

## Parallelism

`download_statements.py` uses a `ThreadPoolExecutor` with `MAX_WORKERS = 5` (configurable). Each worker maintains its own persistent IMAP connection, keeping the total connection count ≤ `MAX_WORKERS`.

---

## Logging

- `download_statements.py` → `~/Downloads/Statements_Raw/pipeline.log` (append mode)
- `decrypt_to_working.py` → timestamped `decrypt_failures_YYYYMMDD_HHMMSS.log` next to the script

---

## Security Checklist Before Committing

- [x] `GMAIL_ID` and `GMAIL_APP_PWD` are read from **environment variables only** — no secrets in source.
- [x] `POSSIBLE_PASSWORDS` ships as an **empty list** in the repo — fill it in locally and keep it out of git.
- [ ] `routing_rules.json` may contain partial account/card numbers — review before pushing to a public repo.

```bash
# Suggested .gitignore additions
MailOrganizer/routing_rules.json
MailOrganizer/__pycache__/
```

If you maintain a personal fork with your passwords filled in, add a pre-commit hook or keep that branch private:

```bash
git update-index --assume-unchanged MailOrganizer/decrypt_to_working.py
git update-index --assume-unchanged MailOrganizer/organize_statements.py
```
