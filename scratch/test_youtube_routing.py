"""
Test YouTube routing with LLM-first (reverse polarity) architecture.

This tests both:
1. Urgent fast rules still work (stop, volume, playback controls, basic chat)
2. Conversational YouTube prompts are routed by the LLM (Groq) correctly
"""
import sys
import os

# Load .env for Groq API key (same as main.py does)
_env_path = os.path.join(os.path.abspath(os.path.dirname(__file__)), "..", ".env")
if os.path.exists(_env_path):
    with open(_env_path, "r", encoding="utf-8") as _f:
        for _line in _f:
            _line = _line.strip()
            if _line and not _line.startswith("#") and "=" in _line:
                _key, _val = _line.split("=", 1)
                os.environ.setdefault(_key.strip(), _val.strip())

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from core.router import IntentRouter

def print_result(text, result, category=""):
    path = result.get("path", "?")
    tool = result.get("tool", "?")
    intent = result.get("intent", "?")
    data = result.get("data", {})
    confidence = result.get("confidence", 0)
    rule = result.get("matched_rule", "")
    print(f"  Path: {path:20s} Tool: {tool:25s} Intent: {intent:20s} Conf: {confidence:.2f}")
    if data:
        print(f"  Data: {data}")
    if rule:
        print(f"  Rule: {rule}")
    print()

def run_tests():
    router = IntentRouter()

    all_pass = True

    # === SECTION 1: Urgent fast rules (should still route instantly, not via LLM) ===
    print("=" * 80)
    print("SECTION 1: URGENT FAST RULES (should NOT go through LLM)")
    print("=" * 80)

    urgent_tests = [
        ("Stop", "stop_action"),
        ("Pause", "youtube_pause", True),
        ("Resume", "youtube_resume", True),
        ("Next video", "youtube_next", True),
        ("Previous video", "youtube_prev", True),
        ("Hello", "general_chat"),
        ("Thank you", "general_chat"),
        ("Volume up", "desktop_volume"),
    ]

    for test in urgent_tests:
        text = test[0]
        if len(test) > 2:
            youtube_active = test[2]
            result = router.classify(text, youtube_active=youtube_active)
        else:
            result = router.classify(text)

        is_fast = result.get("path") == "fast"
        tool_match = result.get("tool") == test[1]
        status = "PASS" if (is_fast and tool_match) else "FAIL"
        if status == "FAIL":
            all_pass = False

        print(f"\nQuery: '{text}'")
        print_result(text, result)
        print(f"Status: {status}")

    # === SECTION 2: Conversational YouTube prompts (should go through LLM / Groq) ===
    print("=" * 80)
    print("SECTION 2: CONVERSATIONAL YOUTUBE PROMPTS (LLM should route)")
    print("=" * 80)

    youtube_tests = [
        # Latest video by channel prompts
        "Search for the latest video by big time",
        "Search for the newest upload from Linus Tech Tips",
        "Can you search for the latest video from Donut",
        "Please search for the latest upload from Veritasium",
        "What's the latest video from MrBeast",
        "Play the latest video from BigTime",

        # General YouTube search prompts
        "Search YouTube for Barcelona vs Real Madrid highlights",
        "Search on YouTube for fried chicken recipes",
        "Look up python tutorials on YouTube",
        "Find on YouTube how to fix a leaky faucet",
        "Search on YouTube for the highlights between Real Madrid and Barcelona",

        # Ambiguous prompts (no explicit "youtube" or "latest video" keywords)
        "Find videos about space exploration",
        "Show me cooking tutorials",
    ]

    for text in youtube_tests:
        result = router.classify(text)
        path = result.get("path")
        tool = result.get("tool")
        confidence = result.get("confidence", 0)

        # Determine expected behavior
        is_llm = (path == "llm_tool")
        is_fast_fallback = (path == "fast_fallback")
        is_youtube_tool = tool in ("youtube_search_latest", "youtube_search", "youtube_play")

        has_channel_or_query = bool(
            result.get("data", {}).get("channel") or
            result.get("data", {}).get("query")
        )

        # Accept: LLM handled it with a YouTube tool and extracted data, OR
        # fast fallback handled it (means LLM failed but fast rules caught it)
        ok = (is_youtube_tool and is_llm and has_channel_or_query) or \
             (is_youtube_tool and is_fast_fallback and has_channel_or_query)
        status = "PASS" if ok else "INFO"

        print(f"\nQuery: '{text}'")
        print_result(text, result)
        print(f"Status: {status}")

    # === SECTION 3: Hot-mic prompts (should still use fast rules) ===
    print("=" * 80)
    print("SECTION 3: HOT-MIC PROMPTS (should be fast rules)")
    print("=" * 80)

    hot_mic_tests = [
        ("Yes", "youtube_play_pip"),
        ("Play it", "youtube_play_pip"),
        ("No", "youtube_stay_results"),
        ("Skip", "youtube_stay_results"),
        ("Actually search from BigTime", "youtube_search_latest"),
    ]

    for text, expected_tool in hot_mic_tests:
        result = router.classify(text, hot_mic=True)
        is_fast = result.get("path") == "fast"
        tool_match = result.get("tool") == expected_tool
        status = "PASS" if (is_fast and tool_match) else "FAIL"
        if status == "FAIL":
            all_pass = False

        print(f"\nQuery: '{text}'")
        print_result(text, result)
        print(f"Status: {status}")

    print("=" * 80)
    if all_pass:
        print("ALL URGENT AND HOT-MIC TESTS PASSED")
    else:
        print("SOME URGENT OR HOT-MIC TESTS FAILED — review above")
    print("YouTube conversational prompts are informational (no pass/fail)")
    print("=" * 80)


if __name__ == "__main__":
    run_tests()
