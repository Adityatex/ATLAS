import random
import re
import time
from pathlib import Path

from core.logger import logger

SUMMARY_TEMPLATES = [
    "Here's what I found: {}",
    "According to my search: {}",
    "I found this information: {}",
    "Here's a summary: {}",
]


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

        return self._research(text, stop_event)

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

        result = self._search_google_via_browser(search_query)
        if result:
            return result

        fallback = self._search_duckduckgo(search_query)
        if fallback:
            combined = "\n".join(fallback[:3])
            summary = self._llm_summarize(combined, query)
            return {
                "ok": True,
                "text": summary or f"Found results:\n{combined[:500]}",
                "sources": fallback[:5],
            }

        return {"ok": False, "text": "No search results found."}

    def _search_google_via_browser(self, query):
        logger.info(f"Searching Google via browser: {query}")

        if not self._browser.is_running:
            self._browser.start()
            time.sleep(2)

        ok = self._browser.search_google(query)
        if not ok:
            logger.warning("Google search navigation failed")
            return None

        time.sleep(3)

        ai_overview = self._browser.extract_ai_overview()
        if ai_overview and len(ai_overview) > 40:
            snippet = ai_overview[:600].strip()
            logger.info(f"AI Overview found ({len(ai_overview)} chars)")
            return {
                "ok": True,
                "text": snippet,
                "source": "google_ai_overview",
            }

        results = self._browser.extract_search_results(max_results=5)
        if results:
            snippets = [
                f"{r['title']}: {r['snippet'][:200]}"
                for r in results if r.get('snippet')
            ]
            if snippets:
                combined = "\n".join(snippets[:3])
                summary = self._llm_summarize(combined, query)
                return {
                    "ok": True,
                    "text": summary or snippets[0][:800],
                    "sources": [r['url'] for r in results],
                    "source": "google_results",
                }

        text = self._browser.get_page_text()
        if text and len(text) > 100:
            lines = [
                l.strip() for l in text.split("\n")
                if l.strip() and len(l.strip()) > 50
            ]
            if lines:
                summary = self._llm_summarize("\n".join(lines[:5]), query)
                return {
                    "ok": True,
                    "text": summary or lines[0][:800],
                    "source": "google_text_fallback",
                }

        return None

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
        text_preview = text[:2000].strip()

        if self._cloud and self._cloud.available:
            try:
                prompt = (
                    f"User asked: {query}\n\n"
                    f"Search results:\n{text_preview}\n\n"
                    f"Provide a concise 4-5 line summary answering the user's question. "
                    f"Use natural speech, not bullet points."
                )
                return self._cloud.generate(
                    "You are a research assistant. Provide concise, natural summaries.",
                    prompt,
                )
            except Exception as e:
                logger.warning(f"Cloud summarization failed: {e}")

        if self._local and self._local.available:
            try:
                prompt = (
                    f"Summarize these search results concisely in 4-5 lines:\n\n"
                    f"{text_preview}"
                )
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
        text = re.sub(
            r"^(search|search the web|search the internet|search for|find|look up|research|google|tell me about|what is|what's|who is|who's)\s+",
            "",
            text,
            flags=re.IGNORECASE,
        )
        text = re.sub(r"\b(please|thanks|thank you)\b", "", text, flags=re.IGNORECASE)
        return text.strip().strip(".,!?:;\"'")
