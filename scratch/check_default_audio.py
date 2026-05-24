import sounddevice as sd

default_in = sd.default.device[0]
devices = sd.query_devices()
print(f"Default Input Device Index: {default_in}")
print(f"Name: {devices[default_in]['name']}")
