import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

try:
    import numpy as np
    # Monkey-patch np.load to allow pickle for loading serialized voices
    original_load = np.load
    def patched_load(*args, **kwargs):
        kwargs['allow_pickle'] = True
        return original_load(*args, **kwargs)
    np.load = patched_load

    from kokoro_onnx import Kokoro
    print("Import successful!")
    
    model_path = ROOT / "models" / "kokoro" / "kokoro-v0_19.onnx"
    voices_path = ROOT / "models" / "kokoro" / "voices.bin"
    
    print(f"Model path: {model_path} (Exists: {model_path.exists()})")
    print(f"Voices path: {voices_path} (Exists: {voices_path.exists()})")
    
    print("Instantiating Kokoro...")
    kokoro = Kokoro(str(model_path), str(voices_path))
    print("Instantiation successful!")
    
    print("Synthesizing 'Hello'...")
    audio, sr = kokoro.create("Hello", voice="bm_lewis", speed=1.0)
    print(f"Success! Audio shape: {audio.shape}, Sample rate: {sr}")
    
except Exception as e:
    print(f"Error encountered: {e}")
    traceback.print_exc()
