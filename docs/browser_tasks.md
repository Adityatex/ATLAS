# Browser Tasks

This document explains how ATLAS handles browser tasks with BrowserOS MCP: how a user request is routed, how BrowserOS is started, how search/open/extract/summarize tasks run, and how results are turned into speech.

## Purpose

Browser tasks are used when ATLAS needs a real browser session instead of a pure API call. The current browser backend is BrowserOS, controlled through its local MCP server.

This is useful for:

- Google searches and factual lookups.
- Opening a URL in a visible browser tab.
- Extracting readable text from a page.
- Summarizing a page or search result.
- YouTube/Gmail UI tasks that still need a browser window alongside API-based agents.

BrowserOS stays open after a task so the user can see or continue interacting with the page.

## Main Files

- `main.py`
  Owns the high-level request pipeline. It classifies the user request, starts BrowserOS for browser intents, and dispatches the task.

- `core/router.py`
  Classifies requests into intents such as `browser_search`, `browser_open_url`, and `browser_extract`.

- `core/tools/dispatcher.py`
  Converts browser intents into calls to `TaskOrchestrator`.

- `core/browser/task_orchestrator.py`
  Decides what kind of browser task to run: open URL, extract text, summarize page, or research/search.

- `core/browser/browser_service.py`
  Provides a clean ATLAS-facing browser API such as `search_google`, `get_page_text`, `get_google_ai_overview`, and `navigate`.

- `core/browser/browseros_mcp.py`
  Talks directly to BrowserOS MCP using JSON-RPC over HTTP.

- `config/settings.yaml`
  Stores BrowserOS configuration, including the MCP URL and executable path.

## Configuration

BrowserOS is configured under `browseros` in `config/settings.yaml`:

```yaml
browseros:
  enabled: true
  mcp_url: "http://127.0.0.1:9000/mcp"
  executable_path: "C:\\Users\\ACER\\AppData\\Local\\Chromium\\Application\\chrome.exe"
  auto_launch: true
```

The MCP URL points to the BrowserOS MCP server. The executable path is used when ATLAS needs to launch BrowserOS and no server is already available.

## End-To-End Flow

### 1. User Gives A Command

Examples:

- "Latest AI news"
- "Search best gaming phone under 50000"
- "Open https://example.com"
- "Extract text from https://example.com"
- "Summarize this page"

The request enters `_process_pipeline()` in `main.py`.

### 2. Intent Router Classifies The Request

`core/router.py` checks fast keyword rules first. Browser search rules catch commands like:

- latest/recent/current news or updates
- upcoming events
- explicit search/google/look up/research commands
- what is/who is/tell me about questions

If a fast rule matches, the router returns a browser intent immediately. If no fast rule matches, the LLM tool router can still classify the request as a web task.

Typical browser route output:

```python
{
    "intent": "browser_search",
    "tool": "browser_search",
    "data": {},
    "confidence": 0.95,
    "path": "fast"
}
```

### 3. Main Pipeline Starts BrowserOS If Needed

In `_dispatch_tool_route()` in `main.py`, browser intents are grouped together:

- `browser_search`
- `browser_open_url`
- `browser_extract`
- `youtube_play`
- `youtube_search`
- `gmail_check`
- `gmail_send`

If the intent is browser-related and BrowserOS is not running, ATLAS calls:

```python
self.browser_service.start()
```

This delegates startup to the BrowserOS MCP client.

### 4. BrowserOS MCP Client Checks Readiness

`BrowserOSMCPClient` in `core/browser/browseros_mcp.py` handles MCP connection details.

Readiness works like this:

1. Check whether the MCP server URL is bound.
2. If it is already bound, do not launch another BrowserOS instance.
3. Poll `tools/list` until BrowserOS responds with its available tools.
4. Mark the client as ready only after BrowserOS accepts MCP tool requests.

BrowserOS MCP POST requests require this header:

```python
Accept: application/json, text/event-stream
```

Without this header, the server may respond as if it is running but still reject JSON-RPC tool calls.

### 5. Dispatcher Sends The Browser Task To The Orchestrator

`TaskDispatcher.process_browser_task()` in `core/tools/dispatcher.py` updates the HUD and calls:

```python
core.task_orchestrator.execute_task(text, stop_event=stop_event)
```

After the task returns, the dispatcher speaks the result through TTS.

## TaskOrchestrator Behavior

`TaskOrchestrator.execute_task()` chooses the task type based on the text.

### Open URL

If the command contains `open https://...`, it calls `_open_url(url)`.

Steps:

1. Start BrowserOS if needed.
2. Navigate to the URL.
3. Wait briefly for the page to load.
4. Read the active page title.
5. Return a short confirmation like `Opened Example Domain.`

### Extract Text

If the command contains `extract text`, it calls `_extract_text(url)`.

Steps:

1. Start BrowserOS if needed.
2. Navigate to the URL if one was provided.
3. Extract clean page content through BrowserOS MCP.
4. Return a short preview and the full content length.

### Summarize

If the command contains `summarize`, it calls `_summarize(url, original_query)`.

Steps:

1. Start BrowserOS if needed.
2. Navigate to the URL if one was provided.
3. Extract page text.
4. Send the first chunk of content to the configured summarizer.
5. Return the LLM summary, or a fallback preview if no LLM is available.

### Search / Research

Most browser questions go through `_research(query)`.

Steps:

1. Clean the query by removing prefixes like `search`, `google`, `look up`, or `tell me about`.
2. Try Google through BrowserOS.
3. If Google/browser search fails, fall back to DuckDuckGo text search.
4. If that fails too, return `No search results found.`

## Google Search Flow

Google search is handled by `_search_google_via_browser(query)`.

### Step 1: Navigate To Google

ATLAS calls:

```python
self._browser.search_google(query)
```

`BrowserService` forwards this to `BrowserOSMCPClient.search_google()`, which builds:

```text
https://www.google.com/search?q=<encoded query>&hl=en
```

The MCP client then uses BrowserOS tool `navigate_page` on the active page. If no active page is found, it opens a new page.

### Step 2: Wait For Results

The orchestrator waits briefly so Google can render results and any AI Overview section.

### Step 3: Prefer Google AI Overview

ATLAS first tries:

```python
self._browser.get_google_ai_overview()
```

This runs JavaScript in the active Google results page and looks for an actual `AI Overview` marker. If the marker is present, it extracts only that section and cleans repeated UI lines such as `Show more`, `Show less`, `Feedback`, and `Learn more`.

This is the preferred path because Google has already gathered and condensed the relevant information. ATLAS then sends a much smaller context to Groq/local summarization.

AI Overview path:

1. Find AI Overview on Google results page.
2. Extract the overview text.
3. Cap summarization context to a small size.
4. Ask the LLM for a concise 4-5 line answer.
5. Return result with:

```python
"source": "google_ai_overview"
```

### Step 4: Fall Back To Full Search Page Text

If Google does not render an AI Overview, ATLAS falls back to:

```python
self._browser.get_page_text()
```

This extracts clean markdown-like page content from the current Google results page using BrowserOS MCP `get_page_content`.

Fallback path:

1. Extract the full search page content.
2. Send a larger but capped chunk to the summarizer.
3. Return result with:

```python
"source": "google_snapshot"
```

### Why AI Overview First?

The AI Overview-first strategy is mainly for efficiency:

- Google performs the heavy retrieval and initial synthesis.
- ATLAS sends a smaller, more relevant context to Groq.
- Free-tier LLM usage is reduced.
- Responses are faster and less noisy.
- Full page extraction is still available when Google does not provide an overview.

## BrowserOS MCP Tool Usage

ATLAS does not use Playwright-style tool names directly. BrowserOS exposes its own MCP tools.

Current important mappings:

| ATLAS action | BrowserOS MCP tool |
| --- | --- |
| Check current tab | `get_active_page` |
| Open/navigate URL | `navigate_page` |
| Open new tab if needed | `new_page` |
| Extract clean content | `get_page_content` |
| Run page JavaScript | `evaluate_script` |
| Take screenshot | `take_screenshot` |
| Click snapshot element | `click` |

`BrowserOSMCPClient` hides these details so the rest of ATLAS can use simple methods like:

```python
navigate(url)
search_google(query)
snapshot()
evaluate(script)
get_active_page()
```

## Summarization

Summarization is handled by `_llm_summarize()` in `TaskOrchestrator`.

Priority:

1. Cloud client, usually Groq, if available.
2. Local client, usually Ollama, if available.
3. Raw extracted preview if no LLM is available.

For Google AI Overview, the context label is `Google AI Overview`, and the context size is kept small.

For fallback search-page extraction, the context label is `Google search results page`, and the context size is larger because the content is less focused.

## Result Output

When the orchestrator returns a result, `TaskDispatcher.process_browser_task()` speaks:

```python
result.get("text", "Done.")
```

The text is passed through `core._naturalize()` before TTS, so the spoken output sounds less mechanical.

The task flow then finalizes and wake word listening is re-armed unless the task was stopped or a follow-up is pending.

## Failure And Fallback Behavior

Browser tasks are designed to degrade in layers:

1. If BrowserOS is not ready, the MCP client waits before sending commands.
2. If Google navigation fails, the Google path returns `None`.
3. If Google has no AI Overview, ATLAS extracts full page text.
4. If BrowserOS search content fails, ATLAS tries DuckDuckGo text search.
5. If no search backend returns content, ATLAS reports that no results were found.

## Example: "Latest AI News"

1. User says: `Latest AI news`.
2. Router fast rule `browser_search_latest` returns `browser_search`.
3. `main.py` starts BrowserOS if needed.
4. Dispatcher calls `TaskOrchestrator.execute_task("Latest AI news")`.
5. Orchestrator cleans the query to `Latest AI news`.
6. BrowserOS opens Google search.
7. ATLAS checks for AI Overview.
8. If AI Overview exists, it summarizes that small section.
9. If AI Overview does not exist, it summarizes the extracted Google results page.
10. The answer is spoken through TTS.
11. BrowserOS remains open on the search page.

## Notes

- BrowserOS is preferred for normal browser tasks because it is a real user browser session.
- Google app tasks should still use structured Google APIs when available.
- BrowserOS should not be closed automatically after a task; leaving it open supports inspection and follow-up work.
- Google AI Overview availability changes by query, region, account, and page state, so the fallback path is expected and important.
