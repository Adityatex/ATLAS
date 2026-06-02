
import requests
import os
from kokoro_onnx import Kokoro
print('Downloading voices-v1.0.bin...')
url = 'https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin'
r = requests.get(url)
with open('voices_temp_v1.bin', 'wb') as f: f.write(r.content)

print('Downloading kokoro-v1.0.onnx...')
url_model = 'https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx'
r2 = requests.get(url_model)
with open('kokoro_temp_v1.onnx', 'wb') as f: f.write(r2.content)

kokoro = Kokoro('kokoro_temp_v1.onnx', 'voices_temp_v1.bin')
print(kokoro.get_voices())

