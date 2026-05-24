import sys
import os

# Add project root to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from core.brain import Brain
from core.router import IntentRouter

def test_conversational_intents():
    try:
        brain = Brain()
        router = IntentRouter()
    except Exception as e:
        print(f"Failed to initialize models. Is Ollama running? Error: {e}")
        return

    test_cases = [
        "Hey Atlas, I've had a really long day at work today and I'm exhausted. Do you mind putting on some relaxing lofi music on YouTube for me?",
        "I was talking to Sarah earlier and I completely forgot if I replied. Could you do me a favor and check my unread emails real quick?",
        "This weather is absolutely crazy today! Speaking of which, what's the capital of Australia again? I keep forgetting.",
        "Man, this beat is amazing. Definitely make sure you add this to my liked songs before it finishes."
    ]

    print("--- Testing Conversational Intent Routing (Live via Ollama) ---")
    for text in test_cases:
        print(f"\n[User Query]: '{text}'")
        
        # 1. Check Gatekeeper Route
        route_result = router.classify(text)
        route = route_result['intent']
        print(f"[Gatekeeper Route]: {route} (Confidence: {route_result.get('confidence', 'N/A')})")
        
        # 2. Get Brain's Tool Selection
        # We force "LOCAL_TOOL" to specifically test the 3B model's tool selection logic
        print("[Testing Brain Tool Selection (Forced LOCAL_TOOL)]...")
        try:
            response = brain.generate_response(text, route="LOCAL_TOOL")
            print(f"[Brain Output]: {response.strip()}")
        except Exception as e:
            print(f"[Brain Output]: ERROR - {e}")

if __name__ == "__main__":
    test_conversational_intents()
