#!/usr/bin/env python3
"""
run_pipeline.py
───────────────
Master orchestrator for the Financial Statement Automation Pipeline.
Runs the downloader first, followed by the statement organizer/decrypter.
"""

import os
import sys
import subprocess


def run_stage(script_name: str) -> bool:
    print(f"\n[Stage] Running {script_name}...")
    script_path = os.path.join(os.path.dirname(__file__), script_name)
    try:
        # Run the script and stream its stdout/stderr to the terminal
        subprocess.run([sys.executable, script_path], check=True)
        return True
    except subprocess.CalledProcessError as e:
        print(f"\n[ERROR] Stage '{script_name}' failed: {e}")
        return False
    except KeyboardInterrupt:
        print(f"\n[WARN] Stage '{script_name}' interrupted by user.")
        return False


def main():
    print("=" * 60)
    print("FINANCIAL STATEMENT AUTOMATION PIPELINE")
    print(f"Start Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S') if 'datetime' in globals() else ''}")
    print("=" * 60)

    # Step 1: Download attachments from Gmail
    download_success = run_stage("download_statements.py")
    if not download_success:
        print("\n[ERROR] Pipeline aborted: Download stage failed.")
        sys.exit(1)

    # Step 2: Organize and decrypt the downloaded statements
    organize_success = run_stage("organize_statements.py")
    if not organize_success:
        print("\n[ERROR] Pipeline aborted: Organization stage failed.")
        sys.exit(1)

    print("\n" + "=" * 60)
    print("Pipeline completed successfully.")
    print("=" * 60)


if __name__ == "__main__":
    from datetime import datetime
    main()
