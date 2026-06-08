import os
import sys
import httpx
import json

# Add project root to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from main import _load_env
_load_env()

mcp_url = os.environ.get("BROWSEROS_MCP_URL", "http://127.0.0.1:9000/mcp")

def call_tool(name, arguments=None):
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": name,
            "arguments": arguments or {}
        }
    }
    headers = {"Accept": "application/json, text/event-stream"}
    try:
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(mcp_url, json=payload, headers=headers)
            if resp.status_code == 200:
                return resp.json().get("result")
    except Exception as e:
        print(f"Failed to call MCP tool: {e}")
    return None

def main():
    active_page_result = call_tool("get_active_page", {})
    page = active_page_result.get("structuredContent", {}).get("page", {})
    page_id = page.get("pageId")
    
    if not page_id:
        print("No active page.")
        return
        
    js_test_selectors = """
    (() => {
        const videos = [];
        const items = document.querySelectorAll('ytd-rich-item-renderer, ytd-video-renderer');
        for (const item of items) {
            const anchor = item.querySelector('a[href*="/watch?v="]');
            const href = anchor ? anchor.getAttribute('href') : '';
            if (!href || href.includes('/shorts/')) continue;
            
            const titleEl = item.querySelector('.ytLockupMetadataViewModelTitle, #video-title');
            const title = titleEl ? (titleEl.innerText || titleEl.textContent || '').trim() : '';
            
            const timeEl = item.querySelector('badge-shape, .ytBadgeShapeText, span.ytd-thumbnail-overlay-time-status-renderer, span.ytd-badge-supported-renderer');
            const duration = timeEl ? (timeEl.innerText || timeEl.textContent || '').trim() : '';
            
            if (duration) {
                const parts = duration.split(':').map(Number);
                let secs = 0;
                if (parts.length === 3) {
                    secs = parts[0]*3600 + parts[1]*60 + parts[2];
                } else if (parts.length === 2) {
                    secs = parts[0]*60 + parts[1];
                } else {
                    secs = parts[0];
                }
                if (secs < 60) continue;
            }
            
            const img = item.querySelector('img.yt-core-image, img.ytCoreImageHost, img#img');
            const thumbnail = img ? (img.getAttribute('src') || img.getAttribute('data-thumb') || '') : '';
            
            const metaEls = item.querySelectorAll('#metadata-line span, .ytContentMetadataViewModelMetadataText');
            let relativeTime = '';
            for (const el of metaEls) {
                const txt = (el.innerText || el.textContent || '').trim();
                if (/\\d+\\s*(second|minute|hour|day|week|month|year)/i.test(txt)) {
                    relativeTime = txt;
                    break;
                }
            }
            
            videos.push({ title, url: 'https://www.youtube.com' + href, relativeTime, thumbnail });
        }
        return JSON.stringify(videos.slice(0, 5));
    })()
    """
    
    res = call_tool("evaluate_script", {"page": page_id, "expression": js_test_selectors})
    val = res.get("structuredContent", {}).get("value")
    print(f"Extraction Output:\n{json.dumps(json.loads(val) if val else [], indent=2)}")

if __name__ == "__main__":
    main()
