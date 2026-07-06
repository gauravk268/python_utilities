import imaplib
import email
import logging
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

from tqdm import tqdm
from tqdm.contrib.logging import logging_redirect_tqdm

# ==================== CONFIGURATION ====================
EMAIL_USER = os.getenv("GMAIL_ID")
EMAIL_PASS = os.getenv("GMAIL_APP_PWD")

DOWNLOAD_DIR       = os.path.expanduser("~/Downloads/Statements_Raw")
LOG_FILE           = os.path.join(DOWNLOAD_DIR, "pipeline.log")
GMAIL_TARGET_LABEL = "Processed_Statements"
MAX_WORKERS        = 5  # Gmail allows ~10-15 concurrent connections; verify pass adds 1 more

BANK_SENDERS = [
    "customernotification@icici.bank.in",
    "no-reply@bankofbaroda.bank.in",
    "noreply@phonepe.com",
    "estatements@indusind.com",
    "corporatenetbanking.automailer@hdfcbank.bank.in",
    "estatement@bankofbaroda.bank.in",
    "estatement@icici.bank.in",
    "Statements@sbicard.com",
    "credit_cards@icici.bank.in",
    "statement@getonecard.app",
    "hdfcbanksmartstatement@hdfcbank.bank.in",
    "donotreply@bobcard.co.in",
    "scapiacards@federalbank.co.in",
    "fedmail@federal.bank.in",
    "noreply@jupiter.money",
    "alerts@hdfcbank.net",
    "@aubank.in",
    "@axis.bank.in",
    "@axisbank.com",
    "@bankbazaar.com",
    "@bankofbaroda.bank.in",
    "@bankofbaroda.com",
    "@billdesk.in",
    "@canarabank.com",
    "@citibank.com",
    "@dbs.com",
    "@federal.bank.in",
    "@federalbank.co.in",
    "@hdfcbank.bank.in",
    "@hdfcbank.com",
    "@hdfcbank.net",
    "@hsbc.bank.in",
    "@hsbc.co.in",
    "@icici.bank.in",
    "@icicibank.com",
    "@idfcfirstbank.com",
    "@indusind.com",
    "@kotak.bank.in",
    "@kotak.com",
    "@kotakalert.bank.in",
    "@mailers.hdfcbank.bank.in",
    "@onlinesbi.com",
    "@pnb.co.in",
    "@rbl.bank.in",
    "@sbi.co.in",
    "@sbmbank.co.in",
    "@sc.com",
    "@unionbankofindia.co.in",
    "@yesbank.in",
    "@hdfc.bank.in",
    "@5paisa.com",
    "@adityabirlasunlife.com",
    "@alertsmailer.zerodha.net",
    "@angelone.in",
    "@axisamc.com",
    "@axismf.com",
    "@bseindia.com",
    "@bseindia.in",
    "@camsonline.com",
    "@cdslindia.co.in",
    "@cdslstatement.com",
    "@dhan.co",
    "@dspim.com",
    "@franklintempleton.com",
    "@groww.in",
    "@hdfcfund.com",
    "@hdfcsec.com",
    "@icicidirect.com",
    "@icicipruamc.com",
    "@icicisecurities.com",
    "@invesco.com",
    "@invest.hdfcsecmail.com",
    "@kfintech.com",
    "@kotakmf.com",
    "@mailer.zerodha.com",
    "@mcxindia.com",
    "@mirae-asset.com",
    "@miraeasset.com",
    "@miraeassetmf.co.in",
    "@motilaloswal.com",
    "@motilaloswalmf.com",
    "@nipponindiaim.com",
    "@nipponindiamf.com",
    "@nsdl.com",
    "@nse.co.in",
    "@ppfas.com",
    "@quant.in",
    "@rathi.com",
    "@rksv.in",
    "@sbimf.com",
    "@sebi.gov.in",
    "@smallcase.com",
    "@upstox.com",
]
# =======================================================

# Gmail system labels that must never be stripped — Gmail manages these automatically.
# We only remove \Inbox (to archive) and stray user-defined labels.
GMAIL_SYSTEM_LABELS = {
    '\\Important', '\\Starred', '\\Sent', '\\Drafts',
    '\\Spam',      '\\Trash',  '\\All', '\\Flagged',
}


_thread_local    = threading.local()   # per-thread IMAP connection cache
_active_conns:   list[imaplib.IMAP4_SSL] = []
_conns_lock      = threading.Lock()    # guards _active_conns list
_file_write_lock = threading.Lock()    # guards filesystem writes


def setup_logging() -> logging.Logger:
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    log = logging.getLogger("pipeline")
    log.setLevel(logging.INFO)
    if not log.handlers:
        # mode='a' → always append; never truncate an existing log file
        fh = logging.FileHandler(LOG_FILE, mode="a", encoding="utf-8")
        fh.setFormatter(logging.Formatter(
            "%(asctime)s  %(levelname)-8s  %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        ))
        log.addHandler(fh)
    return log


def _make_imap_connection() -> imaplib.IMAP4_SSL:
    """Open a fresh IMAP connection and select All Mail."""
    mail = imaplib.IMAP4_SSL("imap.gmail.com")
    mail.login(EMAIL_USER, EMAIL_PASS)
    mail.select('"[Gmail]/All Mail"', readonly=False)
    return mail


def _get_thread_mail() -> imaplib.IMAP4_SSL:
    """Return a cached per-thread IMAP connection, creating one if needed."""
    if getattr(_thread_local, "mail", None) is None:
        mail = _make_imap_connection()
        _thread_local.mail = mail
        with _conns_lock:
            _active_conns.append(mail)
        logging.getLogger("pipeline").info(
            f"[Thread-{threading.get_ident()}] IMAP connection established"
        )
    return _thread_local.mail


def _domain_prefix(sender: str) -> str:
    """
    Extract a short, human-readable domain label from a sender address.

    Strategy:
      1. Isolate the domain part after '@'  (e.g. "hdfcbank.bank.in").
      2. Split by '.' — the FIRST label is almost always the recognisable
         brand name (hdfcbank, groww, icici, kfintech …).
      3. Strip generic noise words (mail, mailer, alerts, noreply, no-reply,
         donotreply, estatement, statement, auto, smtp, send, notification,
         notifications) that sometimes appear as the first label and hide the
         real brand.  If the first label is noisy, try the second.
      4. Uppercase the result for visual separation.

    Examples:
      customernotification@icici.bank.in  →  ICICI
      noreply@phonepe.com                 →  PHONEPE
      @hdfcbank.bank.in                   →  HDFCBANK
      @alertsmailer.zerodha.net           →  ZERODHA   (alertsmailer skipped)
      @mailers.hdfcbank.bank.in           →  HDFCBANK  (mailers skipped)
    """
    _NOISE = frozenset({
        'mail', 'mailer', 'mailers', 'alerts', 'alert',
        'noreply', 'no-reply', 'donotreply', 'do-not-reply',
        'estatement', 'estatements', 'statement', 'statements',
        'auto', 'automailer', 'smtp', 'send', 'sender',
        'notification', 'notifications', 'info', 'support',
        'customer', 'corporate', 'service', 'services', 'online',
        'smart', 'invest', 'alertsmailer', 'corporatenetbanking',
    })

    try:
        domain = sender.split('@', 1)[-1].lower().strip()
        labels = domain.split('.')
        for label in labels:
            if label and label not in _NOISE:
                return label.upper()
        return labels[0].upper() if labels else 'UNKNOWN'
    except Exception:
        return 'UNKNOWN'


def _write_pdf_safe(filepath: str, data: bytes) -> str:
    """Thread-safe write: appends a counter suffix on filename collision."""
    with _file_write_lock:
        if os.path.exists(filepath):
            root, ext = os.path.splitext(filepath)
            counter = 1
            while os.path.exists(filepath):
                filepath = f"{root}_{counter}{ext}"
                counter += 1
        with open(filepath, "wb") as f:
            f.write(data)
    return os.path.basename(filepath)


def ensure_gmail_label_exists(mail, label_name):
    status, folders = mail.list()
    if status == "OK":
        for folder in folders:
            if label_name in folder.decode("utf-8"):
                return
    mail.create(label_name)
    tqdm.write(f"Created new Gmail label: '{label_name}'")


def search_sender(sender: str, log: logging.Logger, pbar: tqdm) -> list:
    """
    Phase 1 worker: searches Gmail for unprocessed PDF emails from one sender.
    Returns a list of (sender, mail_id) tuples for Phase 2.
    """
    try:
        mail = _get_thread_mail()
        search_query = f"from:{sender} has:attachment filename:pdf -label:{GMAIL_TARGET_LABEL}"
        status, messages = mail.search(None, "X-GM-RAW", f'"{search_query}"')

        if status != "OK" or not messages[0]:
            log.info(f"[SKIP]  {sender}  — no new statements")
            return []

        mail_ids = messages[0].split()
        log.info(f"[FOUND] {sender}  — {len(mail_ids)} email(s)")
        return [(sender, mid) for mid in mail_ids]

    except Exception as e:
        log.error(f"[ERROR] search {sender}: {e}", exc_info=True)
        _thread_local.mail = None
        return []
    finally:
        pbar.update(1)


def process_email(sender: str, mail_id: bytes, log: logging.Logger, pbar: tqdm) -> bool:
    """
    Phase 2 worker: fetches, downloads attachments, and archives one email.
    Any free thread in the pool picks this up, ensuring maximum utilisation.
    Returns True on success.
    """
    try:
        mail = _get_thread_mail()
        res, msg_data = mail.fetch(mail_id, "(RFC822)")

        for response_part in msg_data:
            if not isinstance(response_part, tuple):
                continue
            msg     = email.message_from_bytes(response_part[1])
            subject = msg["Subject"] or "(no subject)"
            log.info(f"  [{sender}] Processing: {subject}")

            for part in msg.walk():
                if part.get_content_maintype() == "multipart":
                    continue
                if part.get("Content-Disposition") is None:
                    continue
                filename = part.get_filename()
                if filename and filename.lower().endswith(".pdf"):
                    safe_name = os.path.basename(filename)
                    name, ext = os.path.splitext(safe_name)
                    try:
                        ts = email.utils.parsedate_to_datetime(
                            msg["Date"]
                        ).strftime("%Y%m%d_%H%M%S")
                    except Exception:
                        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                    domain_tag = _domain_prefix(sender)
                    unique_filename = f"{domain_tag}_{name}_{ts}{ext}"
                    filepath = os.path.join(DOWNLOAD_DIR, unique_filename)
                    saved = _write_pdf_safe(filepath, part.get_payload(decode=True))
                    log.info(f"    -> Downloaded: {saved}")

        # Archive the email
        mail.copy(mail_id, GMAIL_TARGET_LABEL)
        mail.store(mail_id, "+FLAGS", "\\Seen")
        mail.store(mail_id, "-X-GM-LABELS", "\\Inbox")
        return True

    except Exception as e:
        log.error(f"[ERROR] {sender} [{mail_id}]: {e}", exc_info=True)
        _thread_local.mail = None
        return False
    finally:
        pbar.update(1)


def _close_all_thread_connections(log: logging.Logger):
    """Expunge and logout every IMAP connection opened by the thread pool."""
    with _conns_lock:
        for conn in _active_conns:
            try:
                conn.expunge()
                conn.logout()
            except Exception:
                pass
        _active_conns.clear()
    log.info("All thread IMAP connections closed.")


def _verify_one_mail(mail_id: bytes, log: logging.Logger, pbar: tqdm) -> bool:
    """
    Phase 3 worker: fetches X-GM-LABELS for one just-processed message (in
    All Mail context) and strips any stray labels — \\Inbox or user-defined
    labels — leaving only Processed_Statements and system labels intact.
    """
    try:
        mail = _get_thread_mail()
        res, data = mail.fetch(mail_id, "(X-GM-LABELS)")
        if res != "OK" or not data or not data[0]:
            return False

        raw   = data[0].decode("utf-8") if isinstance(data[0], bytes) else str(data[0])
        match = re.search(r"X-GM-LABELS \(([^)]*)\)", raw, re.IGNORECASE)
        if not match:
            return False

        label_str = match.group(1).strip()
        if not label_str:
            return False

        all_labels = re.findall(r'"[^"]*"|\S+', label_str)
        to_remove  = [
            l for l in all_labels
            if l.strip('"') != GMAIL_TARGET_LABEL           # keep our label
            and (
                'Inbox' in l                                 # remove \\Inbox (archive)
                or not l.strip('"').startswith('\\')         # remove user labels
            )
        ]
        if not to_remove:
            return False

        mail.store(mail_id, "-X-GM-LABELS", "(" + " ".join(to_remove) + ")")
        log.info(f"  [Verify] [{mail_id.decode()}] Stripped: {to_remove}")
        return True

    except Exception as e:
        log.error(f"[Verify] {mail_id}: {e}")
        _thread_local.mail = None
        return False
    finally:
        pbar.update(1)


def download_attachments():
    log = setup_logging()
    log.info("=" * 60)
    log.info("Pipeline run started")
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)

    # One-time setup on a dedicated connection (label creation)
    tqdm.write("Connecting to Gmail — verifying label setup...")
    setup_mail = _make_imap_connection()
    ensure_gmail_label_exists(setup_mail, GMAIL_TARGET_LABEL)
    setup_mail.logout()

    tqdm.write(
        f"Starting parallel download — {MAX_WORKERS} workers, "
        f"{len(BANK_SENDERS)} senders to scan..."
    )
    log.info(f"Workers: {MAX_WORKERS} | Senders: {len(BANK_SENDERS)}")

    with logging_redirect_tqdm(loggers=[log]):
        # ── Single executor for both phases: threads & their IMAP connections ──
        # ── are reused across phases, keeping the total connection count ≤ MAX_WORKERS ─
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:

            # Phase 1 — search all senders in parallel
            tqdm.write(f"Phase 1 — Searching {len(BANK_SENDERS)} senders...")
            search_pbar = tqdm(
                total=len(BANK_SENDERS), desc="Searching",
                unit="sender", dynamic_ncols=True
            )
            all_work: list[tuple[str, bytes]] = []
            search_futures = {
                executor.submit(search_sender, sender, log, search_pbar): sender
                for sender in BANK_SENDERS
            }
            for future in as_completed(search_futures):
                try:
                    all_work.extend(future.result())
                except Exception as e:
                    log.error(f"[FAIL] search {search_futures[future]}: {e}")
            search_pbar.close()

            # Phase 2 — every email is its own task, all free threads compete
            total_emails = len(all_work)
            tqdm.write(f"Phase 2 — Downloading {total_emails} email(s) across {MAX_WORKERS} workers...")
            log.info(f"Total emails to download: {total_emails}")
            email_pbar = tqdm(
                total=total_emails, desc="Emails",
                unit="mail", dynamic_ncols=True
            )
            email_futures = {
                executor.submit(process_email, sender, mid, log, email_pbar): (sender, mid)
                for sender, mid in all_work
            }
            for future in as_completed(email_futures):
                try:
                    future.result()
                except Exception as e:
                    log.error(f"[FAIL] email task: {e}")
            # Phase 3 — verify label removal only on emails processed this run
            processed_mail_ids = [mid for _, mid in all_work]
            total_verify       = len(processed_mail_ids)
            tqdm.write(f"\n[Verify] Checking label removal on {total_verify} just-processed email(s)...")
            log.info(f"[Verify] Starting label audit on {total_verify} processed email(s)")

            verify_pbar = tqdm(
                total=total_verify, desc="[Verify]",
                unit="mail", dynamic_ncols=True
            )
            verify_futures = {
                executor.submit(_verify_one_mail, mid, log, verify_pbar): mid
                for mid in processed_mail_ids
            }
            cleaned = 0
            for future in as_completed(verify_futures):
                try:
                    if future.result():
                        cleaned += 1
                except Exception as e:
                    log.error(f"[Verify] task error: {e}")
            verify_pbar.close()
            tqdm.write(f"[Verify] Done — {cleaned} message(s) cleaned.")
            log.info(f"[Verify] Done — {cleaned} message(s) cleaned")

    _close_all_thread_connections(log)

    tqdm.write("\nGlobal download pipeline complete.")
    log.info("Pipeline run finished")
    log.info("=" * 60)


if __name__ == "__main__":
    download_attachments()
