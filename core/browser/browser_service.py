import asyncio
import threading
import time
from pathlib import Path

import yaml

from core.logger import logger


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = ROOT / "config" / "settings.yaml"


class BrowserService:
    def __init__(self, config, desktop_bridge=None):
        if isinstance(config, (str, Path)):
            with open(config, "r") as f:
                self._config = yaml.safe_load(f)
        else:
            self._config = config

        self._desktop_bridge = desktop_bridge
        self._browser = None
        self._context = None
        self._page = None
        self._running = False
        self._lock = threading.Lock()
        self._loop = None

        browser_cfg = self._config.get("browser", {})
        self._headless = bool(browser_cfg.get("headless", False))
        self._chrome_profile = browser_cfg.get("chrome_profile_path", "")
        self._data_dir = browser_cfg.get("data_dir", "data/browser_profiles")
        Path(self._data_dir).mkdir(parents=True, exist_ok=True)

        logger.info(f"BrowserService initialized (headless={self._headless})")

    @property
    def is_running(self):
        return self._running and self._page is not None

    def start(self):
        if self._running:
            return
        self._running = True
        self._loop = asyncio.new_event_loop()
        thread = threading.Thread(target=self._run_loop, daemon=True)
        thread.start()
        time.sleep(0.5)
        logger.info("Browser service started")

    def stop(self):
        self._running = False
        if self._loop:
            try:
                future = asyncio.run_coroutine_threadsafe(self._cleanup(), self._loop)
                future.result(timeout=10)
            except Exception as e:
                logger.warning(f"Browser cleanup error: {e}")
        logger.info("Browser service stopped")

    def _run_loop(self):
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._init_browser())

    async def _init_browser(self):
        try:
            from playwright.async_api import async_playwright
            self._playwright = await async_playwright().start()

            launch_options = {
                "headless": self._headless,
                "args": [
                    "--disable-blink-features=AutomationControlled",
                    "--no-sandbox",
                    "--disable-gpu",
                    "--disable-dev-shm-usage",
                ],
            }

            if self._chrome_profile and Path(self._chrome_profile).exists():
                launch_options["executable_path"] = str(Path(self._chrome_profile).parent.parent / "chrome.exe")

            self._browser = await self._playwright.chromium.launch(**launch_options)
            self._context = await self._browser.new_context(
                viewport={"width": 1280, "height": 720},
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
            )
            self._page = await self._context.new_page()
            await self._page.goto("about:blank")
            logger.info("Playwright browser initialized")

        except ImportError:
            logger.warning("playwright not installed, browser service unavailable")
            self._running = False
        except Exception as e:
            logger.error(f"Browser init error: {e}")
            self._running = False

    async def _cleanup(self):
        try:
            if self._page:
                await self._page.close()
            if self._context:
                await self._context.close()
            if self._browser:
                await self._browser.close()
            if self._playwright:
                await self._playwright.stop()
        except Exception as e:
            logger.warning(f"Browser cleanup error: {e}")
        self._page = None
        self._context = None
        self._browser = None
        self._playwright = None

    def navigate(self, url):
        if not self.is_running:
            return False
        try:
            future = asyncio.run_coroutine_threadsafe(
                self._page.goto(url, wait_until="domcontentloaded", timeout=30000),
                self._loop,
            )
            future.result(timeout=35)
            logger.info(f"Navigated to: {url}")
            return True
        except Exception as e:
            logger.error(f"Navigation error: {e}")
            return False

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
        try:
            future = asyncio.run_coroutine_threadsafe(
                self._page.evaluate("""
                    () => {
                        const video = document.querySelector('video');
                        if (video) { video.play(); return true; }
                        const btn = document.querySelector('.ytp-play-button');
                        if (btn) { btn.click(); return true; }
                        return false;
                    }
                """),
                self._loop,
            )
            return future.result(timeout=10)
        except Exception:
            return False

    def pause_youtube_video(self):
        if not self.is_running:
            return False
        try:
            future = asyncio.run_coroutine_threadsafe(
                self._page.evaluate("""
                    () => {
                        const video = document.querySelector('video');
                        if (video && !video.paused) { video.pause(); return true; }
                        return false;
                    }
                """),
                self._loop,
            )
            return future.result(timeout=10)
        except Exception:
            return False

    def toggle_pip(self, enabled=True):
        if not self.is_running:
            return False
        try:
            future = asyncio.run_coroutine_threadsafe(
                self._page.evaluate(f"""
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
                """),
                self._loop,
            )
            return future.result(timeout=10)
        except Exception:
            return False

    def minimize(self):
        if self._desktop_bridge:
            self._desktop_bridge.send_hotkey("win+d")
        return True

    def get_youtube_summary(self):
        if not self.is_running:
            return ""
        try:
            future = asyncio.run_coroutine_threadsafe(
                self._page.evaluate("""
                    () => {
                        const desc = document.querySelector('#description') ||
                                     document.querySelector('#description-text') ||
                                     document.querySelector('[itemprop="description"]');
                        if (desc) return desc.innerText || desc.textContent || '';
                        const meta = document.querySelector('meta[name="description"]');
                        if (meta) return meta.content;
                        return '';
                    }
                """),
                self._loop,
            )
            result = future.result(timeout=10)
            return (result or "").strip()
        except Exception:
            return ""

    def compose_gmail_ui(self, recipient, subject="", body=""):
        if not self.is_running:
            return False
        try:
            future = asyncio.run_coroutine_threadsafe(
                self._page.evaluate(f"""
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
                """),
                self._loop,
            )
            return future.result(timeout=15)
        except Exception:
            return False

    def get_page_text(self):
        if not self.is_running:
            return ""
        try:
            future = asyncio.run_coroutine_threadsafe(
                self._page.evaluate("() => document.body.innerText"),
                self._loop,
            )
            return (future.result(timeout=10) or "").strip()
        except Exception:
            return ""

    def get_page_title(self):
        if not self.is_running:
            return ""
        try:
            future = asyncio.run_coroutine_threadsafe(
                self._page.evaluate("() => document.title"),
                self._loop,
            )
            return (future.result(timeout=5) or "").strip()
        except Exception:
            return ""

    def screenshot(self, path=None):
        if not self.is_running:
            return None
        if path is None:
            path = ROOT / "data" / "tmp" / f"browser_{int(time.time())}.png"
        try:
            future = asyncio.run_coroutine_threadsafe(
                self._page.screenshot(path=str(path)),
                self._loop,
            )
            future.result(timeout=15)
            return str(path)
        except Exception:
            return None
