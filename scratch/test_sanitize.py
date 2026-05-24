import sys
sys.path.insert(0, ".")
from core.browser_agent import _sanitize_for_speech

sample = """### Summary: Upcoming Nvidia GTC 2026 Keynote

**Upcoming Events:**
- **GTC Taipei at COMPUTEX**: June 1-4, 2026
- **GTC Berlin**: October 20-22, 2026
- **Watch On-Demand Keynote**: Highlights and announcements from Jensen Huang's keynote are available.

**Key Highlights:**
- **Shift to Continuous Inference**: The AI industry is transitioning from model training to continuous inference.
- **New Hardware Architectures**: Introduction of Grace Blackwell and Vera Rubin for efficient token output per watt.
- **Physical AI Systems**: Expansion into robotics, autonomous vehicles, and space infrastructure.
Sources:
- https://www.nvidia.com/gtc/keynote/
- https://www.datacenterfrontier.com/machine-learning/news/55364406/jensen-huang-maps-the-ai-factory-era-at-nvidia-gtc-2026"""

result = _sanitize_for_speech(sample)
print("=== SPEECH OUTPUT ===")
print(result)
print(f"\n=== LENGTH: {len(result)} chars ===")
