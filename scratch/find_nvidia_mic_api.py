import sounddevice as sd

print("Searching for NVIDIA Broadcast Mic with API info...")
devices = sd.query_devices()
host_apis = sd.query_hostapis()
for i, dev in enumerate(devices):
    if "NVIDIA Broadcast" in dev['name'] and dev['max_input_channels'] > 0:
        api_name = host_apis[dev['hostapi']]['name']
        print(f"Index {i}: {dev['name']} (API: {api_name})")
