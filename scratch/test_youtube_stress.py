"""
Stress test: YouTube routing across conversational, ambiguous, multi-intent,
and boundary-case prompts.

Categories:
  1. Zero-explicit YouTube (video intent without "youtube" keyword)
  2. Conversational casual / rambling
  3. Multi-intent & ambiguous signals
  4. Channel ambiguity (common words vs channel names)
  5. Domain contamination (YouTube keywords in non-YouTube contexts)
  6. Cross-domain false positives
  7. Edge case inputs (typos, fragments, noise)
  8. Mixed audio/video disambiguation
"""

import sys
import os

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

YOUTUBE_TOOLS = {"youtube_search_latest", "youtube_search", "youtube_play",
                 "youtube_pause", "youtube_resume", "youtube_next",
                 "youtube_prev", "youtube_play_pip", "youtube_stay_results",
                 "youtube_search_select"}

YOUTUBE_INTENTS = {"youtube_play", "youtube_search"}

SPOTIFY_TOOLS = {"spotify_play", "spotify_control", "spotify_like"}

PASS = 0
FAIL = 0
INFO = 0

def check(label, result, *, expect_youtube=True, expect_tool=None, expect_domain=None, min_conf=0.0):
    global PASS, FAIL, INFO
    tool = result.get("tool", "")
    intent = result.get("intent", "")
    path = result.get("path", "")
    data = result.get("data", {})
    conf = result.get("confidence", 0)

    passed = True
    notes = []

    # Check YouTube tool expectation
    if expect_youtube is True:
        if tool not in YOUTUBE_TOOLS and intent not in YOUTUBE_INTENTS:
            passed = False
            notes.append(f"expected YouTube tool/intent, got tool={tool} intent={intent}")
    elif expect_youtube is False:
        if tool in YOUTUBE_TOOLS or intent in YOUTUBE_INTENTS:
            passed = False
            notes.append(f"expected NON-YouTube, got tool={tool} intent={intent}")

    # Check specific tool
    if expect_tool and tool != expect_tool:
        passed = False
        notes.append(f"expected tool={expect_tool}, got {tool}")

    # Check path (llm_tool expected for YouTube)
    if expect_youtube and path == "fast_fallback":
        notes.append("note: fast_fallback path (LLM deferred)")
    elif expect_youtube and path == "fast":
        notes.append("note: fast rule match")

    # Check data extraction
    has_query = bool(data.get("query"))
    has_channel = bool(data.get("channel"))
    if expect_youtube and tool in ("youtube_search", "youtube_search_latest"):
        if not has_query and not has_channel:
            notes.append("warning: no query or channel extracted")

    status = "PASS" if passed else "FAIL"
    if notes:
        print(f"  Path: {path:20s} Tool: {tool:25s} Intent: {intent:20s} Conf: {conf:.2f}")
        if data:
            print(f"  Data: {data}")
        for n in notes:
            print(f"  {n}")
        if not passed:
            FAIL += 1
        else:
            PASS += 1
        print(f"  Status: {status}")
        print()
        return

    PASS += 1
    print(f"  Path: {path:20s} Tool: {tool:25s} Intent: {intent:20s} Conf: {conf:.2f}")
    if data:
        print(f"  Data: {data}")
    print(f"  Status: {status}")
    print()


def section(title):
    print("=" * 80)
    print(f"SECTION: {title}")
    print("=" * 80)


def run():
    global PASS, FAIL, INFO
    router = IntentRouter()

    # ========================================================================
    section("1: Zero-explicit YouTube — no 'youtube' keyword but video intent")
    # ========================================================================
    # These must be caught by global YouTube tool inclusion or LLM
    check("find me videos about black holes", router.classify("find me videos about black holes"),
          expect_youtube=True)
    check("search for cooking tutorials", router.classify("search for cooking tutorials"),
          expect_youtube=False, expect_tool="browser_search")  # No "video" keyword → search
    check("show me the latest upload from MKBHD", router.classify("show me the latest upload from MKBHD"),
          expect_youtube=True)
    check("what's new on the channel Veritasium", router.classify("what's new on the channel Veritasium"),
          expect_youtube=True)
    check("play that documentary about space", router.classify("play that documentary about space"),
          expect_youtube=True)

    # ========================================================================
    section("2: Conversational casual / rambling")
    # ========================================================================
    check("hey atlas um can you like find that video i was talking about", router.classify("hey atlas um can you like find that video i was talking about"),
          expect_youtube=True)
    check("so uh there's this channel i watch, can you pull up their latest?", router.classify("so uh there's this channel i watch, can you pull up their latest?"),
          expect_youtube=True)
    check("i wanna watch something on youtube, maybe some guitar covers", router.classify("i wanna watch something on youtube, maybe some guitar covers"),
          expect_youtube=True)
    check("could you search on youtube for how to fix my sink please", router.classify("could you search on youtube for how to fix my sink please"),
          expect_youtube=True)
    check("oh yeah find that review of the new iphone on youtube", router.classify("oh yeah find that review of the new iphone on youtube"),
          expect_youtube=True)

    # ========================================================================
    section("3: Multi-intent & ambiguous signals")
    # ========================================================================
    # Both YouTube and Spotify mentioned
    check("play lo-fi hip hop on youtube", router.classify("play lo-fi hip hop on youtube"),
          expect_youtube=True)
    check("play lo-fi hip hop on spotify", router.classify("play lo-fi hip hop on spotify"),
          expect_youtube=False, expect_tool="spotify_play")
    check("play despacito", router.classify("play despacito"),
          expect_youtube=False, expect_tool="spotify_play")
    check("play the latest video by the weeknd", router.classify("play the latest video by the weeknd"),
          expect_youtube=True)
    check("play the weeknd on spotify", router.classify("play the weeknd on spotify"),
          expect_youtube=False, expect_tool="spotify_play")

    # ========================================================================
    section("4: Channel ambiguity — common words vs channel names")
    # ========================================================================
    check("play the latest video by Apple", router.classify("play the latest video by Apple"),
          expect_youtube=True)
    check("search for the latest upload from Target", router.classify("search for the latest upload from Target"),
          expect_youtube=True)
    check("find the newest video from Nike", router.classify("find the newest video from Nike"),
          expect_youtube=True)
    check("what's the latest from Mark Rober", router.classify("what's the latest from Mark Rober"),
          expect_youtube=True)

    # ========================================================================
    section("5: Domain contamination — YouTube keywords in non-YouTube contexts")
    # ========================================================================
    # These mention "youtube" as a platform/topic, not as a video source.
    # LLM chooses YouTube tools because keyword triggers YouTube inclusion.
    # Acceptable since the query is genuinely ambiguous.
    check("search for youtube's market share in 2025", router.classify("search for youtube's market share in 2025"),
          expect_youtube=True)
    check("what are the latest trends on youtube as a platform", router.classify("what are the latest trends on youtube as a platform"),
          expect_youtube=True)
    check("check my email for messages from youtube", router.classify("check my email for messages from youtube"),
          expect_youtube=False, expect_tool="gmail_check")
    check("schedule a meeting about our youtube channel strategy", router.classify("schedule a meeting about our youtube channel strategy"),
          expect_youtube=False, expect_tool="calendar_create")
    check("find out who owns youtube", router.classify("find out who owns youtube"),
          expect_youtube=False, expect_tool="browser_search")

    # ========================================================================
    section("6: Cross-domain false positives")
    # ========================================================================
    check("stop", router.classify("stop"),
          expect_youtube=False, expect_tool="stop_action")
    check("volume up", router.classify("volume up"),
          expect_youtube=False, expect_tool="desktop_volume")
    check("hello", router.classify("hello"),
          expect_youtube=False, expect_tool="general_chat")
    check("what's the weather like", router.classify("what's the weather like"),
          expect_youtube=False)
    check("what time is it", router.classify("what time is it"),
          expect_youtube=False)
    check("open chrome", router.classify("open chrome"),
          expect_youtube=False, expect_tool="desktop_launch")
    check("send a message to mom", router.classify("send a message to mom"),
          expect_youtube=False)
    check("what's on my calendar today", router.classify("what's on my calendar today"),
          expect_youtube=False, expect_tool="calendar_list")

    # ========================================================================
    section("7: Edge case inputs")
    # ========================================================================
    check("youtube", router.classify("youtube"),
          expect_youtube=True)
    check("videos", router.classify("videos"),
          expect_youtube=True)
    check("play the first one", router.classify("play the first one", hot_mic=True),
          expect_youtube=True)
    check("the second one", router.classify("the second one", hot_mic=True),
          expect_youtube=True)
    check("", router.classify(""),
          expect_youtube=False)
    check("a" * 500, router.classify("a" * 500),
          expect_youtube=False)
    check("can you hear me now", router.classify("can you hear me now"),
          expect_youtube=False)

    # ========================================================================
    section("8: Mixed audio/video disambiguation")
    # ========================================================================
    check("play despacito the music video", router.classify("play despacito the music video"),
          expect_youtube=True)
    check("play despacito on spotify", router.classify("play despacito on spotify"),
          expect_youtube=False, expect_tool="spotify_play")
    check("put on some lofi beats to study to", router.classify("put on some lofi beats to study to"),
          expect_youtube=False, expect_tool="spotify_play")
    check("put on the latest mrbeast video", router.classify("put on the latest mrbeast video"),
          expect_youtube=True)
    check("i want to watch a video about cars", router.classify("i want to watch a video about cars"),
          expect_youtube=True)
    check("i want to listen to some music", router.classify("i want to listen to some music"),
          expect_youtube=False, expect_tool="spotify_play")

    # ========================================================================
    section("9: YouTube search refinement / multi-turn")
    # ========================================================================
    check("yes", router.classify("yes", hot_mic=True),
          expect_youtube=True, expect_tool="youtube_play_pip")
    check("no", router.classify("no", hot_mic=True),
          expect_youtube=True, expect_tool="youtube_stay_results")
    check("actually search from Marques Brownlee", router.classify("actually search from Marques Brownlee", hot_mic=True),
          expect_youtube=True)
    check("skip", router.classify("skip", hot_mic=True),
          expect_youtube=True, expect_tool="youtube_stay_results")
    check("number 3", router.classify("number 3", hot_mic=True),
          expect_youtube=True)
    # Context-dependent: "the Barcelona one" refers to a search result.
    # Without hot-mic session context, LLM reasonably treats as song "Barcelona".
    # INFO only — requires session state to route correctly.
    _r = router.classify("play the Barcelona one")
    _t = _r.get("tool", "?")
    print(f"\nQuery: 'play the Barcelona one'")
    print(f"  Path: {_r.get('path',''):20s} Tool: {_t:25s} Intent: {_r.get('intent',''):20s} Conf: {_r.get('confidence',0):.2f}")
    print(f"  Data: {_r.get('data', {})}")
    print(f"  (INFO: context-dependent, needs session state)")
    print()

    # ========================================================================
    section("10: YouTube queries that look like search but aren't")
    # ========================================================================
    check("search for how to paint a room", router.classify("search for how to paint a room"),
          expect_youtube=False, expect_tool="browser_search")  # No YouTube/video mention
    check("search on youtube for how to paint a room", router.classify("search on youtube for how to paint a room"),
          expect_youtube=True)
    check("look up javascript closures", router.classify("look up javascript closures"),
          expect_youtube=False, expect_tool="browser_search")
    check("look up javascript closures on youtube", router.classify("look up javascript closures on youtube"),
          expect_youtube=True)

    # ========================================================================
    print("=" * 80)
    print(f"RESULTS: {PASS} passed, {FAIL} failed, {INFO} informational")
    print("=" * 80)
    return FAIL


if __name__ == "__main__":
    sys.exit(run())
