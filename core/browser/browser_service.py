import asyncio
import json
import threading
import time
from pathlib import Path

import yaml

from core.logger import logger

ROOT = Path(__file__).resolve().parents[2]


class BrowserService:
    def __init__(self, config, desktop_bridge=None, profile_manager=None):
        if isinstance(config, (str, Path)):
            with open(config, "r") as f:
                self._config = yaml.safe_load(f)
        else:
            self._config = config

        self._desktop_bridge = desktop_bridge
        self._profile_mgr = profile_manager
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None
        self._running = False
        self._lock = threading.Lock()
        self._loop = None
        self._start_time = 0
        self._chrome_proc = None

        browser_cfg = self._config.get("browser", {})
        self._headless = bool(browser_cfg.get("headless", False))
        self._executable_path = browser_cfg.get("executable_path", "")
        self._copied_profile_dir = browser_cfg.get("copied_profile_dir", "")
        self._restart_interval = int(browser_cfg.get("restart_interval_min", 45))
        self._search_engine = browser_cfg.get("search_engine", "google")
        self._auto_manage = bool(browser_cfg.get("auto_manage", True))

        logger.info(
            f"BrowserService initialized (headless={self._headless}, "
            f"search_engine={self._search_engine})"
        )

    @property
    def is_running(self):
        return self._running and self._page is not None and not self._page.is_closed()

    @property
    def current_page(self):
        return self._page

    def start(self):
        if self._running:
            self._ensure_page()
            return

        self._auto_create_profile_manager()

        if self._profile_mgr:
            self._profile_mgr.ensure()

        self._running = True
        self._loop = asyncio.new_event_loop()
        thread = threading.Thread(target=self._run_loop, daemon=True)
        thread.start()
        self._wait_ready(timeout=30)
        logger.info("Browser service started")

    def _auto_create_profile_manager(self):
        if self._profile_mgr is not None:
            return
        browser_cfg = self._config.get("browser", {})
        src = browser_cfg.get("source_profile_path", "")
        profile = browser_cfg.get("source_profile_name", "Default")
        dest = browser_cfg.get("copied_profile_dir", "")
        if src and dest:
            from core.browser.profile_manager import ProfileManager
            self._profile_mgr = ProfileManager(src, profile, dest)

    def _wait_ready(self, timeout=30):
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self._lock:
                if self._page is not None and not self._page.is_closed():
                    return True
            time.sleep(0.3)
        logger.warning("Browser service did not become ready in time")
        return False

    def stop(self):
        self._running = False
        if self._loop and self._loop.is_running():
            try:
                future = asyncio.run_coroutine_threadsafe(self._cleanup(), self._loop)
                future.result(timeout=10)
            except Exception as e:
                logger.warning(f"Browser cleanup error: {e}")
            finally:
                self._loop.call_soon_threadsafe(self._loop.stop)
        if self._chrome_proc and self._chrome_proc.poll() is None:
            try:
                self._chrome_proc.terminate()
            except Exception:
                pass
        self._page = None
        self._context = None
        self._browser = None
        self._playwright = None
        self._chrome_proc = None
        logger.info("Browser service stopped")

    def restart(self):
        logger.info("Restarting browser service...")
        self.stop()
        time.sleep(2)
        self.start()

    def _run_loop(self):
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._init_browser())
        self._loop.run_forever()

    def _ensure_page(self):
        if not self._loop or not self._loop.is_running():
            return
        try:
            future = asyncio.run_coroutine_threadsafe(
                self._ensure_page_async(), self._loop
            )
            future.result(timeout=15)
        except Exception as e:
            logger.warning(f"Ensure page error: {e}")

    async def _ensure_page_async(self):
        if self._page and not self._page.is_closed():
            return
        try:
            if not self._context or not self._context.pages:
                self._context = await self._browser.new_context(
                    viewport={"width": 1280, "height": 720},
                    user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36",
                    no_viewport=True,
                )
            if self._context.pages:
                self._page = self._context.pages[0]
            else:
                self._page = await self._context.new_page()
            self._patch_page(self._page)
        except Exception as e:
            logger.error(f"Ensure page error: {e}")

    def _patch_page(self, page):
        try:
            asyncio.run_coroutine_threadsafe(
                self._patch_page_async(page), self._loop
            ).result(timeout=5)
        except Exception as e:
            logger.warning(f"Page patch error (non-fatal): {e}")

    async def _patch_page_async(self, page):
        try:
            from playwright_stealth import Stealth
            await Stealth().apply_stealth_async(page)
        except ImportError:
            logger.warning("playwright-stealth not installed, skipping stealth patches")
        except Exception as e:
            logger.debug(f"Stealth patch skipped (non-fatal): {e}")

    async def _init_browser(self):
        try:
            from playwright.async_api import async_playwright
            self._playwright = await async_playwright().start()

            if self._profile_mgr and self._profile_mgr.exists:
                user_data_dir = self._profile_mgr.user_data_dir
            elif self._copied_profile_dir and Path(self._copied_profile_dir).exists():
                user_data_dir = self._copied_profile_dir
            else:
                logger.warning("Copied profile not found, launching with temp profile")
                user_data_dir = str(ROOT / "data" / "browser_profiles")

            launch_options = {
                "headless": self._headless,
                "channel": "chrome",
                "args": [
                    "--disable-sync",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--test-type",
                ],
                "ignore_default_args": ["--enable-automation"],
                "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36",
            }

            if self._executable_path and Path(self._executable_path).exists():
                launch_options["executable_path"] = self._executable_path

            launch_options["user_data_dir"] = user_data_dir

            self._browser = await self._playwright.chromium.launch_persistent_context(
                **launch_options
            )

            self._context = self._browser

            try:
                from playwright_stealth import Stealth
                await Stealth().apply_stealth_async(self._context)
            except ImportError:
                pass
            except Exception as e:
                logger.debug(f"Context stealth patch skipped: {e}")

            # Backup anti-bot measures in case stealth fails or is missing
            try:
                await self._context.add_init_script("""
                    Object.defineProperty(navigator, 'webdriver', {
                        get: () => undefined
                    });
                    window.navigator.chrome = { runtime: {} };
                """)
            except Exception as e:
                logger.debug(f"Init script injection failed: {e}")

            self._page = self._context.pages[0] if self._context.pages else await self._context.new_page()
            if not self._context.pages:
                self._patch_page(self._page)

            try:
                await self._page.goto("about:blank", timeout=10000)
            except Exception:
                pass

            self._start_time = time.time()
            logger.info("Playwright browser initialized with persistent profile")
        except ImportError:
            logger.warning("playwright not installed, browser service unavailable")
            self._running = False
        except Exception as e:
            logger.error(f"Browser init error: {e}")
            self._running = False

    async def _cleanup(self):
        try:
            if self._context:
                await self._context.close()
            if self._playwright:
                await self._playwright.stop()
        except Exception as e:
            logger.warning(f"Browser cleanup error: {e}")

    def _run_async(self, coro, timeout=30):
        if not self._loop or not self._loop.is_running():
            return None
        try:
            future = asyncio.run_coroutine_threadsafe(coro, self._loop)
            return future.result(timeout=timeout)
        except Exception as e:
            logger.error(f"Async op error: {e}")
            return None

    def navigate(self, url):
        if not self.is_running:
            return False
        return self._run_async(
            self._page.goto(url, wait_until="domcontentloaded", timeout=30000),
            timeout=35,
        ) is not None

    def search_google(self, query):
        if not self.is_running:
            logger.warning("Browser not running, cannot search")
            return False
        encoded = query.replace(" ", "+")
        url = f"https://www.google.com/search?q={encoded}&hl=en"
        return self.navigate(url)

    def extract_ai_overview(self):
        if not self.is_running:
            return None
        js = """
        () => {
            const selectors = [
                '[data-attrid="kc:/g"]',
                '[data-attrid="wa:/description"]',
                '.kp-wholepage',
                '.XcVN5d',
                '[data-md="119"]',
                '.qLRx3b',
                '.gqLncc',
                '.c2xzTb',
                '.ILfuVd',
                '.hgKElc',
                '.lR1Ymb',
                '[data-mh] .lAhF7d'
            ];
            for (const sel of selectors) {
                const el = document.querySelector(sel);
                if (el && el.innerText.trim().length > 40) {
                    return el.innerText.trim();
                }
            }
            const aiBox = document.querySelector('.sXLaOe');
            if (aiBox) return aiBox.innerText.trim();
            return null;
        }
        """
        return self._run_async(
            self._page.evaluate(js),
            timeout=10,
        )

    def extract_search_results(self, max_results=5):
        if not self.is_running:
            return []
        js = f"""
        () => {{
            const results = [];
            const items = document.querySelectorAll('div.g, div[data-hveid]');
            for (const item of items) {{
                if (results.length >= {max_results}) break;
                const titleEl = item.querySelector('h3');
                const linkEl = item.querySelector('a[href]');
                const snippetEl = item.querySelector('.VwiC3b, [data-sncf], .lEBKkf, .st');
                if (titleEl && linkEl) {{
                    const href = linkEl.getAttribute('href') || '';
                    let url = '';
                    try {{ url = new URL(href).toString(); }} catch(e) {{ url = href; }}
                    results.push({{
                        title: titleEl.innerText.trim(),
                        url: url,
                        snippet: snippetEl ? snippetEl.innerText.trim() : '',
                    }});
                }}
            }}
            return JSON.stringify(results);
        }}
        """
        raw = self._run_async(
            self._page.evaluate(js),
            timeout=10,
        )
        if not raw:
            return []
        try:
            return json.loads(raw)
        except Exception:
            return []

    def get_page_text(self):
        if not self.is_running:
            return ""
        return self._run_async(
            self._page.evaluate("() => document.body.innerText"),
            timeout=10,
        ) or ""

    def get_page_title(self):
        if not self.is_running:
            return ""
        return self._run_async(
            self._page.evaluate("() => document.title"),
            timeout=5,
        ) or ""

    def get_current_url(self):
        if not self.is_running:
            return ""
        try:
            return self._page.url
        except Exception:
            return ""

    def screenshot(self, path=None):
        if not self.is_running:
            return None
        if path is None:
            path = ROOT / "data" / "tmp" / f"browser_{int(time.time())}.png"
        try:
            self._run_async(
                self._page.screenshot(path=str(path)),
                timeout=15,
            )
            return str(path)
        except Exception:
            return None

    def open_youtube(self, query=None):
        if query:
            url = f"https://www.youtube.com/results?search_query={query.replace(' ', '+')}"
        else:
            url = "https://www.youtube.com"
        return self.navigate(url)

    def open_gmail(self):
        return self.navigate("https://mail.google.com")

    def play_youtube_video(self):
        if not self.is_running:
            return False
        js = """
        () => {
            const video = document.querySelector('video');
            if (video) { video.play(); return true; }
            const btn = document.querySelector('.ytp-play-button');
            if (btn) { btn.click(); return true; }
            return false;
        }
        """
        return self._run_async(
            self._page.evaluate(js),
            timeout=10,
        ) or False

    def pause_youtube_video(self):
        if not self.is_running:
            return False
        js = """
        () => {
            const video = document.querySelector('video');
            if (video && !video.paused) { video.pause(); return true; }
            return false;
        }
        """
        return self._run_async(
            self._page.evaluate(js),
            timeout=10,
        ) or False

    def toggle_pip(self, enabled=True):
        if not self.is_running:
            return False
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
        return self._run_async(
            self._page.evaluate(js),
            timeout=10,
        ) or False

    def minimize(self):
        if self._desktop_bridge:
            self._desktop_bridge.send_hotkey("win+d")
        return True

    def get_youtube_summary(self):
        if not self.is_running:
            return ""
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
        result = self._run_async(
            self._page.evaluate(js),
            timeout=10,
        )
        return (result or "").strip()

    def compose_gmail_ui(self, recipient, subject="", body=""):
        if not self.is_running:
            return False
        js = f"""
        () => {{
            const composeBtn = document.querySelector('.T-I.T-I-KE.L3');
            if (composeBtn) composeBtn.click();
            setTimeout(() => {{
                const toField = document.querySelector('textarea[name="to"]');
                if (toField) toField.value = '{recipient}';
                const subjField = document.querySelector('input[name="subjectbox"]');
                if (subjField) subjField.value = '{subject}';
            }}, 1000);
            return true;
        }}
        """
        return self._run_async(
            self._page.evaluate(js),
            timeout=15,
        ) or False

    def is_restart_due(self):
        if self._start_time == 0:
            return False
        elapsed = (time.time() - self._start_time) / 60
        return elapsed >= self._restart_interval

    def check_and_restart(self):
        if self.is_restart_due():
            logger.info(f"Browser uptime exceeds {self._restart_interval}min, restarting")
            self.restart()
            return True
        return False
