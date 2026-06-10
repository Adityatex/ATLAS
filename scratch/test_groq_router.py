import os
from dotenv import load_dotenv

# Load .env variables
load_dotenv(r"e:\Clg Classwork\ATLAS\.env")

from core.router import GroqToolRouter, IntentRouter

def test_groq_router():
    print("Initializing IntentRouter...")
    router = IntentRouter()
    
    print("\nTesting GroqToolRouter directly...")
    groq_router = router._classifier
    
    # Check if available (this tests Ollama base availability, might be False if Ollama is off)
    # But GroqToolRouter's route method might fail if self.available is False
    # Let's see if we need Ollama for domain classification. 
    # Wait, _classify_domain uses requests.post to self.host (Ollama)
    
    test_queries = [
        "Play some music by The Weeknd",
        "Send a message to John on WhatsApp",
        "What's the weather like today?",
        "Open Spotify"
    ]
    
    for query in test_queries:
        print(f"\nQuery: '{query}'")
        try:
            result = groq_router.route(query)
            print(f"Result: {result}")
        except Exception as e:
            print(f"Error: {e}")

if __name__ == "__main__":
    test_groq_router()
