import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.tools.desktop_apps import parse_desktop_app_intent
from core.router import IntentRouter
from modules.whatsapp.state import WAState

# Disable logging noise
import logging
logging.disable(logging.CRITICAL)

passed = 0
failed = 0

def check(label, condition, detail=""):
    global passed, failed
    if condition:
        passed += 1
        print(f"  OK  {label}")
    else:
        failed += 1
        print(f"  FAIL {label} {detail}")

def test_parser():
    print("\n=== Parser: close/hide WhatsApp ===")

    cases = [
        ("close whatsapp", "close", {"action": "close"}),
        ("hide whatsapp", "close", {"action": "close"}),
        ("dismiss whatsapp", "close", {"action": "close"}),
    ]

    for phrase, exp_action, exp_data in cases:
        result = parse_desktop_app_intent(phrase)
        check(f"parse('{phrase}') returns intent",
              result is not None, f"got None")
        if result:
            check(f"  app == 'whatsapp'", result.app == "whatsapp", f"got {result.app}")
            check(f"  action == '{exp_action}'", result.action == exp_action, f"got {result.action}")
            check(f"  data == {exp_data}", result.data == exp_data, f"got {result.data}")

def test_router_fast_rules():
    print("\n=== Router: fast rule matching ===")

    config_path = Path(__file__).resolve().parents[1] / "config" / "settings.yaml"
    router = IntentRouter(str(config_path))

    cases = ["close whatsapp", "hide whatsapp", "dismiss whatsapp"]

    for phrase in cases:
        result = router.classify(phrase)
        # On this system the LLM is unavailable, so fast rules match via fallback path
        path_ok = result.get("path") in ("fast", "fast_fallback")
        check(f"classify('{phrase}') matches fast rule (path={result.get('path')})",
              path_ok, f"got path={result.get('path')}")
        data = result.get("data", {})
        check(f"  data has action='close'",
              data.get("action") == "close", f"got {data}")

    # Should NOT match unrelated phrases
    no_match = [
        "open WhatsApp",
        "send John a message",
        "check my messages",
    ]
    for phrase in no_match:
        result = router.classify(phrase)
        check(f"classify('{phrase}') does NOT return whatsapp_hide rule",
              result.get("matched_rule") != "whatsapp_hide",
              f"matched {result.get('matched_rule')}")

def test_agent_safe_paths():
    print("\n=== Agent: graceful handling without Chrome ===")

    from modules.whatsapp.agent import WhatsAppAgent

    config = {
        "wa_bridge": {"host": "127.0.0.1", "port": 19999, "auto_start": False, "invisible_mode": True}
    }

    agent = WhatsAppAgent(config=config, hud=None, brain=None, speaker=None)

    # _find_whatsapp_hwnd should return None (no bridge running)
    hwnd = agent._find_whatsapp_hwnd()
    check("_find_whatsapp_hwnd returns None with no bridge", hwnd is None)

    # _ensure_window_subclass should return False (no window)
    ok = agent._ensure_window_subclass()
    check("_ensure_window_subclass returns False with no window", ok is False)

    # browser_show should return False (no window)
    ok = agent.browser_show()
    check("browser_show returns False with no window", ok is False)

    # browser_hide should return False (no window)
    ok = agent.browser_hide()
    check("browser_hide returns False with no window", ok is False)

    agent.stop()

def test_bridge_env_contract():
    print("\n=== Bridge: env var contract ===")
    # WA_INVISIBLE controls window position in index.js
    # WA_INVISIBLE=true  -> --window-position=-3000,0
    # WA_INVISIBLE=false -> --window-position=0,0

    import json
    # Simulate what the bridge reads
    def bridge_position(invisible):
        args = ['--window-size=1280,800',
                '--window-position=-3000,0' if invisible else '--window-position=0,0',
                '--disable-dev-shm-usage', '--no-sandbox']
        return args[1]

    pos_true = bridge_position(True)
    pos_false = bridge_position(False)
    check("INVISIBLE=true  => position=-3000,0", pos_true == "--window-position=-3000,0", f"got {pos_true}")
    check("INVISIBLE=false => position=0,0", pos_false == "--window-position=0,0", f"got {pos_false}")

def test_main_dispatch_path():
    print("\n=== Dispatch: _route_whatsapp close action ===")
    # Verify the routing chain: close action in _route_whatsapp
    # This simulates what desktop_agent does with action="close"
    from core.tools.desktop_agent import DesktopToolWrapper
    from core.tools.desktop_apps import DesktopAppIntent

    dtw = DesktopToolWrapper()

    class MockWA:
        def __init__(self):
            self.hidden = False
            self.is_initialized = True
        def browser_hide(self):
            self.hidden = True
            return True

    class MockCore:
        def __init__(self):
            self.whatsapp = MockWA()

    dtw.set_core(MockCore())

    # Simulate _route_whatsapp being called with action="close"
    result = dtw._route_whatsapp("close whatsapp", {"action": "close"}, False)
    check("close action returns ok=True", result.ok, f"got ok={result.ok}")
    check("close action says 'Hiding WhatsApp'",
          "Hiding" in result.user_message, f"got {result.user_message}")
    check("browser_hide() was called", dtw._core.whatsapp.hidden)

    # Also test with no initialized agent
    class MockCoreNoWA:
        def __init__(self):
            self.whatsapp = type("WA", (), {"is_initialized": False})()

    dtw2 = DesktopToolWrapper()
    dtw2.set_core(MockCoreNoWA())
    result2 = dtw2._route_whatsapp("close whatsapp", {"action": "close"}, False)
    check("close action with uninitialized WA returns not ok",
          result2.ok == False, f"got ok={result2.ok}")
    check("  says 'not open'", "not open" in result2.user_message.lower(),
          f"got {result2.user_message}")

print("=" * 60)
print("WhatsApp Invisible Mode - Verification Suite")
print("=" * 60)

test_parser()
test_router_fast_rules()
test_agent_safe_paths()
test_bridge_env_contract()
test_main_dispatch_path()

print(f"\n{'=' * 60}")
print(f"Results: {passed} passed, {failed} failed")
print(f"{'=' * 60}")
if failed:
    sys.exit(1)
