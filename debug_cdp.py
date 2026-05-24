"""
Quick CDP Diagnostic — run this to see exactly why BrowserService can't connect.
Usage:  python debug_cdp.py
"""
import subprocess
import time
import requests
import sys
import os

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
USER_DATA = os.path.abspath(os.path.join(os.path.dirname(__file__), "core", "data", "profiles", "atlas_cdp_diag"))
PROFILE = "Default"
PORT = 9222

print("=== ATLAS CDP Diagnostic ===\n")

# Step 1: Use an isolated diagnostic profile so normal Chrome is untouched.
print("[1] Preparing isolated diagnostic Chrome profile...")
os.makedirs(USER_DATA, exist_ok=True)
print(f"    Profile root: {USER_DATA}")

# Step 2: Launch Chrome with debugging
args = [
    CHROME,
    f"--remote-debugging-port={PORT}",
    f"--user-data-dir={USER_DATA}",
    f"--profile-directory={PROFILE}",
    "--no-first-run",
    "--no-default-browser-check",
    "--remote-allow-origins=*",
]
print(f"\n[2] Launching Chrome...")
proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
print(f"    PID: {proc.pid}")

# Step 3: Poll the debug port every second
print(f"\n[3] Polling http://127.0.0.1:{PORT}/json for 15 seconds...")
for i in range(15):
    time.sleep(1)
    # Check if chrome exited early
    ret = proc.poll()
    if ret is not None:
        print(f"    !! Chrome process EXITED with code {ret} at second {i+1}")
        print("    This means an existing Chrome process intercepted the launch.")
        sys.exit(1)
    
    try:
        resp = requests.get(f"http://127.0.0.1:{PORT}/json", timeout=1, proxies={"http": None, "https": None})
        if resp.status_code == 200:
            targets = resp.json()
            print(f"\n    SUCCESS at second {i+1}! Found {len(targets)} target(s):")
            for t in targets:
                print(f"      - [{t.get('type')}] {t.get('title', '(no title)')} | {t.get('url', '')[:60]}")
            print(f"\n    WebSocket URL: {targets[0].get('webSocketDebuggerUrl') if targets else 'N/A'}")
            sys.exit(0)
        else:
            print(f"    [{i+1:02d}s] HTTP {resp.status_code} (not ready yet)")
    except requests.exceptions.ConnectionError:
        print(f"    [{i+1:02d}s] Connection refused (port not open yet)")
    except Exception as e:
        print(f"    [{i+1:02d}s] Error: {e}")

print("\n    FAILED: Port never opened after 15 seconds.")
print("    Chrome process still alive:", proc.poll() is None)
proc.terminate()
