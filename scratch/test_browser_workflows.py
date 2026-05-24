import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core.browser_agent import BrowserResult, BrowserToolWrapper, _strip_leading_browser_words, _looks_like_error_page


class FakePrimary:
    def __init__(self):
        self.calls = []
        self.should_fail = False

    def run_task(self, task, max_steps=None):
        self.calls.append((task, max_steps))
        if self.should_fail:
            return BrowserResult(
                ok=False,
                action="browseruse_task",
                query=task,
                error="Primary browser task failed.",
                engine="browser-use",
            )
        return BrowserResult(
            ok=True,
            action="browseruse_task",
            query=task,
            text="1. Example - https://example.com",
            sources=["https://example.com"],
            engine="browser-use",
        )


class FakeFallback:
    def __init__(self):
        self.search_calls = []
        self.empty_search = False

    def search(self, query, max_results=5):
        self.search_calls.append((query, max_results))
        if self.empty_search:
            return BrowserResult(
                ok=False,
                action="search",
                query=query,
                error="Search page loaded but no results were captured.",
                engine="playwright",
            )
        return BrowserResult(
            ok=True,
            action="search",
            query=query,
            text="1. Fallback Example - https://example.com",
            sources=["https://example.com"],
            engine="playwright",
        )

    def open_url(self, url):
        return BrowserResult(
            ok=True,
            action="open_url",
            url="https://example.com",
            title="Example Domain",
            text="Example Domain\nThis domain is for use in illustrative examples.",
            sources=["https://example.com"],
            engine="playwright",
        )

    def extract_text(self, url):
        result = self.open_url(url)
        result.action = "extract_text"
        return result


def build_wrapper():
    wrapper = BrowserToolWrapper()
    wrapper.primary = FakePrimary()
    wrapper.fallback = FakeFallback()
    wrapper._playwright_preflight = lambda: None
    wrapper._summarize = lambda query, pages: f"Summary for: {query}"
    wrapper._search_duckduckgo = lambda query, max_results=5: wrapper.fallback.search(query, max_results=max_results)
    return wrapper


def test_search_workflow():
    wrapper = build_wrapper()
    result = wrapper.search("BrowserUse automation")
    assert result.ok
    assert result.engine == "playwright"
    assert "https://example.com" in result.sources
    assert wrapper.fallback.search_calls == [("BrowserUse automation", 5)]
    assert wrapper.primary.calls == []


def test_open_url_workflow():
    wrapper = build_wrapper()
    result = wrapper.run_command("open https://example.com")
    assert result.ok
    assert result.action == "open_url"
    assert "Example Domain" in wrapper.format_hud_output(result)


def test_extract_text_workflow():
    wrapper = build_wrapper()
    result = wrapper.run_command("extract text from https://example.com")
    assert result.ok
    assert result.action == "extract_text"
    assert "illustrative examples" in result.text


def test_setup_required_message():
    wrapper = build_wrapper()
    result = BrowserResult(
        ok=False,
        action="browser_setup_required",
        engine="browser-use/playwright",
        error="missing deps",
        user_message="I can't browse the web yet because my browser tools are not installed.",
    )
    output = wrapper.format_hud_output(result)
    assert output == "I can't browse the web yet because my browser tools are not installed."


def test_compare_uses_browseruse():
    wrapper = build_wrapper()
    result = wrapper.run_command("compare multiple sources about BrowserUse versus Playwright")
    assert result.ok
    assert result.engine == "browser-use"
    assert len(wrapper.primary.calls) == 1
    assert wrapper.fallback.search_calls == []


def test_weather_query_uses_summary_pipeline():
    wrapper = build_wrapper()
    result = wrapper.run_command("What's the weather today in Greater Noida, India?")
    assert result.ok
    assert result.action == "summarize_results"
    assert wrapper.fallback.search_calls == [("What's the weather today in Greater Noida, India?", 3)]


def test_empty_search_result_bubbles_failure():
    wrapper = build_wrapper()
    wrapper.fallback.empty_search = True
    wrapper.primary.should_fail = True
    wrapper._search_duckduckgo = lambda query, max_results=5: (_ for _ in ()).throw(
        RuntimeError("DuckDuckGo returned no usable search results.")
    )
    result = wrapper.search("weather today in Greater Noida")
    assert not result.ok
    assert "duckduckgo returned no usable search results" in result.error.lower()


def test_search_falls_back_to_browseruse():
    wrapper = build_wrapper()
    wrapper._search_duckduckgo = lambda query, max_results=5: (_ for _ in ()).throw(
        RuntimeError("DuckDuckGo returned no usable search results.")
    )
    result = wrapper.search("latest NVIDIA keynote")
    assert result.ok
    assert result.engine == "browser-use"
    assert len(wrapper.primary.calls) == 1


def test_html_fallback_results_are_usable():
    wrapper = BrowserToolWrapper()
    wrapper.http.get = lambda url, **kwargs: _fake_ddg_response(url)
    result = wrapper.search("latest NVIDIA keynote")
    assert result.ok
    assert result.engine == "duckduckgo-html"
    assert "NVIDIA GTC Keynote" in result.text
    assert "https://www.nvidia.com/gtc/keynote/" in result.sources


def test_lite_fallback_results_are_usable():
    wrapper = BrowserToolWrapper()
    wrapper.http.get = lambda url, **kwargs: _fake_lite_then_html_response(url)
    result = wrapper.search("latest NVIDIA keynote")
    assert result.ok
    assert result.engine == "duckduckgo-html"
    assert "NVIDIA Newsroom" in result.text
    assert "https://nvidianews.nvidia.com/" in result.sources


def test_pull_up_phrase_strips_cleanly():
    wrapper = BrowserToolWrapper()
    wrapper.http.get = lambda url, **kwargs: _fake_ddg_response(url)
    result = wrapper.run_command("Pull up the latest NVIDIA keynote.")
    assert result.ok
    assert "NVIDIA GTC Keynote" in result.text


def test_search_the_net_phrase_strips_cleanly():
    assert _strip_leading_browser_words("Search the net for the latest NVIDIA keynote.") == "latest NVIDIA keynote."


def test_404_pages_are_filtered_from_summary():
    bad_page = BrowserResult(
        ok=True,
        action="open_url",
        url="https://example.com/missing",
        title="Page Not Found",
        text="404 page not found",
        engine="playwright",
    )
    assert _looks_like_error_page(bad_page)


def _fake_ddg_response(url):
    class FakeResponse:
        def raise_for_status(self):
            return None

        @property
        def text(self):
            return """
            <html>
              <body>
                <a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.nvidia.com%2Fgtc%2Fkeynote%2F">
                  NVIDIA GTC Keynote
                </a>
              </body>
            </html>
            """

    return FakeResponse()


def _fake_lite_then_html_response(url):
    class FakeResponse:
        def raise_for_status(self):
            return None

        @property
        def text(self):
            if "html.duckduckgo.com" in url:
                return "<html><body>No results</body></html>"
            return """
            <html>
              <body>
                <a href="https://nvidianews.nvidia.com/">NVIDIA Newsroom</a>
              </body>
            </html>
            """

    return FakeResponse()


if __name__ == "__main__":
    for test in (
        test_search_workflow,
        test_open_url_workflow,
        test_extract_text_workflow,
        test_setup_required_message,
        test_compare_uses_browseruse,
        test_weather_query_uses_summary_pipeline,
        test_empty_search_result_bubbles_failure,
        test_search_falls_back_to_browseruse,
        test_html_fallback_results_are_usable,
        test_lite_fallback_results_are_usable,
        test_pull_up_phrase_strips_cleanly,
        test_search_the_net_phrase_strips_cleanly,
        test_404_pages_are_filtered_from_summary,
    ):
        test()
        print(f"{test.__name__}: PASS")
