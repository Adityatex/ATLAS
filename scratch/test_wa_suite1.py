import sys, os, time, threading, json, io, logging
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Load .env FIRST, before any other imports that might depend on env vars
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
from modules.whatsapp.agent import WhatsAppAgent
from modules.whatsapp.state import WAState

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
print("ATLAS WhatsApp Module - Test Suite 1")
print(SEP)

# Initialize WhatsApp Agent - connect to running bridge without killing it
print("\n[SETUP] Connecting to running WA bridge...")
wa = WhatsAppAgent(config=config, hud=hud, brain=brain, speaker=speaker)
# Don't kill the bridge process; just connect to it
if hasattr(wa, '_bridge_process') and wa._bridge_process is None:
    pass
wa._auto_start = False
# Replace _start_bridge_process with a no-op so it doesn't kill the running bridge
wa._start_bridge_process = lambda: None
wa.start()
if wa.is_initialized:
    print(f"[SETUP] WhatsApp initialized: {wa.is_initialized}")
    wa.refresh_contacts()
    print(f"[SETUP] Contacts cached: {len(wa.get_cached_contacts())}")
else:
    print("[SETUP] WhatsApp not connected - QR scan needed. Tests 1.1-1.5/1.7-1.8 will hit 'not connected' path.")

# Initialize Router
print("[SETUP] Initializing IntentRouter...")
router = IntentRouter(config_path)

# Desktop Tool Wrapper with mock core
class MockWakeEngine:
    def resume(self): pass
    def pause(self): pass

class MockCore:
    def __init__(self):
        self.whatsapp = wa
        self.desktop = None  # will be set after DesktopToolWrapper creation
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

from core.tools.dispatcher import TaskDispatcher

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
        payload = {"app": "whatsapp", "action": "check", **data}
        TaskDispatcher.process_desktop_task(mock_core, text, data_override=payload)
        return True
    return False

def run_test(number, prompt, description):
    speaker.said.clear()
    hud.events.clear()
    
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
    
    if path in ("fast", "llm_tool") and dispatch_tool_route(prompt, classification):
        print(f"  [DISPATCH] Routed to WhatsApp agent")
    else:
        print(f"  [DISPATCH] Not routed (falls through to brain response)")
        resp = brain.generate_response(prompt)
        speaker.speak(resp)
    
    def _safe(s): return s.encode('ascii', 'replace').decode('ascii') if isinstance(s, str) else str(s)
    print(f"  [RESULT] TTS: {_safe(str(speaker.said))}")
    wa_events = [e for e in hud.events if e[0] == "set_wa_state"]
    if wa_events:
        s = wa_events[-1][1]
        print(f"  [RESULT] HUD: status={s.get('status')}, unread={s.get('unread')}, last_contact={_safe(str(s.get('last_contact', '')))}")
    else:
        print(f"  [RESULT] HUD: no wa_state update")

# ===== TEST SUITE 1: Notification & Discovery =====
tests = [
    ("1.1", "do I have any new messages",       "Query unread count with TTS summary"),
    ("1.2", "any WhatsApp messages",            "Shortened form regex match"),
    ("1.3", "who texted me",                    "Colloquial phrasing"),
    ("1.4", "did anyone message me on WhatsApp", "Conditional phrasing"),
    ("1.5", "check my messages",                "Minimal command"),
    ("1.6", None,                               "No speech (VAD timeout) - simulated"),
    ("1.7", "do I have new messages",           "Zero unread state"),
    ("1.8", "show me my recent WhatsApp notifications", "HUD-only update, no TTS"),
]

for num, prompt, desc in tests:
    if prompt is None:
        print(f"\n{SEP}")
        print(f"Test 1.6: [no speech / VAD timeout]")
        print(f"  Expect: {desc}")
        print(SEP)
        print("  [VAD TIMEOUT] No speech detected within pre_speech_timeout")
        print("  [VAD] Capture ended with no speech. Resetting VAD and re-arming wake word.")
        continue
    run_test(num, prompt, desc)

if wa.is_initialized:
    print(f"\n{SEP}")
    print("Checking actual unread messages via bridge...")
    try:
        result = wa.check_unread_messages(silent=False)
        print(f"  check_unread_messages() returned: {result}")
    except Exception as e:
        print(f"  check_unread_messages() failed: {e}")
print(f"\n{SEP}")
print("TEST SUITE 1 COMPLETE")
print(SEP)

wa.stop()
logger.removeHandler(log_handler)
