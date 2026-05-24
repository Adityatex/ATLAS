"""Quick test: launch browser, search, extract text."""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))

from core.browser.browser_service import BrowserService

config = {
    "browser_v2": {
        "user_data_dir": r"C:\Users\ACER\AppData\Local\Google\Chrome\User Data",
        "profile_directory": "Profile 2",
        "headless": False,
        "screencast_fps": 5,
    }
}

svc = BrowserService(config)
print("[1] Starting...")
ok = svc.start()
print(f"[2] Started: {ok}")
if not ok:
    print("FAILED"); sys.exit(1)

print("[3] Searching...")
ok = svc.search_google("latest AI news 2026")
print(f"[4] Search ok: {ok}")

import time; time.sleep(2)

title = svc.get_page_title()
url = svc.get_current_url()
text = svc.get_page_text()[:800]
print(f"[5] Title: {title}")
print(f"[6] URL: {url}")
print(f"[7] Text (first 800):\n{text}")

svc.stop()
print("DONE.")
