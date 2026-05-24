import sounddevice as sd

nvidia_indices = [2, 15, 31]
for idx in nvidia_indices:
    try:
        info = sd.query_devices(idx, 'input')
        print(f"Index {idx}: {info['name']}")
        print(f"  Default Sample Rate: {info['default_samplerate']}")
        # Test 16000
        try:
            sd.check_input_settings(device=idx, samplerate=16000, channels=1)
            print(f"  16000 Hz: Supported")
        except Exception as e:
            print(f"  16000 Hz: NOT Supported ({e})")
    except Exception as e:
        print(f"Index {idx}: Error querying ({e})")
