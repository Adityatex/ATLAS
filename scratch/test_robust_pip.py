import os
import sys
import time
from pathlib import Path

# Add project root to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from main import _load_env
_load_env()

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
    
    video_url = "https://www.youtube.com/watch?v=_tQHXZoXv9A"
    print(f"\n1. Navigating to video: {video_url}")
    service._mcp.navigate(video_url)
    
    print("\n2. Calling robust enter_pip()...")
    success = service.enter_pip()
    print(f"enter_pip() result: {success}")
    print(f"Checking is_in_pip(): {service.is_in_pip()}")
    
    time.sleep(2.0)
    print("\n3. Exiting PiP...")
    exit_success = service.exit_pip()
    print(f"exit_pip() result: {exit_success}")
    print(f"Checking is_in_pip(): {service.is_in_pip()}")

if __name__ == "__main__":
    main()
