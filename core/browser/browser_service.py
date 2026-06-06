import json
import time
from pathlib import Path

import yaml

from core.logger import logger

ROOT = Path(__file__).resolve().parents[2]


class BrowserService:
    def __init__(self, config, mcp_client, desktop_bridge=None):
        if isinstance(config, (str, Path)):
            with open(config, "r") as f:
                self._config = yaml.safe_load(f)
        else:
            self._config = config

        self._mcp = mcp_client
        self._desktop_bridge = desktop_bridge
        self._running = False

        browser_cfg = self._config.get("browser", {})
        self._search_engine = browser_cfg.get("search_engine", "google")

        logger.info("BrowserService initialized (backend: BrowserOS MCP)")

    @property
    def is_running(self):
        return self._mcp.is_running()

    def start(self):
        if self._running:
            return
        self._mcp.start()
        self._running = True
        logger.info("Browser service started (BrowserOS MCP)")

    def stop(self):
        self._running = False
        logger.info("Browser service stopped (BrowserOS left open)")

    def navigate(self, url):
        return self._mcp.navigate(url)

    def search_google(self, query):
        import urllib.parse
        browser_cfg = self._config.get("browser", {})
        encoded = urllib.parse.quote_plus(query)
        
        if browser_cfg.get("ai_mode", False):
            url = f"https://www.google.com/search?udm=50&q={encoded}"
        else:
            url = f"https://www.google.com/search?q={encoded}&hl=en"
            
        return self._mcp.navigate(url)

    def get_page_text(self):
        snapshot = self._mcp.snapshot()
        if not snapshot:
            return ""
        if isinstance(snapshot, dict):
            return snapshot.get("content", snapshot.get("text", json.dumps(snapshot)))
        return str(snapshot)

    def get_google_ai_overview(self):
        js = """
        (() => {
            const textOf = (el) => (el?.innerText || el?.textContent || '').trim();
            const clean = (text) => {
                const seen = new Set();
                return text
                    .split('\\n')
                    .map((line) => line.trim())
                    .filter(Boolean)
                    .filter((line) => !/^(show more|show less|feedback|learn more|view all|हिन्दी)$/i.test(line))
                    .filter((line) => {
                        const key = line.toLowerCase();
                        if (seen.has(key)) return false;
                        seen.add(key);
                        return true;
                    })
                    .join('\\n')
                    .replace(/^AI Overview\\s*/i, '')
                    .trim();
            };

            if (!/AI Overview\\b/i.test(textOf(document.body))) {
                return '';
            }

            const markers = Array.from(document.querySelectorAll('h1,h2,h3,div,span'))
                .filter((el) => /^AI Overview\\b/i.test(textOf(el)));

            for (const marker of markers) {
                let node = marker;
                for (let depth = 0; node && depth < 7; depth += 1, node = node.parentElement) {
                    const text = clean(textOf(node));
                    if (text.length >= 120 && text.length <= 4000 && /\\w/.test(text)) {
                        return text;
                    }
                }
            }

            const knownSelectors = [
                '[data-attrid="wa:/description"]',
                '[data-attrid="kc:/g"]',
                '[data-md="119"]',
                '.qLRx3b',
                '.gqLncc',
                '.c2xzTb',
                '.hgKElc',
                '.lR1Ymb'
            ];

            for (const selector of knownSelectors) {
                const el = document.querySelector(selector);
                const text = clean(textOf(el));
                if (text.length >= 80 && text.length <= 4000) return text;
            }

            return '';
        })()
        """
        result = self._mcp.evaluate(js)
        return (result or "").strip()

    def get_page_title(self):
        return self._mcp.get_active_page().get("title", "")

    def get_current_url(self):
        return self._mcp.get_active_page().get("url", "")

    def screenshot(self, path=None):
        return self._mcp.screenshot(path)

    def open_youtube(self, query=None):
        if query:
            url = f"https://www.youtube.com/results?search_query={query.replace(' ', '+')}"
        else:
            url = "https://www.youtube.com"
        return self._mcp.navigate(url)

    def open_gmail(self):
        return self._mcp.navigate("https://mail.google.com/mail/u/0/#inbox")

    def open_calendar(self):
        return self._mcp.navigate("https://calendar.google.com/calendar/u/0/r")

    def play_youtube_video(self):
        result = self._mcp.evaluate(
            "document.querySelector('video')?.play(); true;"
        )
        return result is True

    def pause_youtube_video(self):
        result = self._mcp.evaluate(
            "() => { const v = document.querySelector('video'); if (v && !v.paused) { v.pause(); return true; } return false; }"
        )
        return result is True

    def toggle_pip(self, enabled=True):
        js = f"""
        () => {{
            const video = document.querySelector('video');
            if (!video) return false;
            if ({str(enabled).lower()} && !document.pictureInPictureElement) {{
                video.requestPictureInPicture().catch(() => {{}});
                return true;
            }}
            if (!{str(enabled).lower()} && document.pictureInPictureElement) {{
                document.exitPictureInPicture().catch(() => {{}});
                return true;
            }}
            return false;
        }}
        """
        result = self._mcp.evaluate(js)
        return result is True

    def get_youtube_summary(self):
        js = """
        () => {
            const desc = document.querySelector('#description') ||
                         document.querySelector('#description-text') ||
                         document.querySelector('[itemprop="description"]');
            if (desc) return desc.innerText || desc.textContent || '';
            const meta = document.querySelector('meta[name="description"]');
            if (meta) return meta.content;
            return '';
        }
        """
        result = self._mcp.evaluate(js)
        return (result or "").strip()

    def navigate_to_channel_videos(self, channel_name):
        channel_clean = channel_name.strip().replace(" ", "")
        url = f"https://www.youtube.com/@{channel_clean}/videos"
        return self._mcp.navigate(url)

    def get_visible_videos(self):
        js = """
        () => {
            const videos = [];
            const items = document.querySelectorAll('ytd-rich-item-renderer, ytd-video-renderer');
            for (const item of items) {
                const anchor = item.querySelector('a#thumbnail');
                const href = anchor ? anchor.getAttribute('href') : '';
                if (!href || href.includes('/shorts/')) continue;
                const titleEl = item.querySelector('#video-title');
                const title = titleEl ? (titleEl.innerText || titleEl.textContent || '').trim() : '';
                const timeEl = item.querySelector('span.ytd-thumbnail-overlay-time-status-renderer, span.ytd-badge-supported-renderer');
                const duration = timeEl ? (timeEl.innerText || timeEl.textContent || '').trim() : '';
                if (duration) {
                    const parts = duration.split(':').map(Number);
                    const secs = parts.length === 2 ? parts[0]*60 + parts[1] : parts[0];
                    if (secs < 60) continue;
                }
                const metaEls = item.querySelectorAll('#metadata-line span');
                let relativeTime = '';
                for (const el of metaEls) {
                    const txt = (el.innerText || el.textContent || '').trim();
                    if (/\\d+\\s*(second|minute|hour|day|week|month|year)/i.test(txt)) {
                        relativeTime = txt;
                        break;
                    }
                }
                videos.push({ title, url: 'https://www.youtube.com' + href, relativeTime });
            }
            return JSON.stringify(videos.slice(0, 5));
        }
        """
        result = self._mcp.evaluate(js)
        if result:
            try:
                return json.loads(result) if isinstance(result, str) else result
            except (json.JSONDecodeError, TypeError):
                pass
        return []

    def click_first_video(self):
        js = """
        () => {
            const items = document.querySelectorAll('ytd-rich-item-renderer, ytd-video-renderer');
            for (const item of items) {
                const anchor = item.querySelector('a#thumbnail');
                if (anchor) {
                    const href = anchor.getAttribute('href');
                    if (href && !href.includes('/shorts/')) {
                        anchor.click();
                        return true;
                    }
                }
            }
            return false;
        }
        """
        result = self._mcp.evaluate(js)
        return result is True

    def minimize_browser(self):
        js = """
        () => {
            if (typeof window !== 'undefined' && window.windowControl) {
                window.windowControl.minimize();
                return true;
            }
            return false;
        }
        """
        result = self._mcp.evaluate(js)
        return result is True

    def enter_pip(self):
        js = """
        () => {
            const video = document.querySelector('video');
            if (video && !document.pictureInPictureElement) {
                video.requestPictureInPicture().catch(() => {});
                return true;
            }
            return false;
        }
        """
        result = self._mcp.evaluate(js)
        return result is True

    def exit_pip(self):
        js = """
        () => {
            if (document.pictureInPictureElement) {
                document.exitPictureInPicture().catch(() => {});
                return true;
            }
            return false;
        }
        """
        result = self._mcp.evaluate(js)
        return result is True

    def click_next_video(self):
        js = """
        () => {
            const btn = document.querySelector('a.ytp-next-button');
            if (btn) { btn.click(); return true; }
            return false;
        }
        """
        result = self._mcp.evaluate(js)
        return result is True

    def click_prev_video(self):
        js = """
        () => {
            const btn = document.querySelector('a.ytp-prev-button');
            if (btn) { btn.click(); return true; }
            return false;
        }
        """
        result = self._mcp.evaluate(js)
        return result is True
