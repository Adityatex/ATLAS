import sounddevice as sd
print("Finding USB and Default devices using reliable APIs (MME/WASAPI):")
devices = sd.query_devices()
for i, dev in enumerate(devices):
    if dev['max_input_channels'] > 0:
        api_name = sd.query_hostapis(dev['hostapi'])['name']
        if 'USB' in dev['name'] or 'Microphone' in dev['name']:
            if api_name in ['MME', 'Windows WASAPI', 'Windows DirectSound']:
                print(f"[{i}] {dev['name']} ({api_name})")
