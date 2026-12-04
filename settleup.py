"""Settle-ups: starting runner.py, and reading how far it got (phase 2, W3).

The app never sends a payment request itself. A settle-up writes the combined
event to a file and starts `runner.py` on it as a subprocess, with the
settle-up's own run database (decision 47). The runner does everything phase 1
proved: intent saved before sending, the stored token reused on a retry, so a
crash in window C followed by Resume sends nothing twice.

This module knows three things:
- RunnerPool: which runners this app process started and whether they are
  still running. At most one runner per settle-up, so two Resumes can never
  put two runners on one run database.
- read_steps: the runner's own database, read-only, as the source of each
  payment's status (decision 54).
- service_is_up: a quick check before Approve, so nothing is created or locked
  while the payment service is down.
"""

import os
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RUNNER = ROOT / "runner.py"
CRASH_VARS = ("CRASH_AT", "CRASH_ON_STEP")

# Exit codes from runner.py, in words for the status page.
EXIT_MESSAGES = {
    2: "The runner refused the event file. This is a bug, not a crash.",
    3: "Couldn't reach the payment service. Resume once it's running again.",
    4: "The payment service rejected a request. This is a bug, not a crash.",
    5: "The payments no longer match this settle-up's run. This is a bug, not a crash.",
    6: "The payment service answered with a different request. This is a bug, not a crash.",
    7: "Stopped on purpose (demo crash). Resume to finish sending.",
}
STOPPED_UNKNOWN = "Sending stopped before it finished. Resume to finish sending."


def exit_message(exit_code):
    """The status page's words for how the runner stopped. A negative code is
    a signal (subprocess's convention: -9 is SIGKILL), i.e. someone or
    something outside stopped it (decision 93)."""
    if exit_code is not None and exit_code < 0:
        return (f"Sending was stopped from outside (signal {-exit_code}). "
                "Resume to finish sending.")
    return EXIT_MESSAGES.get(exit_code, STOPPED_UNKNOWN)


class RunnerPool:
    """The runner subprocesses this app process started, one per settle-up.

    A settle-up counts as running from the moment its runner starts until its
    exit code has been written to app.db, so nothing ever sees a gap where the
    runner has exited but the result isn't recorded yet.
    """

    def __init__(self, on_exit):
        self.on_exit = on_exit          # on_exit(settle_up_id, exit_code)
        self.lock = threading.Lock()
        self.procs = {}

    def running(self, settle_up_id):
        with self.lock:
            return settle_up_id in self.procs

    def start(self, settle_up_id, args, env, log_path):
        """Start a runner unless one is already running for this settle-up.
        Returns False (and starts nothing) if one is."""
        with self.lock:
            if settle_up_id in self.procs:
                return False
            with open(log_path, "a") as log:
                proc = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, env=env)
            self.procs[settle_up_id] = proc
        threading.Thread(target=self._wait, args=(settle_up_id, proc), daemon=True).start()
        return True

    def _wait(self, settle_up_id, proc):
        code = proc.wait()
        try:
            self.on_exit(settle_up_id, code)
        finally:
            with self.lock:
                del self.procs[settle_up_id]

    def wait_all(self, timeout=30):
        """Tests: wait until no runner is running. Not just until the processes
        exit: a settle-up counts as running until its waiter thread has
        recorded the exit code, so wait for the pool to empty."""
        deadline = time.monotonic() + timeout
        while True:
            with self.lock:
                procs = list(self.procs.values())
            if not procs:
                return
            if time.monotonic() > deadline:
                raise TimeoutError("runners still running")
            for proc in procs:
                proc.wait(timeout=max(0.0, deadline - time.monotonic()))
            time.sleep(0.01)


def runner_env(crash_on_step=None):
    """The runner's environment. Crash variables are always removed first, so a
    leftover CRASH_AT in the shell can never fire (decision 55); they are added
    back only for a --demo crash on the first start."""
    env = {k: v for k, v in os.environ.items() if k not in CRASH_VARS}
    if crash_on_step is not None:
        env["CRASH_AT"] = "after_effect"   # window C, the main demo
        env["CRASH_ON_STEP"] = str(crash_on_step)
    return env


def runner_args(run_db, event_file, service_url):
    return [sys.executable, str(RUNNER), "--db", str(run_db), "--event", str(event_file),
            "--service-url", service_url]


def read_steps(run_db):
    """The runner's steps as dicts, read-only. [] if the runner hasn't written
    them yet (no file, or no table yet)."""
    run_db = Path(run_db)
    if not run_db.exists():
        return []
    try:
        conn = sqlite3.connect(f"{run_db.as_uri()}?mode=ro", uri=True, timeout=5)
    except sqlite3.OperationalError:
        return []
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT position, payer, payee, amount_cents, status, token, response_body"
            " FROM steps ORDER BY position"
        ).fetchall()
    except sqlite3.OperationalError:
        return []
    finally:
        conn.close()
    return [dict(row) for row in rows]


def service_is_up(service_url, timeout=1):
    if not service_url:
        return False
    try:
        with urllib.request.urlopen(service_url.rstrip("/") + "/inbox", timeout=timeout) as r:
            return r.status == 200
    except (urllib.error.URLError, OSError):
        return False


def tail(path, lines=40):
    path = Path(path)
    if not path.exists():
        return []
    return path.read_text(errors="replace").splitlines()[-lines:]
