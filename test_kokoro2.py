
from kokoro_onnx import Kokoro
kokoro = Kokoro('models/kokoro/kokoro-v0_19.onnx', 'models/kokoro/voices.bin')
print(kokoro.get_voices())

