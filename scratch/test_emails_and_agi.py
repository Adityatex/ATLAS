import os
from dotenv import load_dotenv

# Load .env variables
load_dotenv(r"e:\Clg Classwork\ATLAS\.env")

from core.router import IntentRouter

def test():
    print("Initializing IntentRouter...")
    router = IntentRouter()
    
    test_queries = [
        "Do I have any new emails?",
        "Check for any new emails.",
        "What's the difference between AI and AGI and how far along are we on that road?"
    ]
    
    for query in test_queries:
        print(f"\nQuery: '{query}'")
        try:
            # We can classify directly via IntentRouter
            result = router.classify(query)
            print(f"IntentRouter.classify result: {result}")
            
            # Let's also check domain classification directly
            domain = router._classifier._classify_domain(query)
            print(f"Domain classification: {domain}")
        except Exception as e:
            print(f"Error: {e}")

if __name__ == "__main__":
    test()
