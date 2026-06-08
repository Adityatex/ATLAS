import json
import os
import subprocess
import time
import urllib.parse
from pathlib import Path

import httpx

from core.logger import logger

ROOT = Path(__file__).resolve().parents[2]
MCP_HEADERS = {"Accept": "application/json, text/event-stream"}


class BrowserOSMCPClient:
    def __init__(self, mcp_url, executable_path="", auto_launch=True):
        self._mcp_url = mcp_url.rstrip("/")
        self._executable_path = executable_path
        self._auto_launch = auto_launch
        self._proc = None
        self._ready = False
        self._request_id = 0

    def is_server_bound(self):
        try:
            with httpx.Client(timeout=2.0) as client:
                client.get(self._mcp_url)
            return True
        except Exception:
            return False

    def start(self):
        if self.is_running():
            logger.info("BrowserOS already running and ready")
            return True
            
        if self.is_server_bound():
            logger.info("BrowserOS MCP server is already listening on the port (but might not be fully ready). Avoiding launch of a new instance.")
            return self.wait_ready(timeout=30)

        if not self._executable_path or not Path(self._executable_path).exists():
            logger.warning("BrowserOS executable not found, attempting to connect to running instance")
            if self._health_check():
                self._ready = True
                return True
            logger.error("No BrowserOS executable configured and no running instance found")
            return False

        logger.info(f"Launching BrowserOS: {self._executable_path}")
        try:
            self._proc = subprocess.Popen(
                [self._executable_path],
                shell=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            
            # Auto-apply transparency
            def auto_transparency():
                import time
                try:
                    from core.tools.desktop_automation import DesktopAutomationAgent
                    app_name = Path(self._executable_path).name.replace(".exe", "")
                    if not app_name:
                        app_name = "chrome"
                    
                    for _ in range(5):
                        time.sleep(2.0)
                        result = DesktopAutomationAgent.set_transparency(app_name, 220)
                        if result.get("success"):
                            logger.info(f"Auto-applied transparency to BrowserOS ({app_name})")
                            break
                except Exception as e:
                    logger.error(f"Failed to set transparency for BrowserOS: {e}")
            
            import threading
            threading.Thread(target=auto_transparency, daemon=True).start()
            
            return self.wait_ready(timeout=30)
        except Exception as e:
            logger.error(f"Failed to launch BrowserOS: {e}")
            return False

    def stop(self):
        pass

    def wait_ready(self, timeout=30):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self._health_check():
                self._ready = True
                logger.info("BrowserOS MCP server is ready")
                return True
            time.sleep(1)
        logger.warning("BrowserOS MCP server did not become ready in time")
        self._ready = False
        return False

    def is_running(self):
        if self._proc is not None and self._proc.poll() is not None:
            self._proc = None
            self._ready = False
            return False
        return self._health_check()

    def navigate(self, url):
        if not url:
            return False
        page_id = self._get_active_page_id()
        if page_id is None:
            result = self._call_tool("new_page", {"url": url, "background": False})
            return result is not None
        result = self._call_tool(
            "navigate_page",
            {"page": page_id, "action": "url", "url": url},
        )
        return result is not None

    def search_google(self, query):
        encoded = urllib.parse.quote_plus(query)
        return self.navigate(f"https://www.google.com/search?q={encoded}&hl=en")

    def snapshot(self):
        page_id = self._get_active_page_id()
        if page_id is None:
            return ""
        result = self._call_tool(
            "get_page_content",
            {"page": page_id, "includeLinks": True, "includeImages": False},
        )
        if result and isinstance(result, dict):
            structured = result.get("structuredContent") or {}
            if structured.get("content"):
                return structured["content"]
            return self._content_text(result)
        return ""

    def screenshot(self, path=None):
        page_id = self._get_active_page_id()
        if page_id is None:
            return None
        result = self._call_tool("take_screenshot", {"page": page_id, "format": "png"})
        if not result:
            return None
        if path is None:
            path = str(ROOT / "data" / "tmp" / f"browser_{int(time.time())}.png")
        try:
            image_data = result
            if isinstance(result, dict):
                content = result.get("content")
                if isinstance(content, list) and len(content) > 0:
                    first = content[0]
                    if isinstance(first, dict):
                        image_data = first.get("data", first.get("text", ""))
                else:
                    image_data = result.get("data", result.get("content", ""))
            
            if isinstance(image_data, str):
                import base64
                image_bytes = base64.b64decode(image_data)
            else:
                image_bytes = bytes(image_data)
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            with open(path, "wb") as f:
                f.write(image_bytes)
            return path
        except Exception as e:
            logger.error(f"Failed to save screenshot: {e}")
            return None

    def get_active_page(self):
        result = self._call_tool("get_active_page", {})
        if isinstance(result, dict):
            structured = result.get("structuredContent") or {}
            return structured.get("page") or {}
        return {}

    def click(self, selector):
        page_id = self._get_active_page_id()
        if page_id is None:
            return False
        try:
            element = int(str(selector).strip().strip("[]#"))
        except ValueError:
            logger.warning("BrowserOS click expects an element id from take_snapshot")
            return False
        result = self._call_tool("click", {"page": page_id, "element": element})
        return result is not None

    def click_at(self, x, y):
        page_id = self._get_active_page_id()
        if page_id is None:
            return False
        result = self._call_tool("click_at", {"page": page_id, "x": x, "y": y})
        return result is not None

    def evaluate(self, script):
        page_id = self._get_active_page_id()
        if page_id is None:
            return None
        result = self._call_tool(
            "evaluate_script",
            {"page": page_id, "expression": script},
        )
        if result and isinstance(result, dict):
            structured = result.get("structuredContent") or {}
            return structured.get("value", structured.get("text", self._content_text(result)))
        return result

    def _call_tool(self, name, arguments=None):
        return self._mcp_request(
            "tools/call",
            {"name": name, "arguments": arguments or {}},
        )

    def _get_active_page_id(self):
        page_id = self.get_active_page().get("pageId")
        if page_id is not None:
            return page_id
        return None

    @staticmethod
    def _content_text(result):
        content = result.get("content") if isinstance(result, dict) else None
        if isinstance(content, list):
            return "\n".join(
                item.get("text", "")
                for item in content
                if isinstance(item, dict) and item.get("type") == "text"
            ).strip()
        if isinstance(content, str):
            return content
        return ""

    def _mcp_request(self, method, params=None):
        if not self._ready:
            if not self._health_check():
                logger.warning("BrowserOS MCP not ready, cannot send request")
                return None

        self._request_id += 1
        payload = {
            "jsonrpc": "2.0",
            "id": self._request_id,
            "method": method,
        }
        if params is not None:
            payload["params"] = params

        try:
            with httpx.Client(timeout=60.0) as client:
                resp = client.post(self._mcp_url, json=payload, headers=MCP_HEADERS)
                resp.raise_for_status()
                data = resp.json()
                if "error" in data and data["error"]:
                    logger.error(f"MCP error: {data['error']}")
                    return None
                return data.get("result")
        except httpx.TimeoutException:
            logger.warning(f"MCP request timed out: {method}")
            return None
        except Exception as e:
            logger.warning(f"MCP request failed ({method}): {e}")
            return None

    def _health_check(self):
        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.post(
                    self._mcp_url,
                    json={"jsonrpc": "2.0", "id": 0, "method": "tools/list"},
                    headers=MCP_HEADERS,
                )
                if resp.status_code != 200:
                    return False
                data = resp.json()
                tools = data.get("result", {}).get("tools", [])
                return any(tool.get("name") == "get_active_page" for tool in tools)
        except Exception:
            return False
