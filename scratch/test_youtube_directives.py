import sys
import os

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from core.router import IntentRouter, Intent


def run_tests():
    router = IntentRouter()

    test_cases = [
        # === EXISTING TESTS (regression check) ===

        # Stage 1 / Stage 2 latest videos (hot_mic=False, youtube_active=False)
        ("Play the latest video from Donut", "youtube_search_latest", {"channel": "Donut"}, False, False),
        ("Play the newest video by BigTime", "youtube_search_latest", {"channel": "BigTime"}, False, False),
        ("What's the latest upload from Linus Tech Tips?", "youtube_search_latest", {"channel": "Linus Tech Tips"}, False, False),
        ("Show me the most recent video from Donut Media", "youtube_search_latest", {"channel": "Donut Media"}, False, False),
        ("Play their latest video", "youtube_search_latest", {"contextual": True}, False, False),

        # Conversational prefixed latest videos
        ("Can you play the latest video from Donut", "youtube_search_latest", {"channel": "Donut"}, False, False),
        ("Could you show me the most recent video from Donut Media", "youtube_search_latest", {"channel": "Donut Media"}, False, False),
        ("Hey Atlas, what's the latest upload from Linus Tech Tips?", "youtube_search_latest", {"channel": "Linus Tech Tips"}, False, False),

        # Hot mic state confirmations (hot_mic=True, youtube_active=False)
        ("Yes, play it", "youtube_play_pip", None, True, False),
        ("Yes, that one. Play it", "youtube_play_pip", None, True, False),
        ("No, not this one", "youtube_stay_results", None, True, False),
        ("No, don't need to play it", "youtube_stay_results", None, True, False),
        ("No, actually search for the latest video from BigTime", "youtube_search_latest", {"channel": "BigTime"}, True, False),

        # Playback control commands (hot_mic=False, youtube_active=True)
        ("Pause", "youtube_pause", None, False, True),
        ("Resume", "youtube_resume", None, False, True),
        ("Play", "youtube_resume", None, False, True),
        ("Next video", "youtube_next", None, False, True),
        ("Previous video", "youtube_prev", None, False, True),

        # === NEW TESTS: Search for latest video by channel (with search prefix) ===
        ("Search for the latest video by big time", "youtube_search_latest", {"channel": "big time"}, False, False),
        ("Search for the newest upload from Linus Tech Tips", "youtube_search_latest", {"channel": "Linus Tech Tips"}, False, False),
        ("Can you search for the latest video from Donut", "youtube_search_latest", {"channel": "Donut"}, False, False),
        ("Could you search for the newest video by MrBeast", "youtube_search_latest", {"channel": "MrBeast"}, False, False),
        ("Please search for the latest upload from Veritasium", "youtube_search_latest", {"channel": "Veritasium"}, False, False),

        # === NEW TESTS: General YouTube search (explicit youtube keyword) ===
        ("Search YouTube for Barcelona vs Real Madrid highlights", "youtube_search", {"query": "Barcelona vs Real Madrid highlights"}, False, False),
        ("Search on YouTube for fried chicken recipes", "youtube_search", {"query": "fried chicken recipes"}, False, False),
        ("Look up python tutorials on YouTube", "youtube_search", {"query": "python tutorials"}, False, False),
        ("Search on YouTube for the highlights between Real Madrid and Barcelona", "youtube_search", {"query": "the highlights between Real Madrid and Barcelona"}, False, False),
        ("Find on YouTube how to fix a leaky faucet", "youtube_search", {"query": "how to fix a leaky faucet"}, False, False),
        ("Search in YouTube for meditation music", "youtube_search", {"query": "meditation music"}, False, False),
    ]

    print("=== RUNNING YOUTUBE AGENT DIRECTIVES ROUTING TESTS ===")
    failed = 0
    for text, expected_tool, expected_data, hot_mic, youtube_active in test_cases:
        result = router.classify(text, hot_mic=hot_mic, youtube_active=youtube_active)
        tool = result.get("tool")
        data = result.get("data", {})

        is_tool_ok = (tool == expected_tool)
        is_data_ok = True
        if expected_data:
            for k, v in expected_data.items():
                if data.get(k) != v:
                    is_data_ok = False

        status = "PASS" if (is_tool_ok and is_data_ok) else "FAIL"
        if status == "FAIL":
            failed += 1

        print(f"\nQuery: '{text}' (hot_mic={hot_mic}, youtube_active={youtube_active})")
        print(f"Expected Tool: {expected_tool}, Expected Data: {expected_data}")
        print(f"Actual Tool:   {tool}, Actual Data:   {data}")
        print(f"Status:        {status}")

    print(f"\nTest Summary: {len(test_cases) - failed}/{len(test_cases)} Passed. Failed: {failed}")
    return failed == 0


if __name__ == "__main__":
    success = run_tests()
    sys.exit(0 if success else 1)
