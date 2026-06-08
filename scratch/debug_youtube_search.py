import os
import sys
import time
import json
from pathlib import Path

# Add project root to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from main import _load_env
_load_env()

from core.router import IntentRouter
from core.browser.browseros_mcp import BrowserOSMCPClient
from core.browser.browser_service import BrowserService

def main():
    config_path = "config/settings.yaml"
    import yaml
    with open(config_path, 'r') as f:
        config = yaml.safe_load(f)

    browseros_cfg = config.get("browseros", {})
    mcp_client = BrowserOSMCPClient(
        mcp_url=browseros_cfg.get("mcp_url", "http://127.0.0.1:9000/mcp"),
        executable_path=browseros_cfg.get("executable_path", ""),
        auto_launch=browseros_cfg.get("auto_launch", True),
    )
    
    if not mcp_client.is_server_bound():
        print("BrowserOS MCP server not running. Starting it...")
        mcp_client.start()
    else:
        mcp_client._ready = True
        print("Connected to running BrowserOS MCP server.")

    service = BrowserService(config, mcp_client=mcp_client)
    
    print("\n1. Navigating to direct handle URL for 'Donut'...")
    channel_name = "Donut"
    channel_clean = channel_name.strip().replace(" ", "")
    url = f"https://www.youtube.com/@{channel_clean}/videos"
    print(f"Target URL: {url}")
    
    service._mcp.navigate(url)
    
    print("\n2. Polling for 15 seconds to trace page state...")
    for i in range(30):
        time.sleep(0.5)
        videos = service.get_visible_videos()
        active_page = mcp_client.get_active_page()
        page_title = active_page.get("title", "Unknown Title")
        page_url = active_page.get("url", "Unknown URL")
        page_id = active_page.get("pageId", "Unknown ID")
        print(f"[{i+1}/30] URL: {page_url} | Title: {page_title} | PageID: {page_id} | Videos Found: {len(videos)}")

    print("\n3. Checking 404 indicators...")
    title = service.get_page_title()
    page_text = service.get_page_text()
    is_404 = "404" in title or "This page isn't available" in page_text or "Try searching for something else" in page_text
    print(f"Is 404: {is_404} (Title: '{title}', text length: {len(page_text)})")
    
    print("\n4. Taking screenshot...")
    screenshot_path = "scratch/debug_youtube.png"
    mcp_client.screenshot(screenshot_path)
    print(f"Screenshot saved to {screenshot_path}")

    # Check videos one more time
    videos = service.get_visible_videos()
    print(f"\nFinal visible videos: {len(videos)}")
    if videos:
        print(json.dumps(videos, indent=2))

if __name__ == "__main__":
    main()
