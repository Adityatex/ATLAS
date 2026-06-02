
import asyncio
from kokoro_onnx import Kokoro
kokoro = Kokoro('models/kokoro/kokoro-v0_19.onnx', 'models/kokoro/voices.bin')
async def test():
    stream = kokoro.create_stream('Hello world', voice='bm_daniel', speed=1.0, lang='en-us')
    async for samples, sr in stream:
        print(len(samples), sr)
asyncio.run(test())

