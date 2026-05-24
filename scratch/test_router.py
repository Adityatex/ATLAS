from core.router import IntentRouter
from pprint import pprint

router = IntentRouter()

examples = [
    "Delete the main.py file right now.",
    "Search the web for the latest weather in New York.",
    "Open the terminal.",
    "What's the capital of France?",
    "Hey ATLAS, can you remember that my favorite color is blue?",
    "Mute the volume.",
    "Can you scan my screen and tell me what you see?",
    "I just wanna talk..."
]

for text in examples:
    print(f"\n--- Text: {text} ---")
    result = router.classify(text)
    pprint(result)
    is_allowed = router.execute_permission_gate(result['intent'])
    print(f"Allowed to Execute: {is_allowed}")
