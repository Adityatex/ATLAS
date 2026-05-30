import time
from pathlib import Path
from kokoro_onnx import Kokoro
import soundfile as sf

model_path = "models/kokoro/kokoro-v0_19.onnx"
voices_path = "models/kokoro/voices.bin"
k = Kokoro(model_path, voices_path)

text = "Hello! I am ATLAS, an advanced intelligence here to serve and assist you, Sir. How may I be of service today?"

import re
def split_sentences(text):
    sentences = re.split(r'([.!?]+|\n+)', text)
    result = []
    current = ""
    for i in range(len(sentences)):
        if i % 2 == 0:
            current += sentences[i]
        else:
            current += sentences[i]
            if current.strip():
                result.append(current.strip())
            current = ""
    if current.strip():
        result.append(current.strip())
    return result

print("Testing split sentences...")
start = time.time()
for s in split_sentences(text):
    s_start = time.time()
    audio, sr = k.create(s, voice="bm_lewis", speed=1.0)
    print(f"Generated '{s}' in {time.time() - s_start:.3f}s (audio len: {len(audio)/sr:.3f}s)")
print(f"Total split time: {time.time() - start:.3f}s")

print("\nTesting full create...")
start = time.time()
audio, sr = k.create(text, voice="bm_lewis", speed=1.0)
print(f"Total full create time: {time.time() - start:.3f}s (audio len: {len(audio)/sr:.3f}s)")

import asyncio
async def test_stream():
    print("\nTesting create_stream...")
    start = time.time()
    async for audio, sr in k.create_stream(text, voice="bm_lewis", speed=1.0):
        print(f"Stream yielded chunk in {time.time() - start:.3f}s (audio len: {len(audio)/sr:.3f}s)")
        start = time.time()

asyncio.run(test_stream())
