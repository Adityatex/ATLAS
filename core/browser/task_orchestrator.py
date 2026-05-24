import re
import time
from pathlib import Path

from core.logger import logger


class TaskOrchestrator:
    def __init__(self, browser_service, cloud_client=None, local_client=None):
        self._browser = browser_service
        self._cloud = cloud_client
        self._local = local_client

    def execute_task(self, text, stop_event=None):
        text = text.strip()
        if not text:
            return {"ok": False, "text": "No task provided."}

        lower = text.lower()

        if re.search(r"\bopen\s+https?://\S+", text):
            url = re.search(r"https?://\S+", text).group()
            return self._open_url(url)

        if re.search(r"\bextract\s+text\b", lower):
            url = self._extract_url(text)
            return self._extract_text(url)

        if re.search(r"\bsummarize\b", lower):
            url = self._extract_url(text)
            return self._summarize(url, text)

        if re.search(r"\b(?:compare|research|search)\b", lower):
            return self._research(text, stop_event)

        return self._search_web(text, stop_event)

    def _open_url(self, url):
        logger.info(f"Opening URL: {url}")
        if not self._browser.is_running:
            self._browser.start()
            time.sleep(1)
        self._browser.navigate(url)
        time.sleep(2)
        title = self._browser.get_page_title()
        return {
            "ok": True,
            "text": f"Opened {title or url}.",
            "url": url,
            "title": title,
        }

    def _extract_text(self, url=None):
        if url and not self._browser.is_running:
            self._browser.start()
            time.sleep(1)
        if url:
            self._browser.navigate(url)
            time.sleep(2)
        text = self._browser.get_page_text()
        if not text:
            return {"ok": False, "text": "Could not extract text from page."}
        title = self._browser.get_page_title()
        preview = text[:800].strip()
        return {
            "ok": True,
            "text": f"Extracted text from {title or 'page'}:\n{preview}",
            "title": title,
            "full_length": len(text),
        }

    def _summarize(self, url=None, original_query=""):
        if url and not self._browser.is_running:
            self._browser.start()
            time.sleep(1)
        if url:
            self._browser.navigate(url)
            time.sleep(2)

        title = self._browser.get_page_title()
        page_text = self._browser.get_page_text()
        if not page_text:
            return {"ok": False, "text": "No content to summarize."}

        text_for_summary = page_text[:3000].strip()
        summary = self._llm_summarize(text_for_summary, original_query)
        return {
            "ok": True,
            "text": summary or f"Summary of {title or 'page'}:\n{text_for_summary[:500]}",
            "title": title,
        }

    def _research(self, query, stop_event=None):
        search_query = self._clean_query(query)
        results = self._search_duckduckgo(search_query)

        if not results:
            return {"ok": False, "text": "No search results found."}

        combined = "\n".join(results[:3])
        summary = self._llm_summarize(combined, query)
        return {
            "ok": True,
            "text": summary or f"Found results:\n{combined[:500]}",
            "sources": results[:5],
        }

    def _search_web(self, text, stop_event=None):
        query = self._clean_query(text)
        results = self._search_duckduckgo(query)

        if not results:
            return {"ok": False, "text": "No search results found."}

        answer = results[0][:1000] if results else ""
        return {
            "ok": True,
            "text": answer,
            "sources": results[:5],
        }

    def _search_duckduckgo(self, query, max_results=5):
        try:
            from duckduckgo_search import DDGS
            results = list(DDGS().text(query, max_results=max_results))
            if results:
                return [
                    f"{r.get('title', '')}: {r.get('href', '')} - {r.get('body', '')[:200]}"
                    for r in results
                ]
            return self._search_via_playwright(query)
        except ImportError:
            logger.warning("duckduckgo_search not installed, using playwright fallback")
            return self._search_via_playwright(query)
        except Exception as e:
            logger.warning(f"DuckDuckGo search failed: {e}")
            return self._search_via_playwright(query)

    def _search_via_playwright(self, query):
        if not self._browser.is_running:
            self._browser.start()
            time.sleep(1)
        try:
            search_url = f"https://lite.duckduckgo.com/lite/?q={query.replace(' ', '+')}"
            self._browser.navigate(search_url)
            time.sleep(2)
            text = self._browser.get_page_text()
            if text:
                lines = [l.strip() for l in text.split("\n") if l.strip() and len(l.strip()) > 30]
                return lines[:5]
            return []
        except Exception as e:
            logger.error(f"Playwright search failed: {e}")
            return []

    def _llm_summarize(self, text, query):
        if self._cloud and self._cloud.available:
            try:
                prompt = (
                    f"Summarize the following information related to: {query}\n\n"
                    f"{text}\n\nSummary:"
                )
                return self._cloud.generate("You are a research assistant. Provide concise summaries.", prompt)
            except Exception as e:
                logger.warning(f"Cloud summarization failed: {e}")

        if self._local and self._local.available:
            try:
                prompt = f"Summarize this concisely:\n\n{text}"
                return self._local.generate("You summarize text briefly.", prompt)
            except Exception as e:
                logger.warning(f"Local summarization failed: {e}")

        return None

    @staticmethod
    def _extract_url(text):
        m = re.search(r"https?://\S+", text)
        return m.group(0) if m else None

    @staticmethod
    def _clean_query(text):
        text = re.sub(r"^(search|search the web|search the internet|search for|find|look up|research)\s+", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\b(please|thanks|thank you)\b", "", text, flags=re.IGNORECASE)
        return text.strip().strip(".,!?:;\"'")
