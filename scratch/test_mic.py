import sounddevice as sd

fs = 16000
device_index = 68

try:
    print(f"Testing device {device_index}...")
    def callback(indata, frames, time, status):
        pass
    with sd.InputStream(samplerate=fs, channels=1, callback=callback, device=device_index):
        print("Successfully opened stream!")
except Exception as e:
    print(f"Error: {e}")
