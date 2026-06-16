import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil


ROOT = Path(__file__).resolve().parent


def _python_command():
    venv_python = ROOT / ".venv" / "Scripts" / "python.exe"
    if venv_python.exists():
        return str(venv_python)
    return sys.executable


def _npm_command():
    if os.name == "nt":
        return "npm.cmd"
    return "npm"


def _relay_filtered_output(stream):
    if stream is None:
        return

    try:
        for line in iter(stream.readline, ""):
            if not line:
                break
            if "debug_utils.cc" in line or "Hit debug scenario" in line:
                continue
            print(line, end="")
    finally:
        try:
            stream.close()
        except Exception:
            pass


def ensure_ollama_server(models_path):
    """Restarts Ollama with the correct models directory."""
    print(f"Setting OLLAMA_MODELS to {models_path}")
    os.environ["OLLAMA_MODELS"] = models_path
    os.environ["OLLAMA_KEEP_ALIVE"] = "-1"
    os.environ.setdefault("OLLAMA_DEBUG", "0")
    
    # Try to stop existing Ollama to ensure it picks up the new environment
    if os.name == "nt":
        subprocess.run(["taskkill", "/f", "/im", "ollama.exe"], capture_output=True)
        subprocess.run(["taskkill", "/f", "/im", "ollama_app.exe"], capture_output=True)
    
    # Start Ollama server in background
    print("🌩️ Starting Ollama server...")
    proc = subprocess.Popen(
        ["ollama", "serve"],
        env=os.environ,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(2) # Give it a moment to start
    return proc

def main() -> int:
    ROOT = Path(__file__).resolve().parent
    models_path = str(ROOT / "models" / "ollama")
    ollama_proc = ensure_ollama_server(models_path)

    backend_env = os.environ.copy()
    backend_env["PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION"] = "python"
    
    # Ensure Ollama uses our local models directory
    models_path = str(ROOT / "models" / "ollama")
    backend_env["OLLAMA_MODELS"] = models_path
    backend_env["OLLAMA_KEEP_ALIVE"] = "-1"
    os.environ["OLLAMA_MODELS"] = models_path
    os.environ["OLLAMA_KEEP_ALIVE"] = "-1"
    
    backend = subprocess.Popen(
        [_python_command(), str(ROOT / "main.py")],
        cwd=str(ROOT),
        env=backend_env,
    )

    electron_env = os.environ.copy()
    electron_env.pop("ELECTRON_ENABLE_LOGGING", None)
    electron_env.pop("ELECTRON_ENABLE_STACK_DUMPING", None)
    electron_env.pop("ELECTRON_LOG_LEVEL", None)
    electron_env["ELECTRON_NO_ATTACH_CONSOLE"] = "1"

    electron = subprocess.Popen(
        [_npm_command(), "run", "start"],
        cwd=str(ROOT),
        env=electron_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )

    electron_output = threading.Thread(target=_relay_filtered_output, args=(electron.stdout,), daemon=True)
    electron_output.start()

    exit_code = 0

    try:
        exit_code = electron.wait()
    except KeyboardInterrupt:
        exit_code = 130
    finally:
        def kill_tree(pid):
            try:
                parent = psutil.Process(pid)
                children = parent.children(recursive=True)
                # Terminate children gracefully first
                for child in children:
                    try:
                        child.terminate()
                    except psutil.NoSuchProcess:
                        pass
                
                _, alive = psutil.wait_procs(children, timeout=3)
                
                # Force kill remaining
                for child in alive:
                    try:
                        child.kill()
                    except psutil.NoSuchProcess:
                        pass
                
                # Kill parent
                try:
                    parent.terminate()
                    parent.wait(timeout=3)
                except (psutil.NoSuchProcess, psutil.TimeoutExpired):
                    try:
                        parent.kill()
                    except psutil.NoSuchProcess:
                        pass
            except psutil.NoSuchProcess:
                pass

        if backend.poll() is None:
            try:
                kill_tree(backend.pid)
            except KeyboardInterrupt:
                pass

        if electron.poll() is None:
            try:
                kill_tree(electron.pid)
            except KeyboardInterrupt:
                pass
            
        if ollama_proc and ollama_proc.poll() is None:
            try:
                kill_tree(ollama_proc.pid)
            except KeyboardInterrupt:
                pass

        electron_output.join(timeout=2)

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
