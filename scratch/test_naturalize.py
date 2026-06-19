import os
from dotenv import load_dotenv

# Load .env variables
load_dotenv(r"e:\Clg Classwork\ATLAS\.env")

from core.brain import Brain

def test():
    brain = Brain()
    
    test_cases = [
        "Google Calendar is not configured.",  # Short error - should remain unchanged
        "I couldn't retrieve your calendar events.",  # Short error - should remain unchanged
        "Created 'South Korea vs Mexico match' on Friday, June 19 at 06:30 AM for 30 minutes.",  # Long event summary - should be naturalized
    ]
    
    print("Testing Brain.naturalize...")
    for text in test_cases:
        rephrased = brain.naturalize(text)
        print(f"\nOriginal: '{text}'")
        print(f"Rephrased: '{rephrased}'")

if __name__ == "__main__":
    test()
