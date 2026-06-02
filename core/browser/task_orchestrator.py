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

        ai_overview = self._browser.get_google_ai_overview()
        if ai_overview:
            logger.info(f"Using Google AI Overview for search summary ({len(ai_overview)} chars)")
            summary = self._llm_summarize(
                ai_overview,
                query,
                context_label="Google AI Overview",
                max_chars=1800,
            )
            return {
                "ok": True,
                "text": summary or ai_overview[:700],
                "source": "google_ai_overview",
            }

        logger.info("Google AI Overview not found; falling back to full search page text")
        text = self._browser.get_page_text()
        if text and len(text) > 100:
            summary = self._llm_summarize(
                text,
                query,
                context_label="Google search results page",
                max_chars=5000,
            )
            return {
                "ok": True,
                "text": summary or text[:500],
                "source": "google_snapshot",
            }

        return None

    def _search_duckduckgo(self, query, max_results=5):
        try:
            from ddgs import DDGS
            results = list(DDGS().text(query, max_results=max_results))
            if results:
                return [
                    f"{r.get('title', '')}: {r.get('href', '')} - {r.get('body', '')[:200]}"
                    for r in results
                ]
            return self._search_via_browser(query)
        except ImportError:
            logger.warning("duckduckgo_search not installed, using browser fallback")
            return self._search_via_browser(query)
        except Exception as e:
            logger.warning(f"DuckDuckGo search failed: {e}")
            return self._search_via_browser(query)

    def _search_via_browser(self, query):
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
            logger.error(f"Browser search failed: {e}")
            return []

    def _llm_summarize(self, text, query, context_label="Search results", max_chars=2000):
        text_preview = text[:max_chars].strip()

        if self._cloud and self._cloud.available:
            try:
                prompt = (
                    f"User asked: {query}\n\n"
                    f"{context_label}:\n{text_preview}\n\n"
                    f"Provide a very concise 2-3 line summary answering the user's question. "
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
                    f"Summarize these search results concisely in 2-3 lines:\n\n"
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
