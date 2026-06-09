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
            "(() => { const v = document.querySelector('video'); if (v && !v.paused) { v.pause(); return true; } return false; })()"
        )
        return result is True

    def toggle_pip(self, enabled=True):
        if enabled:
            return self.enter_pip()
        else:
            return self.exit_pip()

    def get_youtube_summary(self):
        js = """
        (() => {
            const desc = document.querySelector('#description') ||
                         document.querySelector('#description-text') ||
                         document.querySelector('[itemprop="description"]');
            if (desc) return desc.innerText || desc.textContent || '';
            const meta = document.querySelector('meta[name="description"]');
            if (meta) return meta.content;
            return '';
        })()
        """
        result = self._mcp.evaluate(js)
        return (result or "").strip()

    def navigate_to_channel_videos(self, channel_name):
        import urllib.parse
        if channel_name.startswith("@"):
            url = f"https://www.youtube.com/{channel_name}/videos"
            self._mcp.navigate(url)
            # Wait for videos to load (up to 15s)
            for _ in range(30):
                time.sleep(0.5)
                if self.get_visible_videos():
                    break
            return True

        # Try direct handle navigation first
        channel_clean = channel_name.strip().replace(" ", "")
        url = f"https://www.youtube.com/@{channel_clean}/videos"
        logger.info(f"Navigating to direct handle URL: {url}")
        self._mcp.navigate(url)

        # Wait up to 15.0s for videos to load
        videos = None
        for i in range(30):  # 30 * 0.5s = 15.0s
            time.sleep(0.5)
            videos = self.get_visible_videos()
            if videos:
                logger.info(f"Direct handle navigation succeeded for: @{channel_clean} (loaded in {0.5 * (i+1)}s)")
                return True

        # If we have 0 videos, let's verify if this is actually a 404 page
        title = self.get_page_title()
        page_text = self.get_page_text()
        is_404 = "404" in title or "This page isn't available" in page_text or "Try searching for something else" in page_text

        if not is_404:
            logger.info(f"Direct handle page @{channel_clean} is likely valid (no 404 indicators found). Continuing on page.")
            return True

        # Direct handle returned 404. Fall back to search for resolving correct handle.
        logger.info(f"Direct handle @{channel_clean} returned 404. Searching YouTube for handle...")
        search_query = urllib.parse.quote_plus(channel_name)
        search_url = f"https://www.youtube.com/results?search_query={search_query}"
        self._mcp.navigate(search_url)
        time.sleep(2.5)

        # Extract first channel handle containing /@
        js = r"""
        (() => {
            const links = document.querySelectorAll('a[href*="/@"]');
            for (const link of links) {
                const href = link.getAttribute('href');
                if (href) {
                    const match = href.match(/\/(@[a-zA-Z0-9_\\-\\.]+)/);
                    if (match) return match[1];
                }
            }
            return null;
        })()
        """
        handle = self._mcp.evaluate(js)
        if handle:
            logger.info(f"Resolved channel handle via search results: {handle}")
            url = f"https://www.youtube.com/{handle}/videos"
            self._mcp.navigate(url)
            # Wait for videos to load
            for _ in range(10):
                time.sleep(0.5)
                if self.get_visible_videos():
                    break
            return True
        else:
            logger.warning(f"Could not resolve handle for '{channel_name}', continuing with original URL")
            url = f"https://www.youtube.com/@{channel_clean}/videos"
            self._mcp.navigate(url)
            return False

    def sort_by_date_added(self):
        js = """
        (() => {
            const sortButtons = document.querySelectorAll('[aria-label="Sort by"], #sort-button, yt-sort-filter-sub-renderer');
            for (const btn of sortButtons) {
                if (btn.offsetParent !== null) {
                    btn.click();
                    break;
                }
            }
            setTimeout(() => {
                const options = document.querySelectorAll('ytd-menu-service-item-renderer, tp-yt-paper-item, yt-formatted-string');
                for (const opt of options) {
                    const text = (opt.innerText || opt.textContent || '').trim();
                    if (text.includes('Date added (newest)') || text === 'Latest' || text === 'Newest') {
                        opt.click();
                        break;
                    }
                }
            }, 300);
            return true;
        })()
        """
        result = self._mcp.evaluate(js)
        return result is True

    def get_visible_videos(self):
        js = """
        (() => {
            const videos = [];
            const seenUrls = new Set();
            let items = document.querySelectorAll('ytd-rich-item-renderer, ytd-video-renderer, yt-lockup-view-model, .ytLockupViewModelHost, ytd-grid-video-renderer');
            if (items.length === 0) {
                const anchors = document.querySelectorAll('a[href*="/watch?v="]');
                const uniqueContainers = new Set();
                for (const a of anchors) {
                    const container = a.closest('ytd-rich-item-renderer, ytd-video-renderer, yt-lockup-view-model, ytd-grid-video-renderer, ytd-rich-grid-media') || a.parentElement;
                    if (container) uniqueContainers.add(container);
                }
                items = Array.from(uniqueContainers);
            }
            for (const item of items) {
                const anchor = item.querySelector('a[href*="/watch?v="]');
                const href = anchor ? anchor.getAttribute('href') : '';
                if (!href || href.includes('/shorts/')) continue;
                
                const fullUrl = 'https://www.youtube.com' + href;
                if (seenUrls.has(fullUrl)) continue;
                
                let title = '';
                const titleEl = item.querySelector('.ytLockupMetadataViewModelTitle, #video-title, h3');
                if (titleEl) {
                    title = (titleEl.innerText || titleEl.textContent || '').trim();
                } else if (anchor) {
                    title = (anchor.innerText || anchor.textContent || '').trim();
                }
                
                // Find duration in the thumbnail overlays first to prevent picking up other unrelated badge numbers
                const overlayEl = item.querySelector('yt-thumbnail-overlay-time-status-renderer, yt-thumbnail-badge-view-model, ytd-thumbnail-overlay-time-status-renderer, .ytd-thumbnail-overlay-time-status-renderer');
                const timeEl = overlayEl ? overlayEl.querySelector('badge-shape, .ytBadgeShapeText, span') : item.querySelector('badge-shape, .ytBadgeShapeText, span.ytd-thumbnail-overlay-time-status-renderer, span.ytd-badge-supported-renderer');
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
                    if (!isNaN(secs) && secs < 60) continue;
                }
                
                const img = item.querySelector('img.yt-core-image, img.ytCoreImageHost, img#img, img');
                const thumbnail = img ? (img.getAttribute('src') || img.getAttribute('data-thumb') || '') : '';
                
                // Exclude spans inside headers/titles when looking for relative upload time metadata
                let metaEls = Array.from(item.querySelectorAll('#metadata-line span, .ytContentMetadataViewModelMetadataText'));
                if (metaEls.length === 0) {
                    metaEls = Array.from(item.querySelectorAll('span')).filter(el => !el.closest('h3, .ytLockupMetadataViewModelTitle, #video-title'));
                }
                
                let relativeTime = '';
                for (const el of metaEls) {
                    const txt = (el.innerText || el.textContent || '').trim();
                    if (/\\d+\\s*(second|minute|hour|day|week|month|year)/i.test(txt)) {
                        relativeTime = txt;
                        break;
                    }
                }
                
                videos.push({ title, url: fullUrl, relativeTime, thumbnail });
                seenUrls.add(fullUrl);
            }
            return JSON.stringify(videos.slice(0, 5));
        })()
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
        (() => {
            const items = document.querySelectorAll('ytd-rich-item-renderer, ytd-video-renderer');
            for (const item of items) {
                const anchor = item.querySelector('a[href*="/watch?v="]');
                if (anchor) {
                    const href = anchor.getAttribute('href');
                    if (href && !href.includes('/shorts/')) {
                        anchor.click();
                        return true;
                    }
                }
            }
            return false;
        })()
        """
        result = self._mcp.evaluate(js)
        return result is True

    def minimize_browser_os(self):
        js = """
        (() => {
            if (typeof window !== 'undefined' && window.windowControl && window.windowControl.minimize) {
                window.windowControl.minimize();
                return true;
            }
            return false;
        })()
        """
        result = self._mcp.evaluate(js)
        return result is True

    def restore_browser_os(self):
        js = """
        (() => {
            if (typeof window !== 'undefined' && window.windowControl && window.windowControl.restore) {
                window.windowControl.restore();
                return true;
            }
            return false;
        })()
        """
        result = self._mcp.evaluate(js)
        return result is True

    def is_in_pip(self):
        js = """
        (() => {
            return !!document.pictureInPictureElement;
        })()
        """
        return self._mcp.evaluate(js) is True

    def enter_pip(self, timeout=8.0):
        start_time = time.time()
        
        while time.time() - start_time < timeout:
            if self.is_in_pip():
                logger.info("Already in Picture-in-Picture mode.")
                return True

            import json
            pos_raw = self._mcp.evaluate("JSON.stringify({l: window.screenLeft || window.screenX || 0, t: window.screenTop || window.screenY || 0, w: window.innerWidth, h: window.innerHeight})")
            pos = json.loads(pos_raw) if pos_raw and pos_raw != 'null' else {'l': 0, 't': 0, 'w': 800, 'h': 600}
            cx, cy = pos['l'] + pos['w'] // 2, pos['t'] + pos['h'] // 2

            # Inject a transparent overlay and bind the PiP request directly to its click event.
            # This cleanly satisfies Chrome's "transient user activation" requirement while preventing
            # the click from interacting with the underlying YouTube player.
            js_click = """
            (() => {
                const v = document.querySelector('video');
                if (!v) return 'no_video';
                window.__pip_ready = false;
                window.__pip_err = null;
                
                let div = document.getElementById('__activation_overlay');
                if (!div) {
                    div = document.createElement('div');
                    div.id = '__activation_overlay';
                    div.style.position = 'fixed';
                    div.style.top = '0';
                    div.style.left = '0';
                    div.style.width = '100vw';
                    div.style.height = '100vh';
                    div.style.zIndex = '2147483647';
                    div.style.background = 'transparent';
                    document.body.appendChild(div);
                }
                
                div.addEventListener('click', () => { 
                    div.remove(); 
                    v.requestPictureInPicture()
                        .then(() => { window.__pip_ready = true; })
                        .catch(e => { window.__pip_err = e.toString(); });
                }, { once: true });
                
                return 'ready';
            })()
            """
            status = self._mcp.evaluate(js_click)
            if status == 'no_video':
                time.sleep(0.5)
                continue
                
            # Dispatch absolute OS-level hardware click to hit the center of the viewport (which hits our invisible div)
            time.sleep(0.3)
            logger.info("Attempting OS-level click to trigger PiP.")
            import ctypes
            ctypes.windll.user32.SetCursorPos(int(cx), int(cy))
            ctypes.windll.user32.mouse_event(0x0002, 0, 0, 0, 0) # Left down
            time.sleep(0.05)
            ctypes.windll.user32.mouse_event(0x0004, 0, 0, 0, 0) # Left up

            # Poll briefly for success
            t0 = time.time()
            while time.time() - t0 < 1.0:
                time.sleep(0.1)
                if self.is_in_pip():
                    logger.info("PiP activated successfully via primary method")
                    return True
                err = self._mcp.evaluate("window.__pip_err")
                if err:
                    logger.error(f"PiP failed: {err}")
                    self._mcp.evaluate("window.__pip_err = null; const d = document.getElementById('__activation_overlay'); if(d) d.remove();")
                    break
                    
            if self.is_in_pip():
                logger.info("PiP activated successfully on fallback check")
                return True
                
            time.sleep(0.5)

        logger.warning("Failed to enter Picture-in-Picture mode within timeout.")
        return self.is_in_pip()

    def exit_pip(self):
        js = """
        (() => {
            if (document.pictureInPictureElement) {
                document.exitPictureInPicture().catch(() => {});
                return true;
            }
            return false;
        })()
        """
        self._mcp.evaluate(js)
        for _ in range(5):
            if not self.is_in_pip():
                return True
            time.sleep(0.2)
        return False

    def click_next_video(self):
        js = """
        (() => {
            const btn = document.querySelector('a.ytp-next-button');
            if (btn) { btn.click(); return true; }
            return false;
        })()
        """
        result = self._mcp.evaluate(js)
        return result is True

    def click_prev_video(self):
        js = """
        (() => {
            const btn = document.querySelector('a.ytp-prev-button');
            if (btn) { btn.click(); return true; }
            return false;
        })()
        """
        result = self._mcp.evaluate(js)
        return result is True

    def get_youtube_playback_state(self):
        js = """
        (() => {
            const video = document.querySelector('video');
            if (!video) return 'no_video';
            return {
                paused: video.paused,
                ended: video.ended,
                currentTime: video.currentTime,
                duration: video.duration
            };
        })()
        """
        result = self._mcp.evaluate(js)
        return result
