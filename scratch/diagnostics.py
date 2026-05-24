import sys
import argparse
import yaml
from pathlib import Path

# Force UTF-8 encoding on stdout for Windows compatibility with emojis
try:
    sys.stdout.reconfigure(encoding='utf-8')
except AttributeError:
    pass


# Add project root to path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

def print_section(title):
    print("\n" + "=" * 50)
    print(f"🔍 {title}")
    print("=" * 50)

def print_result(name, success, message=""):
    status = "🟢 SUCCESS" if success else "🔴 FAILED"
    details = f" - {message}" if message else ""
    print(f"[{status}] {name}{details}")

def run_config_test():
    print_section("Config & Environment Diagnostics")
    config_path = ROOT / "config" / "settings.yaml"
    if not config_path.exists():
        print_result("settings.yaml check", False, f"File not found at {config_path}")
        return None
    
    try:
        with open(config_path, "r") as f:
            cfg = yaml.safe_load(f)
        print_result("settings.yaml load", True, "Successfully loaded YAML config")
        
        # Verify essential keys
        required_sections = ["audio", "wake_word", "groq", "ollama", "hud", "browser"]
        missing = [sec for sec in required_sections if sec not in cfg]
        if missing:
            print_result("Config schema check", False, f"Missing sections: {missing}")
        else:
            print_result("Config schema check", True, "All base sections present")
        return cfg
    except Exception as e:
        print_result("settings.yaml load", False, f"Error: {e}")
        return None

def run_brain_test(cfg):
    print_section("Brain Module Diagnostics")
    try:
        from core.brain import Brain
        brain = Brain(cfg)
        print_result("Brain Instantiation", True)
        
        stats = brain.stats
        print(f"   Cloud Model: {stats.get('cloud_model')} (Available: {stats.get('cloud_available')})")
        print(f"   Local Model: {stats.get('local_model')} (Available: {stats.get('local_available')})")
        
        # Test generation with local LLM if available
        if stats.get('local_available'):
            print("   Running local generation test...")
            resp = brain.generate_response("Hello, ATLAS. Are you ready?", route="general_chat")
            print_result("Local LLM Response Test", True, f"Response: {resp}")
        else:
            print_result("Local LLM Response Test", False, "Local Ollama server is unreachable or qwen2.5 is not pulled.")
            
    except Exception as e:
        print_result("Brain Test", False, f"Error: {e}")
        import traceback
        traceback.print_exc()

def run_router_test(cfg):
    print_section("Intent Router Diagnostics")
    try:
        from core.router import IntentRouter
        router = IntentRouter(cfg)
        print_result("IntentRouter Instantiation", True)
        
        test_queries = [
            ("stop", "stop_action"),
            ("play some jazz on youtube", "youtube_play"),
            ("what is the capital of France?", "browser_search"),
            ("hello, how is the weather today?", "fast_query")
        ]
        
        print("   Running classification tests:")
        all_passed = True
        for query, expected in test_queries:
            try:
                res = router.classify(query)
                intent = res.get("intent")
                confidence = res.get("confidence", 0)
                passed = intent == expected
                if not passed:
                    all_passed = False
                print_result(f"Query: '{query}'", passed, f"Routed to: {intent} (Expected: {expected}, Conf: {confidence})")
            except Exception as ex:
                all_passed = False
                print_result(f"Query: '{query}'", False, f"Error: {ex}")
                
        print_result("Overall Routing Classifications", all_passed)
    except Exception as e:
        print_result("Intent Router Test", False, f"Error: {e}")
        import traceback
        traceback.print_exc()

def run_memory_test(cfg):
    print_section("Memory Module Diagnostics")
    try:
        from core.memory import Memory
        memory = Memory(cfg)
        print_result("Memory Instantiation", True)
        
        print("   Testing fact recording and semantic recall...")
        test_fact = "The user's favorite programming language is Python."
        memory.save_fact(test_fact)
        print_result("Save Fact", True)
        
        context = memory.get_context("What is my favorite programming language?", limit=2)
        recalled = any("favorite programming language" in doc.lower() or "python" in doc.lower() for doc in context)
        print_result("Recall Context Query", recalled, f"Context retrieved: {context}")

        
    except Exception as e:
        print_result("Memory Test", False, f"Error: {e}")
        import traceback
        traceback.print_exc()

def run_audio_test(cfg):
    print_section("Audio Pipeline Diagnostics")
    
    # 1. Imports
    try:
        import sounddevice as sd
        import soundfile as sf
        print_result("Audio Libraries Check", True, "sounddevice and soundfile imported successfully")
    except ImportError as e:
        print_result("Audio Libraries Check", False, f"ImportError: {e}")
        return

    # 2. Devices
    try:
        devices = sd.query_devices()
        input_devices = [d for d in devices if d['max_input_channels'] > 0]
        output_devices = [d for d in devices if d['max_output_channels'] > 0]
        print_result("Device Enumeration", True, f"Found {len(input_devices)} input(s) and {len(output_devices)} output(s)")
        print(f"   Default Input: {sd.query_devices(kind='input').get('name')}")
        print(f"   Default Output: {sd.query_devices(kind='output').get('name')}")
    except Exception as e:
        print_result("Device Enumeration", False, f"Error: {e}")

    # 3. Speaker TTS
    try:
        from core.speaker import Speaker
        speaker = Speaker(cfg)
        print_result("Speaker Instantiation", True)
        print("   Testing sound generation / TTS...")
        speaker.speak("Diagnostics test check.")
        print_result("TTS Speak Output", True, "Successfully completed beep / text speech attempt")
    except Exception as e:
        print_result("Speaker Test", False, f"Error: {e}")

    # 4. Listener / Whisper
    try:
        from core.listener import Listener
        listener = Listener(cfg)
        print_result("Listener Instantiation", True)
        print(f"   Whisper model path: {listener._backend.model_path}")
        print(f"   Whisper model available: {listener._backend.available}")
    except Exception as e:
        print_result("Listener Test", False, f"Error: {e}")

def run_wake_test(cfg):
    print_section("VAD & Wake-Word Diagnostics")
    
    # 1. ONNX Runtime & Wake engine check
    try:
        import onnxruntime as ort
        print_result("ONNX Runtime Check", True, f"onnxruntime imported successfully (Version: {ort.__version__})")
    except ImportError as e:
        print_result("ONNX Runtime Check", False, f"ImportError: {e}")
    
    # 2. VAD
    try:
        from core.vad import VadDetector
        vad = VadDetector()
        print_result("VAD Detector Instantiation", True)
    except Exception as e:
        print_result("VAD Detector Instantiation", False, f"Error: {e}")

    # 3. Wake Word Engine
    try:
        from core.wake_word import WakeWordEngine
        model_path = ROOT / cfg.get("wake_word", {}).get("model_path", "")
        print(f"   Target Wake-Word Model: {model_path}")
        if not model_path.exists():
            print_result("Wake-Word Model Existence", False, "ONNX model file not found in path")
        else:
            print_result("Wake-Word Model Existence", True)
            
        ww = WakeWordEngine(cfg, on_wake=lambda: print("WOKE UP!"))
        print_result("WakeWordEngine Instantiation", True)
    except Exception as e:
        print_result("WakeWordEngine Instantiation", False, f"Error: {e}")

def main():
    parser = argparse.ArgumentParser(description="ATLAS Core Modules Diagnostic Tool")
    parser.add_argument(
        "--module",
        choices=["all", "config", "brain", "router", "memory", "audio", "wake"],
        default="all",
        help="Specify the module to run diagnostics for (default: all)"
    )
    args = parser.parse_args()
    
    print("==================================================")
    print("🛡️  ATLAS System Diagnostics Utility")
    print("==================================================")
    
    cfg = run_config_test()
    if cfg is None:
        print("❌ Cannot proceed with remaining tests: configuration file invalid or missing.")
        sys.exit(1)
        
    m = args.module
    if m == "all" or m == "brain":
        run_brain_test(cfg)
    if m == "all" or m == "router":
        run_router_test(cfg)
    if m == "all" or m == "memory":
        run_memory_test(cfg)
    if m == "all" or m == "wake":
        run_wake_test(cfg)
    if m == "all" or m == "audio":
        run_audio_test(cfg)

if __name__ == "__main__":
    main()
