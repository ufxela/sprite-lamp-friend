"""
Meta Bridge + Mic abstraction

Documented in wakeword.py - this file holds the HTTP endpoint Glue uses.

Usage in main.py:
  from voice import VoiceRouter
  router = VoiceRouter(config.voice, glue_callback)
  router.start()
"""
from .wakeword import VoiceListenerBase, VoiceCommand, parse_intent, OpenWakeWordDetector, WhisperSTT, MetaBridgeListener
import threading, queue, sounddevice as sd
from typing import Callable

class VoiceRouter:
    def __init__(self, cfg, on_command: Callable[[VoiceCommand],None]):
        self.cfg = cfg
        self.on_command = on_command
        mode = cfg.mode if hasattr(cfg,"mode") else cfg.get("mode","meta_bridge")
        self.mode = mode
        self.listener: VoiceListenerBase = None
        if mode == "meta_bridge":
            port = cfg.get("port",8765) if isinstance(cfg, dict) else 8765
            self.listener = MetaBridgeListener(port=port, on_command=on_command)
        elif mode == "direct_mic":
            self.listener = DirectMicListener(cfg, on_command)
        else:
            self.listener = KeyboardTestListener(on_command)

    def start(self):
        if self.listener: self.listener.start()
    def stop(self):
        if self.listener: self.listener.stop()

# ------------------------------------------------------------------
# Direct mic (USB mic or BT headset paired to Pi)
# Pi 3: use 16k mono, block 0.5s
# ------------------------------------------------------------------
class DirectMicListener(VoiceListenerBase):
    def __init__(self, cfg, on_command):
        super().__init__(on_command)
        self.cfg = cfg
        self.detector = OpenWakeWordDetector(threshold=getattr(cfg,"wake_threshold",0.5))
        self.stt = WhisperSTT(model=getattr(cfg,"whisper_model","tiny.en"))
        self._thread = None

    def start(self):
        super().start()
        self.stt.load()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self):
        try:
            import sounddevice as sd, numpy as np, tempfile, scipy.io.wavfile
        except ImportError:
            print("[DirectMic] sounddevice missing. pip install sounddevice")
            return
        import queue
        q = queue.Queue()
        def callback(indata, frames, time, status):
            q.put(indata.copy())
        try:
            with sd.InputStream(samplerate=16000, channels=1, callback=callback):
                buf = []
                while self.running:
                    chunk = q.get()
                    buf.append(chunk)
                    if len(buf) > 20:  # ~1 sec @ 16k/512 frames
                        # naive concat for wake word
                        import numpy as np
                        audio = np.concatenate(buf)
                        buf = buf[-10:]
                        if self.detector.is_wake(audio):
                            # capture 2 sec for STT
                            import numpy as np, tempfile, os
                            full = np.concatenate(buf[-40:])
                            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                                from scipy.io import wavfile
                                wavfile.write(tf.name, 16000, (full*32767).astype("int16"))
                                text = self.stt.transcribe(tf.name)
                                os.unlink(tf.name)
                            intent = parse_intent(text)
                            if intent!="unknown":
                                self.on_command(VoiceCommand(text=text, intent=intent, confidence=0.7, source="direct_mic"))
        except Exception as e:
            print(f"[DirectMic] error: {e}")

class KeyboardTestListener(VoiceListenerBase):
    def start(self):
        super().start()
        def loop():
            while self.running:
                try:
                    txt = input("Type command (e.g. 'hey sprite turn my light on'): ")
                except EOFError: break
                intent = parse_intent(txt)
                self.on_command(VoiceCommand(text=txt, intent=intent, confidence=1.0, source="keyboard"))
        threading.Thread(target=loop, daemon=True).start()

__all__ = ["VoiceRouter","VoiceCommand"]
