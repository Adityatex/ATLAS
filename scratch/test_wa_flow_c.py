import sys, os, time, threading, json, io, logging, re
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.logger import logger
from core.router import IntentRouter
from core.tools.desktop_agent import DesktopToolWrapper
from core.tools.dispatcher import TaskDispatcher
from modules.whatsapp.agent import WhatsAppAgent
from modules.whatsapp.state import WAState, WAContext

class MockHud:
    def __init__(self):
        self.events = []
        self.pending_action = None
    def set_wa_state(self, **kw):
        self.events.append(("set_wa_state", kw))
    def add_event(self, cat, msg):
        self.events.append(("add_event", f"{cat}: {msg}"))
    def set_pending_action(self, **kw):
        self.pending_action = kw
        self.events.append(("set_pending_action", kw))
    def clear_pending_action(self):
        self.pending_action = None
        self.events.append(("clear_pending_action",))
    def set_microphone(self, **kw): pass
    def add_conversation(self, *a): pass
    def set_browser(self, **kw): pass
    def set_camera(self, **kw): pass

class MockSpeaker:
    def __init__(self):
        self.said = []
    def speak(self, text):
        self.said.append(text)
        print(f"  [TTS] {text}")
    def speak_async(self, text):
        self.speak(text)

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

print("\n[SETUP] Initializing mock WhatsApp agent...")
wa = WhatsAppAgent(config=config, hud=hud, brain=brain, speaker=speaker)
wa._auto_start = False
wa._start_bridge_process = lambda: None
wa._initialized = True
wa.context.state = WAState.IDLE

# Populate contacts cache for Flow C
wa._contact_cache = [
    {"id": "919876543201@c.us", "name": "Aditya", "number": "919876543201"},
    {"id": "919876543202@c.us", "name": "Mom", "number": "919876543202"},
    {"id": "919876543203@c.us", "name": "Vakar", "number": "919876543203"},
    {"id": "919876543204@c.us", "name": "Rahul Sharma", "number": "919876543204"},
    {"id": "919876543205@c.us", "name": "Rahul Verma", "number": "919876543205"},
    {"id": "919876543206@c.us", "name": "Shayaan", "number": "919876543206"},
    {"id": "120363043818318182@g.us", "name": "Project Alpha", "number": "120363043818318182", "isGroup": True},
]
wa._resolver.rebuild(wa._contact_cache)
print(f"[SETUP] Contacts cached: {len(wa.get_cached_contacts())}")

# Rebind browser methods
navigated_chats = []
typed_messages = []
current_chat_id = "919876543206@c.us" # active chat starts as Shayaan

def _mock_browser_navigate(chat_id):
    global current_chat_id
    print(f"  [MOCK] browser_navigate({chat_id})")
    navigated_chats.append(chat_id)
    current_chat_id = chat_id

def _mock_browser_type(text):
    print(f"  [MOCK] browser_type('{text}')")
    typed_messages.append(text)
    return {"success": True}

def _mock_get_current_chat():
    global current_chat_id
    for c in wa._contact_cache:
        if c["id"] == current_chat_id:
            return c
    return None

def _mock_browser_press_key(key):
    print(f"  [MOCK] browser_press_key('{key}')")

def _mock_sync(coro, timeout=15.0):
    # Mock return values for browser calls
    import inspect
    coro_name = coro.__name__ if hasattr(coro, "__name__") else str(coro)
    if "get_active_chat_has_text" in coro_name:
        return False
    return {"success": True}

wa.browser_navigate_to_chat = _mock_browser_navigate
wa.browser_type_message = _mock_browser_type
wa.browser_press_key = _mock_browser_press_key
wa._orchestrator._get_current_chat = _mock_get_current_chat
wa._sync = _mock_sync

from main import AtlasCore

# Create Mock Core subclassing AtlasCore but overriding standard startup
class TestingCore(AtlasCore):
    def __init__(self):
        super().__init__(config_path)
        self.whatsapp = wa
        self.speaker = speaker
        self.hud = hud
        self.brain = brain
        wa.core = self
        
    def start(self): pass
    def stop(self): pass
    def _finalize_task_flow(self, stop_event=None): pass
    def _start_followup_listening(self):
        print("  [SYSTEM] Follow-up listening triggered.")

core = TestingCore()

# Setup tests
def reset_state():
    global current_chat_id, navigated_chats, typed_messages
    navigated_chats.clear()
    typed_messages.clear()
    current_chat_id = "919876543206@c.us" # Shayaan is active chat
    wa.context.state = WAState.BROWSER_VISIBLE
    wa.context.active_chat_id = "919876543206@c.us"
    wa.context.active_chat_name = "Shayaan"
    wa.context.pending_message = None
    core.active_context = None
    core.pending_input_task = None
    speaker.said.clear()
    hud.events.clear()

SEP = "=" * 70

print(SEP)
print("RUNNING FLOW C TESTS")
print(SEP)

# Test 4.1
reset_state()
print("\nTest 4.1: Send a message to Aditya that I'll be eating out tonight. Gonna be late.")
core._handle_input_text("Send a message to Aditya that I'll be eating out tonight. Gonna be late.")
assert "919876543201@c.us" in navigated_chats, "Should navigate to Aditya"
assert "I'll be eating out tonight. Gonna be late." in typed_messages, "Should type message"
assert core.active_context and core.active_context["task"] == "whatsapp_browser_send", "Should wait for confirm"

# Test 4.2
reset_state()
print("\nTest 4.2: Text Mom saying I'm fine")
core._handle_input_text("Text Mom saying I'm fine")
assert "919876543202@c.us" in navigated_chats, "Should navigate to Mom"
assert "I'm fine" in typed_messages, "Should type message"
assert core.active_context and core.active_context["task"] == "whatsapp_browser_send", "Should wait for confirm"

# Test 4.3
reset_state()
print("\nTest 4.3: Send a message to Vakar that the meeting is cancelled (simulating Whisper 'wacar')")
core._handle_input_text("Send a message to wacar that the meeting is cancelled")
assert "919876543203@c.us" in navigated_chats, "Should resolve phonetic wacar to Vakar"
assert "the meeting is cancelled" in typed_messages, "Should type message"
assert core.active_context and core.active_context["task"] == "whatsapp_browser_send", "Should wait for confirm"

# Test 4.4 & 4.5
reset_state()
print("\nTest 4.4: Send a message to Rahul that I'll call him later")
core._handle_input_text("Send a message to Rahul that I'll call him later")
assert core.active_context and core.active_context["task"] == "whatsapp_disambiguate", "Should prompt to disambiguate"
assert any("Rahul Sharma or Rahul Verma" in s for s in speaker.said), "TTS should include options"

print("\nTest 4.5: User responds 'Rahul Sharma'")
core._handle_input_text("Rahul Sharma")
assert "919876543204@c.us" in navigated_chats, "Should navigate to Rahul Sharma"
assert "I'll call him later" in typed_messages, "Should type message"
assert core.active_context and core.active_context["task"] == "whatsapp_browser_send", "Should wait for confirm"

# Test 4.6
reset_state()
print("\nTest 4.6: Send a message to someone named like Wacar")
core._handle_input_text("Send a message to someone named like Wacar")
assert core.active_context and core.active_context["task"] == "whatsapp_fuzzy_confirm", "Should prompt for fuzzy confirmation"
assert any("Did you mean Vakar" in s for s in speaker.said), "TTS should ask for confirmation"

print("\nUser responds 'yes'")
core._handle_input_text("yes")
assert core.pending_input_task and core.pending_input_task[1] == "whatsapp_send_browser_message", "Should ask what to say"
assert any("What would you like to say" in s for s in speaker.said)

print("\nUser says 'hello world'")
core._handle_input_text("hello world")
assert "919876543203@c.us" in navigated_chats, "Should navigate to Vakar"
assert "hello world" in typed_messages, "Should type message"
assert core.active_context and core.active_context["task"] == "whatsapp_browser_send", "Should wait for confirm"

# Test 4.7
reset_state()
print("\nTest 4.7: Send a message to XYZ that blah blah")
core._handle_input_text("Send a message to XYZ that blah blah")
assert any("I couldn't find anyone named XYZ" in s for s in speaker.said), "TTS should tell user contact wasn't found"

# Test 4.8
reset_state()
print("\nTest 4.8: Send a message to Shayaan that I'm busy (Shayaan is already active)")
core._handle_input_text("Send a message to Shayaan that I'm busy")
assert not navigated_chats, "Should skip navigation since Shayaan is active"
assert "I'm busy" in typed_messages, "Should type message"
assert core.active_context and core.active_context["task"] == "whatsapp_browser_send", "Should wait for confirm"

# Test 4.9
reset_state()
print("\nTest 4.9: Send a message to 919876543210 saying hello")
core._handle_input_text("Send a message to 919876543210 saying hello")
assert "919876543210@c.us" in navigated_chats, "Should format and navigate to raw phone number"
assert "hello" in typed_messages, "Should type message"
assert core.active_context and core.active_context["task"] == "whatsapp_browser_send", "Should wait for confirm"

# Test 4.10
reset_state()
print("\nTest 4.10: Send a message to the group Project Alpha that deadline moved")
core._handle_input_text("Send a message to the group Project Alpha that deadline moved")
assert "120363043818318182@g.us" in navigated_chats, "Should resolve group name and navigate"
assert "deadline moved" in typed_messages, "Should type message"
assert core.active_context and core.active_context["task"] == "whatsapp_browser_send", "Should wait for confirm"

print("\n" + SEP)
print("ALL TESTS PASSED SUCCESSFULLY!")
print(SEP)
