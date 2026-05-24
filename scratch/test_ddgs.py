from ddgs import DDGS

results = list(DDGS().text("latest NVIDIA keynote", max_results=5))
print(f"Results: {len(results)}")
for r in results[:3]:
    print(f"  {r['title']}: {r['href']}")
