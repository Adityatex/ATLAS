import sounddevice as sd

print("Searching for NVIDIA Broadcast Mic...")
devices = sd.query_devices()
found = False
for i, dev in enumerate(devices):
    if "NVIDIA Broadcast" in dev['name'] and dev['max_input_channels'] > 0:
        print(f"FOUND: Index {i}: {dev['name']} (Input Channels: {dev['max_input_channels']})")
        found = True

if not found:
    print("NVIDIA Broadcast Mic NOT found. Listing all input devices instead:")
    for i, dev in enumerate(devices):
        if dev['max_input_channels'] > 0:
            print(f"Index {i}: {dev['name']}")
