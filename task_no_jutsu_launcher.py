#!/usr/bin/env python3
"""
Launch Task no Jutsu:
- If backend on localhost:8787 is not healthy, start it
- Open the frontend HTML in the default browser
- If we started the backend, keep running and shut it down gracefully on Ctrl+C
"""

import os
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from urllib.request import urlopen
from urllib.error import URLError

BACKEND_PORT = 8787
BACKEND_URL = f"http://localhost:{BACKEND_PORT}"
HEALTH_URL = f"{BACKEND_URL}/api/health"
BACKEND_START_TIMEOUT = 15.0

CODE_ACTIVITY_PORT = 8765
CODE_ACTIVITY_URL = f"http://localhost:{CODE_ACTIVITY_PORT}/status"

ROOT_DIR = Path(__file__).resolve().parent
BACKEND_DIR = ROOT_DIR / "backend"
FRONTEND_HTML = ROOT_DIR / "task-no-jutsu.html"


def is_backend_healthy() -> bool:
    try:
        with urlopen(HEALTH_URL, timeout=1.0) as resp:
            return resp.status == 200
    except (URLError, Exception):
        return False


def is_code_activity_healthy() -> bool:
    try:
        with urlopen(CODE_ACTIVITY_URL, timeout=1.0) as resp:
            return resp.status == 200
    except (URLError, Exception):
        return False


def start_code_activity_server() -> subprocess.Popen:
    script = BACKEND_DIR / "code_activity_server.py"
    if not script.exists():
        print(f"[task-no-jutsu] WARNING: code_activity_server.py not found")
        return None
    
    print(f"[task-no-jutsu] Starting Code Activity Server...")
    proc = subprocess.Popen(
        [sys.executable, str(script)],
        cwd=str(BACKEND_DIR),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return proc


def start_amp_activity_hook() -> subprocess.Popen:
    script = BACKEND_DIR / "amp_activity_hook.py"
    if not script.exists():
        print(f"[task-no-jutsu] WARNING: amp_activity_hook.py not found")
        return None
    
    print(f"[task-no-jutsu] Starting Amp Activity Hook...")
    proc = subprocess.Popen(
        [sys.executable, str(script)],
        cwd=str(BACKEND_DIR),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return proc


def wait_for_code_activity(timeout: float = 5.0) -> bool:
    start = time.time()
    while time.time() - start < timeout:
        if is_code_activity_healthy():
            return True
        time.sleep(0.3)
    return False


def start_backend() -> subprocess.Popen:
    main_py = BACKEND_DIR / "main.py"
    if not main_py.exists():
        print(f"[task-no-jutsu] ERROR: backend main.py not found at: {main_py}")
        sys.exit(1)

    print(f"[task-no-jutsu] Starting backend...")
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8787"],
        cwd=str(BACKEND_DIR),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return proc


def wait_for_backend(timeout: float) -> bool:
    start = time.time()
    while time.time() - start < timeout:
        if is_backend_healthy():
            return True
        time.sleep(0.5)
    return False


def open_frontend():
    print(f"[task-no-jutsu] Opening frontend...")
    webbrowser.open_new_tab(BACKEND_URL)


def main():
    backend_proc = None
    code_activity_proc = None
    amp_hook_proc = None
    started_here = False

    if is_backend_healthy():
        print(f"[task-no-jutsu] Backend already running")
    else:
        backend_proc = start_backend()
        started_here = True

        if not wait_for_backend(BACKEND_START_TIMEOUT):
            print("[task-no-jutsu] ERROR: Backend did not start in time")
            sys.exit(1)
        print(f"[task-no-jutsu] Backend is up")

    # Start Code Activity Server if not running
    if is_code_activity_healthy():
        print(f"[task-no-jutsu] Code Activity Server already running")
    else:
        code_activity_proc = start_code_activity_server()
        if code_activity_proc and wait_for_code_activity():
            print(f"[task-no-jutsu] Code Activity Server is up")
        elif code_activity_proc:
            print(f"[task-no-jutsu] WARNING: Code Activity Server may not be ready")

    # NOTE: Amp Activity Hook disabled - it causes a detection loop
    # where Amp running commands triggers its own heartbeats.
    # Code tracking now relies solely on shell commands from interactive terminals.
    # amp_hook_proc = start_amp_activity_hook()
    amp_hook_proc = None

    open_frontend()

    if started_here and backend_proc is not None:
        print("[task-no-jutsu] Press Ctrl+C to stop")
        try:
            backend_proc.wait()
        except KeyboardInterrupt:
            print("\n[task-no-jutsu] Stopping services...")
            
            # Stop backend
            backend_proc.terminate()
            try:
                backend_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                backend_proc.kill()
            
            # Stop Code Activity Server
            if code_activity_proc:
                code_activity_proc.terminate()
                try:
                    code_activity_proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    code_activity_proc.kill()
            
            # Stop Amp Hook
            if amp_hook_proc:
                amp_hook_proc.terminate()
                try:
                    amp_hook_proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    amp_hook_proc.kill()
            
            print("[task-no-jutsu] All services stopped")


if __name__ == "__main__":
    main()
