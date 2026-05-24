import sounddevice as sd

print("Available Audio Devices:")
devices = sd.query_devices()
for i, dev in enumerate(devices):
    if dev['max_input_channels'] > 0:
        print(f"Index {i}: {dev['name']} (Input Channels: {dev['max_input_channels']})")
