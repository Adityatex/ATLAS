import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import time
from core.speaker import Speaker

def main():
    print("Initializing Speaker...")
    s = Speaker()
    
    print("Testing EdgeTTS Butler (en-GB-RyanNeural)...")
    s.set_voice("butler")
    s.speak("Greetings, sir. I am your automated butler, operating via the cloud.")
    
    time.sleep(1)
    
    print("Testing EdgeTTS Friend (en-US-GuyNeural)...")
    s.set_voice("friend")
    s.speak("Hey man! I'm Guy, your friendly AI assistant. How is it going?")
    
    time.sleep(1)
    
    print("Testing Fallback to Piper Butler...")
    s.set_voice("piper_butler")
    s.speak("I am the fallback piper butler voice.")
    
    time.sleep(1)
    print("All tests completed.")

if __name__ == "__main__":
    main()
