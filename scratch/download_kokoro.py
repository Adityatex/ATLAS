import os
import sys
import shutil
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "models" / "kokoro"
MODEL_PATH = MODEL_DIR / "kokoro-v0_19.onnx"
VOICES_PATH = MODEL_DIR / "voices.bin"

MODEL_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files/kokoro-v0_19.onnx"
VOICES_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files/voices.bin"

def download_file(url, dest_path):
    print(f"\n[INFO] Downloading {url}...")
    print(f"[INFO] Saving to {dest_path}")
    
    headers = {"User-Agent": "ATLAS-Agent/1.0"}
    try:
        response = requests.get(url, stream=True, headers=headers, timeout=30)
        response.raise_for_status()
        
        total_size = int(response.headers.get('content-length', 0))
        block_size = 1024 * 1024 # 1MB blocks
        downloaded = 0
        
        with open(dest_path, 'wb') as f:
            for data in response.iter_content(block_size):
                f.write(data)
                downloaded += len(data)
                if total_size:
                    percent = int((downloaded / total_size) * 100)
                    sys.stdout.write(f"\rProgress: [{('=' * (percent // 2)):<50}] {percent}% ({downloaded / (1024*1024):.1f} MB / {total_size / (1024*1024):.1f} MB)")
                    sys.stdout.flush()
                else:
                    sys.stdout.write(f"\rDownloaded: {downloaded / (1024*1024):.1f} MB")
                    sys.stdout.flush()
        print("\n[SUCCESS] Download completed!")
        return True
    except Exception as e:
        print(f"\n[ERROR] Failed to download {url}: {e}")
        return False

def main():
    print("=" * 60)
    print("                KOKORO TTS ASSETS DOWNLOADER")
    print("=" * 60)
    
    # 1. Create model directory
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    print(f"[INFO] Verified model directory at {MODEL_DIR}")
    
    # 2. Handle voices.bin
    scratch_voices_bin = ROOT / "scratch" / "voices.bin"
    if scratch_voices_bin.exists():
        try:
            shutil.copy2(scratch_voices_bin, VOICES_PATH)
            print(f"[INFO] Copied voices.bin from {scratch_voices_bin} to {VOICES_PATH} ({VOICES_PATH.stat().st_size / 1024:.1f} KB)")
        except Exception as e:
            print(f"[WARNING] Failed to copy local voices.bin: {e}. Will attempt downloading.")
            download_file(VOICES_URL, VOICES_PATH)
    else:
        print("[INFO] Local voices.bin not found. Downloading from Hugging Face...")
        download_file(VOICES_URL, VOICES_PATH)
        
    # 3. Handle model file
    if MODEL_PATH.exists() and MODEL_PATH.stat().st_size > 300 * 1024 * 1024:
        print(f"[INFO] Kokoro model already exists at {MODEL_PATH} ({MODEL_PATH.stat().st_size / (1024*1024):.1f} MB)")
    else:
        success = download_file(MODEL_URL, MODEL_PATH)
        if not success:
            print("[ERROR] Failed to download Kokoro ONNX model.")
            sys.exit(1)
            
    print("\n" + "=" * 60)
    print("               KOKORO TTS ASSETS ARE READY!")
    print("=" * 60)

if __name__ == "__main__":
    main()
