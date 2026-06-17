import sys, os, time, threading, json, io, logging
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env")
if os.path.exists(env_path):
    with open(env_path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ[k.strip()] = v.strip()

from core.logger import logger
from core.router import IntentRouter
from core.tools.desktop_agent import DesktopToolWrapper
from core.tools.dispatcher import TaskDispatcher
from modules.whatsapp.agent import WhatsAppAgent
from modules.whatsapp.state import WAState, WAContext

log_capture = io.StringIO()
log_handler = logging.StreamHandler(log_capture)
log_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S"))
logger.addHandler(log_handler)

class MockHud:
    def __init__(self): self.events = []
    def set_wa_state(self, **kw): self.events.append(("set_wa_state", kw))
    def add_event(self, cat, msg): self.events.append(("add_event", f"{cat}: {msg}"))
    def set_pending_action(self, **kw): self.events.append(("set_pending_action", kw))
    def clear_pending_action(self): self.events.append(("clear_pending_action",))
    def set_microphone(self, **kw): pass
    def add_conversation(self, *a): pass
    def set_browser(self, **kw): pass
    def set_camera(self, **kw): pass

class MockSpeaker:
    def __init__(self): self.said = []
    @staticmethod
    def _safe(s): return s.encode('ascii', 'replace').decode('ascii') if isinstance(s, str) else str(s)
    def speak(self, text):
        self.said.append(text)
        if text:
            print(f"  [TTS] {self._safe(text[:120])}")
    def speak_async(self, text): self.speak(text)

class MockBrain:
    class MockClient:
        def chat(self, *a, **kw):
            class R:
                def __init__(self):
                    self.choices = [type("c",(),{"message":type("m",(),{"content":"I'm not sure about that."})})()]
            return R()
    def __init__(self):
        self.cloud_client = self.MockClient()
        self.local_client = self.MockClient()
        self.gemma_client = self.MockClient()
    def generate_response(self, text, **kw): return "I can help with that."
    def warmup(self): pass

config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "config", "settings.yaml")
import yaml
with open(config_path) as f:
    config = yaml.safe_load(f)

hud = MockHud()
speaker = MockSpeaker()
brain = MockBrain()

SEP = "-" * 60
print(SEP)
print("ATLAS WhatsApp Module - Flow A: Opening Messages in Browser")
print(SEP)

# Initialize WhatsApp Agent
print("\n[SETUP] Initializing WhatsApp agent...")
wa = WhatsAppAgent(config=config, hud=hud, brain=brain, speaker=speaker)
wa._auto_start = False
wa._start_bridge_process = lambda: None

# Manually set up the agent without starting the bridge
wa._initialized = True
wa.context.state = WAState.IDLE
wa._loop_thread = threading.Thread(target=lambda: None)
print(f"[SETUP] WhatsApp initialized (mock): {wa.is_initialized}")

# Populate contacts cache with test contacts
wa._contact_cache = [
    {"id": "919999999991@c.us", "name": "Mom", "number": "919999999991"},
    {"id": "919999999992@c.us", "name": "Aditya", "number": "919999999992"},
    {"id": "919999999993@c.us", "name": "Shayaan", "number": "919999999993"},
]
wa._resolver.rebuild(wa._contact_cache)
print(f"[SETUP] Contacts cached: {len(wa.get_cached_contacts())}")

# Create mock notification
mock_notification = {
    "chat_id": "919999999993@c.us",
    "contact_name": "Shayaan",
    "body": "Hey, are you coming to the party?",
    "timestamp": time.time(),
    "has_media": False,
    "is_group": False,
}

# Initialize Router
print("[SETUP] Initializing IntentRouter...")
router = IntentRouter(config_path)

class MockWakeEngine:
    def resume(self): pass
    def pause(self): pass

class MockCore:
    def __init__(self):
        self.whatsapp = wa
        self.desktop = None
        self.active_context = None
        self.pending_input_task = None
        self.speaker = speaker
        self.hud = hud
        self.brain = brain
        self.files = None
        self._confirm_timer = None
        self.wake_engine = MockWakeEngine()
    def _naturalize(self, t): return t
    def _abort_current_task(self): pass
    def _cancel_confirm_timer(self): pass
    def _start_followup_listening(self): pass
    def _trigger_followup_if_needed(self): pass
    def _start_hot_mic_listening(self): pass
    def _play_filler(self, *a): pass
    def get_active_email_session(self): return None
    def _is_confirmation(self, t): return False
    def _is_rejection(self, t): return False
    def handle_hud_deny(self):
        self.active_context = None
        self.pending_input_task = None

mock_core = MockCore()
dtw = DesktopToolWrapper(config_path)
dtw.set_core(mock_core)
mock_core.desktop = dtw

def dispatch_tool_route(text, classification, stop_event=None):
    intent = classification.get("intent", "")
    tool = classification.get("tool", intent)
    data = classification.get("data") or {}
    print(f"  [DISPATCH] tool={tool}, intent={intent}, data={data}")
    if intent == "whatsapp_send":
        payload = {"app": "whatsapp", "action": "send", **data}
        TaskDispatcher.process_desktop_task(mock_core, text, data_override=payload)
        return True
    if intent == "whatsapp_check":
        payload = {"app": "whatsapp", **data}
        if "action" not in payload:
            payload["action"] = "check"
        TaskDispatcher.process_desktop_task(mock_core, text, data_override=payload)
        return True
    if tool.startswith("whatsapp_"):
        payload = {"app": "whatsapp", **data}
        payload.setdefault("action", tool.removeprefix("whatsapp_"))
        TaskDispatcher.process_desktop_task(mock_core, text, data_override=payload)
        return True
    return False

def run_test(number, prompt, description, setup_fn=None):
    speaker.said.clear()
    hud.events.clear()

    if setup_fn:
        setup_fn()

    print(f"\n{SEP}")
    print(f"Test {number}: [{prompt}]")
    print(f"  Expect: {description}")
    print(SEP)

    classification = router.classify(prompt)
    intent = classification.get("intent", "")
    tool = classification.get("tool", "")
    data = classification.get("data", {})
    path = classification.get("path", "")
    print(f"  [CLASSIFY] intent={intent}, tool={tool}, data={data}, path={path}")

    if path in ("fast", "fast_fallback", "llm_tool") and dispatch_tool_route(prompt, classification):
        print(f"  [DISPATCH] Routed to WhatsApp agent")
    else:
        print(f"  [DISPATCH] Not routed (falls through to brain response)")
        resp = brain.generate_response(prompt)
        speaker.speak(resp)

    def _safe(s): return s.encode('ascii', 'replace').decode('ascii') if isinstance(s, str) else str(s)
    print(f"  [RESULT] TTS: {_safe(str(speaker.said))}")
    print(f"  [RESULT] WA state: {wa.context.state.value}, active_chat_id={wa.context.active_chat_id}, active_chat_name={wa.context.active_chat_name}")

# ===== FLOW A: Opening Messages in Browser =====

# Mock browser methods to avoid needing a real bridge
original_browser_navigate = wa.browser_navigate_to_chat
original_browser_show = wa.browser_show
original_browser_hide = wa.browser_hide
original_navigate_to_contact = wa.navigate_to_contact
original_open_from_notification = wa.open_browser_to_notification

def _mock_browser_navigate(chat_id):
    print(f"  [MOCK] browser_navigate_to_chat({chat_id})")
    # Still update context state so our tests can verify
    wa.context.active_chat_id = chat_id
    # Resolve contact name from cache
    for c in wa._contact_cache:
        if c["id"] == chat_id:
            wa.context.active_chat_name = c.get("name", "Unknown")
            break

def _mock_browser_show():
    print(f"  [MOCK] browser_show()")
    wa.context.state = WAState.BROWSER_VISIBLE
    return True

def _mock_browser_hide():
    print(f"  [MOCK] browser_hide()")
    wa.context.state = WAState.IDLE
    return True

def _mock_navigate_to_contact(contact_query):
    print(f"  [MOCK] navigate_to_contact({contact_query})")
    resolved = wa.resolve_contact(contact_query)
    if resolved["status"] == "found":
        contact = resolved["contact"]
        wa.context.active_chat_id = contact["id"]
        wa.context.active_chat_name = contact.get("name", contact_query)
        wa.context.state = WAState.BROWSER_VISIBLE
        return contact["id"]
    return None

def _mock_open_from_notification():
    print(f"  [MOCK] open_browser_to_notification()")
    notif = wa.context.last_notification
    if not notif:
        return False
    chat_id = notif.get("chat_id", "")
    contact_name = notif.get("contact_name", "Unknown")
    wa.context.active_chat_id = chat_id
    wa.context.active_chat_name = contact_name
    wa.context.state = WAState.BROWSER_VISIBLE
    return True

wa.browser_navigate_to_chat = _mock_browser_navigate
wa.browser_show = _mock_browser_show
wa.browser_hide = _mock_browser_hide
wa.navigate_to_contact = _mock_navigate_to_contact
wa.open_browser_to_notification = _mock_open_from_notification

# Pre-seed notification for tests 2.1-2.4
def set_notification():
    wa.context.state = WAState.IDLE
    wa.context.last_notification = mock_notification
    print(f"  [SETUP] Notification seeded: from {mock_notification['contact_name']}")

# Clear notification for tests 2.5-2.6
def clear_notification():
    wa.context.last_notification = None
    wa.context.active_chat_id = None
    wa.context.active_chat_name = None
    wa.context.state = WAState.IDLE
    print(f"  [SETUP] Notification cleared, state reset to IDLE")

# ---- Test 2.1 ----
run_test("2.1", "Open it on WhatsApp",
    "Navigate visible browser to Shayaan's chat. context.active_chat_id = Shayaan. TTS: 'Opening Shayaan's chat.'",
    setup_fn=set_notification)

# ---- Test 2.2 ----
run_test("2.2", "Show me this message on WhatsApp",
    "Same as 2.1. Tests demonstrative 'this.'",
    setup_fn=set_notification)

# ---- Test 2.3 ----
run_test("2.3", "Show it to me on WhatsApp",
    "Same as 2.1. Tests pronoun reordering.",
    setup_fn=set_notification)

# ---- Test 2.4 ----
run_test("2.4", "Open that on WhatsApp",
    "Same as 2.1. Tests 'that' reference.",
    setup_fn=set_notification)

# ---- Test 2.5 ----
run_test("2.5", "Open it on WhatsApp",
    "TTS: 'I'm not sure which message you mean. You have no recent notifications.' State remains IDLE.",
    setup_fn=clear_notification)

# ---- Test 2.6 ----
run_test("2.6", "Open WhatsApp",
    "Ambiguous. Opens browser or defaults to last active.",
    setup_fn=clear_notification)

# ---- Test 2.7 ----
run_test("2.7", "Show me Mom's messages on WhatsApp",
    "Navigate to Mom's chat directly. Tests explicit contact without notification context.",
    setup_fn=clear_notification)

# ---- Test 2.8 ----
run_test("2.8", "Open WhatsApp and show me Aditya's chat",
    "Compound command. Router extracts contact, navigates.",
    setup_fn=clear_notification)

print(f"\n{SEP}")
print("FLOW A TEST SUITE COMPLETE")
print(SEP)

logger.removeHandler(log_handler)
