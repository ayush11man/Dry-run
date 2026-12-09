"""Microphone recording in the background while the webcam loop runs."""
import threading
import wave

import numpy as np

from . import config


class Recorder:
    """Records 16 kHz mono audio from the default microphone.

    start() / stop() can be called many times; stop() returns the audio of
    the last recording as float32 numbers between -1 and 1.
    """

    def __init__(self, samplerate=config.SAMPLE_RATE, device=None):
        import sounddevice as sd
        self.sd = sd
        self.samplerate = samplerate
        self.device = device
        self._chunks, self._lock = [], threading.Lock()
        self._recording = False
        self.level = 0.0                     # live input level 0..1 for a meter
        self.stream = sd.InputStream(samplerate=samplerate, channels=1, dtype="float32",
                                     device=device, callback=self._callback, blocksize=1024)
        self.stream.start()

    def _callback(self, indata, frames, time_info, status):  # noqa: ARG002
        mono = indata[:, 0].copy()
        self.level = float(min(1.0, np.sqrt(np.mean(mono ** 2)) * 10))
        if self._recording:
            with self._lock:
                self._chunks.append(mono)

    def start(self):
        with self._lock:
            self._chunks = []
        self._recording = True

    def stop(self):
        self._recording = False
        with self._lock:
            audio = np.concatenate(self._chunks) if self._chunks else np.zeros(0, np.float32)
            self._chunks = []
        return audio

    def close(self):
        self.stream.stop()
        self.stream.close()


def save_wav(path, audio, samplerate=config.SAMPLE_RATE):
    pcm = (np.clip(audio, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(samplerate)
        wf.writeframes(pcm.tobytes())


def load_audio(path, samplerate=config.SAMPLE_RATE):
    """Any audio/video file -> float32 mono at 16 kHz (decoded with PyAV)."""
    import av
    chunks = []
    with av.open(str(path)) as container:
        if not container.streams.audio:
            raise ValueError("the file has no audio track")
        resampler = av.AudioResampler(format="s16", layout="mono", rate=samplerate)
        for frame in container.decode(audio=0):
            for out in resampler.resample(frame):
                chunks.append(out.to_ndarray().reshape(-1))
        for out in resampler.resample(None):           # flush
            chunks.append(out.to_ndarray().reshape(-1))
    if not chunks:
        return np.zeros(0, np.float32)
    return (np.concatenate(chunks).astype(np.float32) / 32768.0)
