#!/usr/bin/env python3
"""
analyze_statements.py
─────────────────────
Scans ~/Downloads/Statements_Raw, groups PDFs by their canonical filename
prefix (stripping trailing timestamps / numeric IDs), prints a report, and
interactively lets you assign each group to a Financial_Records sub-folder.

Routing rules are saved to routing_rules.json so organize_statements.py
can read them instead of using hardcoded ROUTING_RULES.

Usage:
    python analyze_statements.py          # full interactive mode
    python analyze_statements.py --report # report only, no prompts
"""

import argparse
import json
import os
import re
from collections import defaultdict

# ==================== CONFIGURATION ====================
RAW_DIR     = os.path.expanduser("~/Downloads/Statements_Working")
RECORDS_DIR = os.path.expanduser("~/Downloads/Financial_Records")
RULES_FILE  = os.path.join(os.path.dirname(__file__), "routing_rules.json")

# These token values appear as FILE PREFIXES, not as the primary account ID.
# When one of these is the first underscore-delimited token we skip it and
# look at the next one to find the real client/account identifier.
_SKIP_TOKENS = frozenset({
    'RL', 'CN', 'OT', 'STT', 'LDWK', 'DN', 'CML', 'DIB', 'AOF',
    'DPBT', 'WLDP', 'DPTH', 'AUEPP', 'AGTS', 'DAILY', 'CONTRACT',
    'NOTE', 'MARGIN', 'STATEMENT', 'MONTHLY', 'LEDGER', 'REVISED',
    'FY', 'TCHS', 'ANNEXURE', 'HKGPK2766C',
})

# Destination menu shown during interactive routing.
# Structure: <StatementType>/<BrandName_Identifier>
# Year/ is appended automatically by organize_statements.py at file-move time.
DESTINATIONS = [
    # ── Bank Accounts ─────────────────────────────────────────────────────
    ("Bank_Accounts/HDFC_Savings",          "HDFC — Savings Account"),
    ("Bank_Accounts/HDFC_Salary",           "HDFC — Salary Account"),
    ("Bank_Accounts/ICICI_Salary",          "ICICI — Salary Account"),
    ("Bank_Accounts/ICICI_Savings",         "ICICI — Savings Account"),
    ("Bank_Accounts/BOB_Savings",           "BOB — Savings Account"),
    ("Bank_Accounts/Federal_Savings",       "Federal — Savings Account"),
    ("Bank_Accounts/Jupiter_Savings",       "Jupiter — Federal Bank Savings"),
    ("Bank_Accounts/IndusInd_Savings",      "IndusInd — Savings Account"),
    ("Bank_Accounts/SBI_Savings",           "SBI — Savings Account"),
    ("Bank_Accounts/Axis_Savings",          "Axis — Savings Account"),
    ("Bank_Accounts/Kotak_Savings",         "Kotak — Savings Account"),
    ("Bank_Accounts/IDFC_Savings",          "IDFC First — Savings Account"),
    ("Bank_Accounts/Yes_Savings",           "Yes Bank — Savings Account"),
    ("Bank_Accounts/RBL_Savings",           "RBL — Savings Account"),
    ("Bank_Accounts/PNB_Savings",           "PNB — Savings Account"),
    ("Bank_Accounts/Canara_Savings",        "Canara — Savings Account"),
    ("Bank_Accounts/UnionBank_Savings",     "Union Bank — Savings Account"),
    ("Bank_Accounts/DBS_Savings",           "DBS — Savings Account"),
    ("Bank_Accounts/Citibank_Savings",      "Citibank — Savings Account"),
    ("Bank_Accounts/HSBC_Savings",          "HSBC — Savings Account"),
    ("Bank_Accounts/SC_Savings",            "Standard Chartered — Savings Account"),
    ("Bank_Accounts/SBM_Savings",           "SBM — Savings Account"),
    # ── Credit Cards ──────────────────────────────────────────────────────
    ("Credit_Cards/HDFC_Millennia",         "HDFC — Millennia Card"),
    ("Credit_Cards/HDFC_Regalia",           "HDFC — Regalia Card"),
    ("Credit_Cards/HDFC_UPI_RuPay",         "HDFC — UPI RuPay Card"),
    ("Credit_Cards/SBI_Cashback",           "SBI — Cashback Credit Card"),
    ("Credit_Cards/ICICI_Amazon_Pay",       "ICICI — Amazon Pay Card"),
    ("Credit_Cards/ICICI_Rubyx",            "ICICI — Rubyx Card"),
    ("Credit_Cards/ICICI_Rubyx_UPI",        "ICICI — Rubyx UPI Card"),
    ("Credit_Cards/Federal_Scapia",         "Scapia — Federal Credit Card"),
    ("Credit_Cards/OneCard",                "OneCard — Credit Card"),
    ("Credit_Cards/CSB_Edge",               "CSB — Edge RuPay Card"),
    ("Credit_Cards/BOB_Card_Upi",           "BOB — Credit / UPI Card"),
    ("Credit_Cards/BoB_Uni_Rupay",          "BOB — Uni RuPay Card"),
    ("Credit_Cards/Indusind_Legend",        "IndusInd — Legend Card"),
    ("Credit_Cards/AuBank_Ixigo",           "AU Bank — Ixigo Card"),
    ("Credit_Cards/Axis_Card",              "Axis — Credit Card"),
    ("Credit_Cards/Kotak_Card",             "Kotak — Credit Card"),
    ("Credit_Cards/IDFC_Card",              "IDFC First — Credit Card"),
    ("Credit_Cards/Yes_Card",               "Yes Bank — Credit Card"),
    ("Credit_Cards/RBL_Card",               "RBL — Credit Card"),
    ("Credit_Cards/SC_Card",                "Standard Chartered — Credit Card"),
    ("Credit_Cards/Citibank_Card",          "Citibank — Credit Card"),
    ("Credit_Cards/HSBC_Card",              "HSBC — Credit Card"),
    # ── Fixed / Recurring Deposits ────────────────────────────────────────
    ("Fixed_Deposits/HDFC_FD",              "HDFC — Fixed Deposit"),
    ("Fixed_Deposits/ICICI_FD",             "ICICI — Fixed Deposit"),
    ("Fixed_Deposits/BOB_FD",               "BOB — Fixed Deposit"),
    ("Fixed_Deposits/SBM_FD",               "SBM — Fixed Deposit"),
    ("Fixed_Deposits/Federal_FD",           "Federal — Fixed / Recurring Deposit"),
    ("Fixed_Deposits/SBI_RD",               "SBI — Recurring Deposit"),
    ("Fixed_Deposits/Kotak_FD",             "Kotak — Fixed Deposit"),
    ("Fixed_Deposits/IDFC_FD",              "IDFC First — Fixed Deposit"),
    ("Fixed_Deposits/Yes_FD",               "Yes Bank — Fixed Deposit"),
    # ── Mutual Funds ──────────────────────────────────────────────────────
    ("Mutual_Funds/Zerodha_Coin",           "Zerodha — Coin MF"),
    ("Mutual_Funds/Groww",                  "Groww — Mutual Fund"),
    ("Mutual_Funds/CAMS",                   "CAMS — Consolidated Statement"),
    ("Mutual_Funds/KFintech",               "KFintech — Consolidated Statement"),
    ("Mutual_Funds/HDFC_Fund",              "HDFC AMC — Mutual Fund"),
    ("Mutual_Funds/ICICI_Pru",              "ICICI Prudential AMC — Mutual Fund"),
    ("Mutual_Funds/Axis_MF",                "Axis AMC — Mutual Fund"),
    ("Mutual_Funds/Kotak_MF",               "Kotak AMC — Mutual Fund"),
    ("Mutual_Funds/SBI_MF",                 "SBI AMC — Mutual Fund"),
    ("Mutual_Funds/DSP",                    "DSP AMC — Mutual Fund"),
    ("Mutual_Funds/Mirae_Asset",            "Mirae Asset — Mutual Fund"),
    ("Mutual_Funds/Nippon",                 "Nippon India AMC — Mutual Fund"),
    ("Mutual_Funds/Motilal",                "Motilal Oswal AMC — Mutual Fund"),
    ("Mutual_Funds/Franklin",               "Franklin Templeton — Mutual Fund"),
    ("Mutual_Funds/Invesco",                "Invesco AMC — Mutual Fund"),
    ("Mutual_Funds/PPFAS",                  "PPFAS — Parag Parikh MF"),
    ("Mutual_Funds/Quant",                  "Quant AMC — Mutual Fund"),
    ("Mutual_Funds/Aditya_Birla",           "Aditya Birla Sun Life AMC"),
    ("Mutual_Funds/AngelOne",               "Angel One — Mutual Fund"),
    # ── Demat / Brokers ───────────────────────────────────────────────────
    ("Demat/HDFC_Sec",                      "HDFC Sec — Demat Statement"),
    ("Demat/Zerodha",                       "Zerodha — Demat / P&L"),
    ("Demat/Groww",                         "Groww — Demat / P&L"),
    ("Demat/Dhan",                          "Dhan — Demat / P&L"),
    ("Demat/Upstox",                        "Upstox — Demat / P&L"),
    ("Demat/AngelOne",                      "Angel One — Demat / P&L"),
    ("Demat/5Paisa",                        "5Paisa — Demat / P&L"),
    ("Demat/Motilal",                       "Motilal Oswal — Demat / P&L"),
    ("Demat/ARathi",                        "A. Rathi — Demat / P&L"),
    ("Demat/Smallcase",                     "Smallcase — Portfolio Statement"),
    ("Demat/ICICI_Direct",                  "ICICI Direct — Demat / P&L"),
    ("Demat/ICICI_Sec",                     "ICICI Securities — Demat"),
    ("Demat/NSDL_CDSL",                     "NSDL / CDSL — Demat Statement"),
    ("Demat/NSE",                           "NSE — Funds & Securities"),
    ("Demat/BSE",                           "BSE — Funds & Securities"),
    ("Demat/MCX",                           "MCX — Commodity Demat"),
    ("Demat/SEBI",                          "SEBI — Regulatory Statement"),
    # ── Apps / Payments ───────────────────────────────────────────────────
    ("Apps/PhonePe",                        "PhonePe — Transaction Statement"),
    ("Apps/BankBazaar",                     "BankBazaar — Statement"),
    # ── Insurance ─────────────────────────────────────────────────────────
    ("Insurance/LIC",                       "LIC — Policy / Premium Receipt"),
    ("Insurance/Two_Wheeler",               "Insurance — Two Wheeler"),
    ("Insurance/Health",                    "Insurance — Health"),
    # ── Receipts ──────────────────────────────────────────────────────────
    ("Receipts/UPPCL",                      "UPPCL — Electricity Receipt"),
    ("Receipts/Billdesk",                   "Billdesk — Payment Receipt"),
    ("Receipts/Generic",                    "Generic Payment Receipt"),
    # ── Travel ────────────────────────────────────────────────────────────
    ("Travel/IRCTC",                        "IRCTC — Train Ticket"),
    # ── Skip ──────────────────────────────────────────────────────────────
    ("_SKIP_",                              "Skip — not a financial statement"),
]
# =======================================================


def is_date_or_month_year_token(tok: str) -> bool:
    """
    Check if a token represents a date or month/year pattern (variable parts).
    These should not be treated as stable client/account identifiers.
    """
    tok_upper = tok.upper()

    # 1. Matches YYYYMTHMM
    if re.match(r'^\d{4}MTH\d{2}$', tok_upper):
        return True

    # 2. MonYYYY, YYYYMon, MonYY, YYMon
    months = r'(?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)'
    if re.match(fr'^{months}\d{{4}}$', tok_upper) or re.match(fr'^\d{{4}}{months}$', tok_upper):
        return True
    if re.match(fr'^{months}\d{{2}}$', tok_upper) or re.match(fr'^\d{{2}}{months}$', tok_upper):
        return True

    # 3. Full dates or date components with dashes/slashes, e.g., 01-AUG-2024, 01-AUG-24
    if re.search(fr'\b\d{{1,2}}[-/]{months}[-/]\d{{2,4}}\b', tok_upper):
        return True

    # 4. Pure dates with dashes/slashes like DD-MM-YYYY or YYYY-MM-DD
    if re.match(r'^\d{2}[-/]\d{2}[-/]\d{2,4}$', tok_upper) or re.match(r'^\d{4}[-/]\d{2}[-/]\d{2}$', tok_upper):
        return True

    return False


def resolve_route(filename: str, prefix: str, rules: dict) -> str:
    """
    Resolves the destination folder for a filename based on routing rules.

    Matching passes (first match wins, longest key prioritised within each pass):
      1. Exact match on canonical prefix.
      2. Case-sensitive substring match of key inside filename.
      3. Case-insensitive substring match (handles .PDF vs .pdf, mixed-case keys).
      4. Regex match — key is treated as a regex pattern via re.search so that
         rules can use patterns like ``ADHOC0+`` to match any ADHOC file with
         a variable number of zeros, or any other regex the user writes.
         Plain literal keys also work here, giving a final fuzzy catch-all.

    Returns the mapped folder path, or None if no match is found.
    """
    # 1. Exact match on canonical prefix
    if prefix in rules and rules[prefix]:
        return rules[prefix]

    keys_by_length = sorted(rules.keys(), key=len, reverse=True)

    # 2. Case-sensitive substring match (original behaviour)
    for key in keys_by_length:
        if key and key in filename:
            return rules[key]

    # 3. Case-insensitive substring match
    filename_lower = filename.lower()
    for key in keys_by_length:
        if key and key.lower() in filename_lower:
            return rules[key]

    # 4. Regex match — key is interpreted as a regex pattern
    for key in keys_by_length:
        if not key:
            continue
        try:
            if re.search(key, filename, re.IGNORECASE):
                return rules[key]
        except re.error:
            # Key is not a valid regex; skip silently
            pass

    return None


def _canonical_prefix(stem: str) -> str:
    """
    Extract the root client/account identifier from a filename stem.

    Step 1 — strip our own timestamp suffix (_YYYYMMDD_HHMMSS).
    Step 2 — walk underscore-delimited tokens and return the first one
             that looks like a real account/client/PAN identifier:
               * Mixed alphanumeric AND length ≥ 5  (PAN, client code, …)
               * Pure digit string AND length ≥ 9   (10-digit account number)
             Short pure-alpha tokens (RL, CN, STT …) in _SKIP_TOKENS are
             skipped so the real ID behind them is picked up.
    Step 3 — fall back to first_token_second_token if nothing qualifies.
    """
    # ── Step 1: strip our timestamp suffix and very long numeric IDs ──────
    s = re.sub(r'_\d{8}_\d{6}(?:_\d+)?$', '', stem).rstrip('_- ')
    s = re.sub(r'_[a-f0-9]{32,}$', '', s).rstrip('_- ')   # md5/guid
    s = re.sub(r'_\d{14,}$',       '', s).rstrip('_- ')   # 14+ digit blob

    # ── Step 2: find first meaningful ID token ────────────────────────────
    tokens = re.split(r'[_\s]+', s)
    for tok in tokens:
        if not tok:
            continue
        upper = tok.upper()
        if upper.startswith('776620') or upper.startswith('7766XX'):
            return '776620'
        if upper in _SKIP_TOKENS or is_date_or_month_year_token(tok):
            continue
        has_alpha = any(c.isalpha() for c in tok)
        has_digit = any(c.isdigit() for c in tok)
        # Mixed alphanumeric ≥ 5 chars  → client code / PAN / card number
        if has_alpha and has_digit and len(tok) >= 5:
            return tok
        # Pure digit string ≥ 9 chars   → account / folio number
        if not has_alpha and has_digit and len(tok) >= 9:
            return tok

    # ── Step 3: fallback ──────────────────────────────────────────────────
    non_empty = [t for t in tokens if t]
    if len(non_empty) >= 2:
        return f"{non_empty[0]}_{non_empty[1]}"
    return non_empty[0] if non_empty else s


def scan_raw_dir() -> dict[str, list[str]]:
    """Return {canonical_prefix: [filename, ...]} for all PDFs in RAW_DIR."""
    if not os.path.isdir(RAW_DIR):
        print(f"[WARN] Directory not found: {RAW_DIR}")
        return {}
    groups: dict[str, list[str]] = defaultdict(list)
    for fname in sorted(os.listdir(RAW_DIR)):
        fpath = os.path.join(RAW_DIR, fname)
        if not os.path.isfile(fpath) or not fname.lower().endswith('.pdf'):
            continue
        stem, _ = os.path.splitext(fname)
        groups[_canonical_prefix(stem)].append(fname)
    return dict(groups)


def load_rules() -> dict:
    if os.path.isfile(RULES_FILE):
        with open(RULES_FILE, encoding='utf-8') as f:
            return json.load(f)
    return {}


def save_rules(rules: dict) -> None:
    with open(RULES_FILE, 'w', encoding='utf-8') as f:
        json.dump(rules, f, indent=2, ensure_ascii=False)
    print(f"\nRouting rules saved → {RULES_FILE}")


def print_report(groups: dict, rules: dict) -> None:
    total = sum(len(v) for v in groups.values())

    routed = set()
    unrouted = set()
    for p, files in groups.items():
        sample_file = files[0] if files else ""
        if resolve_route(sample_file, p, rules):
            routed.add(p)
        else:
            unrouted.add(p)

    print(f"\n{'═'*72}")
    print(f"  STATEMENT ANALYSIS REPORT")
    print(f"  Folder : {RAW_DIR}")
    print(f"  PDFs   : {total}   |   Groups : {len(groups)}   "
          f"|   Routed : {len(routed)}   |   Unrouted : {len(unrouted)}")
    print(f"{'═'*72}")

    if routed:
        print(f"\n── Already routed ({len(routed)}) ───────────────────────────────────────\n")
        print(f"  {'PREFIX':<44} {'#':>4}  DESTINATION")
        print(f"  {'─'*68}")
        for p in sorted(routed):
            sample_file = groups[p][0] if groups[p] else ""
            dest = resolve_route(sample_file, p, rules)
            print(f"  {p:<44} {len(groups[p]):>4}  → {dest}")

    if unrouted:
        print(f"\n── Needs routing ({len(unrouted)}) ───────────────────────────────────────\n")
        print(f"  {'PREFIX':<44} {'#':>4}  SAMPLE FILE")
        print(f"  {'─'*68}")
        for p in sorted(unrouted, key=lambda x: -len(groups[x])):
            sample = groups[p][0]
            print(f"  {p:<44} {len(groups[p]):>4}  {sample}")
    print()


def interactive_route(groups: dict, rules: dict) -> dict:
    unrouted = {}
    for p, files in groups.items():
        sample_file = files[0] if files else ""
        if not resolve_route(sample_file, p, rules):
            unrouted[p] = files

    if not unrouted:
        print("All groups already routed — nothing to assign.")
        return rules

    print(f"\n{'═'*72}")
    print(f"  INTERACTIVE ROUTING  ({len(unrouted)} group(s))")
    print(f"{'═'*72}\n")
    print("  Destination options:\n")
    for i, (dest, label) in enumerate(DESTINATIONS, 1):
        print(f"  {i:>2}.  {label:<40} {dest}")

    print()
    for prefix, files in sorted(unrouted.items(), key=lambda x: -len(x[1])):
        print(f"\n  Prefix : '{prefix}'")
        print(f"  Count  : {len(files)} file(s)")
        for f in files[:4]:
            print(f"    • {f}")
        if len(files) > 4:
            print(f"    … and {len(files) - 4} more")

        while True:
            raw = input(f"\n  Route to [1-{len(DESTINATIONS)}] or Enter to skip: ").strip()
            if not raw:
                break
            if raw.isdigit() and 1 <= int(raw) <= len(DESTINATIONS):
                dest, label = DESTINATIONS[int(raw) - 1]
                if dest != '_SKIP_':
                    rules[prefix] = dest
                    print(f"  ✓  '{prefix}'  →  {dest}")
                else:
                    print(f"  –  Skipped.")
                break
            print(f"  Enter a number 1–{len(DESTINATIONS)}.")

    return rules


def print_folder_tree(rules: dict, groups: dict) -> None:
    """Print the full Financial_Records folder tree implied by routing rules."""
    if not rules:
        return

    # Gather years mentioned in filenames per destination
    dest_years: dict[str, set] = defaultdict(set)

    # Resolve destinations for all files
    dest_map: dict[str, str] = {}
    for p, files in groups.items():
        sample_file = files[0] if files else ""
        dest = resolve_route(sample_file, p, rules)
        if dest:
            dest_map[p] = dest

    for prefix, dest in dest_map.items():
        for fname in groups.get(prefix, []):
            ts_match = re.search(r'_(\d{4})\d{4}_\d{6}(?:_\d+)?\.pdf$', fname, re.IGNORECASE)
            if ts_match:
                dest_years[dest].add(ts_match.group(1))
            else:
                # Fallback to any 4-digit year starting with 20
                for yr in re.findall(r'20\d{2}', fname):
                    dest_years[dest].add(yr)

    print(f"\n{'═'*72}")
    print(f"  PROPOSED  ~/Financial_Records  FOLDER STRUCTURE")
    print(f"{'═'*72}\n")

    # Group destinations by top-level section
    sections: dict[str, list[str]] = defaultdict(list)
    for dest in sorted(set(rules.values())):
        top = dest.split('/')[0]
        sections[top].append(dest)

    print(f"{RECORDS_DIR}/")
    for section, dests in sorted(sections.items()):
        print(f"├── {section}/")
        for dest in sorted(dests):
            sub = '/'.join(dest.split('/')[1:])
            years = sorted(dest_years.get(dest, ['YYYY']))
            print(f"│   ├── {sub}/")
            for yr in years:
                print(f"│   │   └── {yr}/")
    print()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Analyze downloaded PDF statements.")
    parser.add_argument('--report', action='store_true',
                        help="Print report only — skip interactive routing")
    args = parser.parse_args()

    print("Scanning raw folder...")
    groups = scan_raw_dir()
    rules  = load_rules()

    print_report(groups, rules)
    print_folder_tree(rules, groups)

    if not args.report:
        unrouted = sum(1 for p in groups if p not in rules)
        if unrouted:
            ans = input(
                f"Assign routing for {unrouted} unrouted group(s)? [Y/n]: "
            ).strip().lower()
            if ans != 'n':
                rules = interactive_route(groups, rules)
                save_rules(rules)
                print_folder_tree(rules, groups)
        else:
            print("All groups routed. Run with --report to view summary anytime.")
