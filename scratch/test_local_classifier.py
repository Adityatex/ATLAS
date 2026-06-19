import json
import requests

def test_prompt(prompt, queries):
    print("=" * 60)
    print("Testing optimized prompt:")
    print(prompt[:300] + "...")
    print("-" * 60)
    
    for query in queries:
        try:
            r = requests.post(
                "http://127.0.0.1:11434/api/chat",
                json={
                    "model": "liquidai/lfm2.5-1.2b-instruct",
                    "messages": [{"role": "user", "content": prompt + f"\n\nUser request: {query}"}],
                    "stream": False,
                    "format": "json",
                    "options": {"temperature": 0.0, "num_predict": 50},
                },
                timeout=10,
            )
            r.raise_for_status()
            content = r.json().get("message", {}).get("content", "").strip()
            print(f"Query: '{query}' -> Response: {content}")
        except Exception as e:
            print(f"Query: '{query}' -> Error: {e}")

queries = [
    "What's the difference between AI and AGI and how far along are we on that road?",
    "Do I have any new emails?",
    "Check for any new emails.",
    "Tell me a joke.",
    "Who are you?",
    "Who is the current prime minister of India?"
]

prompt_optimized = (
    "You are ATLAS's domain classifier. Categorize the user's request into exactly one of these domains:\n"
    "1. chat: Casual conversation, greeting, jokes, personal/identity questions, remembering user preferences, vision analysis.\n"
    "2. communication: WhatsApp, email, messages, calendar, scheduling, meetings, reminders, tasks, checking inbox.\n"
    "3. system: Desktop apps, files, folders, volume, status, workflows.\n"
    "4. web: Web browsing, factual search, concept explanations, comparisons, queries that benefit from a Google Search.\n"
    "5. media: Playing music, Spotify, YouTube, play/pause controls.\n\n"
    "Rules:\n"
    "- If the user asks to 'play' or 'put on' a song, video, artist, album, or playlist, MUST choose 'media'.\n"
    "- If the user asks about emails, messages, calendar, meetings, schedules, or tasks, MUST choose 'communication'.\n"
    "- If the user is asking a factual question, a comparison, a concept definition, or a search query (e.g. 'What is the difference...', 'Who is the prime minister...'), MUST choose 'web'.\n"
    "- If the user is just making casual conversation, greeting you, or asking a personal/identity question (e.g. 'tell me a joke', 'who are you', 'how are you'), MUST choose 'chat'.\n"
    "- Output ONLY a JSON object with the key 'domain'. Example: {\"domain\": \"chat\"}\n"
)

if __name__ == "__main__":
    test_prompt(prompt_optimized, queries)
