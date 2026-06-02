import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import edge_tts
import asyncio
import io
import soundfile as sf
import time

async def main():
    print("Fetching EdgeTTS...")
    start = time.time()
    communicate = edge_tts.Communicate("Hello.", "en-US-GuyNeural")
    audio_data = b""
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio_data += chunk["data"]
            
    print(f"Fetched in {time.time() - start:.2f}s")
    
    with io.BytesIO(audio_data) as f:
        audio, sample_rate = sf.read(f)
        
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
        
    print(f"Original length: {len(audio) / sample_rate:.3f}s")
    
    # Trim logic
    threshold = 0.005 # quite low
    non_silent = np.where(np.abs(audio) > threshold)[0]
    
    if len(non_silent) > 0:
        first = non_silent[0]
        last = non_silent[-1]
        print(f"Leading silence: {first / sample_rate:.3f}s")
        print(f"Trailing silence: {(len(audio) - last) / sample_rate:.3f}s")
        trimmed = audio[first:last+1]
        print(f"Trimmed length: {len(trimmed) / sample_rate:.3f}s")
    else:
        print("Audio is entirely silent below threshold.")

asyncio.run(main())
