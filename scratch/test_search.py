import sys
sys.path.insert(0, ".")
from core.browser_agent import BrowserToolWrapper

wrapper = BrowserToolWrapper()
result = wrapper.search("latest NVIDIA keynote")
print(f"OK: {result.ok}")
print(f"Engine: {result.engine}")
print(f"Sources: {len(result.sources)}")
print(f"Text preview:\n{result.text[:500]}")
