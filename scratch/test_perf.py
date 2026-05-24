import sys, time
sys.path.insert(0, ".")
from core.browser_agent import BrowserToolWrapper

wrapper = BrowserToolWrapper()

start = time.time()
result = wrapper.run_command("Search for the latest NVIDIA keynote")
elapsed = time.time() - start

print(f"OK: {result.ok} | Engine: {result.engine} | Time: {elapsed:.1f}s")
print(f"\n--- Speech Output ---")
print(wrapper.format_speech_output(result))
