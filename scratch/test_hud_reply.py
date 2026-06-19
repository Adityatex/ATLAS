import json
import time
import urllib.request
import threading
from core.hud_bridge import HudBridge

class MockWhatsAppAgent:
    def __init__(self):
        self.is_initialized = True
        self.sent_messages = []

    def send_to_chat(self, chat_id, text, contact_name=""):
        self.sent_messages.append(("chat", chat_id, text))
        return {"status": "sent"}

    def send_message_to_contact(self, query, text):
        self.sent_messages.append(("contact", query, text))
        return {"status": "sent"}

class MockCore:
    def __init__(self):
        self.whatsapp = MockWhatsAppAgent()
        self.persona = type("Persona", (), {"current": "butler"})()

def test_whatsapp_reply_endpoint():
    print("Initializing HudBridge with mock core...")
    core = MockCore()
    config = {
        "hud": {
            "host": "127.0.0.1",
            "port": 8769 # test port to avoid conflict
        }
    }
    
    bridge = HudBridge(core, config)
    bridge.start()
    time.sleep(1.0) # wait for server thread to start
    
    url = "http://127.0.0.1:8769/api/whatsapp/reply"
    payload = {
        "chatId": "Shayaan",
        "text": "Hey Shayaan, this is a test reply from ATLAS!"
    }
    headers = {"Content-Type": "application/json"}
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST"
    )
    
    print(f"Sending POST request to {url}...")
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            status = response.getcode()
            body = response.read().decode("utf-8")
            data = json.loads(body)
            
            print(f"Response status: {status}")
            assert status == 200, f"Expected 200, got {status}"
            assert "connection" in data, "Expected connection state in JSON response"
            
            # Wait for thread to process
            time.sleep(1.0)
            
            print(f"Sent messages log: {core.whatsapp.sent_messages}")
            assert len(core.whatsapp.sent_messages) == 1, "Expected exactly 1 sent message"
            msg_type, target, text = core.whatsapp.sent_messages[0]
            assert msg_type == "contact", "Expected name-based resolution trigger"
            assert target == "Shayaan", f"Expected target 'Shayaan', got '{target}'"
            assert text == "Hey Shayaan, this is a test reply from ATLAS!", f"Unexpected text '{text}'"
            
            print("Endpoint test passed successfully!")
            
    except Exception as e:
        print(f"Test failed with error: {e}")
        raise
    finally:
        bridge.stop()

if __name__ == "__main__":
    test_whatsapp_reply_endpoint()
