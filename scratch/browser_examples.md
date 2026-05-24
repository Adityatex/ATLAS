# ATLAS Browser Commands

Fast queries now bypass BrowserUse and return direct answers.

- "What's the weather today in Greater Noida?"
- "What time is it?"
- "What's today's date?"
- "Calculate 45 times 12."
- "Convert 10 USD to INR."
- "How much disk space is left?"

Browser and research commands:

- "Search the internet for the latest Python 3.13 release notes."
- "Open https://example.com."
- "Extract text from https://example.com."
- "Summarize the latest news about local AI assistants."
- "Compare multiple sources about BrowserUse versus Playwright."
- "Research the best way to install Chromium for Playwright on Windows."

Setup:

```powershell
pip install -r requirements.txt
playwright install chromium
ollama serve
```

DuckDuckGo's direct API is the default search backend for instant web lookups. BrowserUse is reserved for multi-step browsing tasks like comparison and chained research. Playwright stays in the loop for direct URL opening and text extraction.
