import numpy as np


class VadDetector:
    def __init__(self, speech_threshold=0.02, silence_duration=0.8, pre_speech_timeout=5.0, max_record_time=15.0, hangover_duration=0.25):
        self.speech_threshold = speech_threshold
        self.silence_duration = silence_duration
        self.pre_speech_timeout = pre_speech_timeout
        self.max_record_time = max_record_time
        self.hangover_duration = hangover_duration
        self._reset_state()

    def _reset_state(self):
        self._silent_samples = 0
        self._speech_samples = 0
        self._has_speech = False
        self._total_samples = 0
        self._last_speech_samples = 0

    def is_speech(self, frame):
        energy = np.sqrt(np.mean(frame ** 2))
        return energy > self.speech_threshold

    def process_frame(self, frame, sample_rate):
        frame_samples = len(frame)
        self._total_samples += frame_samples
        if self.is_speech(frame):
            self._speech_samples += frame_samples
            self._silent_samples = 0
            self._has_speech = True
            self._last_speech_samples = self._total_samples
        else:
            self._silent_samples += frame_samples
        elapsed = self._total_samples / sample_rate
        return self._should_stop(elapsed, sample_rate)

    def _should_stop(self, elapsed, sample_rate):
        if elapsed > self.max_record_time:
            return True
        if not self._has_speech and elapsed > self.pre_speech_timeout:
            return True
        if self._has_speech:
            samples_since_speech = self._total_samples - self._last_speech_samples
            if samples_since_speech < int(self.hangover_duration * sample_rate):
                return False
            silence_sec = self._silent_samples / sample_rate
            if silence_sec > self.silence_duration:
                return True
        return False

    def reset(self):
        self._reset_state()

    @property
    def stats(self):
        return {
            "speech_threshold": self.speech_threshold,
            "silence_duration": self.silence_duration,
            "pre_speech_timeout": self.pre_speech_timeout,
            "max_record_time": self.max_record_time,
            "hangover_duration": self.hangover_duration,
            "has_speech": self._has_speech,
            "speech_samples": self._speech_samples,
            "silent_samples": self._silent_samples,
            "total_samples": self._total_samples,
            "last_speech_samples": self._last_speech_samples,
        }
