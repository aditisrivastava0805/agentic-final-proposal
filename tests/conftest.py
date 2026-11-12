import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

SERVICE = Path(__file__).resolve().parent.parent / "service.py"


class ServiceProcess:
    """The mock service running as a real subprocess with its own DB file."""

    def __init__(self, tmp_path):
        self.db_path = tmp_path / "service.db"
        self.log_path = tmp_path / "service.log"
        self.proc = None
        self.url = None

    def start(self):
        port = free_port()
        self.url = f"http://127.0.0.1:{port}"
        log = open(self.log_path, "a")
        self.proc = subprocess.Popen(
            [sys.executable, str(SERVICE), "--db", str(self.db_path), "--port", str(port)],
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        log.close()
        wait_until_listening(port, self.proc)

    def kill(self):
        """Hard kill: no cleanup code runs in the service."""
        if self.proc is not None:
            self.proc.kill()
            self.proc.wait()
            self.proc = None

    def log(self):
        return self.log_path.read_text()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_until_listening(port, proc, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError("service exited during startup")
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            return
        except OSError:
            time.sleep(0.05)
    raise RuntimeError("service did not start listening in time")


@pytest.fixture
def service(tmp_path):
    svc = ServiceProcess(tmp_path)
    svc.start()
    yield svc
    svc.kill()
