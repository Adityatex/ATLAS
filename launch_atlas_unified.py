import os
import subprocess
import sys
import time

def launch_atlas():
    os.environ.setdefault("OLLAMA_KEEP_ALIVE", "-1")
    os.environ.setdefault("OLLAMA_DEBUG", "0")
    print("🚀 Initializing ATLAS Desktop Environment...")
    
    # 1. Check for Ollama
    try:
        subprocess.run(["ollama", "--version"], capture_output=True, check=True)
    except:
        print("❌ Error: Ollama not found. Please install it first.")
        return

    # 2. Start Python Core in background
    print("🧠 Starting Core Engine...")
    python_executable = sys.executable
    core_proc = subprocess.Popen([python_executable, "main.py"], env=os.environ.copy())

    # 3. Wait for core to initialize bridge
    time.sleep(3)

    # 4. Start Electron HUD
    print("🖥️ Starting HUD Interface...")
    try:
        subprocess.run(["npm", "run", "launch"], shell=True)
    except KeyboardInterrupt:
        print("\n👋 Shutting down...")
    finally:
        core_proc.terminate()

if __name__ == "__main__":
    launch_atlas()
