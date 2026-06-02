import asyncio
import io
import soundfile as sf
import edge_tts

async def main():
    communicate = edge_tts.Communicate("Hello world, this is a test.", "en-US-AriaNeural")
    audio_data = b""
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio_data += chunk["data"]
    
    print(f"Got {len(audio_data)} bytes of audio.")
    
    with io.BytesIO(audio_data) as f:
        audio, sample_rate = sf.read(f)
        print(f"Sample rate: {sample_rate}, Shape: {audio.shape}")

asyncio.run(main())
