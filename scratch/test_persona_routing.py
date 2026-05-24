import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core.router import IntentRouter


def test_persona_routing():
    """Test that persona switch phrases are caught by fast regex rules."""
    # Load config to instantiate the router
    import yaml
    with open(os.path.join(PROJECT_ROOT, "config", "settings.yaml"), "r") as f:
        cfg = yaml.safe_load(f)

    router = IntentRouter(cfg)

    test_cases = [
        # (input_text, expected_intent, expected_persona)
        ("switch to casual mode", "persona_switch", "friend"),
        ("switch to formal mode", "persona_switch", "butler"),
        ("protocol jarvis", "persona_switch", "butler"),
        ("protocol friday", "persona_switch", "friend"),
        ("initiate protocol butler", "persona_switch", "butler"),
        ("activate friend mode", "persona_switch", "friend"),
        ("initiate butler protocol", "persona_switch", "butler"),
        ("enable casual mode", "persona_switch", "friend"),
    ]

    all_passed = True
    for text, expected_intent, expected_persona in test_cases:
        result = router.classify(text)
        intent = result.get("intent", "")
        persona = result.get("data", {}).get("persona", "")
        path = result.get("path", "")

        passed = intent == expected_intent and persona == expected_persona and path == "fast"
        status = "PASS" if passed else "FAIL"
        if not passed:
            all_passed = False
        print(f"[{status}] \"{text}\" -> intent={intent} persona={persona} path={path}")

    print(f"\n{'All tests passed!' if all_passed else 'Some tests FAILED.'}")
    return all_passed


if __name__ == "__main__":
    success = test_persona_routing()
    sys.exit(0 if success else 1)
